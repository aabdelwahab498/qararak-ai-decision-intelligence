import pytest
from langgraph.types import Command
from app.workflows.checkpoint import get_postgres_checkpointer
from app.workflows.decision_graph import build_decision_graph


def test_workflow_pause_and_resume_with_postgres_checkpointer():
    """
    Verifies that:
    1. LangGraph workflow executes against live PostgreSQL checkpointer and pauses at human_review_gate.
    2. Checkpoint state is persisted durably to PostgreSQL.
    3. Resuming with a valid reviewer decision completes execution to END.
    """
    thread_id = "thread-phase1-workflow-001"
    config = {"configurable": {"thread_id": thread_id}}

    with get_postgres_checkpointer() as checkpointer:
        checkpointer.setup()
        graph = build_decision_graph(checkpointer=checkpointer)

        initial_state = {
            "analysis_id": "anl-wf-phase1-01",
            "workflow_version": "1.0.0",
            "title": "Airborne Early Warning Evaluation",
            "author_id": "usr-test-alice",
            "status": "INITIATED",
            "risk_score": 0.0,
            "requires_human_review": False,
            "review_decision": None,
            "reviewer_id": None,
            "review_comment": None,
            "execution_log": [],
        }

        # Step 1: Execute graph - expected to pause at human_review_gate
        graph.invoke(initial_state, config=config)

        snapshot = graph.get_state(config)
        assert snapshot.next == ("human_review_gate",)
        assert snapshot.values["risk_score"] == 0.85
        assert snapshot.values["status"] == "AWAITING_REVIEW"
        assert snapshot.values["requires_human_review"] is True

        # Step 2: Resume with authorized reviewer decision
        graph.invoke(
            Command(resume={
                "reviewer_id": "usr-test-bob",
                "decision": "APPROVED",
                "comment": "Verified against active radar sweeps.",
            }),
            config=config,
        )

        final_snapshot = graph.get_state(config)
        assert final_snapshot.next == ()  # Workflow reached END
        assert final_snapshot.values["status"] == "REVIEWED"
        assert final_snapshot.values["review_decision"] == "APPROVED"
        assert final_snapshot.values["reviewer_id"] == "usr-test-bob"


def test_workflow_separation_of_duties_enforced_at_gate():
    """
    Verifies that if an author attempts to resume the workflow gate directly,
    a PermissionError (Separation of Duties violation) is raised.
    """
    thread_id = "thread-phase1-sod-002"
    config = {"configurable": {"thread_id": thread_id}}

    with get_postgres_checkpointer() as checkpointer:
        checkpointer.setup()
        graph = build_decision_graph(checkpointer=checkpointer)

        initial_state = {
            "analysis_id": "anl-wf-sod-02",
            "workflow_version": "1.0.0",
            "title": "Electronic Warfare Configuration",
            "author_id": "usr-test-alice",
            "status": "INITIATED",
            "risk_score": 0.0,
            "requires_human_review": False,
            "review_decision": None,
            "reviewer_id": None,
            "review_comment": None,
            "execution_log": [],
        }

        graph.invoke(initial_state, config=config)

        # Alice attempts self-approval
        with pytest.raises(PermissionError) as exc_info:
            graph.invoke(
                Command(resume={
                    "reviewer_id": "usr-test-alice",  # Author ID matches!
                    "decision": "APPROVED",
                }),
                config=config,
            )

        assert "Separation of duties violation" in str(exc_info.value)
