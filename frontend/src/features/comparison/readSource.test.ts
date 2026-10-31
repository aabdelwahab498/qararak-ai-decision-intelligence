import { describe, expect, it } from "vitest";
import { fileKind, readSource, validSourceUrl, MAX_SOURCE_BYTES } from "./readSource";
describe("researcher source reading", () => {
  it("accepts supported formats and rejects unsafe links", () => {
    expect(fileKind("SOURCE.PDF")).toBe("pdf"); expect(fileKind("scan.png")).toBe("image"); expect(fileKind("x.exe")).toBeNull();
    expect(validSourceUrl("https://example.org/report")).toBe(true); expect(validSourceUrl("javascript:alert(1)")).toBe(false);
  });
  it("reads real text and rejects empty/oversized files", async () => {
    const f = new File(["Researcher supplied text"], "report.txt");
    Object.defineProperty(f, "text", { value: async () => "Researcher supplied text" });
    expect(await readSource(f, false, "eng", () => {})).toBe("Researcher supplied text");
    await expect(readSource(new File([], "report.pdf"), false, "eng", () => {})).rejects.toThrow("size");
    Object.defineProperty(f, "size", { value: MAX_SOURCE_BYTES + 1 });
    await expect(readSource(f, false, "eng", () => {})).rejects.toThrow("size");
  });
});