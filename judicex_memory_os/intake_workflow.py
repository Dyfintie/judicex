"""Choose the next intake step from the client evidence and room state."""

from __future__ import annotations

from typing import TypedDict

from .intake_extraction import suggestions


class IntakeState(TypedDict, total=False):
    turns: list[dict]
    ended: bool
    saved: str | None
    agent_candidates: list[dict]
    agent_question: dict[str, str]
    form: dict
    phase: str
    follow_up: dict[str, str] | None


def extract_fields(state: IntakeState) -> IntakeState:
    return {"form": suggestions(state["turns"], state.get("agent_candidates", []))}


def select_next_step(state: IntakeState) -> IntakeState:
    if state["saved"]:
        return {"phase": "saved", "follow_up": None}
    if state["ended"]:
        return {"phase": "lawyer_review", "follow_up": None}
    for status in ("conflicting", "missing"):
        for key, field in state["form"].items():
            if field["status"] == status:
                agent_question = state.get("agent_question", {})
                question = (agent_question.get("text") if agent_question.get("field") == key else None)
                return {
                    "phase": "collecting",
                    "follow_up": {"field": key, "status": status, "question": question or field["question"]},
                }
    return {"phase": "ready_for_review", "follow_up": None}


def run_intake(state: IntakeState) -> IntakeState:
    extracted = {**state, **extract_fields(state)}
    return {**extracted, **select_next_step(extracted)}


def build_langgraph_runner():
    try:
        from langgraph.graph import END, START, StateGraph
        from langsmith import tracing_context
    except ImportError as error:
        raise RuntimeError("Install Judicex with the [workflow] extra to use LangGraph.") from error

    graph = StateGraph(IntakeState)
    graph.add_node("extract_fields", extract_fields)
    graph.add_node("select_next_step", select_next_step)
    graph.add_edge(START, "extract_fields")
    graph.add_edge("extract_fields", "select_next_step")
    graph.add_edge("select_next_step", END)
    compiled = graph.compile()

    def run(state: IntakeState) -> IntakeState:
        with tracing_context(enabled=False):
            return compiled.invoke(state)

    return run
