"""Only used by the disposable routing browser test."""
import os
from types import SimpleNamespace

from app.api.routes import conversations
from app.main import app as app

if os.getenv("DOCUMIND_ROUTING_FIXTURE") != "1":
    raise RuntimeError("Requires an isolated browser test environment")


class LimitedModel:
    def bind(self, **kwargs):
        return self

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        failure = RuntimeError("Synthetic limit")
        failure.status_code = 429
        failure.response = SimpleNamespace(headers={"retry-after": "180"})
        raise failure


conversations.provider_model = lambda *_: LimitedModel()

@app.get("/routing-test-only")
async def fixture_guard():
    return {"simulated": True}
