from app.agents.contract import BaseAgent, AgentManifest, AgentTaskResponse


class ForcesCapabilityAnalysisAgent(BaseAgent):
    async def check_readiness(self):
        return True

    @property
    def manifest(self):
        return AgentManifest(
            id="forces-capability-analysis-agent",
            category="decision_support",
            name="Forces Capability Analysis Agent",
            version="1.0.0",
            description="Non-operational personnel readiness and logistics assessment.",
            supported_task_types=["assess_resource_readiness"],
            input_schema={
                "type": "object",
                "properties": {
                    "personnelTotal": {"type": "integer", "minimum": 0},
                    "personnelAvailable": {"type": "integer", "minimum": 0},
                    "trainingCompletionPercent": {
                        "type": "number", "minimum": 0, "maximum": 100
                    },
                },
                "required": [
                    "personnelTotal",
                    "personnelAvailable",
                    "trainingCompletionPercent"
                ],
            },
            output_schema={"type": "object"},
        )

    async def execute(self, request):
        p = request.parameters
        total = p["personnelTotal"]
        available = p["personnelAvailable"]

        if available > total:
            raise ValueError("Available personnel cannot exceed total personnel.")

        availability = round(available / total * 100, 2) if total else 0

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self.manifest.id,
            agent_version="1.0.0",
            status="succeeded",
            data={
                "personnelAvailabilityPercent": availability,
                "trainingCompletionPercent": p["trainingCompletionPercent"],
                "assessmentType": "administrative_resource_readiness",
                "operationalRecommendation": False,
            },
        )


class WeaponsInventorySafetyAgent(BaseAgent):
    async def check_readiness(self):
        return True

    @property
    def manifest(self):
        return AgentManifest(
            id="weapons-inventory-safety-agent",
            category="decision_support",
            name="Weapons Inventory and Safety Agent",
            version="1.0.0",
            description="Inventory record quality, maintenance and safety compliance.",
            supported_task_types=["audit_inventory_safety"],
            input_schema={
                "type": "object",
                "properties": {
                    "inventoryRecords": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "assetId": {"type": "string"},
                                "inspectionCurrent": {"type": "boolean"},
                                "maintenanceOverdue": {"type": "boolean"},
                            },
                            "required": [
                                "assetId",
                                "inspectionCurrent",
                                "maintenanceOverdue"
                            ],
                        },
                    }
                },
                "required": ["inventoryRecords"],
            },
            output_schema={"type": "object"},
        )

    async def execute(self, request):
        records = request.parameters["inventoryRecords"]

        overdue = sum(
            bool(item["maintenanceOverdue"]) for item in records
        )
        missing_inspection = sum(
            not bool(item["inspectionCurrent"]) for item in records
        )

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self.manifest.id,
            agent_version="1.0.0",
            status="succeeded",
            data={
                "totalRecords": len(records),
                "maintenanceOverdueCount": overdue,
                "inspectionNotCurrentCount": missing_inspection,
                "assessmentType": "inventory_safety_compliance",
                "operationalRecommendation": False,
            },
        )
