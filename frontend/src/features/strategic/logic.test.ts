import { describe, expect, it } from "vitest";
import { canonicalUrl, emptyEvidence, evidenceSchema, isDuplicateSource, isStale, newAssessment, sourceReliability, supportedFindings, definitionSchema, comparable } from "./logic";
import type { StrategicIndicator } from "@/types/domain";

describe("strategic public evidence", () => {
  it("validates scope and chronology", () => {
    expect(definitionSchema.safeParse({ title: "Research", entity: "Entity", question: "Policy?", startAt: "2026-01-01", endAt: "2025-01-01" }).success).toBe(false);
    const e = { ...emptyEvidence("1", "Entity"), title: "Source", publisher: "Publisher", url: "https://example.org", publishedAt: "2026-01-01", accessedAt: "2026-10-13", excerpt: "User supplied passage" };
    expect(evidenceSchema.safeParse(e).success).toBe(true);
    expect(evidenceSchema.safeParse({ ...e, url: "javascript:alert(1)" }).success).toBe(false);
    expect(evidenceSchema.safeParse({ ...e, publishedAt: "2026-02-30" }).success).toBe(false);
  });
  it("deduplicates tracking URLs but preserves separate passages", () => {
    expect(canonicalUrl("https://example.org/report?utm_source=x#p1")).toBe("https://example.org/report");
    const a = { ...emptyEvidence("1", "Entity"), url: "https://example.org/report" };
    expect(isDuplicateSource([a], { ...a, id: "2", url: "https://example.org/report?utm_source=x" })).toBe(true);
    expect(isDuplicateSource([a], { ...a, id: "2", passage: "Page 2" })).toBe(false);
  });
  it("does not turn missing ratings or official publication into confidence", () => {
    const a = newAssessment("1"); const e = emptyEvidence("e1", "Entity");
    expect(sourceReliability(e, a.qualityWeights)).toEqual({ score: null, level: "insufficient" });
    for (const key of Object.keys(e.quality) as (keyof typeof e.quality)[]) e.quality[key] = 4;
    expect(sourceReliability(e, a.qualityWeights).score).toBe(100);
    e.accessibility = "inaccessible";
    expect(sourceReliability(e, a.qualityWeights).score).toBeNull();
  });
  it("checks staleness against a specified cutoff", () => {
    expect(isStale("2020-01-01", "2026-01-01", 365)).toBe(true);
    expect(isStale("", "2026-01-01", 365)).toBe(false);
  });
  it("requires checked accessible evidence for report support", () => {
    const a = newAssessment("1");
    a.findings = [{ id: "f", kind: "strength", statement: "Analyst claim", evidenceIds: ["e"], contradictoryIds: [], confidence: "low", relevance: "", verifiedAt: "", commentary: "", reviewStatus: "unreviewed" }];
    expect(supportedFindings(a)).toHaveLength(0);
    a.evidence = [{ ...emptyEvidence("e", "Entity"), reviewStatus: "analyst_checked", accessibility: "accessible" }];
    expect(supportedFindings(a)).toHaveLength(1);
  });
  it("distinguishes missing values from zero and incompatible periods", () => {
    const a: StrategicIndicator = { id: "i", category: "economic", entity: "A", name: "GDP", definition: "Definition", unit: "USD", period: "2025", value: 0, evidenceId: "e", updatedAt: "", limitations: "" };
    expect(comparable(a, { ...a, entity: "B" })).toBe(true);
    expect(comparable(a, { ...a, value: null })).toBe(false);
    expect(comparable(a, { ...a, period: "2024" })).toBe(false);
  });
});