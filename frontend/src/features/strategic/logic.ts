import { z } from "zod";
import type { SourceQualityKey, StrategicAssessment, StrategicEvidence, StrategicCategory, StrategicIndicator } from "@/types/domain";

export const STRATEGIC_CATEGORIES: StrategicCategory[] = ["political", "economic", "defense", "infrastructure", "technology", "social", "information", "international"];
export const QUALITY_KEYS: SourceQualityKey[] = ["credibility", "directness", "transparency", "recency", "corroboration", "bias", "completeness", "translation"];
export const METHODOLOGY_VERSION = "public-evidence-0.1";
const required = z.string().trim().min(1);
const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/).refine((v) => !Number.isNaN(Date.parse(v)) && new Date(v).toISOString().slice(0, 10) === v);
export const definitionSchema = z.object({ title: required.min(3), entity: required, question: required, startAt: isoDate, endAt: isoDate }).refine((v) => v.endAt >= v.startAt);
export const evidenceSchema = z.object({ title: required, publisher: required, url: z.string().url().refine((v) => /^https?:\/\//.test(v)), publishedAt: isoDate, accessedAt: isoDate, entity: required, excerpt: required }).refine((v) => v.accessedAt >= v.publishedAt);
export function newAssessment(id: string): StrategicAssessment {
  return { id, title: "", entity: "", question: "", topic: "", geography: "", horizon: "", startAt: "", endAt: "", cutoffAt: "", languages: ["ar", "en"], context: "", assumptions: "", categories: [...STRATEGIC_CATEGORIES], evidence: [], indicators: [], findings: [], scenarios: [], reviewStatus: "draft", reviewComments: "", qualityWeights: Object.fromEntries(QUALITY_KEYS.map((k) => [k, 1])) as Record<SourceQualityKey, number>, staleAfterDays: 365, audit: [] };
}
export function emptyEvidence(id: string, entity: string): StrategicEvidence {
  return { id, title: "", publisher: "", url: "", publishedAt: "", accessedAt: "", language: "en", category: "government", indicator: "political", entity, excerpt: "", passage: "", classification: "fact", accessibility: "unchecked", corroboratingIds: [], contradictoryIds: [], notes: "", reviewStatus: "unreviewed", quality: Object.fromEntries(QUALITY_KEYS.map((k) => [k, null])) as Record<SourceQualityKey, number | null> };
}
export function canonicalUrl(raw: string): string {
  try { const u = new URL(raw); u.hash = ""; for (const k of [...u.searchParams.keys()]) if (/^utm_|^(fbclid|gclid)$/i.test(k)) u.searchParams.delete(k); u.searchParams.sort(); return u.toString().replace(/\/$/, ""); } catch { return raw.trim(); }
}
export function isDuplicateSource(items: StrategicEvidence[], incoming: StrategicEvidence): boolean {
  return items.some((e) => e.id !== incoming.id && canonicalUrl(e.url) === canonicalUrl(incoming.url) && e.passage.trim() === incoming.passage.trim());
}
/** Analyst-supplied ratings only; missing ratings cannot be converted into a score. */
export function sourceReliability(source: StrategicEvidence, weights: Record<SourceQualityKey, number>) {
  const active = QUALITY_KEYS.filter((k) => weights[k] > 0);
  if (source.accessibility === "inaccessible" || !active.length || active.some((k) => source.quality[k] === null || !Number.isFinite(source.quality[k]) || Number(source.quality[k]) < 0 || Number(source.quality[k]) > 4)) return { score: null, level: "insufficient" as const };
  const total = active.reduce((sum, k) => sum + weights[k], 0);
  const score = Math.round(active.reduce((sum, k) => sum + Number(source.quality[k]) / 4 * weights[k], 0) / total * 100);
  return { score, level: score >= 75 ? "high" as const : score >= 50 ? "moderate" as const : "low" as const };
}
export function isStale(publishedAt: string, cutoff: string, days: number): boolean {
  const delta = Date.parse(cutoff) - Date.parse(publishedAt);
  return Number.isFinite(delta) && delta > days * 86400000;
}
export function comparable(a: StrategicIndicator, b: StrategicIndicator): boolean {
  return a.name.trim().toLowerCase() === b.name.trim().toLowerCase() && a.definition.trim() === b.definition.trim() && a.unit === b.unit && a.period === b.period && a.category === b.category && a.value !== null && b.value !== null;
}
export function supportedFindings(assessment: StrategicAssessment) {
  return assessment.findings.filter((f) => f.evidenceIds.length > 0 && f.evidenceIds.every((id) => assessment.evidence.some((e) => e.id === id && e.reviewStatus === "analyst_checked" && e.accessibility === "accessible")));
}