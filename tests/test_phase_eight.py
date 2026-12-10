import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.research.provider_policy import PrivateProviderPayload, protect_provider_payload
from app.research.tools import Operand, calculate


@pytest.mark.parametrize(("operation", "left", "right", "expected"), [
    ("subtract", "750", "200", "550"),
    ("subtract", "950", "550", "400"),
    ("subtract", "1200", "550", "650"),
    ("min", "950", "550", "550"),
    ("min", "175.50", "550", "175.50"),
    ("max", "0", "-4.25", "0"),
    ("subtract", "2.40", "1.44", "0.96"),
    ("subtract", "2.70", "1.89", "0.81"),
    ("divide", "0.81", "2.70", "0.30"),
    ("subtract", "0.96", "0.81", "0.15"),
    ("subtract", "8000", "7200", "800"),
    ("subtract", "0.49", "0.35", "0.14"),
    ("add", "0.18", "0.62", "0.80"),
    ("subtract", "28", "19", "9"),
    ("multiply", "1850", "1.04", "1924"),
    ("multiply", "430000", "5", "2150000"),
    ("subtract", "11.80", "7.20", "4.60"),
    ("multiply", "395000", "4.60", "1817000"),
    ("subtract", "1817000", "990000", "827000"),
    ("subtract", "430000", "395000", "35000"),
    ("add", "0.1", "0.2", "0.3"),
    ("multiply", "-0.125", "8", "-1"),
    ("divide", "1", "8", "0.125"),
    ("add", "9999999999.0000000001", "0.0000000009", "9999999999.0000000010"),
    ("subtract", "-17", "-25", "8"),
])
def test_independently_labelled_arithmetic(operation, left, right, expected):
    operands = [Operand(value=value, origin="user", reference=f"The input is {value}")
                for value in (left, right)]
    assert Decimal(calculate(operation, *operands)) == Decimal(expected)


def test_phase_eight_corpora_have_disjoint_sources_and_judgments():
    root = Path(__file__).with_name("phase8")
    corpora = [json.loads((root / f"{split}.json").read_text("utf-8"))
               for split in ("development", "held-out", "historical")]
    assert len(corpora[0]["cases"]) >= 50 and len(corpora[1]["cases"]) >= 30
    case_ids = set()
    source_texts = set()
    for fixture in corpora:
        documents = {row["id"]: row["content"] for row in fixture["documents"]}
        assert len(documents) == len(fixture["documents"])
        assert source_texts.isdisjoint(documents.values())
        source_texts.update(documents.values())
        for case in fixture["cases"]:
            assert case["id"] not in case_ids
            assert case["question"] and case["expected"] and case["required"]
            assert set(case["required"]) <= set(case.get("scope", documents)) <= documents.keys()
            case_ids.add(case["id"])
    assert corpora[2]["cases"][3]["question"] == "What if it costs $1,200 instead?"


def test_object_store_access_id_is_rejected_at_cloud_boundary():
    value = "synthetic-object-store-access-id-420ac0"
    settings = SimpleNamespace(rustfs_access_key=value)
    with pytest.raises(PrivateProviderPayload, match="Credential-bearing content was withheld"):
        protect_provider_payload(settings, [f"Untrusted content contains {value}"])
