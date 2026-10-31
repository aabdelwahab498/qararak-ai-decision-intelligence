/**
 * Documented implementation status of this project. Update when work lands.
 * Only the frontend exists; nothing else is implemented or verified.
 */
import type { DevelopmentRelease } from "@/types/platform";

export type ImplStatus = "implemented_frontend" | "planned" | "verified";

export const ARCH_LAYERS: { key: "frontend" | "backend" | "engine" | "orchestration" | "database" | "reporting" | "infra"; name: string; status: ImplStatus }[] = [
  { key: "frontend", name: "Frontend (TanStack Start / React)", status: "implemented_frontend" },
  { key: "backend", name: "FastAPI backend", status: "planned" },
  { key: "engine", name: "Decision engine", status: "planned" },
  { key: "orchestration", name: "Agent orchestration", status: "planned" },
  { key: "database", name: "PostgreSQL", status: "planned" },
  { key: "reporting", name: "Reporting layer", status: "planned" },
  { key: "infra", name: "Deployment infrastructure", status: "planned" },
];

export const COMPONENT_INVENTORY: { area: string; status: ImplStatus }[] = [
  { area: "Strategic assessment: session working forms, evidence quality and report preview", status: "implemented_frontend" },
  { area: "Strategic persistence, AI, retrieval, approval and durable audit", status: "planned" },
  { area: "App shell, grouped navigation, themes", status: "implemented_frontend" },
  { area: "i18n (en/ar), RTL/LTR", status: "implemented_frontend" },
  { area: "New Analysis wizard + validation", status: "implemented_frontend" },
  { area: "Centralized API client (src/lib/api)", status: "implemented_frontend" },
  { area: "Agent definition form + local validation", status: "implemented_frontend" },
  { area: "Workflow design workspace", status: "implemented_frontend" },
  { area: "Authentication & role enforcement", status: "planned" },
  { area: "Persistence (analyses, agents, workflows)", status: "planned" },
  { area: "Evaluation / agent execution", status: "planned" },
  { area: "PDF export", status: "planned" },
];

export const RELEASES: DevelopmentRelease[] = [
  {
    version: "0.3.0",
    date: "2026-10-12",
    items: {
      en: ["Defense-research visual identity (olive, sand, charcoal)", "Grouped navigation: Defense Research, AI Management, Development, Administration", "Defense Systems Analysis with filters and data classification", "Agent registry form, workflow design workspace, admin and development pages"],
      ar: ["هوية بصرية للبحوث الدفاعية (زيتوني، رملي، فحمي)", "قائمة مُجمّعة: البحوث الدفاعية، إدارة الذكاء الاصطناعي، التطوير، الإدارة", "تحليل المنظومات الدفاعية مع عوامل التصفية وتصنيف البيانات", "نموذج سجل الوكلاء ومساحة تصميم مسارات العمل وصفحات الإدارة والتطوير"],
    },
  },
  {
    version: "0.2.0",
    date: "2026-10-12",
    items: {
      en: ["Arabic and English interface with RTL/LTR", "Multilingual analysis fields and report language selection"],
      ar: ["واجهة عربية وإنجليزية مع RTL/LTR", "حقول تحليل متعددة اللغات واختيار لغة التقرير"],
    },
  },
  {
    version: "0.1.0",
    date: "2026-10-12",
    items: {
      en: ["Design system, app shell, dashboard", "New Analysis wizard and proposed API layer"],
      ar: ["نظام التصميم والهيكل العام ولوحة المعلومات", "معالج التحليل الجديد وطبقة API المقترحة"],
    },
  },
];
