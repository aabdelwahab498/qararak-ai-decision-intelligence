import asyncio
import time
import pytest
import pytest_asyncio  # type: ignore # pyright: ignore[reportMissingImports]
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.adapters.evidence_agent import EvidenceRetrievalAgent
from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.registry import get_agent_registry


# =====================================================================
# DETERMINISTIC TEST AGENTS FOR API INTEGRATION TESTING
# =====================================================================

class FastApiMockAgent(BaseAgent):
    """Synthetic fast agent for API integration tests."""
    def __init__(self, agent_id: str = "fast-api-agent"):
        self._id = agent_id

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="testing",
            name=f"Fast API Agent {self._id}",
            description="Returns immediately with structured data for API testing.",
            supported_task_types=["fast_task", "compute_metrics"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
            data={
                "agent_id": self._id,
                "task_id": request.context.task_id,
                "output": f"processed-{request.parameters.get('item', 'default')}",
            },
        )


class FailingApiMockAgent(BaseAgent):
    """Synthetic failing agent for testing error propagation via API."""
    def __init__(self, agent_id: str = "failing-api-agent"):
        self._id = agent_id

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="testing",
            name="Failing API Agent",
            description="Always raises an internal execution error.",
            supported_task_types=["fail_task"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        raise RuntimeError("External compute failure in agent service.")


# Register test agents in global registry
@pytest.fixture(autouse=True)
def setup_api_test_agents():
    registry = get_agent_registry()
    if not registry.is_registered("fast-api-agent"):
        registry.register(FastApiMockAgent("fast-api-agent"))
    if not registry.is_registered("fast-api-agent-b"):
        registry.register(FastApiMockAgent("fast-api-agent-b"))
    if not registry.is_registered("failing-api-agent"):
        registry.register(FailingApiMockAgent("failing-api-agent"))
    if not registry.is_registered("evidence-retrieval-agent"):
        registry.register(EvidenceRetrievalAgent())


@pytest_asyncio.fixture(autouse=True)
async def clean_orchestrator_tables(db_session: AsyncSession):
    """Cleans up workflow records in test database between API tests."""
    yield
    try:
        await db_session.execute(
            text("TRUNCATE TABLE workflow_task_transitions, workflow_task_dependencies, workflow_tasks, workflow_executions CASCADE;")
        )
        await db_session.commit()
    except Exception:
        await db_session.rollback()


# =====================================================================
# TEST 1: Mandatory Demonstration — Fan-In Workflow Execution via API
# =====================================================================

@pytest.mark.asyncio
async def test_api_submit_workflow_success_fan_in(alice_client: AsyncClient):
    """
    Mandatory Acceptance Demonstration 1:
    - Authenticated analyst (Alice) submits a workflow with two parallel tasks (A, B)
      and one dependent task (C).
    - Checks synchronous durable execution response.
    - Follows up with a GET request retrieving persisted execution status and confirmed results.
    - Follows up with a GET request for task details.
    """
    unique_id = f"api-fanin-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": unique_id,
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "task-a",
                "agentId": "fast-api-agent",
                "taskType": "fast_task",
                "parameters": {"item": "alpha"},
                "dependencies": [],
            },
            {
                "taskId": "task-b",
                "agentId": "fast-api-agent-b",
                "taskType": "fast_task",
                "parameters": {"item": "beta"},
                "dependencies": [],
            },
            {
                "taskId": "task-c",
                "agentId": "fast-api-agent",
                "taskType": "fast_task",
                "parameters": {"item": "gamma"},
                "dependencies": [
                    {"taskId": "task-a", "requiredStatus": "succeeded"},
                    {"taskId": "task-b", "requiredStatus": "succeeded"},
                ],
            },
        ],
        "maxConcurrency": 4,
        "metadata": {"analysis": "air-defense-fanin"},
    }

    # Step 1: Submit workflow via POST /api/v1/orchestrator/workflows/run
    post_res = await alice_client.post(
        "/api/v1/orchestrator/workflows/run",
        json=payload,
        headers={"X-Correlation-ID": "corr-api-test-01"},
    )
    assert post_res.status_code == 201, f"Expected 201 Created, got {post_res.status_code}: {post_res.text}"
    post_body = post_res.json()

    # Verify execution summary
    assert post_body["executionId"] == unique_id
    assert post_body["status"] == "completed"
    assert post_body["correlationId"] == "corr-api-test-01"
    assert post_body["ownerId"] == "usr-test-alice"
    assert len(post_body["tasks"]) == 3
    assert all(t["status"] == "succeeded" for t in post_body["tasks"])
    assert post_body["executionLog"] is not None
    assert len(post_body["executionLog"]) > 0

    # Step 2: Retrieve persisted execution via GET /api/v1/orchestrator/workflows/{execution_id}
    get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{unique_id}")
    assert get_res.status_code == 200, f"Expected 200 OK, got {get_res.status_code}: {get_res.text}"
    get_body = get_res.json()

    assert get_body["executionId"] == unique_id
    assert get_body["status"] == "completed"
    assert get_body["ownerId"] == "usr-test-alice"
    assert len(get_body["tasks"]) == 3
    task_map = {t["taskId"]: t for t in get_body["tasks"]}
    assert task_map["task-a"]["resultStatus"] == "succeeded"
    assert task_map["task-b"]["resultStatus"] == "succeeded"
    assert task_map["task-c"]["resultStatus"] == "succeeded"
    assert task_map["task-a"]["resultData"]["output"] == "processed-alpha"
    assert task_map["task-b"]["resultData"]["output"] == "processed-beta"
    assert task_map["task-c"]["resultData"]["output"] == "processed-gamma"

    # Step 3: Retrieve task details via GET /api/v1/orchestrator/workflows/{execution_id}/tasks
    tasks_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{unique_id}/tasks")
    assert tasks_res.status_code == 200
    tasks_body = tasks_res.json()

    assert tasks_body["executionId"] == unique_id
    assert tasks_body["total"] == 3
    assert len(tasks_body["tasks"]) == 3


# =====================================================================
# TEST 2: Mandatory Demonstration — Rejection of Unauthorized Access
# =====================================================================

@pytest.mark.asyncio
async def test_api_ownership_and_unauthorized_access(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    admin_client: AsyncClient,
    client: AsyncClient,
):
    """
    Mandatory Acceptance Demonstration 2:
    - Alice creates a workflow execution.
    - Bob (non-owner reviewer) attempting to inspect it receives HTTP 403 Forbidden.
    - Unauthenticated caller attempting access receives HTTP 401 Unauthorized.
    - System Administrator (admin_client) possesses oversight access and receives HTTP 200 OK.
    """
    exec_id = f"api-owner-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": exec_id,
        "tasks": [
            {
                "taskId": "task-single",
                "agentId": "fast-api-agent",
                "taskType": "fast_task",
                "parameters": {"item": "classified"},
            }
        ],
    }

    # 1. Alice creates the workflow
    create_res = await alice_client.post("/api/v1/orchestrator/workflows", json=payload)
    assert create_res.status_code in (201, 202)

    # 2. Bob (different user) attempts to read Alice's execution -> 403 Forbidden
    bob_get_res = await bob_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
    assert bob_get_res.status_code == 403
    bob_body = bob_get_res.json()
    assert bob_body["error"]["code"] == "FORBIDDEN_WORKFLOW_ACCESS"

    # Bob attempts to read tasks -> 403 Forbidden
    bob_tasks_res = await bob_client.get(f"/api/v1/orchestrator/workflows/{exec_id}/tasks")
    assert bob_tasks_res.status_code == 403
    assert bob_tasks_res.json()["error"]["code"] == "FORBIDDEN_WORKFLOW_ACCESS"

    # 3. Unauthenticated client -> 401 Unauthorized
    unauth_res = await client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
    assert unauth_res.status_code == 401
    assert unauth_res.json()["error"]["code"] == "UNAUTHORIZED"

    # 4. Administrator -> 200 OK (admin oversight permitted)
    admin_res = await admin_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
    assert admin_res.status_code == 200
    assert admin_res.json()["executionId"] == exec_id


# =====================================================================
# TEST 3: Role Authorization on Workflow Submission
# =====================================================================

@pytest.mark.asyncio
async def test_api_role_authorization_on_submit(bob_client: AsyncClient, client: AsyncClient):
    """
    Verifies that only authorized roles ('analyst', 'administrator') can submit workflows.
    Reviewer (Bob) attempting to submit receives HTTP 403 Forbidden.
    Unauthenticated caller receives HTTP 401 Unauthorized.
    """
    payload = {
        "tasks": [
            {"taskId": "t1", "agentId": "fast-api-agent", "taskType": "fast_task"}
        ]
    }

    # Reviewer Bob blocked from workflow submission
    bob_res = await bob_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert bob_res.status_code == 403
    assert bob_res.json()["error"]["code"] == "FORBIDDEN_ROLE"

    # Unauthenticated client blocked
    unauth_res = await client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert unauth_res.status_code == 401
    assert unauth_res.json()["error"]["code"] == "UNAUTHORIZED"


# =====================================================================
# TEST 4: Mandatory Demonstration — Pre-Dispatch Rejection of Invalid Workflows
# =====================================================================

@pytest.mark.asyncio
async def test_api_rejects_circular_dependency(alice_client: AsyncClient):
    """Verifies that circular DAGs are rejected before dispatch with HTTP 422 CIRCULAR_DEPENDENCY."""
    payload = {
        "tasks": [
            {"taskId": "t1", "agentId": "fast-api-agent", "taskType": "fast_task", "dependencies": ["t2"]},
            {"taskId": "t2", "agentId": "fast-api-agent", "taskType": "fast_task", "dependencies": ["t1"]},
        ]
    }
    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "CIRCULAR_DEPENDENCY"
    assert "t1" in body["error"]["message"] and "t2" in body["error"]["message"]


@pytest.mark.asyncio
async def test_api_rejects_missing_dependency(alice_client: AsyncClient):
    """Verifies that referencing a non-existent task is rejected with HTTP 422 MISSING_DEPENDENCY."""
    payload = {
        "tasks": [
            {"taskId": "t1", "agentId": "fast-api-agent", "taskType": "fast_task", "dependencies": ["ghost-task"]}
        ]
    }
    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "MISSING_DEPENDENCY"
    assert "ghost-task" in body["error"]["message"]


@pytest.mark.asyncio
async def test_api_rejects_duplicate_task_ids(alice_client: AsyncClient):
    """Verifies that duplicate task IDs are rejected before dispatch with HTTP 422 DUPLICATE_TASK_ID."""
    payload = {
        "tasks": [
            {"taskId": "duplicate-id", "agentId": "fast-api-agent", "taskType": "fast_task"},
            {"taskId": "duplicate-id", "agentId": "fast-api-agent", "taskType": "fast_task"},
        ]
    }
    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "DUPLICATE_TASK_ID"


@pytest.mark.asyncio
async def test_api_rejects_unregistered_agent(alice_client: AsyncClient):
    """Verifies that requesting an unregistered agent is rejected before dispatch with HTTP 422 UNSUPPORTED_AGENT."""
    payload = {
        "tasks": [
            {"taskId": "t1", "agentId": "unregistered-phantom-agent", "taskType": "fast_task"}
        ]
    }
    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "UNSUPPORTED_AGENT"
    assert "unregistered-phantom-agent" in body["error"]["message"]


@pytest.mark.asyncio
async def test_api_rejects_unsupported_task_type(alice_client: AsyncClient):
    """Verifies that requesting an unsupported task type is rejected before dispatch with HTTP 422 UNSUPPORTED_AGENT."""
    payload = {
        "tasks": [
            {"taskId": "t1", "agentId": "fast-api-agent", "taskType": "unsupported_capability_xyz"}
        ]
    }
    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "UNSUPPORTED_AGENT"


# =====================================================================
# TEST 5: Mandatory Demonstration — Dependency Failure Cancels Downstream
# =====================================================================

@pytest.mark.asyncio
async def test_api_dependency_failure_cancels_downstream(alice_client: AsyncClient):
    """
    Mandatory Acceptance Demonstration:
    - Task A fails during execution.
    - Task B depends on Task A.
    - Verifies Task B is marked CANCELLED, workflow status is FAILED,
      and persisted states in PostgreSQL reflect the failure.
    """
    exec_id = f"api-fail-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": exec_id,
        "tasks": [
            {
                "taskId": "task-prereq-fail",
                "agentId": "failing-api-agent",
                "taskType": "fail_task",
            },
            {
                "taskId": "task-blocked-downstream",
                "agentId": "fast-api-agent",
                "taskType": "fast_task",
                "dependencies": [{"taskId": "task-prereq-fail"}],
            },
        ],
    }

    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 201
    body = res.json()

    assert body["status"] == "failed"
    task_map = {t["taskId"]: t for t in body["tasks"]}
    assert task_map["task-prereq-fail"]["status"] == "failed"
    assert task_map["task-blocked-downstream"]["status"] == "cancelled"

    # Verify via subsequent GET
    get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
    assert get_res.status_code == 200
    get_body = get_res.json()
    assert get_body["status"] == "failed"
    get_task_map = {t["taskId"]: t for t in get_body["tasks"]}
    assert get_task_map["task-prereq-fail"]["status"] == "failed"
    assert get_task_map["task-blocked-downstream"]["status"] == "cancelled"


# =====================================================================
# TEST 6: Interoperability with Registered Evidence Retrieval Agent
# =====================================================================

@pytest.mark.asyncio
async def test_api_evidence_retrieval_agent_workflow(alice_client: AsyncClient):
    """
    Verifies full API execution with the real registered EvidenceRetrievalAgent.
    """
    exec_id = f"api-evid-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": exec_id,
        "tasks": [
            {
                "taskId": "extract-1",
                "agentId": "evidence-retrieval-agent",
                "taskType": "extract_evidence",
                "parameters": {"query": "Active Electronically Scanned Array", "maxResults": 3},
            },
            {
                "taskId": "synthesize-2",
                "agentId": "evidence-retrieval-agent",
                "taskType": "synthesize_evidence",
                "parameters": {"query": "Synthesize radar detection specifications"},
                "dependencies": [{"taskId": "extract-1"}],
            },
        ],
    }

    res = await alice_client.post("/api/v1/orchestrator/workflows/run", json=payload)
    assert res.status_code == 201
    body = res.json()

    assert body["status"] == "completed"
    task_map = {t["taskId"]: t for t in body["tasks"]}
    assert task_map["extract-1"]["status"] == "succeeded"
    assert task_map["synthesize-2"]["status"] == "succeeded"
    assert "findingsCount" in task_map["extract-1"]["resultData"]
    assert "summary" in task_map["synthesize-2"]["resultData"]

    # Verify via GET tasks
    tasks_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}/tasks")
    assert tasks_res.status_code == 200
    tasks_body = tasks_res.json()
    assert tasks_body["total"] == 2


# =====================================================================
# TEST 7: Not Found on Non-Existent Execution ID
# =====================================================================

@pytest.mark.asyncio
async def test_api_not_found_on_unknown_execution(alice_client: AsyncClient):
    """Verifies that querying a non-existent execution ID returns HTTP 404 NOT_FOUND."""
    res = await alice_client.get("/api/v1/orchestrator/workflows/exec-nonexistent-99999")
    assert res.status_code == 404
    body = res.json()
    assert body["error"]["code"] == "NOT_FOUND"
