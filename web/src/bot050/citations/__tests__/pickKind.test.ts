/**
 * Cite-2 — pickKind branches by mime first, falls back to filename
 * extension. Cheap unit coverage so the DocumentViewer routing logic
 * stays honest.
 */

import { describe, expect, it } from "vitest";
import { pickKind } from "../documentKind";
import type { Attachment } from "../../store";

function att(filename: string, mime?: string | null): Attachment {
  return {
    id: "att",
    scene_id: "sc",
    filename,
    mime_type: mime ?? null,
    size_bytes: 1,
    sha256: "x",
    uploaded_at: "2026-04-28T00:00:00Z",
  };
}

describe("pickKind", () => {
  it("recognises markdown by mime", () => {
    expect(pickKind(att("notes", "text/markdown"))).toBe("markdown");
  });
  it("recognises markdown by extension fallback", () => {
    expect(pickKind(att("notes.md"))).toBe("markdown");
  });
  it("recognises plain text", () => {
    expect(pickKind(att("notes.txt", "text/plain"))).toBe("text");
  });
  it("recognises pdf by mime", () => {
    expect(pickKind(att("doc.pdf", "application/pdf"))).toBe("pdf");
  });
  it("recognises pdf by extension fallback", () => {
    expect(pickKind(att("doc.pdf", null))).toBe("pdf");
  });
  it("recognises docx", () => {
    expect(
      pickKind(
        att(
          "report.docx",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
      ),
    ).toBe("docx");
  });
  it("recognises audio by mime prefix", () => {
    expect(pickKind(att("interview.mp3", "audio/mpeg"))).toBe("audio");
  });
  it("falls back to other for unknown formats", () => {
    expect(pickKind(att("data.bin", "application/octet-stream"))).toBe("other");
  });
  it("returns other when attachment is undefined", () => {
    expect(pickKind(undefined)).toBe("other");
  });
});
