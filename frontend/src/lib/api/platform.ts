/**
 * PROPOSED endpoints for defense systems, agents, and workflows.
 * None are confirmed. API_CONTRACT documents every proposed endpoint and is
 * the single source for the Development → API Contract page.
 */
import { queryOptions } from "@tanstack/react-query";
import { apiRequest, isApiConfigured } from "./client";
import type { AgentDefinition, DefenseSystem, WorkflowDefinition } from "@/types/platform";

export type AgentDefinitionInput = Pick<AgentDefinition, "slug" | "name" | "description" | "purpose" | "category" | "version" | "configuration"> & {
  requestEnable: boolean;
};

const enc = encodeURIComponent;

export const platformApi = {
  listDefenseSystems: () => apiRequest<{ items: DefenseSystem[] }>("/api/v1/defense-systems"),
  listAgents: () => apiRequest<{ items: AgentDefinition[] }>("/api/v1/agents"),
  createAgent: (body: AgentDefinitionInput) => apiRequest<AgentDefinition>("/api/v1/agents", { method: "POST", body }),
  updateAgent: (id: string, body: AgentDefinitionInput) => apiRequest<AgentDefinition>(`/api/v1/agents/${enc(id)}`, { method: "PUT", body }),
  saveWorkflow: (body: WorkflowDefinition) => apiRequest<WorkflowDefinition>("/api/v1/workflows", { method: "POST", body }),
};

export const platformQueries = {
  defenseSystems: () => queryOptions({ queryKey: ["defense-systems"], queryFn: platformApi.listDefenseSystems, enabled: isApiConfigured(), retry: 1 }),
  agents: () => queryOptions({ queryKey: ["agents"], queryFn: platformApi.listAgents, enabled: isApiConfigured(), retry: 1 }),
};

export type ContractStatus = "proposed" | "confirmed";
export interface ContractEndpoint {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  path: string;
  purpose: string;
  status: ContractStatus;
}

/** Technical documentation (identifiers kept in English in every locale). */
export const API_CONTRACT: ContractEndpoint[] = [
  { method: "POST", path: "/api/v1/strategic-assessments", purpose: "PROPOSED ONLY: StrategicAssessment creation → StrategicAssessment; authenticated analyst + ownership required; no execution enabled", status: "proposed" },
  { method: "GET", path: "/api/v1/strategic-assessments/{id}", purpose: "PROPOSED ONLY: retrieve StrategicAssessment; owner/reviewer access required; missing persistence and verified permissions", status: "proposed" },
  { method: "POST", path: "/api/v1/analyses", purpose: "Create analysis (CreateAnalysisRequest, incl. input/analysis/report_language)", status: "proposed" },
  { method: "GET", path: "/api/v1/analyses", purpose: "List analyses → ListAnalysesResponse", status: "proposed" },
  { method: "GET", path: "/api/v1/analyses/{id}", purpose: "Get analysis → Analysis", status: "proposed" },
  { method: "POST", path: "/api/v1/analyses/{id}/alternatives", purpose: "Add alternatives", status: "proposed" },
  { method: "POST", path: "/api/v1/analyses/{id}/evaluate", purpose: "Start evaluation → EvaluateResponse", status: "proposed" },
  { method: "GET", path: "/api/v1/analyses/{id}/report?report_language=", purpose: "Get report → Report", status: "proposed" },
  { method: "POST", path: "/api/v1/analyses/{id}/review", purpose: "Submit human review", status: "proposed" },
  { method: "GET", path: "/api/v1/defense-systems", purpose: "List DefenseSystem profiles", status: "proposed" },
  { method: "GET", path: "/api/v1/agents", purpose: "List AgentDefinition records", status: "proposed" },
  { method: "POST", path: "/api/v1/agents", purpose: "Create AgentDefinition (audited)", status: "proposed" },
  { method: "PUT", path: "/api/v1/agents/{id}", purpose: "Update AgentDefinition → new AgentVersion (audited)", status: "proposed" },
  { method: "POST", path: "/api/v1/workflows", purpose: "Save WorkflowDefinition (audited)", status: "proposed" },
];
