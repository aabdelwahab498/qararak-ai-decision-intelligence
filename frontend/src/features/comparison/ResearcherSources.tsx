import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText, Link2, Upload, Library, ScanText, BookOpen, Trash2, Check, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useI18n } from "@/i18n";
import { Field, Choice, FormGrid, Notice } from "@/features/strategic/fields";
import { analysesQueries } from "@/lib/api/analyses";
import { isApiConfigured } from "@/lib/api/client";
import { fileKind, MAX_SOURCE_BYTES, readSource, validSourceUrl } from "./readSource";

type Source = { id: string; title: string; publisher: string; url: string; notes: string; related: string; original: string; text: string; reviewed: boolean; kind: "file" | "manual" | "fromLibrary" | "sourceLink"; file?: File; preview?: string };
const blank = { title: "", publisher: "", url: "", text: "", notes: "", related: "" };
export function ResearcherSources() {
  const { t } = useI18n();
  const [tab, setTab] = useState("link"); const [draft, setDraft] = useState(blank);
  const [sources, setSources] = useState<Source[]>([]); const [error, setError] = useState("");
  const [busy, setBusy] = useState(""); const [percent, setPercent] = useState(0); const [language, setLanguage] = useState("ara+eng");
  const [selected, setSelected] = useState("none"); const input = useRef<HTMLInputElement>(null);
  const urls = useRef(new Set<string>()); const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; urls.current.forEach((url) => URL.revokeObjectURL(url)); urls.current.clear(); }; }, []);
  const q = useQuery({ ...analysesQueries.list(), enabled: tab === "library" && isApiConfigured() });
  const existing = (q.data?.items ?? []).flatMap((a) => a.evidence.map((e) => ({ ...e, analysisTitle: a.title })));
  const library = existing.filter((e, n) => existing.findIndex((x) => x.id === e.id) === n);
  function add(source: Source) {
    if (sources.some((s) => (source.url && s.url === source.url) || (source.file && s.file?.name === source.file.name && s.file?.size === source.file.size))) { setError(t("researcherSources.duplicate")); return; }
    setSources((items) => [...items, source]); setError(""); setDraft(blank);
  }
  function patch(id: string, values: Partial<Source>) { setSources((items) => items.map((s) => s.id === id ? { ...s, ...values } : s)); }
  async function extract(source: Source, ocr: boolean) {
    if (!source.file || busy) return;
    setBusy(source.id); setPercent(0); setError("");
    try {
      const text = await readSource(source.file, ocr, language, (n) => { if (mounted.current) setPercent(n); });
      if (mounted.current) { patch(source.id, { original: text, text, reviewed: false }); if (!text.trim()) setError(t("researcherSources.noText")); }
    } catch (e) { if (mounted.current) setError(t(e instanceof Error && e.message === "pages" ? "researcherSources.pages" : e instanceof Error && e.message === "size" ? "researcherSources.size" : "researcherSources.readFailed")); }
    finally { if (mounted.current) setBusy(""); }
  }
  function upload(files: FileList | null) {
    if (!files) return;
    if (files.length > 10) { setError(t("researcherSources.limits")); return; }
    const additions: Source[] = []; let message = "";
    for (const file of Array.from(files)) {
      if (!fileKind(file.name) || !file.size || file.size > MAX_SOURCE_BYTES) { message = t("researcherSources.size"); continue; }
      if ([...sources, ...additions].some((s) => s.file?.name === file.name && s.file.size === file.size)) { message = t("researcherSources.duplicate"); continue; }
      const preview = URL.createObjectURL(file); urls.current.add(preview);
      additions.push({ ...blank, id: crypto.randomUUID(), title: file.name, original: "", reviewed: false, kind: "file", file, preview });
    }
    setSources((items) => [...items, ...additions]); setError(message);
  }
  return <section className="space-y-5 border-t pt-6">
    <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="flex items-center gap-2 text-xl font-semibold"><BookOpen className="size-5 text-primary" />{t("researcherSources.title")}</h2><span className="text-sm text-muted-foreground">{t("researcherSources.count", { count: sources.length })}</span></div>
    <Notice>{t("researcherSources.temporary")}</Notice>
    <Tabs value={tab} onValueChange={(v) => { setTab(v); setError(""); }}><TabsList className="grid h-auto w-full grid-cols-2 gap-1 sm:grid-cols-4">{[{ value: "link", icon: Link2 }, { value: "upload", icon: Upload }, { value: "library", icon: Library }, { value: "paste", icon: FileText }].map(({ value, icon: Icon }) => <TabsTrigger key={value} value={value} className="min-h-11 whitespace-normal"><Icon className="size-4 shrink-0" />{t(`researcherSources.${value as "link" | "upload" | "library" | "paste"}`)}</TabsTrigger>)}</TabsList></Tabs>
    {(tab === "link" || tab === "paste") && <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (!draft.title.trim() || (tab === "link" ? !validSourceUrl(draft.url) : !draft.text.trim()) || (draft.url && !validSourceUrl(draft.url))) { setError(t("researcherSources.invalid")); return; } add({ ...draft, id: crypto.randomUUID(), original: draft.text, reviewed: false, kind: tab === "link" ? "sourceLink" : "manual" }); }}>
      <FormGrid><Field label={t("researcherSources.name")} value={draft.title} onChange={(title) => setDraft({ ...draft, title })} required /><Field label={t("researcherSources.publisher")} value={draft.publisher} onChange={(publisher) => setDraft({ ...draft, publisher })} /><Field type="url" label={t("researcherSources.url")} value={draft.url} onChange={(url) => setDraft({ ...draft, url })} required={tab === "link"} /><Field label={t("researcherSources.alternative")} value={draft.related} onChange={(related) => setDraft({ ...draft, related })} /></FormGrid>
      <Field label={t("researcherSources.text")} value={draft.text} onChange={(text) => setDraft({ ...draft, text })} multiline /><Field label={t("researcherSources.notes")} value={draft.notes} onChange={(notes) => setDraft({ ...draft, notes })} multiline />
      {tab === "link" && <p className="text-sm text-muted-foreground">{t("researcherSources.linkNotice")}</p>}<Button type="submit"><Link2 />{t("researcherSources.add")}</Button>
    </form>}
    {tab === "upload" && <div className="space-y-4 border border-dashed p-6"><input ref={input} type="file" className="sr-only" aria-label={t("researcherSources.upload")} accept=".pdf,.docx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp" multiple onChange={(e) => { upload(e.target.files); e.target.value = ""; }} /><Button variant="outline" onClick={() => input.current?.click()}><Upload />{t("researcherSources.upload")}</Button><p className="text-sm text-muted-foreground">{t("researcherSources.limits")}</p><Choice label={t("researcherSources.language")} value={language} onChange={setLanguage} options={[{ value: "ara+eng", label: t("researcherSources.both") }, { value: "ara", label: t("researcherSources.ar") }, { value: "eng", label: t("researcherSources.en") }]} /><p className="text-sm text-muted-foreground">{t("researcherSources.ocrNotice")}</p></div>}
    {tab === "library" && <div className="space-y-4">{!isApiConfigured() ? <Notice>{t("researcherSources.libraryEmpty")}</Notice> : q.isError ? <p role="alert">{t("researcherSources.libraryError")}</p> : q.isPending ? <p>{t("common.loading")}</p> : !library.length ? <Notice>{t("researcherSources.libraryEmpty")}</Notice> : <><Choice label={t("researcherSources.select")} value={selected} onChange={setSelected} options={[{ value: "none", label: t("researcherSources.none") }, ...library.map((e) => ({ value: e.id, label: `${e.title} · ${e.analysisTitle}` }))]} /><Button disabled={selected === "none"} onClick={() => { const e = library.find((x) => x.id === selected); if (e) add({ ...blank, id: crypto.randomUUID(), title: e.title, publisher: e.source, url: e.url && validSourceUrl(e.url) ? e.url : "", notes: e.notes ?? "", original: e.originalText ?? "", text: e.originalText ?? "", related: e.analysisTitle, reviewed: false, kind: "fromLibrary" }); }}><Library />{t("researcherSources.choose")}</Button></>}</div>}
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {!sources.length && <p className="py-5 text-center text-muted-foreground">{t("researcherSources.empty")}</p>}
    <div className="space-y-5">{sources.map((s) => <article key={s.id} className="min-w-0 space-y-4 rounded-md border bg-card p-5"><div className="flex items-start justify-between gap-3"><div className="min-w-0"><h3 className="break-words font-semibold" dir="auto">{s.title}</h3><p className="text-xs text-muted-foreground">{t(`researcherSources.${s.kind}`)}{s.file && ` · ${(s.file.size / 1024).toFixed(1)} KB`}</p></div><Button variant="ghost" size="icon" disabled={!!busy} aria-label={t("researcherSources.remove")} onClick={() => { if (s.preview) { URL.revokeObjectURL(s.preview); urls.current.delete(s.preview); } setSources((items) => items.filter((x) => x.id !== s.id)); }}><Trash2 /></Button></div>
      <FormGrid><Field label={t("researcherSources.publisher")} value={s.publisher} onChange={(publisher) => patch(s.id, { publisher })} /><Field label={t("researcherSources.alternative")} value={s.related} onChange={(related) => patch(s.id, { related })} /></FormGrid>
      <div className="flex flex-wrap items-center gap-3">{s.url && <Button asChild variant="outline" size="sm"><a href={s.url} target="_blank" rel="noopener noreferrer"><ExternalLink />{t("researcherSources.open")}</a></Button>}{s.preview && <Button asChild variant="outline" size="sm"><a href={s.preview} target="_blank" rel="noopener noreferrer" download={fileKind(s.file?.name ?? "") === "docx" ? s.title : undefined}><FileText />{t("researcherSources.preview")}</a></Button>}{s.file && fileKind(s.file.name) !== "image" && <Button size="sm" variant="outline" disabled={!!busy} onClick={() => extract(s, false)}><FileText />{t("researcherSources.read")}</Button>}{s.file && ["image", "pdf"].includes(fileKind(s.file.name) ?? "") && <Button size="sm" variant="outline" disabled={!!busy} onClick={() => extract(s, true)}><ScanText />{t("researcherSources.ocr")}</Button>}</div>
      {busy === s.id && <div role="status" className="space-y-2"><p className="text-sm">{t("researcherSources.reading")} {percent}%</p><Progress value={percent} aria-label={t("researcherSources.progress")} /></div>}
      {s.original && <details><summary className="cursor-pointer text-sm font-medium">{t("researcherSources.original")}</summary><pre dir="auto" className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words bg-muted p-3 font-sans text-sm">{s.original}</pre></details>}
      <Field label={t("researcherSources.editable")} value={s.text} onChange={(text) => patch(s.id, { text, reviewed: false })} multiline /><Field label={t("researcherSources.notes")} value={s.notes} onChange={(notes) => patch(s.id, { notes })} multiline />
      <div className="flex flex-wrap items-center gap-3"><Button size="sm" variant="outline" disabled={!s.text.trim() || !!busy || s.reviewed} onClick={() => patch(s.id, { reviewed: true })}><Check />{t("researcherSources.review")}</Button><p className={s.reviewed ? "text-sm text-primary" : "text-sm text-muted-foreground"}>{t(s.reviewed ? "researcherSources.reviewed" : "researcherSources.unreviewed")}</p></div>
    </article>)}</div>
  </section>;
}