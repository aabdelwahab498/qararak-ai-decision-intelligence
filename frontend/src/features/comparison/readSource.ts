export const MAX_SOURCE_BYTES = 20 * 1024 * 1024;
export function fileKind(name: string): "pdf" | "docx" | "text" | "image" | null {
  const ext = name.split(".").pop()?.toLowerCase();
  if (ext === "pdf" || ext === "docx") return ext;
  if (["txt", "md", "csv"].includes(ext ?? "")) return "text";
  if (["png", "jpg", "jpeg", "webp"].includes(ext ?? "")) return "image";
  return null;
}
export function validSourceUrl(raw: string) { try { const u = new URL(raw); return ["http:", "https:"].includes(u.protocol); } catch { return false; } }
/** Called only from browser events; documents are never sent to a server. */
export async function readSource(file: File, ocr: boolean, language: string, progress: (n: number) => void): Promise<string> {
  const kind = fileKind(file.name);
  if (!kind || !file.size || file.size > MAX_SOURCE_BYTES) throw new Error("size");
  if (kind === "text") return file.text();
  if (kind === "docx") {
    const mammoth = await import("mammoth/mammoth.browser");
    return (await mammoth.extractRawText({ arrayBuffer: await file.arrayBuffer() })).value;
  }
  let worker: Awaited<ReturnType<typeof import("tesseract.js")["createWorker"]>> | undefined;
  const recognize = async (image: File | HTMLCanvasElement) => {
    if (!worker) {
      const { createWorker } = await import("tesseract.js");
      worker = await createWorker(language, 1, { logger: (m) => { if (m.status === "recognizing text") progress(Math.round(m.progress * 100)); } });
    }
    return (await worker.recognize(image)).data.text;
  };
  try {
    if (kind === "image") return await recognize(file);
    const pdfjs = await import("pdfjs-dist");
    const { default: workerUrl } = await import("pdfjs-dist/build/pdf.worker.min.mjs?url");
    pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
    const task = pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) });
    const pdf = await task.promise;
    try {
      if (pdf.numPages > 50) throw new Error("pages");
      const pages: string[] = [];
      for (let n = 1; n <= pdf.numPages; n++) {
        const page = await pdf.getPage(n);
        let text: string;
        if (ocr) {
          const viewport = page.getViewport({ scale: 1.5 });
          if (viewport.width * viewport.height > 16000000) throw new Error("size");
          const canvas = document.createElement("canvas");
          canvas.width = Math.ceil(viewport.width); canvas.height = Math.ceil(viewport.height);
          await page.render({ canvas, viewport }).promise;
          text = await recognize(canvas); canvas.width = 0; canvas.height = 0;
        } else {
          const content = await page.getTextContent();
          text = content.items.map((item) => "str" in item ? item.str + (item.hasEOL ? "\n" : " ") : "").join("");
        }
        pages.push(`[${n}]\n${text}`); page.cleanup(); progress(Math.round(n / pdf.numPages * 100));
      }
      return pages.some((p) => p.replace(/^\[\d+\]\s*/, "").trim()) ? pages.join("\n\n") : "";
    } finally { await task.destroy(); }
  } finally { if (worker) await worker.terminate(); }
}