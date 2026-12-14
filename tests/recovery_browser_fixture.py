"""Disposable error-recovery fixture. No cloud requests or generated answers."""
import os

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.api.routes import conversations
from app.main import app

if os.getenv("DOCUMIND_RECOVERY_FIXTURE") != "1":
    raise RuntimeError("Requires isolated recovery fixture")


@app.get("/recovery-fixture")
async def guard():
    return {"offline": True}


class RecoveryFixture:
    def bind(self, **kwargs):
        return self

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        attempts = sum(isinstance(message, ToolMessage) for message in messages)
        if attempts == 0:
            name, args = "get_document_versions", {"document_id": "not-a-uuid"}
        elif attempts == 1:
            question = next(m.content for m in reversed(messages) if isinstance(m, HumanMessage))
            name, args = "hybrid_search", {"query": question}
        else:
            # No approved claims. The API must preserve authorized local findings.
            return AIMessage(content='{"claims":[],"limitations":[]}')
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": str(attempts)}])


conversations.provider_model = lambda *_: RecoveryFixture()
