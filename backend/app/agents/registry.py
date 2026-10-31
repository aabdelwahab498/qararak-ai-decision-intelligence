import asyncio
from typing import Dict, List, Optional
from app.agents.adapters.evidence_agent import EvidenceRetrievalAgent
from app.agents.adapters.bayesian_risk_agent import BayesianRiskAssessmentAgent
from app.agents.adapters.terrain_agent import TerrainAnalysisAgent
from app.agents.adapters.tradeoff_agent import TradeOffAnalysisAgent
from app.agents.adapters.qa_agent import ConsistencyQAAgent
from app.agents.adapters.recommendation_agent import RecommendationSynthesisAgent
from app.agents.contract import AgentManifest, BaseAgent
from app.agents.exceptions import AgentNotFoundError





class AgentRegistry:
    """
    Central in-process registry for discovering and resolving approved agents.
    Provides stable identifier lookup without central orchestration logic.
    """

    def __init__(self):
        self._agents: Dict[str, BaseAgent] = {}
        self._lock = asyncio.Lock()

    def register(self, agent: BaseAgent) -> None:
        """Registers an agent instance by its stable manifest ID."""
        agent_id = agent.manifest.id
        self._agents[agent_id] = agent

    def unregister(self, agent_id: str) -> None:
        """Unregisters an agent from active discovery."""
        self._agents.pop(agent_id, None)

    def get(self, agent_id: str) -> Optional[BaseAgent]:
        """Resolves an agent instance by its stable ID, or None if unregistered."""
        return self._agents.get(agent_id)

    def get_or_raise(self, agent_id: str) -> BaseAgent:
        """Resolves an agent instance by ID, or raises AgentNotFoundError."""
        agent = self.get(agent_id)
        if not agent:
            raise AgentNotFoundError(agent_id)
        return agent

    def is_registered(self, agent_id: str) -> bool:
        """Checks if an agent identifier is registered."""
        return agent_id in self._agents

    def list_manifests(self) -> List[AgentManifest]:
        """Returns the list of all registered agent manifests."""
        return [agent.manifest for agent in self._agents.values()]

    def clear(self) -> None:
        """Resets the registry (used primarily in test teardown)."""
        self._agents.clear()


# Default singleton registry pre-populated with verified Phase 1 approved agents
default_agent_registry = AgentRegistry()
default_agent_registry.register(EvidenceRetrievalAgent())
default_agent_registry.register(BayesianRiskAssessmentAgent())
default_agent_registry.register(TerrainAnalysisAgent())
default_agent_registry.register(TradeOffAnalysisAgent())
default_agent_registry.register(ConsistencyQAAgent())
default_agent_registry.register(RecommendationSynthesisAgent())





def get_agent_registry() -> AgentRegistry:
    """FastAPI dependency yielding the active AgentRegistry."""
    return default_agent_registry
