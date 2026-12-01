from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from app.rag.routing import classify_query


class WorkflowState(TypedDict, total=False):
    kind: str
    input: dict
    status: str
    output: dict
    error: str
    approved: bool
    history: list[dict]


ALLOWED_KINDS = {"ingestion", "qa", "comparison", "extraction", "review"}


def validate_node(state: WorkflowState) -> WorkflowState:
    history = list(state.get("history", []))
    kind = state.get("kind", "")
    if kind not in ALLOWED_KINDS:
        history.append({"node": "validate", "status": "failed"})
        return {
            **state,
            "status": "failed",
            "error": "Unsupported workflow kind",
            "history": history,
        }
    history.append({"node": "validate", "status": "completed"})
    return {**state, "status": "running", "error": "", "history": history}


def execute_node(state: WorkflowState) -> WorkflowState:
    history = list(state.get("history", []))
    if state.get("status") == "failed":
        return state

    kind = state["kind"]
    input_data = state.get("input", {})
    if kind == "ingestion":
        output = {"queued": bool(input_data.get("document_id")), "document_id": input_data.get("document_id")}
    elif kind == "qa":
        evidence = input_data.get("evidence", [])
        output = {
            "answer": input_data.get("answer")
            if evidence
            else "Insufficient evidence",
            "evidence_count": len(evidence),
        }
    elif kind == "comparison":
        output = {"comparison": input_data.get("comparison", {})}
    elif kind == "extraction":
        output = {"data": input_data.get("data", {})}
    else:
        output = {"approval_required": True}

    history.append({"node": "execute", "status": "completed"})
    return {**state, "output": output, "history": history}


def review_node(state: WorkflowState) -> WorkflowState:
    history = list(state.get("history", []))
    if state.get("status") == "failed":
        return state
    if state["kind"] == "review" and not state.get("approved", False):
        history.append({"node": "review", "status": "waiting_approval"})
        return {**state, "status": "waiting_approval", "history": history}
    history.append({"node": "review", "status": "completed"})
    return {**state, "status": "completed", "history": history}


def build_workflow_graph():
    graph = StateGraph(WorkflowState)
    graph.add_node("validate", validate_node)
    graph.add_node("execute", execute_node)
    graph.add_node("review", review_node)
    graph.add_edge(START, "validate")
    graph.add_edge("validate", "execute")
    graph.add_edge("execute", "review")
    graph.add_edge("review", END)
    return graph.compile()


class ChatWorkflowState(TypedDict, total=False):
    question: str
    route: str
    evidence: list[dict]
    status: str
    answer: str
    history: list[dict]


def classify_chat_node(state: ChatWorkflowState) -> ChatWorkflowState:
    route = classify_query(state.get("question", ""))
    history = list(state.get("history", []))
    history.append({"node": "classify", "route": route, "status": "completed"})
    return {**state, "route": route, "history": history}


def direct_node(state: ChatWorkflowState) -> ChatWorkflowState:
    history = list(state.get("history", []))
    history.append({"node": "direct", "status": "completed"})
    return {**state, "status": "completed", "history": history}


def metadata_node(state: ChatWorkflowState) -> ChatWorkflowState:
    history = list(state.get("history", []))
    history.append({"node": "metadata", "status": "completed"})
    return {**state, "status": "completed", "history": history}


def retrieval_node(state: ChatWorkflowState) -> ChatWorkflowState:
    history = list(state.get("history", []))
    history.append({"node": "retrieval", "status": "completed"})
    return {**state, "status": "retrieval_complete", "history": history}


def validation_node(state: ChatWorkflowState) -> ChatWorkflowState:
    history = list(state.get("history", []))
    evidence = state.get("evidence", [])
    history.append({
        "node": "validation",
        "status": "completed",
        "evidence_count": len(evidence),
    })
    return {
        **state,
        "status": "answer_ready" if evidence else "insufficient_evidence",
        "history": history,
    }


def answer_node(state: ChatWorkflowState) -> ChatWorkflowState:
    history = list(state.get("history", []))
    history.append({"node": "answer", "status": "completed"})
    return {**state, "status": "completed", "history": history}


def insufficient_evidence_node(state: ChatWorkflowState) -> ChatWorkflowState:
    history = list(state.get("history", []))
    history.append({"node": "insufficient_evidence", "status": "completed"})
    return {
        **state,
        "status": "completed",
        "answer": "Insufficient evidence: I could not find supporting documents in this workspace.",
        "history": history,
    }


def _chat_route(state: ChatWorkflowState) -> str:
    route = state["route"]
    if route in {"greeting", "general", "arithmetic"}:
        return "direct"
    if route == "metadata":
        return "metadata"
    return "retrieval"


def _validation_route(state: ChatWorkflowState) -> str:
    return "answer" if state.get("evidence") else "insufficient"


def build_chat_routing_graph():
    graph = StateGraph(ChatWorkflowState)
    graph.add_node("classify", classify_chat_node)
    graph.add_node("direct", direct_node)
    graph.add_node("metadata", metadata_node)
    graph.add_node("retrieval", retrieval_node)
    graph.add_node("validation", validation_node)
    graph.add_node("answer", answer_node)
    graph.add_node("insufficient", insufficient_evidence_node)
    graph.add_edge(START, "classify")
    graph.add_conditional_edges(
        "classify",
        _chat_route,
        {
            "direct": "direct",
            "metadata": "metadata",
            "retrieval": "retrieval",
        },
    )
    graph.add_edge("direct", END)
    graph.add_edge("metadata", END)
    graph.add_edge("retrieval", "validation")
    graph.add_conditional_edges(
        "validation",
        _validation_route,
        {"answer": "answer", "insufficient": "insufficient"},
    )
    graph.add_edge("answer", END)
    graph.add_edge("insufficient", END)
    return graph.compile()
