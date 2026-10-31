/**
 * Domain models for the decision-support workflow.
 * These mirror the *proposed* FastAPI contract and may change once the
 * backend schema is finalized.
 */

export type ISODate = string;

export type AnalysisStatus =
  | "draft"
  | "submitted"
  | "processing"
  | "completed"
  | "failed"
  | "awaiting_review"
  | "reviewed";

export type SectionStatus =
  | "not_started"
  | "draft"
  | "processing"
  | "completed"
  | "failed"
  | "awaiting_review";

export type DomainCategory =
  | "equipment_readiness"
  | "logistics"
  | "reliability_risk"
  | "strategic_planning"
  | "evidence_analysis"
  | "general";

export type UserRole = "administrator" | "analyst" | "reviewer";

export type Origin = "user" | "system";

/** BCP-47-style language code, e.g. "ar", "en". See src/i18n/config.ts. */
export type LanguageCode = string;

export type TranslationStatus = "original" | "not_required" | "pending" | "machine_translated" | "human_verified" | "unavailable";

/** A translation linked to — never replacing — the original evidence text. */
export interface TranslatedExcerpt {
  language: LanguageCode;
  text: string;
  status: TranslationStatus;
  qualityWarning?: string | undefined;
}

export interface Evidence {
  id: string;
  title: string;
  source: string;
  sourceType: "report" | "dataset" | "publication" | "observation" | "expert_input" | "other";
  date?: ISODate | undefined;
  url?: string | undefined;
  notes?: string | undefined;
  /** "fact" = verifiable statement, "assumption" = unverified belief */
  kind: "fact" | "assumption";
  verificationStatus: "verified" | "unverified" | "disputed";
  analysisId?: string | undefined;
  sourceLanguage?: LanguageCode | undefined;
  translationStatus: TranslationStatus;
  /** Original text as extracted/entered. Always preserved. */
  originalText?: string | undefined;
  translations?: TranslatedExcerpt[] | undefined;
}

export interface Alternative {
  id: string;
  name: string;
  description: string;
  origin: Origin;
}

export interface EvaluationCriterion {
  id: string;
  name: string;
  description?: string | undefined;
  type: "benefit" | "cost";
  /** Relative weight in percent (0–100). All weights should sum to 100. */
  weight: number;
  unit?: string | undefined;
  minThreshold?: number | undefined;
}

export interface EvaluationResult {
  alternativeId: string;
  rawValues: Record<string, number | null>;
  normalizedValues: Record<string, number | null>;
  aggregateScore: number | null;
  rank: number | null;
  method: string;
}

export interface RiskItem {
  id: string;
  description: string;
  likelihood: "low" | "medium" | "high";
  impact: "low" | "medium" | "high";
  level: "low" | "medium" | "high" | "critical";
  assessmentType: "qualitative" | "statistical";
  evidenceIds: string[];
  mitigation?: string | undefined;
  owner?: string | undefined;
  status: "open" | "mitigating" | "closed";
  reviewDate?: ISODate | undefined;
}

export interface SensitivityScenario {
  id: string;
  name: string;
  weightOverrides: Record<string, number>;
  resultingRanking: string[];
  robust: boolean;
  warnings: string[];
}

export interface Recommendation {
  alternativeId: string;
  rationale: string;
  /** Explanations from an AI model must be marked as such. */
  generatedBy: "calculation" | "ai_explanation" | "analyst";
  confidenceNote?: string | undefined;
}

export interface HumanReview {
  reviewerName: string;
  decision: "approved" | "rejected" | "changes_requested";
  comments: string;
  reviewedAt: ISODate;
}

export interface AuditEvent {
  id: string;
  actor: string;
  action: string;
  timestamp: ISODate;
  details?: string | undefined;
}

export interface Analysis {
  id: string;
  title: string;
  description: string;
  objective: string;
  category: DomainCategory;
  context?: string | undefined;
  constraints?: string | undefined;
  timeHorizon?: string | undefined;
  status: AnalysisStatus;
  inputLanguage?: LanguageCode | undefined;
  documentLanguage?: LanguageCode | undefined;
  analysisLanguage?: LanguageCode | undefined;
  reportLanguage?: LanguageCode | undefined;
  author?: string | undefined;
  createdAt: ISODate;
  updatedAt: ISODate;
  evidence: Evidence[];
  alternatives: Alternative[];
  criteria: EvaluationCriterion[];
  results?: EvaluationResult[] | undefined;
  risks?: RiskItem[] | undefined;
  sensitivity?: SensitivityScenario[] | undefined;
  recommendation?: Recommendation | undefined;
  review?: HumanReview | undefined;
  audit?: AuditEvent[] | undefined;
}

export interface Report {
  analysisId: string;
  language: LanguageCode;
  generatedAt: ISODate;
  sections: { key: string; title: string; content: string; provenance: Recommendation["generatedBy"] | "user_assumption" | "human_decision" | "translation" }[];
}

/** Public-source, strategic-only assessment models. No backend contract is verified. */
export type StrategicCategory = "political" | "economic" | "defense" | "infrastructure" | "technology" | "social" | "information" | "international";
export type StrategicConfidence = "high" | "moderate" | "low" | "insufficient";
export type StrategicReviewStatus = "draft" | "evidence_review" | "analytical_review" | "approved" | "returned";
export type StrategicSourceCategory = "government" | "international" | "research" | "academic" | "institute" | "news" | "company" | "dataset";
export type EvidenceClassification = "fact" | "estimate" | "hypothesis" | "unknown";
export type SourceQualityKey = "credibility" | "directness" | "transparency" | "recency" | "corroboration" | "bias" | "completeness" | "translation";
export interface StrategicEvidence {
  id: string;
  title: string;
  publisher: string;
  url: string;
  publishedAt: string;
  accessedAt: string;
  language: "ar" | "en";
  category: StrategicSourceCategory;
  indicator: StrategicCategory;
  entity: string;
  excerpt: string;
  passage: string;
  classification: EvidenceClassification;
  accessibility: "unchecked" | "accessible" | "inaccessible";
  corroboratingIds: string[];
  contradictoryIds: string[];
  notes: string;
  reviewStatus: "unreviewed" | "analyst_checked";
  quality: Record<SourceQualityKey, number | null>;
}
export interface StrategicFinding {
  id: string;
  kind: "strength" | "constraint" | "resilience" | "unknown";
  statement: string;
  evidenceIds: string[];
  contradictoryIds: string[];
  confidence: StrategicConfidence;
  relevance: string;
  verifiedAt: string;
  commentary: string;
  reviewStatus: "unreviewed" | "analyst_checked";
}
export interface StrategicIndicator {
  id: string;
  category: StrategicCategory;
  entity: string;
  name: string;
  definition: string;
  unit: string;
  period: string;
  value: number | null;
  evidenceId: string;
  updatedAt: string;
  limitations: string;
}
export interface StrategicScenario {
  id: string;
  kind: "baseline" | "alternative";
  title: string;
  assumptions: string;
  observableIndicators: string;
  consequences: string;
  strengthen: string;
  weaken: string;
  evidenceIds: string[];
  confidence: StrategicConfidence;
  reviewAt: string;
  triggers: string;
}
export interface StrategicAssessment {
  id: string;
  title: string;
  entity: string;
  question: string;
  topic: string;
  geography: string;
  horizon: string;
  startAt: string;
  endAt: string;
  cutoffAt: string;
  languages: ("ar" | "en")[];
  context: string;
  assumptions: string;
  categories: StrategicCategory[];
  evidence: StrategicEvidence[];
  indicators: StrategicIndicator[];
  findings: StrategicFinding[];
  scenarios: StrategicScenario[];
  reviewStatus: StrategicReviewStatus;
  reviewComments: string;
  qualityWeights: Record<SourceQualityKey, number>;
  staleAfterDays: number;
  audit: { id: string; at: string; action: "definition" | "evidence" | "indicator" | "finding" | "scenario" | "methodology" | "review"; target: string; rationale: string }[];
}

