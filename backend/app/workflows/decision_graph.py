from typing import Any, Dict, List, Optional, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command


class DecisionWorkflowState(TypedDict):
    analysis_id: str
    workflow_version: str
    title: str
    author_id: str
    status: str
    risk_score: float
    requires_human_review: bool
    review_decision: Optional[str]
    reviewer_id: Optional[str]
    review_comment: Optional[str]
    execution_log: List[str]


def extract_evidence_node(state: DecisionWorkflowState) -> Dict[str, Any]:
    """Analytical node extracting evidence and evaluating risk threshold."""
    log = list(state.get("execution_log", []))
    log.append("Evidence processed: risk assessed at 0.85")
    return {
        "risk_score": 0.85,
        "requires_human_review": True,
        "status": "AWAITING_REVIEW",
        "execution_log": log,
    }


def human_review_gate_node(state: DecisionWorkflowState) -> Dict[str, Any]:
    """
    Human-in-the-loop review gate.
    Pauses execution via interrupt() awaiting reviewer action.
    Resumes only when a validated Command(resume={...}) is provided.
    """
    review_action = interrupt({
        "prompt": "Human Review Required",
        "analysis_id": state["analysis_id"],
        "risk_score": state["risk_score"],
        "requires_separation_of_duties": True,
    })

    reviewer_id = review_action.get("reviewer_id")
    decision = review_action.get("decision", "APPROVED").upper()
    comment = review_action.get("comment", "")

    # Security verification
    if reviewer_id == state.get("author_id"):
        raise PermissionError(
            f"Separation of duties violation: Author '{reviewer_id}' cannot review own analysis"
        )

    log = list(state.get("execution_log", []))
    log.append(f"Human review gate passed: {decision} by {reviewer_id}")

    final_status = "REVIEWED" if decision in ("APPROVED", "REJECTED") else "DRAFT"

    return {
        "status": final_status,
        "review_decision": decision,
        "reviewer_id": reviewer_id,
        "review_comment": comment,
        "execution_log": log,
    }


def finalize_decision_node(state: DecisionWorkflowState) -> Dict[str, Any]:
    """Final node post-approval completing workflow execution."""
    log = list(state.get("execution_log", []))
    log.append("Workflow execution finalized cleanly.")
    return {
        "execution_log": log,
    }


def build_decision_graph(checkpointer=None):
    """Compiles the decision workflow state graph with the given checkpointer."""
    builder = StateGraph(DecisionWorkflowState)

    builder.add_node("extract_evidence", extract_evidence_node)
    builder.add_node("human_review_gate", human_review_gate_node)
    builder.add_node("finalize_decision", finalize_decision_node)

    builder.add_edge(START, "extract_evidence")
    builder.add_edge("extract_evidence", "human_review_gate")
    builder.add_edge("human_review_gate", "finalize_decision")
    builder.add_edge("finalize_decision", END)

    return builder.compile(checkpointer=checkpointer)
