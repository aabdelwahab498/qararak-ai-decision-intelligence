import type { Alternative, DomainCategory, EvaluationCriterion, Evidence, LanguageCode } from "@/types/domain";
import type { TKey } from "@/i18n/types";

export interface AnalysisDraft {
  title: string;
  description: string;
  objective: string;
  category: DomainCategory | "";
  context: string;
  constraints: string;
  timeHorizon: string;
  inputLanguage: LanguageCode;
  analysisLanguage: LanguageCode;
  reportLanguage: LanguageCode;
  evidence: Evidence[];
  alternatives: Alternative[];
  criteria: EvaluationCriterion[];
}

export const emptyDraft = (lang: LanguageCode = "en"): AnalysisDraft => ({
  title: "",
  description: "",
  objective: "",
  category: "",
  context: "",
  constraints: "",
  timeHorizon: "",
  inputLanguage: lang,
  analysisLanguage: lang,
  reportLanguage: lang,
  evidence: [],
  alternatives: [],
  criteria: [],
});

export const newId = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : String(Math.random()).slice(2));

export const STEP_COUNT = 5;

/** A translatable validation message: dictionary key + interpolation values. */
export type Issue = { key: TKey; vars?: Record<string, string | number> };
export type StepIssues = { errors: Issue[]; warnings: Issue[] };

/** Pure validation — kept outside components so it can be unit-tested. */
export function validateStep(step: number, d: AnalysisDraft): StepIssues {
  const errors: Issue[] = [];
  const warnings: Issue[] = [];
  if (step === 0) {
    if (d.title.trim().length < 3) errors.push({ key: "wizard.v.titleMin" });
    if (d.description.trim().length < 10) errors.push({ key: "wizard.v.descMin" });
    if (!d.objective.trim()) errors.push({ key: "wizard.v.objectiveReq" });
    if (!d.category) errors.push({ key: "wizard.v.categoryReq" });
    if (!d.constraints.trim()) warnings.push({ key: "wizard.v.noConstraints" });
    if (!d.timeHorizon.trim()) warnings.push({ key: "wizard.v.noHorizon" });
  }
  if (step === 1) {
    if (d.evidence.length === 0) warnings.push({ key: "wizard.v.noEvidence" });
    d.evidence.forEach((e, i) => {
      const n = i + 1;
      if (!e.title.trim()) errors.push({ key: "wizard.v.evTitle", vars: { n } });
      if (!e.source.trim()) errors.push({ key: "wizard.v.evSource", vars: { n } });
      if (!e.date) warnings.push({ key: "wizard.v.evDate", vars: { n } });
      if (!e.sourceLanguage) warnings.push({ key: "wizard.v.evLang", vars: { n } });
      if (e.url && !/^https?:\/\/\S+$/.test(e.url)) errors.push({ key: "wizard.v.evUrl", vars: { n } });
    });
    const count = d.evidence.filter((e) => e.kind === "assumption").length;
    if (count > 0) warnings.push({ key: "wizard.v.assumptions", vars: { count } });
  }
  if (step === 2) {
    if (d.alternatives.length < 2) errors.push({ key: "wizard.v.altMin" });
    d.alternatives.forEach((a, i) => {
      if (!a.name.trim()) errors.push({ key: "wizard.v.altName", vars: { n: i + 1 } });
    });
    const names = d.alternatives.map((a) => a.name.trim().toLowerCase()).filter(Boolean);
    if (new Set(names).size !== names.length) errors.push({ key: "wizard.v.altUnique" });
  }
  if (step === 3) {
    if (d.criteria.length === 0) errors.push({ key: "wizard.v.critMin" });
    d.criteria.forEach((c, i) => {
      if (!c.name.trim()) errors.push({ key: "wizard.v.critName", vars: { n: i + 1 } });
      if (!Number.isFinite(c.weight) || c.weight <= 0 || c.weight > 100) errors.push({ key: "wizard.v.critWeight", vars: { n: i + 1 } });
    });
    const total = weightTotal(d.criteria);
    if (d.criteria.length > 0 && Math.abs(total - 100) > 0.01) errors.push({ key: "wizard.v.weightSum", vars: { total } });
  }
  return { errors, warnings };
}

export const weightTotal = (c: EvaluationCriterion[]) => Math.round(c.reduce((s, x) => s + (Number(x.weight) || 0), 0) * 100) / 100;

export function validateAll(d: AnalysisDraft) {
  return [0, 1, 2, 3].map((s) => validateStep(s, d));
}
