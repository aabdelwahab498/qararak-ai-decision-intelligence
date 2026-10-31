from typing import Any, Dict, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.contract import AgentTaskRequest, AgentTaskResponse
from app.agents.exceptions import AgentNotFoundError, AgentValidationError
from app.agents.execution_service import AgentExecutionService
from app.agents.registry import AgentRegistry, get_agent_registry


class AgentDispatcher:
    """
    Direct routing and validation dispatcher for approved agents.
    Validates request schemas and forwards directly to the target agent.
    
    ARCHITECTURAL INVARIANT:
    This dispatcher is strictly a 1-to-1 router. It does NOT coordinate
    multiple agents, maintain workflow DAGs, delegate dynamically, or
    act as an orchestrator.
    """

    def __init__(
        self,
        registry: Optional[AgentRegistry] = None,
        execution_service: Optional[AgentExecutionService] = None,
    ):
        self._registry = registry or get_agent_registry()
        self._execution_service = execution_service or AgentExecutionService()

    def _validate_input_parameters(self, schema: Dict[str, Any], parameters: Dict[str, Any], agent_id: str) -> None:
        """
        Validates input parameters against the agent's declared JSON schema rules.
        Enforces property types, required keys, and bounds without external heavy validators.
        """
        if not schema:
            return

        properties = schema.get("properties", {})
        required = schema.get("required", [])

        # Check required fields
        for req_field in required:
            if req_field not in parameters:
                raise AgentValidationError(
                    f"Agent '{agent_id}' requires parameter '{req_field}'.",
                    details={"missingField": req_field, "agentId": agent_id}
                )

        # Check declared property constraints
        for key, val in parameters.items():
            if key in properties:
                prop_spec = properties[key]
                expected_type = prop_spec.get("type")

                # Type checks
                if expected_type == "string" and not isinstance(val, str):
                    raise AgentValidationError(
                        f"Parameter '{key}' must be a string, got {type(val).__name__}.",
                        details={"parameter": key, "expected": "string", "actual": type(val).__name__}
                    )
                elif expected_type == "integer" and (isinstance(val, bool) or not isinstance(val, int)):
                    raise AgentValidationError(
                        f"Parameter '{key}' must be an integer, got {type(val).__name__}.",
                        details={"parameter": key, "expected": "integer", "actual": type(val).__name__}
                    )
                elif expected_type == "number" and not isinstance(val, (int, float)):
                    raise AgentValidationError(
                        f"Parameter '{key}' must be a number, got {type(val).__name__}.",
                        details={"parameter": key, "expected": "number", "actual": type(val).__name__}
                    )

                # Numeric bounds
                if isinstance(val, (int, float)):
                    if "minimum" in prop_spec and val < prop_spec["minimum"]:
                        raise AgentValidationError(
                            f"Parameter '{key}' value {val} is below minimum {prop_spec['minimum']}.",
                            details={"parameter": key, "minimum": prop_spec["minimum"], "value": val}
                        )
                    if "maximum" in prop_spec and val > prop_spec["maximum"]:
                        raise AgentValidationError(
                            f"Parameter '{key}' value {val} exceeds maximum {prop_spec['maximum']}.",
                            details={"parameter": key, "maximum": prop_spec["maximum"], "value": val}
                        )

                # Enum values
                if "enum" in prop_spec and val not in prop_spec["enum"]:
                    raise AgentValidationError(
                        f"Parameter '{key}' value '{val}' is not in allowed values: {prop_spec['enum']}.",
                        details={"parameter": key, "allowed": prop_spec["enum"], "value": val}
                    )

    def _validate_output_data(self, schema: Dict[str, Any], data: Dict[str, Any], agent_id: str) -> None:
        """Validates agent output payload against declared required properties."""
        if not schema:
            return
        required = schema.get("required", [])
        for req_field in required:
            if req_field not in data:
                raise AgentValidationError(
                    f"Agent '{agent_id}' returned invalid output: Missing required property '{req_field}'.",
                    details={"missingOutputField": req_field, "agentId": agent_id}
                )

    async def dispatch(
        self,
        agent_id: str,
        request: AgentTaskRequest,
        db: Optional[AsyncSession] = None,
        timeout_override: Optional[float] = None,
    ) -> AgentTaskResponse:
        """
        Validates and directly executes the requested agent.
        Raises AgentNotFoundError if agent is unknown.
        Raises AgentValidationError if inputs or outputs violate schemas.
        """
        # 1. Resolve agent from registry
        agent = self._registry.get_or_raise(agent_id)

        # 2. Validate task type
        if request.task_type not in agent.manifest.supported_task_types:
            raise AgentValidationError(
                f"Agent '{agent_id}' does not support task type '{request.task_type}'. "
                f"Supported: {agent.manifest.supported_task_types}",
                details={
                    "agentId": agent_id,
                    "requestedTaskType": request.task_type,
                    "supportedTaskTypes": agent.manifest.supported_task_types,
                }
            )

        # 3. Validate input parameters against manifest input schema
        self._validate_input_parameters(
            schema=agent.manifest.input_schema,
            parameters=request.parameters or {},
            agent_id=agent_id,
        )

        # 4. Supervised direct execution
        response = await self._execution_service.execute_agent(
            agent=agent,
            request=request,
            db=db,
            timeout_override=timeout_override,
        )

        # 5. Validate output if succeeded
        if response.status == "succeeded":
            self._validate_output_data(
                schema=agent.manifest.output_schema,
                data=response.data,
                agent_id=agent_id,
            )

        return response


# Default singleton dispatcher instance
default_agent_dispatcher = AgentDispatcher()


def get_agent_dispatcher() -> AgentDispatcher:
    """FastAPI dependency yielding the active AgentDispatcher."""
    return default_agent_dispatcher
