/**
 * Typed API functions for the PROPOSED analysis endpoints.
 * These contracts are not confirmed — adjust request/response types here only.
 * Wire format uses snake_case for multilingual fields (input_language, etc.).
 */
import { queryOptions } from "@tanstack/react-query";
import { apiRequest, isApiConfigured } from "./client";
import type { Alternative, Analysis, Evidence, HumanReview, LanguageCode, Report, TranslationStatus } from "@/types/domain";

/** Proposed wire-format language fields (not confirmed backend capabilities). */
export interface ApiLanguageFields {
  input_language?: LanguageCode | undefined;
  document_language?: LanguageCode | undefined;
  analysis_language?: LanguageCode | undefined;
  report_language?: LanguageCode | undefined;
}

export interface ApiEvidence extends Omit<Evidence, "sourceLanguage" | "translationStatus"> {
  source_language?: LanguageCode | undefined;
  translation_status: TranslationStatus;
}

export type CreateAnalysisRequest = Pick<Analysis, "title" | "description" | "objective" | "category" | "context" | "constraints" | "timeHorizon" | "alternatives" | "criteria"> &
  ApiLanguageFields & { evidence: ApiEvidence[] };

export type CreateAnalysisInput = Pick<
  Analysis,
  "title" | "description" | "objective" | "category" | "context" | "constraints" | "timeHorizon" | "alternatives" | "criteria" | "evidence" | "inputLanguage" | "documentLanguage" | "analysisLanguage" | "reportLanguage"
>;

export function toCreateAnalysisRequest(a: CreateAnalysisInput): CreateAnalysisRequest {
  const { inputLanguage, documentLanguage, analysisLanguage, reportLanguage, evidence, ...rest } = a;
  return {
    ...rest,
    input_language: inputLanguage,
    document_language: documentLanguage,
    analysis_language: analysisLanguage,
    report_language: reportLanguage,
    evidence: evidence.map(({ sourceLanguage, translationStatus, ...e }) => ({ ...e, source_language: sourceLanguage, translation_status: translationStatus })),
  };
}

export interface ListAnalysesResponse {
  items: Analysis[];
  total: number;
}

export interface EvaluateResponse {
  analysisId: string;
  status: Analysis["status"];
}

export type SubmitReviewRequest = Omit<HumanReview, "reviewedAt">;

const BASE = "/api/v1/analyses";
const enc = encodeURIComponent;

export const analysesApi = {
  create: (input: CreateAnalysisInput) => apiRequest<Analysis>(BASE, { method: "POST", body: toCreateAnalysisRequest(input) }),
  list: () => apiRequest<ListAnalysesResponse>(BASE),
  get: (id: string) => apiRequest<Analysis>(`${BASE}/${enc(id)}`),
  addAlternatives: (id: string, alternatives: Omit<Alternative, "id">[]) =>
    apiRequest<Alternative[]>(`${BASE}/${enc(id)}/alternatives`, { method: "POST", body: { alternatives } }),
  evaluate: (id: string) => apiRequest<EvaluateResponse>(`${BASE}/${enc(id)}/evaluate`, { method: "POST" }),
  /** report_language only affects text; values/weights/rankings must be identical across languages. */
  report: (id: string, reportLanguage?: LanguageCode) =>
    apiRequest<Report>(`${BASE}/${enc(id)}/report${reportLanguage ? `?report_language=${enc(reportLanguage)}` : ""}`),
  review: (id: string, body: SubmitReviewRequest) => apiRequest<HumanReview>(`${BASE}/${enc(id)}/review`, { method: "POST", body }),
};

export const analysesQueries = {
  list: () =>
    queryOptions({
      queryKey: ["analyses", "list"],
      queryFn: () => analysesApi.list(),
      enabled: isApiConfigured(),
      retry: 1,
    }),
  detail: (id: string) =>
    queryOptions({
      queryKey: ["analyses", "detail", id],
      queryFn: () => analysesApi.get(id),
      enabled: isApiConfigured(),
      retry: 1,
    }),
};
