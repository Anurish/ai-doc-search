"""Synthetic provider selecting graph search, for the isolated browser suite only."""
import os
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from app.api.routes import conversations
from app.main import app

if os.getenv("DOCUMIND_GRAPH_FIXTURE") != "1":
    raise RuntimeError("Isolated graph fixture required")


@app.get("/graph-test-only")
async def guard():
    return {"offline": True}


class GraphProbe:
    def bind(self, **kwargs):
        return self

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        if any(isinstance(message, ToolMessage) for message in messages):
            return AIMessage(content='{"claims":[],"limitations":[]}')
        question = next(m.content for m in reversed(messages) if isinstance(m, HumanMessage))
        return AIMessage(content="", tool_calls=[{
            "name": "graph_search", "args": {"query": question, "depth": 3}, "id": "probe",
        }])


conversations.provider_model = lambda *_: GraphProbe()
