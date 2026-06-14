export interface BrowserSaveType {
  description: string;
  accept: Record<string, string[]>;
}

interface SaveFilePickerOptions {
  suggestedName?: string;
  types?: BrowserSaveType[];
}

interface FileSystemWritableFileStreamLike {
  write(data: Blob): Promise<void>;
  close(): Promise<void>;
}

interface FileSystemFileHandleLike {
  createWritable(): Promise<FileSystemWritableFileStreamLike>;
}

type SaveFilePicker = (
  options?: SaveFilePickerOptions,
) => Promise<FileSystemFileHandleLike>;

function browserSaveFilePicker(): SaveFilePicker | undefined {
  return (globalThis as { showSaveFilePicker?: SaveFilePicker }).showSaveFilePicker;
}

export function parseDownloadFilename(
  contentDisposition: string | null,
  fallback: string,
): string {
  if (!contentDisposition) return fallback;

  const encoded = contentDisposition.match(/filename\*=([^;]+)/i)?.[1]?.trim();
  if (encoded) {
    const value = encoded.replace(/^UTF-8''/i, "").replace(/^"|"$/g, "");
    try {
      return decodeURIComponent(value);
    } catch {
      return value || fallback;
    }
  }

  const quoted = contentDisposition.match(/filename="([^"]+)"/i)?.[1];
  if (quoted) return quoted;

  const plain = contentDisposition.match(/filename=([^;]+)/i)?.[1]?.trim();
  return plain ? plain.replace(/^"|"$/g, "") : fallback;
}

function triggerAnchorDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.style.display = "none";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export async function saveBlobFromBrowser(
  blob: Blob,
  filename: string,
  fileType?: BrowserSaveType,
): Promise<boolean> {
  const picker = browserSaveFilePicker();
  if (picker) {
    try {
      const handle = await picker({
        suggestedName: filename,
        types: fileType ? [fileType] : undefined,
      });
      const writable = await handle.createWritable();
      await writable.write(blob);
      await writable.close();
      return true;
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return false;
    }
  }

  triggerAnchorDownload(blob, filename);
  return true;
}
