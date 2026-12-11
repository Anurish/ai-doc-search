"""Provider fixture for a disposable browser acceptance API."""

import json
import os

from langchain_core.messages import AIMessage, ToolMessage

from app.api.routes import conversations
from app.main import app as app
from app.research.graph import REVIEW_RULES, Answer, Claim, GroundingReview


class BrowserFixtureModel:
    def bind(self, **_options):
        return self

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, messages):
        usage = {"input_tokens": 8, "output_tokens": 2, "total_tokens": 10}
        if messages[0].content == REVIEW_RULES:
            review = GroundingReview(supported_claims=[0], supported_limitations=[], answer_covers_objectives=True)
            return AIMessage(content=review.model_dump_json(), usage_metadata=usage)
        results = [message for message in messages if isinstance(message, ToolMessage)]
        if not results:
            return AIMessage(content="", usage_metadata=usage, tool_calls=[{
                "name": "hybrid_search", "args": {"query": "annual employee allowance"}, "id": "fixture",
            }])
        source, *_ = json.loads(results[-1].content)["sources"]
        answer = Answer(claims=[
            Claim(kind="document", text=source["text"].split(".", 1)[0] + ".",
                  source_ids=[source["source_id"]]),
            Claim(kind="document", text="The allowance doubles in summer.",
                  source_ids=[source["source_id"]]),
        ])
        return AIMessage(content=answer.model_dump_json(), usage_metadata=usage)


if os.environ.get("DOCUMIND_PHASE7_BROWSER_FIXTURE") != "1":
    raise RuntimeError("The browser provider fixture requires an isolated test runtime")

conversations.provider_model = lambda *_: BrowserFixtureModel()
