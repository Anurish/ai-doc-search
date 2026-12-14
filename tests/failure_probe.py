"""Simulated provider failure, mounted only on the isolated API."""
import os
from types import SimpleNamespace

from langchain_core.messages import AIMessage, ToolMessage

from app.api.routes import conversations
from app.main import app

if os.getenv("DOCUMIND_FAILURE_FIXTURE") != "1":
    raise RuntimeError("Isolated fixture only")


class Rejection:
    def bind(self, **kwargs):
        return self

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        if any(isinstance(m, ToolMessage) for m in messages):
            exc = RuntimeError("synthetic rejection")
            exc.status_code = 413
            exc.body = {"error": {"code": "rate_limit_exceeded"}}
            exc.response = SimpleNamespace(headers={"retry-after": "25"})
            raise exc
        return AIMessage(content="", tool_calls=[{
            "id": "lookup", "name": "hybrid_search",
            "args": {"query": "emergency lodging evacuation before booking", "objectives": [
                "emergency lodging reimbursement first nights", "financial approval authority whole claim",
            ]},
        }])


conversations.provider_model = lambda *_: Rejection()


@app.get("/failure-test-only")
async def guard():
    return {"offline": True}
