import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { AlertTriangle, Check, ChevronLeft, ChevronRight, Info, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { analysesApi } from "@/lib/api/analyses";
import { ApiError, isApiConfigured } from "@/lib/api/client";
import { useI18n } from "@/i18n";
import { contentLanguageName } from "@/i18n/config";
import { cn } from "@/lib/utils";
import { emptyDraft, STEP_COUNT, validateAll, validateStep, weightTotal, type AnalysisDraft, type Issue } from "./draft";
import { AlternativesStep, CriteriaStep, EvidenceStep, ProblemStep } from "./steps";

export function NewAnalysisWizard() {
  const { t, dict, locale } = useI18n();
  // Draft lives in component state; switching UI language re-renders without remounting, so inputs are preserved.
  const [draft, setDraft] = useState<AnalysisDraft>(() => emptyDraft(locale));
  const [step, setStep] = useState(0);
  const [showErrors, setShowErrors] = useState(false);
  const update = (patch: Partial<AnalysisDraft>) => setDraft((d) => ({ ...d, ...patch }));
  const issues = step < 4 ? validateStep(step, draft) : { errors: [], warnings: [] };
  const all = validateAll(draft);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const msg = (i: Issue) => t(i.key, i.vars);

  const submit = useMutation({
    mutationFn: () => {
      if (!draft.category) throw new ApiError("validation", "category");
      return analysesApi.create({
        title: draft.title.trim(),
        description: draft.description.trim(),
        objective: draft.objective.trim(),
        category: draft.category,
        context: draft.context.trim() || undefined,
        constraints: draft.constraints.trim() || undefined,
        timeHorizon: draft.timeHorizon.trim() || undefined,
        inputLanguage: draft.inputLanguage,
        documentLanguage: undefined,
        analysisLanguage: draft.analysisLanguage,
        reportLanguage: draft.reportLanguage,
        evidence: draft.evidence,
        alternatives: draft.alternatives,
        criteria: draft.criteria,
      });
    },
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ["analyses"] });
      navigate({ to: "/analyses/$id", params: { id: a.id } });
    },
  });

  const next = () => {
    if (issues.errors.length) {
      setShowErrors(true);
      return;
    }
    setShowErrors(false);
    setStep((s) => Math.min(4, s + 1));
  };
  const goTo = (i: number) => {
    if (i <= step || all.slice(0, i).every((x) => x.errors.length === 0)) {
      setShowErrors(false);
      setStep(i);
    }
  };

  const allValid = all.every((x) => x.errors.length === 0);
  const submitErr = submit.error instanceof ApiError ? submit.error : submit.error ? new ApiError("unknown", submit.error.message) : null;

  return (
    <div className="grid gap-6 lg:grid-cols-[240px_1fr]">
      <nav aria-label={t("wizard.stepsLabel")}>
        <ol className="flex gap-2 overflow-x-auto pb-2 lg:flex-col lg:overflow-visible">
          {dict.wizard.steps.map((title, i) => {
            const done = i < step && (i === 4 || all[i]!.errors.length === 0);
            return (
              <li key={i} className="shrink-0">
                <button
                  type="button"
                  onClick={() => goTo(i)}
                  aria-current={i === step ? "step" : undefined}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-md px-3 py-2 text-start text-sm transition-colors",
                    i === step ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-muted",
                  )}
                >
                  <span className={cn("flex h-6 w-6 shrink-0 items-center justify-center rounded-full border font-mono text-xs", i === step && "border-primary", done && "border-success bg-success text-success-foreground")}>
                    {done ? <Check className="h-3 w-3" /> : i + 1}
                  </span>
                  {title}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <Card>
        <CardHeader className="border-b">
          <p className="font-mono text-xs uppercase text-muted-foreground">{t("wizard.stepOf", { n: step + 1, total: STEP_COUNT })}</p>
          <CardTitle className="text-lg">{dict.wizard.steps[step]}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6 pt-6">
          {showErrors && issues.errors.length > 0 && (
            <Alert variant="destructive">
              <AlertTriangle />
              <AlertTitle>{t("wizard.resolve")}</AlertTitle>
              <AlertDescription>
                <ul className="list-disc ps-4">{issues.errors.map((e) => <li key={msg(e)}>{msg(e)}</li>)}</ul>
              </AlertDescription>
            </Alert>
          )}

          {step === 0 && <ProblemStep draft={draft} update={update} />}
          {step === 1 && <EvidenceStep draft={draft} update={update} />}
          {step === 2 && <AlternativesStep draft={draft} update={update} />}
          {step === 3 && <CriteriaStep draft={draft} update={update} />}
          {step === 4 && <ReviewSummary draft={draft} all={all} onEdit={setStep} />}

          {step < 4 && issues.warnings.length > 0 && (
            <div className="rounded-md border border-warning/40 bg-warning/10 p-3 text-xs">
              <p className="mb-1 font-medium">{t("wizard.missingInfo")}</p>
              <ul className="list-disc ps-4 text-muted-foreground">{issues.warnings.map((w) => <li key={msg(w)}>{msg(w)}</li>)}</ul>
            </div>
          )}

          {step === 4 && submitErr && (
            <Alert variant="destructive">
              <AlertTriangle />
              <AlertTitle>{submitErr.kind === "not_configured" ? t("wizard.notConnectedTitle") : t("wizard.submitFailed")}</AlertTitle>
              <AlertDescription>{submitErr.kind === "not_configured" ? t("wizard.notConnectedText") : t(`errors.${submitErr.kind}`)}</AlertDescription>
            </Alert>
          )}
          {step === 4 && !isApiConfigured() && !submitErr && (
            <Alert>
              <Info />
              <AlertTitle>{t("wizard.noBackendTitle")}</AlertTitle>
              <AlertDescription>{t("wizard.noBackendText")}</AlertDescription>
            </Alert>
          )}

          <div className="flex items-center justify-between gap-2 border-t pt-4">
            <Button variant="outline" onClick={() => setStep((s) => Math.max(0, s - 1))} disabled={step === 0}>
              <ChevronLeft className="rtl:rotate-180" /> {t("common.back")}
            </Button>
            {step < 4 ? (
              <Button onClick={next}>
                {t("common.continue")} <ChevronRight className="rtl:rotate-180" />
              </Button>
            ) : (
              <Button onClick={() => submit.mutate()} disabled={!allValid || submit.isPending}>
                <Send className="rtl:-scale-x-100" /> {submit.isPending ? t("wizard.submitting") : t("wizard.submit")}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ReviewSummary({ draft, all, onEdit }: { draft: AnalysisDraft; all: ReturnType<typeof validateAll>; onEdit: (s: number) => void }) {
  const { t, formatNumber } = useI18n();
  const msgs = (list: Issue[]) => list.map((i) => t(i.key, i.vars)).join(" ");
  const Section = ({ i, title, children }: { i: number; title: string; children: ReactNode }) => (
    <section className="rounded-lg border p-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        <Button variant="link" size="sm" className="h-auto p-0" onClick={() => onEdit(i)}>
          {t("common.edit")}
        </Button>
      </div>
      {all[i]!.errors.length > 0 && <p className="mb-2 text-xs text-destructive">{msgs(all[i]!.errors)}</p>}
      {all[i]!.warnings.length > 0 && <p className="mb-2 text-xs text-warning-foreground dark:text-warning">{msgs(all[i]!.warnings)}</p>}
      <div className="text-sm text-muted-foreground">{children}</div>
    </section>
  );
  const assumptions = draft.evidence.filter((e) => e.kind === "assumption");
  return (
    <div className="space-y-4">
      <Section i={0} title={t("details.sections.problem")}>
        <p className="font-medium text-foreground" dir="auto">{draft.title || "—"}</p>
        <p className="mt-1" dir="auto">{draft.description || "—"}</p>
        <dl className="mt-3 grid gap-2 sm:grid-cols-2">
          <div><dt className="text-xs uppercase">{t("wizard.review.objective")}</dt><dd className="text-foreground" dir="auto">{draft.objective || "—"}</dd></div>
          <div><dt className="text-xs uppercase">{t("wizard.review.category")}</dt><dd className="text-foreground">{draft.category ? t(`categories.${draft.category}`) : "—"}</dd></div>
          <div><dt className="text-xs uppercase">{t("wizard.review.constraints")}</dt><dd className="text-foreground" dir="auto">{draft.constraints || t("common.noneRecorded")}</dd></div>
          <div><dt className="text-xs uppercase">{t("wizard.review.horizon")}</dt><dd className="text-foreground" dir="auto">{draft.timeHorizon || t("common.notSpecified")}</dd></div>
          <div className="sm:col-span-2">
            <dt className="text-xs uppercase">{t("wizard.review.languages")}</dt>
            <dd className="text-foreground">
              {t("wizard.lang.input")}: {contentLanguageName(draft.inputLanguage)} · {t("wizard.lang.analysis")}: {contentLanguageName(draft.analysisLanguage)} · {t("wizard.lang.report")}: {contentLanguageName(draft.reportLanguage)}
            </dd>
          </div>
        </dl>
      </Section>
      <Section i={1} title={t("wizard.review.evidence", { count: formatNumber(draft.evidence.length) })}>
        {draft.evidence.length === 0 ? (
          t("wizard.review.noEvidence")
        ) : (
          <ul className="space-y-1">
            {draft.evidence.map((e) => (
              <li key={e.id}>
                <bdi className="text-foreground">{e.title || t("common.untitled")}</bdi> — <bdi>{e.source || t("common.noSource")}</bdi>{" "}
                <span className="font-mono text-[10px]">[{e.sourceLanguage ?? "?"}]</span>{" "}
                <span className={cn("ms-1 rounded px-1.5 py-0.5 text-xs", e.kind === "fact" ? "bg-success/15 text-success" : "bg-warning/15 text-warning-foreground dark:text-warning")}>{t(`wizard.evidence.${e.kind}`)}</span>{" "}
                <span className="text-xs">· {t(`translation.${e.translationStatus}`)}</span>
              </li>
            ))}
          </ul>
        )}
        {assumptions.length > 0 && <p className="mt-2 text-xs">{t("wizard.review.unresolved", { count: formatNumber(assumptions.length) })}</p>}
      </Section>
      <Section i={2} title={t("wizard.review.alternatives", { count: formatNumber(draft.alternatives.length) })}>
        {draft.alternatives.length ? draft.alternatives.map((a) => <bdi key={a.id} className="me-2 inline-block">{a.name || t("common.unnamed")}</bdi>) : t("common.none")}
      </Section>
      <Section i={3} title={t("wizard.review.criteria", { count: formatNumber(draft.criteria.length), total: formatNumber(weightTotal(draft.criteria)) })}>
        <ul className="space-y-1">
          {draft.criteria.map((c) => (
            <li key={c.id}>
              <bdi className="text-foreground">{c.name || t("common.unnamed")}</bdi> · {t(c.type === "benefit" ? "wizard.criteria.benefitShort" : "wizard.criteria.costShort")} · <span dir="ltr">{Number.isFinite(c.weight) ? formatNumber(c.weight) : "?"}%</span>
              {c.unit ? <> · <bdi>{c.unit}</bdi></> : null}
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
