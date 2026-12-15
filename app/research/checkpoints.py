from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy import text

from app.core.config import Settings

# Durable progress deliberately excludes provider messages, queries and retrieved excerpts.
DURABLE_CHANNELS = frozenset({"status", "provider_calls", "tool_calls", "tokens"})


class ResearchCheckpointer(AsyncPostgresSaver):
    async def aput(self, config, checkpoint, metadata, new_versions):
        safe = {
            **checkpoint,
            "channel_values": {
                name: value for name, value in checkpoint["channel_values"].items()
                if name in DURABLE_CHANNELS
            },
        }
        versions = {name: version for name, version in new_versions.items()
                    if name in DURABLE_CHANNELS}
        safe_metadata = {name: metadata[name] for name in ("source", "step") if name in metadata}
        return await super().aput(config, safe, safe_metadata, versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        safe = [(name, value) for name, value in writes if name in DURABLE_CHANNELS]
        if safe:
            await super().aput_writes(config, safe, task_id, task_path)


def research_checkpointer(settings: Settings):
    return ResearchCheckpointer.from_conn_string(
        settings.database_url.replace("postgresql+asyncpg://", "postgresql://", 1),
    )


async def initialize_research_checkpoints(settings: Settings):
    async with research_checkpointer(settings) as saver:
        # Serialize the framework's idempotent setup across API processes.
        await saver.conn.execute("SELECT pg_advisory_lock(431982721)")
        try:
            await saver.setup()
        finally:
            await saver.conn.execute("SELECT pg_advisory_unlock(431982721)")


async def delete_research_checkpoints(session, prefix: str) -> None:
    for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
        if await session.scalar(text("SELECT to_regclass(:name) IS NOT NULL"), {"name": table}):
            await session.execute(text(f"DELETE FROM {table} WHERE starts_with(thread_id, :prefix)"),
                                  {"prefix": prefix})

