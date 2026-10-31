/**
 * PROPOSED frontend contracts for defense research, agent management,
 * workflows, and development oversight. Not confirmed backend capabilities.
 */
import type { ISODate, LanguageCode } from "./domain";

export type DataClassification = "verified" | "estimate" | "assumption" | "ai";
export type DefenseCategory = "ground_vehicle" | "aviation" | "naval" | "communications" | "support";
export type DefenseEvalStatus = "not_evaluated" | "in_review" | "evaluated";

export interface EvidenceSource {
  id: string;
  title: string;
  publisher?: string | undefined;
  url?: string | undefined;
  publishedAt?: ISODate | undefined;
  language?: LanguageCode | undefined;
  verificationStatus: "verified" | "unverified" | "disputed";
}

export interface TechnicalSpecification {
  id: string;
  name: string;
  value: string;
  unit?: string | undefined;
  classification: DataClassification;
  sourceIds: string[];
}

export interface DefenseSystem {
  id: string;
  name: string;
  category: DefenseCategory;
  manufacturer?: string | undefined;
  manufacturerVerified: boolean;
  specifications: TechnicalSpecification[];
  sources: EvidenceSource[];
  confidence: "low" | "medium" | "high" | "unknown";
  evaluationStatus: DefenseEvalStatus;
  analysisDate?: ISODate | undefined;
  maintenanceIndicators?: TechnicalSpecification[] | undefined;
  comparisonCriteria: string[];
  knownGaps: string[];
}

export type AgentCategory = "evidence" | "document" | "risk" | "decision" | "report" | "qa";
export type AgentStatus = "draft" | "configured" | "enabled" | "disabled" | "error";

export interface AgentConfiguration {
  providerRef?: string | undefined;
  allowedTools: string[];
  inputSchema: Record<string, unknown>;
  outputSchema: Record<string, unknown>;
}

export interface AgentEvaluation {
  id: string;
  agentId: string;
  version: string;
  suite: string;
  passed: number;
  failed: number;
  ranAt: ISODate;
}

/** Readiness flags must each be confirmed by the backend. */
export interface AgentReadiness {
  definitionCreated: boolean;
  configurationValidated: boolean;
  backendImplementationAvailable: boolean;
  evaluationPassed: boolean;
  executionVerified: boolean;
}

export interface AgentVersion {
  version: string;
  createdAt: ISODate;
  createdBy?: string | undefined;
  configuration: AgentConfiguration;
  changeNote?: string | undefined;
}

export interface AgentDefinition {
  id: string;
  slug: string;
  name: string;
  description: string;
  purpose: string;
  category: AgentCategory;
  version: string;
  status: AgentStatus;
  configuration: AgentConfiguration;
  validationStatus: "valid" | "invalid" | "unchecked";
  readiness: AgentReadiness;
  lastEvaluation?: AgentEvaluation | undefined;
  history?: AgentVersion[] | undefined;
  createdAt: ISODate;
  updatedAt: ISODate;
}

export type WorkflowNodeKind = "start" | "evidence" | "analysis" | "risk" | "decision" | "quality" | "human" | "report" | "end";

export interface WorkflowNode {
  id: string;
  kind: WorkflowNodeKind;
  agentId?: string | undefined;
}

export interface WorkflowDefinition {
  id?: string | undefined;
  name: string;
  version: string;
  nodes: WorkflowNode[];
  /** Ordered edges [fromId, toId]. */
  edges: [string, string][];
  published: boolean;
}

export interface WorkflowExecution {
  id: string;
  workflowId: string;
  status: "queued" | "running" | "succeeded" | "failed" | "awaiting_human";
  startedAt: ISODate;
  finishedAt?: ISODate | undefined;
}

export type IntegrationState = "not_configured" | "configured" | "connected" | "tested" | "failed";

export interface IntegrationStatus {
  key: string;
  state: IntegrationState;
  checkedAt?: ISODate | undefined;
  detail?: string | undefined;
}

export interface DevelopmentRelease {
  version: string;
  date: ISODate;
  items: { en: string[]; ar: string[] };
}
