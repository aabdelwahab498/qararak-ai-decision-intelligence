import type { ReactNode } from "react";
import { useId } from "react";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { useI18n } from "@/i18n";
import type { StrategicEvidence } from "@/types/domain";

export function Field({ label, value, onChange, type = "text", multiline = false, required = false }: { label: string; value: string; onChange: (v: string) => void; type?: string; multiline?: boolean; required?: boolean }) {
  const id = useId();
  return <div className="min-w-0 space-y-2"><Label htmlFor={id}>{label}{required && <span aria-hidden> *</span>}</Label>{multiline ? <Textarea id={id} value={value} onChange={(e) => onChange(e.target.value)} dir="auto" /> : <Input id={id} type={type} value={value} onChange={(e) => onChange(e.target.value)} dir={type === "url" || type === "date" || type === "number" ? "ltr" : "auto"} required={required} />}</div>;
}
export function Choice<T extends string>({ label, value, onChange, options }: { label: string; value: T; onChange: (v: T) => void; options: { value: T; label: string }[] }) {
  const id = useId();
  return <div className="min-w-0 space-y-2"><Label htmlFor={id}>{label}</Label><Select value={value} onValueChange={(v) => { const option = options.find((o) => o.value === v); if (option) onChange(option.value); }}><SelectTrigger id={id} className="h-auto min-h-10 w-full whitespace-normal text-start"><SelectValue /></SelectTrigger><SelectContent>{options.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}</SelectContent></Select></div>;
}
export function EvidenceLinks({ label, evidence, value, onChange, exclude }: { label: string; evidence: StrategicEvidence[]; value: string[]; onChange: (ids: string[]) => void; exclude?: string }) {
  const { t } = useI18n();
  return <fieldset className="space-y-2"><legend className="mb-2 text-sm font-medium">{label}</legend>{evidence.filter((e) => e.id !== exclude).length === 0 ? <p className="text-sm text-muted-foreground">{t("strategic.noEvidence")}</p> : evidence.filter((e) => e.id !== exclude).map((e) => <label key={e.id} className="flex items-start gap-2 text-sm"><Checkbox checked={value.includes(e.id)} onCheckedChange={(checked) => onChange(checked === true ? [...value, e.id] : value.filter((id) => id !== e.id))} /><span className="break-words" dir="auto">{e.title}</span></label>)}</fieldset>;
}
export function FormGrid({ children }: { children: ReactNode }) { return <div className="grid gap-5 sm:grid-cols-2">{children}</div>; }
export function Notice({ children }: { children: ReactNode }) { return <p role="status" className="border-s-2 border-warning bg-warning/5 px-4 py-3 text-sm text-muted-foreground">{children}</p>; }