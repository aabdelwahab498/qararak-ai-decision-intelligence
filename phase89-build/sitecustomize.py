"""
Phase 89: register two additional administrative agents.
Loaded automatically by Python at startup.
"""

import sys

try:
    from app.agents.registry import default_agent_registry
    from phase89_independent_agents import (
        ForcesCapabilityAnalysisAgent,
        WeaponsInventorySafetyAgent,
    )

    existing = {
        manifest.id
        for manifest in default_agent_registry.list_manifests()
    }

    for cls in (
        ForcesCapabilityAnalysisAgent,
        WeaponsInventorySafetyAgent,
    ):
        agent = cls()

        if agent.manifest.id not in existing:
            default_agent_registry.register(agent)

except ImportError:
    pass
