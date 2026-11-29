from typing import TypedDict

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt


class CaseWorkflowState(TypedDict, total=False):
    case_id: str
    episode_id: str
    question: str
    patient_reply: dict


def _wait_for_patient(state: CaseWorkflowState) -> dict:
    reply = interrupt(
        {
            "case_id": state["case_id"],
            "episode_id": state["episode_id"],
            "question": state["question"],
            "waiting_for": "patient_reply",
        }
    )
    return {"patient_reply": reply}


def compile_case_workflow(checkpointer: AsyncPostgresSaver):
    graph = StateGraph(CaseWorkflowState)
    graph.add_node("wait_for_patient", _wait_for_patient)
    graph.add_edge(START, "wait_for_patient")
    graph.add_edge("wait_for_patient", END)
    return graph.compile(checkpointer=checkpointer)
