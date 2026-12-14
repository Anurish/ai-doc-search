"""Isolated recorded tool plans. No live model, authority synthesis or review judgment."""
import json
import os
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from app.api.routes import conversations
from app.main import app

if os.getenv("DOCUMIND_CORRECTIVE_FIXTURE") != "1":
    raise RuntimeError("Requires the isolated corrective fixture")


@app.get("/corrective-test-only")
async def guard():
    return {"offline": True}


def operand(value, origin, reference):
    return {"value": str(value), "origin": origin, "reference": reference}


def call(name, **args):
    return {"name": name, "args": args, "id": str(uuid4())}


def calc(operation, left, right):
    return call("calculator", operation=operation, left=left, right=right)


class Replay:
    def bind(self, **kwargs):
        return self

    def bind_tools(self, tools):
        return self

    async def ainvoke(self, messages):
        # Exercise the reported-usage branch without consuming cloud quota.
        # These fixture counts are synthetic and must never be presented as measured tokens.
        response = await self.reply(messages)
        incoming = sum(len(str(m.content).encode()) for m in messages) // 3
        outgoing = len(response.model_dump_json().encode()) // 3
        response.usage_metadata = {"input_tokens": incoming, "output_tokens": outgoing,
                                   "total_tokens": incoming + outgoing}
        return response

    async def reply(self, messages):
        if "Review the candidate" in messages[0].content:
            packet = json.loads(messages[-1].content)
            return AIMessage(content=json.dumps({
                "supported_claims": list(range(len(packet["answer"]["claims"]))),
                "supported_limitations": [], "answer_covers_objectives": False,
            }))
        question = next(m.content for m in reversed(messages) if isinstance(m, HumanMessage))
        results = [json.loads(m.content) for m in messages if isinstance(m, ToolMessage)]
        if not results:
            arguments = {"query": "emergency lodging evacuation", "objectives": [
                "financial approval authority complete claim thresholds", "conflicting standard lodging limits",
            ]}
            if len(messages) > 2:
                arguments["continuation"] = question
            return AIMessage(content="", tool_calls=[call("hybrid_search", **arguments)])
        sources = [s for group in results[0] if isinstance(group["result"], dict)
                   for s in group["result"].get("sources", [])]
        if len(results) == 1:

            def source(value):
                item = next(s for s in sources if f"USD {value}" in s["text"])
                return operand(value, "source", item["source_id"])

            def previous(i, value):
                return operand(value, "calculation", f"calculation-{i}")

            nights = operand(2, "user", "two nights")
            price = operand(250, "user", "USD 250 per night")
            if "220" in question:
                steps = [calc("multiply", nights, operand(220, "user", "USD 220 per night"))]
            elif "250" in question:
                steps = [calc("multiply", nights, price), calc("multiply", nights, source(228)),
                         calc("subtract", previous(1, 500), previous(2, 456))]
            else:
                limit = next(s for s in sources if "first two nights" in s["text"] and "USD 228" in s["text"])
                capped = operand(2, "source", limit["source_id"])
                steps = [calc("multiply", operand(3, "user", "three nights"), price),
                         calc("multiply", capped, source(228)),
                         calc("add", previous(2, 456), source(146)),
                         calc("add", previous(2, 456), source(171))]
            return AIMessage(content="", tool_calls=steps)
        claims = [{"kind": "calculation", "calculation_ids": [row["calculation_id"]],
                   "text": f'Fixture calculator result USD {row["result"]}.'}
                  for row in results[1:] if "calculation_id" in row]
        # Copy actual clauses to exercise source validation and citation refresh.
        # No provider judgment about applicability is emulated here.
        for filename in ("05-approval-authority.pdf", "08-policy-exceptions.pdf"):
            page = next(s for s in sources if s["document_name"] == filename and s["page"] == 1)
            claims.append({"kind": "document", "source_ids": [page["source_id"]],
                           "text": "Fixture excerpt " + page["text"][:1100]})
        return AIMessage(content=json.dumps({"claims": claims}))


conversations.provider_model = lambda *_: Replay()
