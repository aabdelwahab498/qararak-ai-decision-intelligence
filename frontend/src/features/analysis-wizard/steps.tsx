import type { ReactNode } from "react";
import { Library, ListChecks, Plus, Scale, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EmptyState } from "@/components/common/ui-states";
import { useI18n } from "@/i18n";
import { CONTENT_LANGUAGES } from "@/i18n/config";
import type { DomainCategory, Evidence, TranslationStatus } from "@/types/domain";
import { cn } from "@/lib/utils";
import { newId, weightTotal, type AnalysisDraft } from "./draft";

type StepProps = { draft: AnalysisDraft; update: (patch: Partial<AnalysisDraft>) => void };

const CATEGORIES: DomainCategory[] = ["equipment_readiness", "logistics", "reliability_risk", "strategic_planning", "evidence_analysis", "general"];
const SOURCE_TYPES: Evidence["sourceType"][] = ["report", "dataset", "publication", "observation", "expert_input", "other"];
const TRANSLATION_STATUSES: TranslationStatus[] = ["original", "not_required", "pending", "machine_translated", "human_verified", "unavailable"];

function Field({ id, label, hint, children, required }: { id: string; label: string; hint?: string; children: ReactNode; required?: boolean }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>
        {label} {required && <span className="text-destructive" aria-hidden>*</span>}
      </Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

/** Select for content languages (not the UI language). Shows native names + support status. */
export function ContentLanguageSelect({ id, value, onChange, allowEmpty }: { id: string; value: string | undefined; onChange: (v: string | undefined) => void; allowEmpty?: boolean }) {
  const { t } = useI18n();
  return (
    <Select value={value ?? "__none"} onValueChange={(v) => onChange(v === "__none" ? undefined : v)}>
      <SelectTrigger id={id}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {allowEmpty && <SelectItem value="__none">{t("common.notSpecified")}</SelectItem>}
        {CONTENT_LANGUAGES.map((l) => (
          <SelectItem key={l.code} value={l.code}>
            <span lang={l.code} dir={l.dir}>{l.nativeName}</span>
            <span className="ms-2 font-mono text-[10px] text-muted-foreground">{l.code}</span>
            {l.support === "untested" && <span className="ms-2 text-[10px] text-muted-foreground">({t("wizard.lang.untested")})</span>}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function ProblemStep({ draft, update }: StepProps) {
  const { t } = useI18n();
  return (
    <div className="grid gap-5 md:grid-cols-2">
      <div className="md:col-span-2">
        <Field id="title" label={t("wizard.problem.title")} required>
          <Input id="title" dir="auto" value={draft.title} maxLength={160} onChange={(e) => update({ title: e.target.value })} placeholder={t("wizard.problem.titlePh")} />
        </Field>
      </div>
      <div className="md:col-span-2">
        <Field id="description" label={t("wizard.problem.description")} required>
          <Textarea id="description" dir="auto" rows={4} maxLength={4000} value={draft.description} onChange={(e) => update({ description: e.target.value })} />
        </Field>
      </div>
      <Field id="objective" label={t("wizard.problem.objective")} required hint={t("wizard.problem.objectiveHint")}>
        <Input id="objective" dir="auto" value={draft.objective} maxLength={300} onChange={(e) => update({ objective: e.target.value })} />
      </Field>
      <Field id="category" label={t("wizard.problem.category")} required>
        <Select value={draft.category} onValueChange={(v) => update({ category: v as DomainCategory })}>
          <SelectTrigger id="category">
            <SelectValue placeholder={t("wizard.problem.categoryPh")} />
          </SelectTrigger>
          <SelectContent>
            {CATEGORIES.map((k) => (
              <SelectItem key={k} value={k}>
                {t(`categories.${k}`)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      <Field id="context" label={t("wizard.problem.context")}>
        <Textarea id="context" dir="auto" rows={3} maxLength={2000} value={draft.context} onChange={(e) => update({ context: e.target.value })} />
      </Field>
      <Field id="constraints" label={t("wizard.problem.constraints")}>
        <Textarea id="constraints" dir="auto" rows={3} maxLength={2000} value={draft.constraints} onChange={(e) => update({ constraints: e.target.value })} placeholder={t("wizard.problem.constraintsPh")} />
      </Field>
      <Field id="horizon" label={t("wizard.problem.horizon")} hint={t("wizard.problem.horizonHint")}>
        <Input id="horizon" dir="auto" value={draft.timeHorizon} maxLength={100} onChange={(e) => update({ timeHorizon: e.target.value })} />
      </Field>

      <fieldset className="rounded-lg border p-4 md:col-span-2">
        <legend className="px-1 text-sm font-semibold">{t("wizard.lang.section")}</legend>
        <p className="mb-4 text-xs text-muted-foreground">{t("wizard.lang.sectionHint")}</p>
        <div className="grid gap-4 md:grid-cols-3">
          <Field id="lang-input" label={t("wizard.lang.input")} hint={t("wizard.lang.inputHint")}>
            <ContentLanguageSelect id="lang-input" value={draft.inputLanguage} onChange={(v) => update({ inputLanguage: v ?? "en" })} />
          </Field>
          <Field id="lang-analysis" label={t("wizard.lang.analysis")}>
            <ContentLanguageSelect id="lang-analysis" value={draft.analysisLanguage} onChange={(v) => update({ analysisLanguage: v ?? "en" })} />
          </Field>
          <Field id="lang-report" label={t("wizard.lang.report")}>
            <ContentLanguageSelect id="lang-report" value={draft.reportLanguage} onChange={(v) => update({ reportLanguage: v ?? "en" })} />
          </Field>
        </div>
      </fieldset>

      <p className="text-xs text-muted-foreground md:col-span-2">{t("wizard.problem.scope")}</p>
    </div>
  );
}

export function EvidenceStep({ draft, update }: StepProps) {
  const { t } = useI18n();
  const set = (id: string, patch: Partial<Evidence>) => update({ evidence: draft.evidence.map((e) => (e.id === id ? { ...e, ...patch } : e)) });
  const add = () =>
    update({
      evidence: [
        ...draft.evidence,
        { id: newId(), title: "", source: "", sourceType: "report", kind: "fact", verificationStatus: "unverified", sourceLanguage: draft.inputLanguage, translationStatus: "original" },
      ],
    });
  return (
    <div className="space-y-4">
      <div className="rounded-md border bg-muted/40 p-3 text-xs text-muted-foreground">
        {t("wizard.evidence.notice")} {t("wizard.evidence.originalNote")}
      </div>
      {draft.evidence.length === 0 && <EmptyState icon={Library} title={t("wizard.evidence.emptyTitle")} description={t("wizard.evidence.emptyText")} />}
      {draft.evidence.map((e, i) => {
        const label = t("wizard.evidence.label", { n: i + 1 });
        return (
          <fieldset key={e.id} className="rounded-lg border bg-card p-4">
            <legend className="sr-only">{label}</legend>
            <div className="mb-3 flex items-center justify-between">
              <span className="font-mono text-xs uppercase text-muted-foreground">{label}</span>
              <Button variant="ghost" size="sm" onClick={() => update({ evidence: draft.evidence.filter((x) => x.id !== e.id) })} aria-label={`${t("common.remove")} — ${label}`}>
                <Trash2 />
              </Button>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <Field id={`ev-t-${e.id}`} label={t("wizard.evidence.titleField")} required>
                <Input id={`ev-t-${e.id}`} dir="auto" value={e.title} maxLength={200} onChange={(x) => set(e.id, { title: x.target.value })} />
              </Field>
              <Field id={`ev-s-${e.id}`} label={t("wizard.evidence.source")} required>
                <Input id={`ev-s-${e.id}`} dir="auto" value={e.source} maxLength={200} onChange={(x) => set(e.id, { source: x.target.value })} />
              </Field>
              <Field id={`ev-st-${e.id}`} label={t("wizard.evidence.sourceType")}>
                <Select value={e.sourceType} onValueChange={(v) => set(e.id, { sourceType: v as Evidence["sourceType"] })}>
                  <SelectTrigger id={`ev-st-${e.id}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {SOURCE_TYPES.map((st) => (
                      <SelectItem key={st} value={st}>
                        {t(`wizard.evidence.sourceTypes.${st}`)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field id={`ev-d-${e.id}`} label={t("wizard.evidence.date")}>
                <Input id={`ev-d-${e.id}`} type="date" value={e.date ?? ""} onChange={(x) => set(e.id, { date: x.target.value || undefined })} />
              </Field>
              <Field id={`ev-sl-${e.id}`} label={t("wizard.evidence.sourceLanguage")}>
                <ContentLanguageSelect id={`ev-sl-${e.id}`} value={e.sourceLanguage} onChange={(v) => set(e.id, { sourceLanguage: v })} allowEmpty />
              </Field>
              <Field id={`ev-ts-${e.id}`} label={t("wizard.evidence.translationStatus")}>
                <Select value={e.translationStatus} onValueChange={(v) => set(e.id, { translationStatus: v as TranslationStatus })}>
                  <SelectTrigger id={`ev-ts-${e.id}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {TRANSLATION_STATUSES.map((s) => (
                      <SelectItem key={s} value={s}>
                        {t(`translation.${s}`)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field id={`ev-u-${e.id}`} label={t("wizard.evidence.url")}>
                <Input id={`ev-u-${e.id}`} type="url" dir="ltr" value={e.url ?? ""} maxLength={500} onChange={(x) => set(e.id, { url: x.target.value || undefined })} />
              </Field>
              <Field id={`ev-k-${e.id}`} label={t("wizard.evidence.classification")}>
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t("wizard.evidence.classification")}>
                  {(["fact", "assumption"] as const).map((k) => (
                    <Button
                      key={k}
                      type="button"
                      role="radio"
                      aria-checked={e.kind === k}
                      variant={e.kind === k ? "default" : "outline"}
                      size="sm"
                      onClick={() => set(e.id, { kind: k, verificationStatus: k === "assumption" ? "unverified" : e.verificationStatus })}
                    >
                      {t(`wizard.evidence.${k}`)}
                    </Button>
                  ))}
                </div>
              </Field>
              <div className="md:col-span-2">
                <Field id={`ev-n-${e.id}`} label={t("wizard.evidence.notes")}>
                  <Textarea id={`ev-n-${e.id}`} dir="auto" rows={2} maxLength={2000} value={e.notes ?? ""} onChange={(x) => set(e.id, { notes: x.target.value })} />
                </Field>
              </div>
            </div>
          </fieldset>
        );
      })}
      <Button variant="outline" onClick={add}>
        <Plus /> {t("wizard.evidence.add")}
      </Button>
    </div>
  );
}

export function AlternativesStep({ draft, update }: StepProps) {
  const { t } = useI18n();
  const set = (id: string, patch: Partial<{ name: string; description: string }>) =>
    update({ alternatives: draft.alternatives.map((a) => (a.id === id ? { ...a, ...patch } : a)) });
  return (
    <div className="space-y-4">
      <div className="rounded-md border bg-muted/40 p-3 text-xs text-muted-foreground">{t("wizard.alternatives.notice")}</div>
      {draft.alternatives.length === 0 && <EmptyState icon={ListChecks} title={t("wizard.alternatives.emptyTitle")} description={t("wizard.alternatives.emptyText")} />}
      {draft.alternatives.map((a, i) => {
        const code = `ALT-${String.fromCharCode(65 + (i % 26))}`;
        return (
          <div key={a.id} className="rounded-lg border bg-card p-4">
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-muted-foreground" dir="ltr">{code}</span>
                <Badge variant="secondary">{t("wizard.alternatives.userProvided")}</Badge>
              </div>
              <Button variant="ghost" size="sm" onClick={() => update({ alternatives: draft.alternatives.filter((x) => x.id !== a.id) })} aria-label={`${t("common.remove")} — ${code}`}>
                <Trash2 />
              </Button>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              <Field id={`alt-n-${a.id}`} label={t("wizard.alternatives.name")} required>
                <Input id={`alt-n-${a.id}`} dir="auto" value={a.name} maxLength={120} onChange={(e) => set(a.id, { name: e.target.value })} />
              </Field>
              <div className="md:col-span-2">
                <Field id={`alt-d-${a.id}`} label={t("wizard.alternatives.description")}>
                  <Textarea id={`alt-d-${a.id}`} dir="auto" rows={2} maxLength={1000} value={a.description} onChange={(e) => set(a.id, { description: e.target.value })} />
                </Field>
              </div>
            </div>
          </div>
        );
      })}
      <Button variant="outline" onClick={() => update({ alternatives: [...draft.alternatives, { id: newId(), name: "", description: "", origin: "user" }] })}>
        <Plus /> {t("wizard.alternatives.add")}
      </Button>
    </div>
  );
}

export function CriteriaStep({ draft, update }: StepProps) {
  const { t, formatNumber } = useI18n();
  const total = weightTotal(draft.criteria);
  const ok = Math.abs(total - 100) < 0.01;
  const set = (id: string, patch: Partial<AnalysisDraft["criteria"][number]>) =>
    update({ criteria: draft.criteria.map((c) => (c.id === id ? { ...c, ...patch } : c)) });
  const distribute = () => {
    const n = draft.criteria.length;
    if (!n) return;
    const base = Math.floor((100 / n) * 100) / 100;
    update({ criteria: draft.criteria.map((c, i) => ({ ...c, weight: i === n - 1 ? Math.round((100 - base * (n - 1)) * 100) / 100 : base })) });
  };
  return (
    <div className="space-y-4">
      <div className={cn("flex flex-wrap items-center justify-between gap-3 rounded-md border p-3 text-sm", ok ? "border-success/40 bg-success/5" : "border-warning/50 bg-warning/10")} aria-live="polite">
        <span>
          {t("wizard.criteria.total")} <strong className="tabular-nums" dir="ltr">{formatNumber(total)}%</strong> {ok ? t("wizard.criteria.consistent") : t("wizard.criteria.mustEqual")}
        </span>
        <Button size="sm" variant="outline" onClick={distribute} disabled={!draft.criteria.length}>
          {t("wizard.criteria.distribute")}
        </Button>
      </div>
      {draft.criteria.length === 0 && <EmptyState icon={Scale} title={t("wizard.criteria.emptyTitle")} description={t("wizard.criteria.emptyText")} />}
      {draft.criteria.map((c, i) => {
        const label = t("wizard.criteria.label", { n: i + 1 });
        return (
          <div key={c.id} className="rounded-lg border bg-card p-4">
            <div className="mb-3 flex items-center justify-between">
              <span className="font-mono text-xs uppercase text-muted-foreground">{label}</span>
              <Button variant="ghost" size="sm" onClick={() => update({ criteria: draft.criteria.filter((x) => x.id !== c.id) })} aria-label={`${t("common.remove")} — ${label}`}>
                <Trash2 />
              </Button>
            </div>
            <div className="grid gap-4 md:grid-cols-4">
              <div className="md:col-span-2">
                <Field id={`cr-n-${c.id}`} label={t("wizard.criteria.name")} required>
                  <Input id={`cr-n-${c.id}`} dir="auto" value={c.name} maxLength={120} onChange={(e) => set(c.id, { name: e.target.value })} />
                </Field>
              </div>
              <Field id={`cr-t-${c.id}`} label={t("wizard.criteria.type")}>
                <Select value={c.type} onValueChange={(v) => set(c.id, { type: v as "benefit" | "cost" })}>
                  <SelectTrigger id={`cr-t-${c.id}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="benefit">{t("wizard.criteria.benefit")}</SelectItem>
                    <SelectItem value="cost">{t("wizard.criteria.cost")}</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field id={`cr-w-${c.id}`} label={t("wizard.criteria.weight")} required>
                <Input id={`cr-w-${c.id}`} type="number" dir="ltr" min={0} max={100} step="0.5" value={Number.isFinite(c.weight) ? c.weight : ""} onChange={(e) => set(c.id, { weight: e.target.value === "" ? NaN : Number(e.target.value) })} />
              </Field>
              <div className="md:col-span-2">
                <Field id={`cr-d-${c.id}`} label={t("wizard.criteria.description")}>
                  <Input id={`cr-d-${c.id}`} dir="auto" value={c.description ?? ""} maxLength={500} onChange={(e) => set(c.id, { description: e.target.value })} />
                </Field>
              </div>
              <Field id={`cr-u-${c.id}`} label={t("wizard.criteria.unit")}>
                <Input id={`cr-u-${c.id}`} dir="auto" value={c.unit ?? ""} maxLength={40} placeholder={t("wizard.criteria.unitPh")} onChange={(e) => set(c.id, { unit: e.target.value || undefined })} />
              </Field>
              <Field id={`cr-m-${c.id}`} label={t("wizard.criteria.threshold")}>
                <Input id={`cr-m-${c.id}`} type="number" dir="ltr" value={c.minThreshold ?? ""} onChange={(e) => set(c.id, { minThreshold: e.target.value === "" ? undefined : Number(e.target.value) })} />
              </Field>
            </div>
          </div>
        );
      })}
      <Button variant="outline" onClick={() => update({ criteria: [...draft.criteria, { id: newId(), name: "", type: "benefit", weight: 0 }] })}>
        <Plus /> {t("wizard.criteria.add")}
      </Button>
    </div>
  );
}
