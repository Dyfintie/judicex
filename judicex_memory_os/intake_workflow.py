"""Choose the next intake step from the client evidence and room state."""

from __future__ import annotations

from typing import TypedDict

from .intake_extraction import INTAKE_PROFILES, suggestions


class IntakeState(TypedDict, total=False):
    profile: str
    turns: list[dict]
    ended: bool
    saved: str | None
    agent_candidates: list[dict]
    agent_questions: dict[str, str]
    form: dict
    phase: str
    follow_up: dict[str, str] | None
    follow_ups: list[dict[str, str]]
    available_follow_ups: list[dict[str, str]]


def extract_fields(state: IntakeState) -> IntakeState:
    return {"form": suggestions(state["turns"], state.get("agent_candidates", []), INTAKE_PROFILES[state.get("profile", "invoice")][1])}


def select_next_step(state: IntakeState) -> IntakeState:
    if state["saved"] or state["ended"]:
        phase = "saved" if state["saved"] else "lawyer_review"
        return {"phase": phase, "follow_up": None, "follow_ups": [], "available_follow_ups": []}
    questions = state.get("agent_questions", {})
    next_questions = [
        {"field": key, "status": status, "question": questions.get(key) or field["question"]}
        for status in ("conflicting", "missing")
        for key, field in state["form"].items()
        if field["status"] == status
    ]
    return {
        "phase": "collecting" if next_questions else "ready_for_review",
        "follow_up": next_questions[0] if next_questions else None,
        "follow_ups": next_questions[:3],
        "available_follow_ups": next_questions,
    }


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
