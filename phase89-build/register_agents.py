from pathlib import Path

path = Path("/app/app/agents/registry.py")
source = path.read_text()

marker = "default_agent_registry ="

if marker not in source:
    raise SystemExit("[FAIL] Registry initialization not found.")

addition = '''
from phase89_independent_agents import (
    ForcesCapabilityAnalysisAgent,
    WeaponsInventorySafetyAgent,
)

for _phase89_cls in (
    ForcesCapabilityAnalysisAgent,
    WeaponsInventorySafetyAgent,
):
    _phase89_agent = _phase89_cls()
    _phase89_existing = {
        manifest.id
        for manifest in default_agent_registry.list_manifests()
    }
    if _phase89_agent.manifest.id not in _phase89_existing:
        default_agent_registry.register(_phase89_agent)
'''

if "ForcesCapabilityAnalysisAgent" in source:
    raise SystemExit("[FAIL] Phase 89 agents already integrated.")

source += "\n" + addition

path.write_text(source)

print("[PASS] Registry integration added.")
