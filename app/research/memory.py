"""Select bounded historical context without treating it as research evidence."""

import json
from collections.abc import Sequence
from contextlib import asynccontextmanager
from uuid import UUID

from langchain_core.embeddings import Embeddings
from langchain_core.messages import HumanMessage, trim_messages
from langgraph.store.postgres.aio import AsyncPostgresStore
from sqlalchemy import select, text

from app.core.timing import timed
from app.embeddings.providers import LocalEmbeddingProvider
from app.models.conversations import Message

HISTORY_BUDGET = 1200
HISTORY_WINDOW = 48
RECENT_TURNS = 3


def estimate_tokens(messages):
    # UTF-8 bytes are a conservative cross-provider estimate. Allow for framing.
    return sum(len(json.dumps(message.content, ensure_ascii=False).encode()) + 12
               for message in messages)


class MemoryEmbeddings(Embeddings):
    def __init__(self, provider):
        self.provider = provider

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self.provider.embed(texts)

    async def aembed_query(self, text: str) -> list[float]:
        return (await self.provider.embed([text], query=True))[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("Use asynchronous local embeddings")

    def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError("Use asynchronous local embeddings")


@asynccontextmanager
async def semantic_store(settings):
    provider = LocalEmbeddingProvider()
    if not provider.enabled:
        raise RuntimeError("Semantic memory requires a configured local embedding model")
    from fastembed import TextEmbedding

    dimensions = TextEmbedding.get_embedding_size(provider.name)
    connection = settings.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    async with AsyncPostgresStore.from_conn_string(connection, index={
        "dims": dimensions, "embed": MemoryEmbeddings(provider), "fields": ["question"],
    }) as store:
        yield store


async def initialize_semantic_memory(settings):
    async with semantic_store(settings) as store:
        await store.setup()


async def forget_semantic_memory(session, conversation, settings):
    if not await session.scalar(text("SELECT to_regclass('store') IS NOT NULL")):
        return
    connection = settings.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    namespace = memory_namespace(conversation)
    async with AsyncPostgresStore.from_conn_string(connection) as store:
        while items := await store.asearch(namespace, limit=100):
            for item in items:
                await store.adelete(namespace, item.key)


def memory_namespace(conversation):
    return ("documind-memory-v1", str(conversation.organization_id),
            str(conversation.workspace_id), str(conversation.owner_id), str(conversation.id))


def terms(text):
    return set(text.casefold().split())


def select_history(rows: Sequence[Message], question: str, semantic_ids: Sequence[str] = ()):
    if not rows:
        return []
    recent = list(rows[:RECENT_TURNS])
    older = list(rows[RECENT_TURNS:])
    query_terms = terms(question)
    semantic_rank = {item: len(semantic_ids) - i for i, item in enumerate(semantic_ids)}
    ranked = sorted(older, key=lambda row: (
        semantic_rank.get(str(row.id), 0), len(query_terms & terms(row.content)), row.position,
    ), reverse=True)
    episodes = [row for row in ranked if str(row.id) in semantic_rank or query_terms & terms(row.content)]
    chosen = sorted([*recent, *episodes[:3]], key=lambda row: row.position)
    notes = [HumanMessage(content=json.dumps({
        "type": "recent question" if row in recent else "earlier research topic",
        "text": row.content[:320].encode()[:720].decode(errors="ignore"),
        "outcome": row.research_outcome,
    }, ensure_ascii=False)) for row in chosen]
    return [json.loads(note.content) for note in trim_messages(
        notes, max_tokens=HISTORY_BUDGET, token_counter=estimate_tokens, strategy="last",
    )]


@timed("memory")
async def conversation_context(
    session, conversation, document_ids, question, settings, *, use_semantic=True, on_semantic_lookup=None,
):
    scoped = select(Message).where(
        Message.conversation_id == conversation.id,
        Message.role == "user",
        Message.position > (conversation.memory_after if conversation.memory_after is not None else -1),
        Message.document_ids.contains(document_ids),
        Message.document_ids.contained_by(document_ids),
    )
    rows = list(await session.scalars(scoped.order_by(Message.position.desc()).limit(HISTORY_WINDOW)))
    semantic_ids = []
    if use_semantic and settings.research_semantic_memory_enabled and len(rows) > RECENT_TURNS:
        namespace = memory_namespace(conversation)
        async with semantic_store(settings) as store:
            for row in rows:
                key = str(row.id)
                if await store.aget(namespace, key) is None:
                    await store.aput(namespace, key, {
                        "question": row.content[:320], "scope": sorted(map(str, document_ids)),
                    })
            hits = await store.asearch(
                namespace, query=question, filter={"scope": sorted(map(str, document_ids))}, limit=6,
            )
            semantic_ids = [hit.key for hit in hits]
            if on_semantic_lookup:
                on_semantic_lookup()
        older_ids = {UUID(key) for key in semantic_ids} - {row.id for row in rows}
        if older_ids:
            rows.extend(await session.scalars(scoped.where(Message.id.in_(older_ids))))
    return select_history(rows, question, semantic_ids)


async def cited_passages(session, conversation, selection, documents, temporal):
    """Re-read current chunks using prior citation IDs only as retrieval hints."""
    from app.api.routes.retrieval import source
    from app.document_policy import PolicyMetadata
    from app.models.conversations import Citation
    from app.models.documents import DocumentChunk

    if not documents:
        return []
    boundary = conversation.memory_after
    rows = await session.scalars(
        select(DocumentChunk)
        .join(Citation, Citation.chunk_id == DocumentChunk.id)
        .join(Message, Message.id == Citation.message_id)
        .where(
            Message.conversation_id == conversation.id, Message.role == "assistant",
            Message.document_ids.contains(selection), Message.document_ids.contained_by(selection),
            Message.position > (boundary if boundary is not None else -1),
            Citation.document_id == DocumentChunk.document_id,
            DocumentChunk.document_id.in_(documents),
        ).order_by(Message.position.desc(), Citation.created_at).limit(40)
        .execution_options(populate_existing=True)
    )
    refreshed = {}
    for chunk in rows:
        doc = documents[chunk.document_id]
        metadata = PolicyMetadata.model_validate(doc.policy_metadata or {})
        if temporal.today and not temporal.comparison and (
            metadata.valid_from or metadata.valid_to or metadata.status in {"draft", "withdrawn", "superseded"}
        ) and not metadata.effective_on(temporal.today):
            continue
        if not temporal.applies(metadata):
            continue
        refreshed[chunk.id] = source(doc, chunk).model_dump(
            mode="json", exclude={"policy_metadata": {"supersedes_id"}},
        )
        if len(refreshed) >= 8:
            break
    return list(refreshed.values())
