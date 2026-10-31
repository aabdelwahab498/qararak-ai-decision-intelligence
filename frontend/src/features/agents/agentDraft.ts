import type { TKey } from "@/i18n/types";
import type { AgentCategory, AgentDefinition } from "@/types/platform";
import type { AgentDefinitionInput } from "@/lib/api/platform";

export interface AgentDraft {
  slug: string;
  name: string;
  description: string;
  purpose: string;
  category: AgentCategory | "";
  version: string;
  providerRef: string;
  tools: string;
  inputSchema: string;
  outputSchema: string;
  requestEnable: boolean;
}

const DEFAULT_SCHEMA = '{\n  "type": "object",\n  "properties": {}\n}';

export const emptyAgentDraft = (): AgentDraft => ({
  slug: "",
  name: "",
  description: "",
  purpose: "",
  category: "",
  version: "0.1.0",
  providerRef: "",
  tools: "",
  inputSchema: DEFAULT_SCHEMA,
  outputSchema: DEFAULT_SCHEMA,
  requestEnable: false,
});

export function draftFromAgent(a: AgentDefinition, clone = false): AgentDraft {
  return {
    slug: clone ? `${a.slug}-copy` : a.slug,
    name: a.name,
    description: a.description,
    purpose: a.purpose,
    category: a.category,
    version: clone ? "0.1.0" : a.version,
    providerRef: a.configuration.providerRef ?? "",
    tools: a.configuration.allowedTools.join(", "),
    inputSchema: JSON.stringify(a.configuration.inputSchema, null, 2),
    outputSchema: JSON.stringify(a.configuration.outputSchema, null, 2),
    requestEnable: false,
  };
}

function parseObject(s: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(s);
    return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** Heuristic: refuse anything resembling a credential in the provider reference. */
const looksLikeSecret = (s: string) => /(sk-|sk_|api[_-]?key|bearer\s|secret|token)/i.test(s) || /[A-Za-z0-9_-]{32,}/.test(s);

export function validateAgentDraft(d: AgentDraft): TKey[] {
  const errs: TKey[] = [];
  if (!d.name.trim()) errs.push("agents.v.nameReq");
  if (!/^[a-z0-9-]{3,64}$/.test(d.slug)) errs.push("agents.v.idFormat");
  if (!/^\d+\.\d+\.\d+$/.test(d.version)) errs.push("agents.v.versionFormat");
  if (!d.category) errs.push("agents.v.categoryReq");
  if (!parseObject(d.inputSchema)) errs.push("agents.v.inputJson");
  if (!parseObject(d.outputSchema)) errs.push("agents.v.outputJson");
  if (d.providerRef && looksLikeSecret(d.providerRef)) errs.push("agents.v.providerSecret");
  return errs;
}

export function toAgentInput(d: AgentDraft): AgentDefinitionInput {
  return {
    slug: d.slug,
    name: d.name.trim(),
    description: d.description.trim(),
    purpose: d.purpose.trim(),
    category: d.category as AgentCategory,
    version: d.version,
    configuration: {
      providerRef: d.providerRef.trim() || undefined,
      allowedTools: d.tools.split(",").map((x) => x.trim()).filter(Boolean),
      inputSchema: parseObject(d.inputSchema) ?? {},
      outputSchema: parseObject(d.outputSchema) ?? {},
    },
    requestEnable: d.requestEnable,
  };
}
