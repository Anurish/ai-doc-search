from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.routes.retrieval import Search, filter_document_versions
from app.document_policy import PolicyMetadata, extract_policy_metadata
from app.models.documents import Document


def test_date_boundaries_and_unknown_validity():
    start = date(2030, 1, 1)
    end = date(2031, 1, 1)
    historical = PolicyMetadata(valid_from=start, valid_to=end, status="superseded")
    replacement = PolicyMetadata(valid_from=end, open_ended=True, status="published")
    assert not historical.effective_on(date(2029, 12, 31))
    assert historical.effective_on(start)
    assert historical.effective_on(date(2030, 12, 31))
    assert not historical.effective_on(end)
    assert replacement.effective_on(end)
    assert not replacement.effective_on(start)
    assert not PolicyMetadata(valid_from=start).effective_on(start)
    assert not PolicyMetadata(published_at=start).effective_on(start)
    assert not PolicyMetadata(valid_from=start, open_ended=True, status="draft").effective_on(start)
    assert not historical.overlaps(replacement)
    assert historical.overlaps(PolicyMetadata(valid_from=start, open_ended=True))
    with pytest.raises(ValidationError):
        PolicyMetadata(valid_from=start, valid_to=start)
    with pytest.raises(ValidationError):
        PolicyMetadata(open_ended=True)


def test_pre_filter_keeps_overlapping_scoped_versions_and_allows_comparison():
    family = uuid4()
    first, second, future, undated = [uuid4() for _ in range(4)]
    documents = {
        doc_id: Document(policy_metadata=metadata.model_dump(mode="json"))
        for doc_id, metadata in (
            (first, PolicyMetadata(document_family_id=family, valid_from=date(2030, 1, 1), open_ended=True)),
            (second, PolicyMetadata(document_family_id=family, valid_from=date(2030, 7, 1), open_ended=True)),
            (future, PolicyMetadata(document_family_id=family, valid_from=date(2035, 1, 1), open_ended=True)),
            (undated, PolicyMetadata(document_family_id=family)),
        )
    }
    base = Search(document_ids=list(documents), query="airfield lighting", document_family_id=family)
    assert set(filter_document_versions(documents, base)) == set(documents)
    assert set(filter_document_versions(documents, base.model_copy(update={"as_of": date(2031, 1, 1)}))) == {
        first, second,
    }


def test_ingestion_only_extracts_explicit_unambiguous_declarations():
    metadata = extract_policy_metadata(
        "Operations | Effective January 1, 2030\nValid to: 2031-01-01\n"
        "Published on 2029-12-24\nVersion: 2.1\nEmployees submit reports by 2030-03-31."
    )
    assert metadata is not None
    assert metadata.valid_from == date(2030, 1, 1)
    assert metadata.valid_to == date(2031, 1, 1)
    assert metadata.published_at == date(2029, 12, 24)
    assert metadata.version == "2.1"
    assert not metadata.verified
    assert not metadata.open_ended
    assert extract_policy_metadata("Effective: 2029-01-01\nValid from: 2030-01-01") is None
    assert extract_policy_metadata("Reports are due January 1, 2030") is None
