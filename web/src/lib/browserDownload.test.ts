import { afterEach, describe, expect, it, vi } from "vitest";

import { parseDownloadFilename, saveBlobFromBrowser } from "./browserDownload";

describe("parseDownloadFilename", () => {
  it("prefers RFC 5987 filename* from Content-Disposition", () => {
    expect(
      parseDownloadFilename(
        "attachment; filename=plain.xlsx; filename*=UTF-8''D2_%E8%8D%AF%E4%BB%B7.xlsx",
        "fallback.xlsx",
      ),
    ).toBe("D2_药价.xlsx");
  });

  it("falls back to the quoted filename token", () => {
    expect(
      parseDownloadFilename('attachment; filename="cross country.xlsx"', "fallback.xlsx"),
    ).toBe("cross country.xlsx");
  });
});

describe("saveBlobFromBrowser", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("uses the browser file picker when available", async () => {
    const write = vi.fn();
    const close = vi.fn();
    const createWritable = vi.fn().mockResolvedValue({ write, close });
    const showSaveFilePicker = vi.fn().mockResolvedValue({ createWritable });
    vi.stubGlobal("showSaveFilePicker", showSaveFilePicker);

    const blob = new Blob(["xlsx"], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    await saveBlobFromBrowser(blob, "cross-country.xlsx", {
      description: "Excel workbook",
      accept: {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
      },
    });

    expect(showSaveFilePicker).toHaveBeenCalledWith(
      expect.objectContaining({ suggestedName: "cross-country.xlsx" }),
    );
    expect(write).toHaveBeenCalledWith(blob);
    expect(close).toHaveBeenCalled();
  });

  it("reports cancellation when the browser file picker is aborted", async () => {
    const showSaveFilePicker = vi.fn().mockRejectedValue(
      new DOMException("The user aborted a request.", "AbortError"),
    );
    vi.stubGlobal("showSaveFilePicker", showSaveFilePicker);

    await expect(saveBlobFromBrowser(new Blob(["xlsx"]), "cross-country.xlsx")).resolves.toBe(
      false,
    );
  });

  it("falls back to an anchor download when the picker is unavailable", async () => {
    const anchor = document.createElement("a");
    const click = vi.spyOn(anchor, "click").mockImplementation(() => undefined);
    const appendChild = vi.spyOn(document.body, "appendChild");
    vi.spyOn(document, "createElement").mockReturnValue(anchor);
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:download"),
      revokeObjectURL: vi.fn(),
    });

    await expect(
      saveBlobFromBrowser(new Blob(["png"], { type: "image/png" }), "timeline.png"),
    ).resolves.toBe(true);

    expect(appendChild).toHaveBeenCalled();
    expect(click).toHaveBeenCalled();
  });
});
