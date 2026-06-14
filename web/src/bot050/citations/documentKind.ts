import type { Attachment } from "../store";

export type DocumentKind = "text" | "markdown" | "pdf" | "docx" | "audio" | "other";

export function pickKind(att: Attachment | undefined, filename?: string): DocumentKind {
  const mime = (att?.mime_type ?? "").toLowerCase();
  const name = (att?.filename ?? filename ?? "").toLowerCase();
  if (mime === "text/markdown" || name.endsWith(".md")) return "markdown";
  if (mime.startsWith("text/")) return "text";
  if (mime === "application/pdf" || name.endsWith(".pdf")) return "pdf";
  if (
    mime ===
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document" ||
    name.endsWith(".docx")
  ) {
    return "docx";
  }
  if (mime.startsWith("audio/")) return "audio";
  return "other";
}
