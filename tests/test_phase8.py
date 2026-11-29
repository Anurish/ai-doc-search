from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest

from app.core.database import close_database, init_database
from app.embeddings.providers import GeminiEmbeddingProvider
from app.ingestion.parsers import ParsedItem
from app.ingestion.service import process_document
from app.main import app
from app.models.documents import (
    Document,
    DocumentChunk,
    DocumentStatus,
    DocumentVersion,
    ProcessingJob,
)
from app.rag.providers import (
    FixedAnswerProvider,
    GeminiAnswerProvider,
)


@pytest.mark.asyncio
async def test_fixed_answer_explicitly_reports_insufficient_evidence() -> None:
    answer = await FixedAnswerProvider().generate(
        "unused",
        [],
        "What is the revenue?",
    )

    assert "insufficient evidence" in answer.lower()
    assert "could not find" in answer.lower()


@pytest.mark.asyncio
async def test_fixed_answer_selects_evidence_relevant_to_the_question() -> None:
    answer = await FixedAnswerProvider().generate(
        "unused",
        [
            {"content": "The report covers the fourth quarter."},
            {"content": "Acme revenue was 125 dollars in 2024."},
        ],
        "What was revenue?",
    )

    assert answer == "Acme revenue was 125 dollars in 2024."


@pytest.mark.asyncio
async def test_fixed_answer_does_not_return_unrelated_evidence() -> None:
    answer = await FixedAnswerProvider().generate(
        "unused",
        [{"content": "The report covers expenses and quarterly forecasts."}],
        "What was revenue?",
    )

    assert "couldn't identify an answer" in answer.lower()



@pytest.mark.asyncio
async def test_fixed_answer_preserves_dates_and_uppercase_facts() -> None:
    answer = await FixedAnswerProvider().generate(
        "Answer using the evidence.",
        [{"content": "PAYMENT DUE: 2026-11-21"}],
        "When is payment due?",
    )
    assert "2026-11-21" in answer


@pytest.mark.asyncio
async def test_fixed_answer_extracts_requested_acknowledgment_number() -> None:
    answer = await FixedAnswerProvider().generate(
        "Answer directly from the evidence.",
        [
            {
                "content": (
                    "Acknowledgement Number: 123456789012345\n"
                    "Document Identification Number (DIN): 987654321098765"
                )
            }
        ],
        "Tell me the acknowledgment number",
    )

    assert answer == "Acknowledgment number: 123456789012345"


@pytest.mark.asyncio
async def test_fixed_answer_does_not_guess_between_acknowledgment_numbers() -> None:
    answer = await FixedAnswerProvider().generate(
        "Answer directly from the evidence.",
        [
            {"content": "Acknowledgment Number: 123456789012345"},
            {"content": "Acknowledgement Number: 987654321098765"},
        ],
        "Tell me the acknowledgment number",
    )

    assert "multiple acknowledgment numbers" in answer.lower()


@pytest.mark.asyncio
async def test_fixed_answer_reads_acknowledgment_number_from_next_line() -> None:
    answer = await FixedAnswerProvider().generate(
        "Answer directly from the evidence.",
        [{"content": "Acknowledgement Number:\n123456789012345"}],
        "Tell me the acknowledgment number",
    )

    assert answer == "Acknowledgment number: 123456789012345"


@pytest.mark.asyncio
async def test_fixed_answer_reports_missing_acknowledgment_number() -> None:
    answer = await FixedAnswerProvider().generate(
        "Answer directly from the evidence.",
        [{"content": "The document contains no acknowledgment field."}],
        "Tell me the acknowledgment number",
    )

    assert "couldn't find an acknowledgment number" in answer.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"candidates": []}, "Gemini returned no answer"),
        ({"candidates": [None]}, "Gemini returned an invalid answer"),
        ({"candidates": [{"content": None}]}, "Gemini returned an invalid answer"),
        ({"candidates": [{"content": {"parts": None}}]}, "Gemini returned an invalid answer"),
        (
            {"candidates": [{"content": {"parts": [{"text": "  "}]}}]},
            "Gemini returned an empty answer",
        ),
    ],
)
async def test_gemini_answer_provider_rejects_empty_responses(
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
    message: str,
) -> None:
    class Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return payload

    class AsyncClient:
        def __init__(self, timeout: float) -> None:
            del timeout

        async def __aenter__(self) -> "AsyncClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            del args

        async def post(self, *args: object, **kwargs: object) -> Response:
            del args, kwargs
            return Response()

    monkeypatch.setattr("app.rag.providers.httpx.AsyncClient", AsyncClient)
    provider = GeminiAnswerProvider(api_key="test-key")

    with pytest.raises(RuntimeError, match=message):
        await provider.generate(
            "Answer from evidence.",
            [{"content": "The answer is supported."}],
            "What is the answer?",
        )


@pytest.mark.asyncio
async def test_fixed_answer_formats_experience_as_concise_redacted_bullets() -> None:
    answer = await FixedAnswerProvider().generate(
        "Provide 3-5 concise bullet points from the evidence.",
        [
            {
                "content": (
                    "Contact\nJANE SAMPLE\njane@example.com\n+1 415 555 0142\n"
                    "Experience\nPHP Developer at Acme\nAug 2024-present\n"
                    "Led development of web applications using PHP and Laravel.\n"
                    "Full Stack Developer at Beta\nBuilt responsive WordPress sites.\n"
                    "Education\nBachelor of Science"
                )
            }
        ],
        "Just give a few points from the experience section.",
    )

    assert answer.startswith("Key points from the experience section:")
    assert answer.count("\n- ") == 2
    assert "Led development" in answer
    assert "Built responsive" in answer
    assert "jane@example.com" not in answer
    assert "415 555" not in answer
    assert "Bachelor of Science" not in answer


@pytest.mark.asyncio
async def test_fixed_answer_reports_when_summary_evidence_is_only_contact_data() -> None:
    answer = await FixedAnswerProvider().generate(
        "Provide 3-5 concise bullet points from the evidence.",
        [{"content": "Contact\njane@example.com\n+1 415 555 0142"}],
        "Summarize this document",
    )

    assert answer == "I couldn't identify any relevant points in the retrieved evidence."


@pytest.mark.asyncio
async def test_conversation_chat_handles_empty_sparse_and_document_name_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex
    await init_database()
    embedding_calls: list[list[str]] = []

    async def unavailable_embedding(
        self: GeminiEmbeddingProvider, texts: list[str]
    ) -> list[list[float]]:
        del self
        embedding_calls.append(texts)
        raise RuntimeError("GEMINI_API_KEY is not configured")

    async def unavailable_answer(self, system_prompt, evidence, question) -> str:
        raise httpx.ConnectError("Gemini unavailable")

    class NoKeyEmbeddingProvider:
        api_key = ""

    class ResumeParser:
        def parse(self, filename: str, content: bytes) -> list[ParsedItem]:
            del filename, content
            return [
                ParsedItem(
                    "Experience: Senior Python Engineer at Example Corp. "
                    "Built Python APIs and PostgreSQL systems.",
                    "text",
                    page_number=1,
                    section_name="Experience",
                ),
                ParsedItem(
                    "Acknowledgement Number: 123456789012345",
                    "text",
                    page_number=2,
                    section_name="Acknowledgment",
                ),
            ]

    monkeypatch.setattr(GeminiEmbeddingProvider, "embed", unavailable_embedding)
    monkeypatch.setattr("app.rag.providers.get_settings", lambda: SimpleNamespace(
        gemini_api_key="test-key", gemini_chat_model="unused-in-test"
    ))
    monkeypatch.setattr(GeminiAnswerProvider, "generate_grounded", unavailable_answer)
    monkeypatch.setattr(
        "app.ingestion.service.GeminiEmbeddingProvider",
        NoKeyEmbeddingProvider,
    )
    monkeypatch.setattr("app.ingestion.service.download_object", lambda _: b"test pdf")
    monkeypatch.setattr("app.ingestion.service.get_parser", lambda _: ResumeParser())

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        password = "a-secure-test-password"
        email = f"phase8-{suffix}@example.com"
        registered = await client.post(
            "/auth/register",
            json={"email": email, "display_name": "Phase 8 Test", "password": password},
        )
        assert registered.status_code == 201
        login = await client.post(
            "/auth/login",
            json={"email": email, "password": password},
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        organization = await client.post(
            "/organizations",
            headers=headers,
            json={"name": "Phase 8 Org", "slug": f"phase8-org-{suffix}"},
        )
        assert organization.status_code == 201
        organization_id = organization.json()["id"]
        workspace = await client.post(
            f"/organizations/{organization_id}/workspaces",
            headers=headers,
            json={"name": "Phase 8 Workspace", "slug": f"phase8-workspace-{suffix}"},
        )
        assert workspace.status_code == 201
        workspace_id = workspace.json()["id"]

        conversation = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations",
            headers=headers,
            json={"title": "Phase 8 Chat"},
        )
        assert conversation.status_code == 201
        conversation_id = conversation.json()["id"]

        chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "What evidence supports the total?"},
        )
        assert chat.status_code == 200
        body = chat.json()

        from app.core import database as database_module
        from app.models.identity import Organization, User

        async with database_module.session_factory() as session:
            document = Document(
                organization_id=UUID(organization_id),
                workspace_id=UUID(workspace_id),
                uploader_id=UUID(registered.json()["id"]),
                original_filename="annual-report.pdf",
                content_type="application/pdf",
                byte_size=100,
                sha256="0" * 64,
                status=DocumentStatus.UPLOADED.value,
            )
            session.add(document)
            await session.flush()
            session.add_all(
                [
                    DocumentVersion(
                        document_id=document.id,
                        version_number=1,
                        object_key=f"test/{suffix}/resume.pdf",
                        byte_size=100,
                        sha256="0" * 64,
                    ),
                    ProcessingJob(
                        document_id=document.id,
                        status="queued",
                        attempt=1,
                    ),
                ]
            )
            await session.commit()

        await process_document(UUID(str(document.id)))

        sparse_chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "just give few points from experience section"},
        )
        assert sparse_chat.status_code == 200
        assert sparse_chat.json()["content"].startswith("Key points from the experience section:")
        assert "Senior Python Engineer" in sparse_chat.json()["content"]
        assert len(sparse_chat.json()["citations"]) == 1

        acknowledgment_chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "tell me the acknowledgment number"},
        )
        assert acknowledgment_chat.status_code == 200
        assert acknowledgment_chat.json()["content"] == "Acknowledgment number: 123456789012345"
        assert len(acknowledgment_chat.json()["citations"]) == 1

        ordinary_chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "Hey, what is the technology used to build APIs on page 1?"},
        )
        assert ordinary_chat.status_code == 200
        assert "Built Python APIs" in ordinary_chat.json()["content"]
        assert [
            (source["document_name"], source["page_number"])
            for source in ordinary_chat.json()["citations"]
        ] == [("annual-report.pdf", 1)]
        retrieval_calls = len(embedding_calls)
        assert retrieval_calls == 4

        name_chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "Hey there can you tell me PDF name?"},
        )
        assert name_chat.status_code == 200
        assert "annual-report.pdf" in name_chat.json()["content"]
        assert name_chat.json()["citations"] == []
        assert len(embedding_calls) == retrieval_calls

        overview_chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "read pdf"},
        )
        assert overview_chat.status_code == 200
        assert "Senior Python Engineer" in overview_chat.json()["content"]
        assert len(overview_chat.json()["citations"]) == 2

        capability_chat = await client.post(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat",
            headers=headers,
            json={"question": "what can you do"},
        )
        assert capability_chat.status_code == 200
        assert "summarize PDFs" in capability_chat.json()["content"]
        assert capability_chat.json()["citations"] == []
        assert len(embedding_calls) == retrieval_calls

        history = await client.get(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/messages",
            headers=headers,
        )
        assert history.status_code == 200
        history_messages = history.json()
        assert len(history_messages) == 14
        assert [message["position"] for message in history_messages] == list(range(14))
        assert history_messages[5]["content"] == "Acknowledgment number: 123456789012345"
        assert len(history_messages[5]["citations"]) == 1

        listed = await client.get(
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations",
            headers=headers,
        )

        # Reproduce a mixed workspace where a lengthy tax return can swamp a short résumé.
        async with database_module.session_factory() as session:
            fixtures = []
            for filename, content, page in [
                ("Morgan_Résumé.pdf", "Experience: Built Python services for Aurora Labs.", 1),
                ("Tax Return.pdf", "Dividend income and refund details for the tax return.", 16),
            ]:
                source = Document(
                    organization_id=UUID(organization_id), workspace_id=UUID(workspace_id),
                    uploader_id=UUID(registered.json()["id"]), original_filename=filename,
                    content_type="application/pdf", byte_size=100, sha256="1" * 64,
                    status=DocumentStatus.COMPLETED.value,
                )
                session.add(source)
                await session.flush()
                fixtures.append(str(source.id))
                session.add(DocumentChunk(
                    document_id=source.id, position=0, content=content, page_number=page,
                ))
            await session.commit()
        resume_id, tax_id = fixtures
        chat_url = (
            f"/organizations/{organization_id}/workspaces/{workspace_id}/conversations/"
            f"{conversation_id}/chat"
        )

        async def ask(question, **options):
            response = await client.post(
                chat_url, headers=headers, json={"question": question, **options},
            )
            assert response.status_code == 200, response.text
            return response.json()

        scoped = await ask("only read me the resume pdf")
        assert scoped["document_ids"] == [resume_id]
        assert "Aurora Labs" in scoped["content"] and "dividend" not in scoped["content"].lower()
        assert {citation["document_id"] for citation in scoped["citations"]} == {resume_id}
        followup = await ask("What did they build?")
        assert followup["document_ids"] == [resume_id]
        assert all(citation["document_id"] == resume_id for citation in followup["citations"])
        wrong_page = await ask("Read page 16")
        assert wrong_page["document_ids"] == [resume_id] and wrong_page["citations"] == []

        conflict = await ask("Read Tax Return.pdf", document_ids=[resume_id])
        assert "selected sources" in conflict["content"] and conflict["citations"] == []
        switched = await ask("Read Tax Return.pdf")
        assert switched["document_ids"] == [tax_id]
        assert {citation["document_id"] for citation in switched["citations"]} == {tax_id}
        missing = await ask("Read absent.pdf")
        assert "couldn't find" in missing["content"] and missing["citations"] == []
        reset = await ask("How many documents?", document_ids=[])
        assert reset["document_ids"] == [] and "3 documents" in reset["content"]
        saved = await client.get(chat_url.removesuffix("chat") + "messages", headers=headers)
        assert saved.status_code == 200
        assert [m["document_ids"] for m in saved.json() if m["role"] == "assistant"][-7:] == [
            [resume_id], [resume_id], [resume_id], [resume_id], [tax_id], [tax_id], [],
        ]

        async with database_module.session_factory() as session:
            await session.delete(await session.get(Organization, UUID(organization_id)))
            await session.delete(await session.get(User, UUID(registered.json()["id"])))
            await session.commit()

    await close_database()
    assert "insufficient evidence" in body["content"].lower()
    assert body["citations"] == []
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == conversation_id


@pytest.mark.asyncio
async def test_chat_consumes_retrieval_evidence_when_gemini_fails(monkeypatch) -> None:
    from app.api.routes import conversations
    from app.api.schemas import ChatRequest
    from app.models.conversations import Citation, Message, MessageRole

    organization_id, workspace_id, conversation_id, document_id, chunk_id = (
        uuid4() for _ in range(5)
    )
    evidence = {
        "chunk_id": str(chunk_id),
        "document_id": str(document_id),
        "document_name": "terms.pdf",
        "content": "The annual fee is 125 dollars.",
        "section_name": "Pricing",
        "page_number": 3,
    }
    search = AsyncMock(return_value=[evidence])
    answer = AsyncMock(side_effect=httpx.ConnectError("Gemini unavailable"))
    monkeypatch.setattr(conversations, "require_workspace_access", AsyncMock())
    monkeypatch.setattr(conversations, "require_conversation", AsyncMock())
    monkeypatch.setattr(conversations, "get_document_metadata", AsyncMock(return_value=[]))
    monkeypatch.setattr(conversations, "search_workspace_chunks", search)
    monkeypatch.setattr("app.rag.providers.get_settings", lambda: SimpleNamespace(
        gemini_api_key="test-key", gemini_chat_model="unused-in-test"
    ))
    monkeypatch.setattr(GeminiAnswerProvider, "generate_grounded", answer)

    added = []

    async def flush():
        for item in added:
            if isinstance(item, Message):
                item.id = uuid4()

    async def scalar(query):
        if not added:
            return None
        return next(item for item in added if isinstance(item, Message)
                    and item.role == MessageRole.ASSISTANT.value)

    session = SimpleNamespace(
        add=added.append,
        scalar=scalar,
        scalars=AsyncMock(side_effect=[[document_id], [chunk_id]]),
        flush=flush,
        commit=AsyncMock(),
    )
    message = await conversations.chat(
        organization_id,
        workspace_id,
        conversation_id,
        ChatRequest(question="Hey, what is the annual fee on page 3?"),
        user=SimpleNamespace(id=uuid4()),
        session=session,
    )

    assert "125 dollars" in message.content
    assert message.position == 1
    assert search.await_args.args[-1] == [3]
    assert answer.await_args.args[1] == [evidence]
    citations = [item for item in added if isinstance(item, Citation)]
    assert [(item.chunk_id, item.document_name, item.page_number) for item in citations] == [
        (chunk_id, "terms.pdf", 3),
    ]
    session.commit.assert_awaited_once()
