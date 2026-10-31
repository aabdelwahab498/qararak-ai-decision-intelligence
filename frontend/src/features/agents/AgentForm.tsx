import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { platformApi } from "@/lib/api/platform";
import { ApiError } from "@/lib/api/client";
import { useI18n } from "@/i18n";
import type { AgentCategory } from "@/types/platform";
import { toAgentInput, validateAgentDraft, type AgentDraft } from "./agentDraft";

export const AGENT_CATEGORIES: AgentCategory[] = ["evidence", "document", "risk", "decision", "report", "qa"];

function F({ id, label, hint, children }: { id: string; label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function AgentForm({ open, onOpenChange, initial, mode, agentId }: { open: boolean; onOpenChange: (o: boolean) => void; initial: AgentDraft; mode: "new" | "edit" | "clone"; agentId?: string | undefined }) {
  const { t } = useI18n();
  const [d, setD] = useState(initial);
  const [touched, setTouched] = useState(false);
  const set = (p: Partial<AgentDraft>) => setD((x) => ({ ...x, ...p }));
  const errors = validateAgentDraft(d);
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: () => (mode === "edit" && agentId ? platformApi.updateAgent(agentId, toAgentInput(d)) : platformApi.createAgent(toAgentInput(d))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["agents"] });
      onOpenChange(false);
    },
  });
  const err = save.error instanceof ApiError ? save.error : null;
  const title = mode === "new" ? t("agents.form.titleNew") : mode === "edit" ? t("agents.form.titleEdit") : t("agents.form.titleClone");

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader className="text-start">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{t("agents.form.intro")}</DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            setTouched(true);
            if (errors.length === 0) save.mutate();
          }}
        >
          <F id="ag-name" label={t("agents.form.name")}><Input id="ag-name" dir="auto" maxLength={120} value={d.name} onChange={(e) => set({ name: e.target.value })} /></F>
          <F id="ag-slug" label={t("agents.form.id")} hint={t("agents.form.idHint")}><Input id="ag-slug" dir="ltr" className="font-mono" maxLength={64} value={d.slug} disabled={mode === "edit"} onChange={(e) => set({ slug: e.target.value })} /></F>
          <F id="ag-cat" label={t("agents.form.category")}>
            <Select value={d.category} onValueChange={(v) => set({ category: v as AgentCategory })}>
              <SelectTrigger id="ag-cat"><SelectValue placeholder="—" /></SelectTrigger>
              <SelectContent>{AGENT_CATEGORIES.map((c) => <SelectItem key={c} value={c}>{t(`agents.categories.${c}`)}</SelectItem>)}</SelectContent>
            </Select>
          </F>
          <F id="ag-ver" label={t("agents.form.version")} hint={t("agents.form.versionHint")}><Input id="ag-ver" dir="ltr" className="font-mono" maxLength={20} value={d.version} onChange={(e) => set({ version: e.target.value })} /></F>
          <div className="sm:col-span-2"><F id="ag-desc" label={t("agents.form.description")}><Textarea id="ag-desc" dir="auto" rows={2} maxLength={1000} value={d.description} onChange={(e) => set({ description: e.target.value })} /></F></div>
          <div className="sm:col-span-2"><F id="ag-purpose" label={t("agents.form.purpose")}><Textarea id="ag-purpose" dir="auto" rows={2} maxLength={1000} value={d.purpose} onChange={(e) => set({ purpose: e.target.value })} /></F></div>
          <F id="ag-prov" label={t("agents.form.provider")} hint={t("agents.form.providerHint")}><Input id="ag-prov" dir="ltr" className="font-mono" maxLength={120} autoComplete="off" value={d.providerRef} onChange={(e) => set({ providerRef: e.target.value })} /></F>
          <F id="ag-tools" label={t("agents.form.tools")} hint={t("agents.form.toolsHint")}><Input id="ag-tools" dir="ltr" className="font-mono" maxLength={500} value={d.tools} onChange={(e) => set({ tools: e.target.value })} /></F>
          <F id="ag-in" label={t("agents.form.inputSchema")} hint={t("agents.form.schemaHint")}><Textarea id="ag-in" dir="ltr" rows={5} className="font-mono text-xs" maxLength={10000} value={d.inputSchema} onChange={(e) => set({ inputSchema: e.target.value })} /></F>
          <F id="ag-out" label={t("agents.form.outputSchema")} hint={t("agents.form.schemaHint")}><Textarea id="ag-out" dir="ltr" rows={5} className="font-mono text-xs" maxLength={10000} value={d.outputSchema} onChange={(e) => set({ outputSchema: e.target.value })} /></F>

          <div className="space-y-2 sm:col-span-2">
            <div className="flex items-center gap-2">
              <Checkbox id="ag-enable" checked={d.requestEnable} onCheckedChange={(c) => set({ requestEnable: c === true })} />
              <Label htmlFor="ag-enable">{t("agents.form.requestEnable")}</Label>
            </div>
            {d.requestEnable && (
              <Alert className="border-warning/50 bg-warning/10">
                <ShieldAlert />
                <AlertDescription>{t("agents.form.enableWarn")}</AlertDescription>
              </Alert>
            )}
          </div>

          <div className="sm:col-span-2">
            {touched && errors.length > 0 ? (
              <Alert variant="destructive">
                <AlertTriangle />
                <AlertDescription><ul className="list-disc ps-4">{errors.map((e) => <li key={e}>{t(e)}</li>)}</ul></AlertDescription>
              </Alert>
            ) : errors.length === 0 ? (
              <p className="flex items-center gap-1.5 text-xs text-success"><CheckCircle2 className="h-3.5 w-3.5" /> {t("agents.form.validLocal")}</p>
            ) : null}
            {err && (
              <Alert variant="destructive" className="mt-3">
                <AlertTriangle />
                <AlertTitle>{t("agents.form.saveFailed")}</AlertTitle>
                <AlertDescription>{err.kind === "not_configured" ? t("agents.form.notConnected") : t(`errors.${err.kind}`)}</AlertDescription>
              </Alert>
            )}
          </div>

          <DialogFooter className="gap-2 sm:col-span-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>{t("agents.form.cancel")}</Button>
            <Button type="submit" disabled={save.isPending}>{save.isPending ? t("agents.form.saving") : t("agents.form.save")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
