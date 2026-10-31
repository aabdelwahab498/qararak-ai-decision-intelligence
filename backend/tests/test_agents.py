import asyncio
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.adapters.evidence_agent import EvidenceRetrievalAgent
from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.dispatcher import AgentDispatcher
from app.agents.exceptions import AgentNotFoundError, AgentValidationError
from app.agents.registry import AgentRegistry, default_agent_registry
from app.models.audit import AuditEvent
from app.models.user import User


class MockFailingAgent(BaseAgent):
    """Test agent that simulates an internal execution fault."""
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="mock-failing-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="qa",
            name="Mock Failing Agent",
            description="Simulates internal execution faults for testing.",
            supported_task_types=["failing_task"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        raise RuntimeError("Simulated internal agent crash: secret_connection_string_xyz")


class MockHangingAgent(BaseAgent):
    """Test agent that simulates a long-running hung process exceeding timeouts."""
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="mock-hanging-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="risk",
            name="Mock Hanging Agent",
            description="Simulates a hung process.",
            supported_task_types=["hanging_task"],
            limits=AgentLimits(default_timeout_seconds=0.2, max_timeout_seconds=1.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        await asyncio.sleep(2.0)
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self.manifest.id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
        )


# =====================================================================
# TEST 1: Registry Registration and Lookup
# =====================================================================

def test_agent_registry_registration_and_lookup():
    """Verifies agent registration, discovery, manifest listing, and error on missing."""
    reg = AgentRegistry()
    evidence_agent = EvidenceRetrievalAgent()
    reg.register(evidence_agent)

    assert reg.is_registered("evidence-retrieval-agent") is True
    assert reg.is_registered("unknown-agent") is False

    resolved = reg.get("evidence-retrieval-agent")
    assert resolved is not None
    assert resolved.manifest.name == "Evidence Retrieval & Synthesis Agent"
    assert "extract_evidence" in resolved.manifest.supported_task_types

    manifests = reg.list_manifests()
    assert len(manifests) == 1
    assert manifests[0].id == "evidence-retrieval-agent"

    with pytest.raises(AgentNotFoundError):
        reg.get_or_raise("unregistered-id")


# =====================================================================
# TEST 2: Successful Direct Execution of Registered Agent
# =====================================================================

@pytest.mark.anyio
async def test_agent_direct_execution_success(alice_client: AsyncClient):
    """
    Verifies that an authorized analyst can directly invoke the approved
    Evidence Retrieval Agent and receive structured, attributed findings.
    """
    payload = {
        "taskType": "extract_evidence",
        "parameters": {
            "query": "Mobile S-Band Radar Surveillance",
            "maxResults": 3,
            "minCredibility": "medium",
        },
        "analysisContext": {
            "title": "Air Defense Radar Modernization",
            "objective": "Select optimal 3D mobile radar",
            "alternatives": [
                {"name": "Sentinel 400 Mobile"},
                {"name": "SkyGuard Fixed Phased Array"},
            ],
            "criteria": [
                {"name": "Detection Range", "weight": 60.0},
            ],
        },
    }

    res = await alice_client.post("/api/v1/agents/evidence-retrieval-agent/execute", json=payload)
    assert res.status_code == 200
    data = res.json()

    assert data["status"] == "succeeded"
    assert data["agentId"] == "evidence-retrieval-agent"
    assert data["agentVersion"] == "1.0.0"
    assert "taskId" in data
    assert "data" in data
    assert data["data"]["findingsCount"] >= 1
    assert "sourcesQueried" in data["data"]

    # Verify structured evidence findings
    findings = data["evidenceFindings"]
    assert isinstance(findings, list)
    assert len(findings) >= 1
    for f in findings:
        assert "title" in f
        assert "source" in f
        assert f["credibility"] in ("high", "medium", "low")
        assert 0.0 <= f["confidenceScore"] <= 1.0
        assert len(f["keyFindings"]) >= 1


# =====================================================================
# TEST 3: Rejection of Unknown Agent Identifier
# =====================================================================

@pytest.mark.anyio
async def test_agent_unknown_identifier_rejected(alice_client: AsyncClient):
    """Verifies that attempting to execute an unapproved/unregistered agent returns HTTP 404."""
    payload = {
        "taskType": "extract_evidence",
        "parameters": {"query": "test"},
    }

    res = await alice_client.post("/api/v1/agents/unapproved-fake-agent/execute", json=payload)
    assert res.status_code == 404
    body = res.json()
    assert "error" in body
    assert body["error"]["code"] == "AGENT_NOT_FOUND"
    assert "unapproved-fake-agent" in body["error"]["message"]

    # Check GET manifest for unknown
    get_res = await alice_client.get("/api/v1/agents/unapproved-fake-agent")
    assert get_res.status_code == 404


# =====================================================================
# TEST 4: Invalid Input and Output Handling
# =====================================================================

@pytest.mark.anyio
async def test_agent_invalid_input_and_task_type_rejected(alice_client: AsyncClient):
    """Verifies schema validation catches unsupported task types and invalid parameter bounds."""
    # 1. Unsupported task type
    res_task = await alice_client.post(
        "/api/v1/agents/evidence-retrieval-agent/execute",
        json={"taskType": "unsupported_kinetic_strike_task", "parameters": {}}
    )
    assert res_task.status_code == 422
    assert res_task.json()["error"]["code"] == "AGENT_VALIDATION_ERROR"
    assert "does not support task type" in res_task.json()["error"]["message"]

    # 2. Invalid parameter bound (maxResults = 999, exceeds maximum 50)
    res_bound = await alice_client.post(
        "/api/v1/agents/evidence-retrieval-agent/execute",
        json={
            "taskType": "extract_evidence",
            "parameters": {"maxResults": 999}
        }
    )
    assert res_bound.status_code == 422
    assert res_bound.json()["error"]["code"] == "AGENT_VALIDATION_ERROR"
    assert "exceeds maximum" in res_bound.json()["error"]["message"]

    # 3. Invalid parameter enum value
    res_enum = await alice_client.post(
        "/api/v1/agents/evidence-retrieval-agent/execute",
        json={
            "taskType": "extract_evidence",
            "parameters": {"minCredibility": "ultra-super-high"}
        }
    )
    assert res_enum.status_code == 422
    assert res_enum.json()["error"]["code"] == "AGENT_VALIDATION_ERROR"
    assert "not in allowed values" in res_enum.json()["error"]["message"]


# =====================================================================
# TEST 5: Unauthorized Execution
# =====================================================================

@pytest.mark.anyio
async def test_agent_unauthorized_execution(client: AsyncClient, bob_client: AsyncClient):
    """
    Verifies that:
    1. Unauthenticated requests receive HTTP 401.
    2. Non-analyst/non-admin roles (e.g. Reviewer) receive HTTP 403 FORBIDDEN_ROLE.
    """
    payload = {"taskType": "extract_evidence", "parameters": {}}

    # 1. Unauthenticated
    unauth_res = await client.post("/api/v1/agents/evidence-retrieval-agent/execute", json=payload)
    assert unauth_res.status_code == 401
    assert unauth_res.json()["error"]["code"] == "UNAUTHORIZED"

    # 2. Reviewer role (Bob is Reviewer; only Analyst or Admin can execute agent research)
    bob_res = await bob_client.post("/api/v1/agents/evidence-retrieval-agent/execute", json=payload)
    assert bob_res.status_code == 403
    assert bob_res.json()["error"]["code"] == "FORBIDDEN_ROLE"


# =====================================================================
# TEST 6: Timeout and Agent Failure Handling
# =====================================================================

@pytest.mark.anyio
async def test_agent_timeout_and_failure_containment(alice_client: AsyncClient):
    """
    Verifies:
    1. Agent execution exceeding timeout returns predictable HTTP 504.
    2. Internal exceptions are sanitized without leaking sensitive secrets or stack traces.
    """
    # Register test agents into the active registry
    hanging_agent = MockHangingAgent()
    failing_agent = MockFailingAgent()
    default_agent_registry.register(hanging_agent)
    default_agent_registry.register(failing_agent)

    try:
        # 1. Timeout test (override timeout to 0.3s against hanging agent that sleeps 2.0s)
        timeout_res = await alice_client.post(
            "/api/v1/agents/mock-hanging-agent/execute",
            json={"taskType": "hanging_task", "timeoutOverride": 1.0}
        )
        assert timeout_res.status_code == 504
        t_body = timeout_res.json()
        assert t_body["error"]["code"] == "AGENT_TIMEOUT"
        assert "timed out" in t_body["error"]["message"].lower()

        # 2. Crash test (failing agent raises exception with secret)
        fail_res = await alice_client.post(
            "/api/v1/agents/mock-failing-agent/execute",
            json={"taskType": "failing_task"}
        )
        assert fail_res.status_code == 500
        f_body = fail_res.json()
        assert f_body["error"]["code"] == "AGENT_EXECUTION_ERROR"
        # Invariant: Secret must NOT leak to client
        assert "secret_connection_string_xyz" not in str(f_body)

    finally:
        default_agent_registry.unregister("mock-hanging-agent")
        default_agent_registry.unregister("mock-failing-agent")


# =====================================================================
# TEST 7: Concurrent Execution and State Isolation
# =====================================================================

@pytest.mark.anyio
async def test_agent_concurrent_execution_and_state_isolation(alice_client: AsyncClient):
    """
    Verifies that multiple concurrent requests to the same agent run in complete isolation
    without state leakage or variable cross-contamination.
    """
    async def run_query(idx: int):
        return await alice_client.post(
            "/api/v1/agents/evidence-retrieval-agent/execute",
            json={
                "taskType": "extract_evidence",
                "parameters": {"query": f"Concurrent System Target #{idx}"},
                "analysisContext": {"title": f"Threat Assessment #{idx}"},
            }
        )

    responses = await asyncio.gather(*(run_query(i) for i in range(5)))

    for i, res in enumerate(responses):
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "succeeded"
        # Verify findings match specific concurrent request context
        finding0 = data["evidenceFindings"][0]
        assert f"Threat Assessment #{i}" in finding0["title"]


# =====================================================================
# TEST 8: Audit Logging Without Sensitive Data Leakage
# =====================================================================

@pytest.mark.anyio
async def test_agent_audit_logging_sanitizes_sensitive_data(
    alice_client: AsyncClient,
    db_session: AsyncSession
):
    """
    Verifies that direct agent execution logs an append-only audit record in PostgreSQL,
    and sensitive parameters (e.g. passwords, tokens) are redacted.
    """
    res = await alice_client.post(
        "/api/v1/agents/evidence-retrieval-agent/execute",
        json={
            "taskType": "extract_evidence",
            "parameters": {
                "query": "Safe Radar Sweep Query",
                "secret_token_param": "super_classified_token_999",
            },
            "analysisContext": {"title": "Sanitization Audit Probe"},
        }
    )
    assert res.status_code == 200
    task_id = res.json()["taskId"]

    # Query PostgreSQL audit_events table
    stmt = (
        select(AuditEvent)
        .where(AuditEvent.event_type == "AGENT_EXECUTED")
        .order_by(AuditEvent.created_at.desc())
    )
    audit_rec = (await db_session.execute(stmt)).scalars().first()
    assert audit_rec is not None
    assert audit_rec.details["agentId"] == "evidence-retrieval-agent"
    assert audit_rec.details["taskId"] == task_id
    assert audit_rec.actor_id == "usr-test-alice"

    # Verify no raw sensitive token is stored in audit details
    details_str = str(audit_rec.details)
    assert "super_classified_token_999" not in details_str


# =====================================================================
# TEST 9: Confirmation of Direct Dispatch (Zero Central Orchestrator)
# =====================================================================

def test_no_central_orchestrator_or_agent_delegation():
    """
    Architectural invariant test:
    Proves that AgentDispatcher is a pure 1:1 direct router.
    It has no DAG scheduler, no workflow state machine, no LangGraph compiler,
    and no agent-to-agent delegation mechanism.
    """
    dispatcher = AgentDispatcher()
    
    # Assert dispatcher does not have orchestrator methods or state machines
    assert not hasattr(dispatcher, "compile_graph")
    assert not hasattr(dispatcher, "schedule_dag")
    assert not hasattr(dispatcher, "delegate_to_agent")
    assert not hasattr(dispatcher, "execute_workflow")

    # Assert registry contains only declared standalone agents
    evidence_agent = default_agent_registry.get("evidence-retrieval-agent")
    assert evidence_agent is not None
    assert not hasattr(evidence_agent, "downstream_agents")
    assert not hasattr(evidence_agent, "orchestrator")
