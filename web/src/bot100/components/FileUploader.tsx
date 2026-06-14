/**
 * FileUploader — paperclip button + chip list of attached files.
 *
 * Files upload immediately to /api/bot100/conv/{cid}/files via the
 * useConversationActions hook. Uploaded files become "pending" — the
 * file_ids will be passed in the next chat request and inlined as
 * <file>...</file> tags by the server (text-like) or referenced by path
 * (binaries).
 */
import { useRef, useState } from "react";
import { FileText, Loader2, Paperclip, X } from "lucide-react";

import type { ConvFileMeta } from "../types";

interface Props {
  files: ConvFileMeta[];
  pendingIds: string[];
  uploading: boolean;
  onUpload: (file: File) => Promise<unknown>;
  onRemove: (fileId: string) => Promise<unknown>;
  disabled?: boolean;
}

function fmtSize(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function FileUploader({
  files,
  pendingIds,
  uploading,
  onUpload,
  onRemove,
  disabled,
}: Props) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState(false);

  const handlePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setBusy(true);
    try {
      await onUpload(f);
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const pendingFiles = files.filter((f) => pendingIds.includes(f.file_id));

  return (
    <>
      {pendingFiles.length > 0 && (
        <div className="flex flex-wrap gap-1.5 px-2 pt-2">
          {pendingFiles.map((f) => (
            <span
              key={f.file_id}
              className="inline-flex items-center gap-1.5 px-2 py-1 rounded-md bg-[#dbe2f9]/70 border border-[#565e71]/20 text-[11px] text-[#31332c]"
              title={`${f.filename} · ${fmtSize(f.size)} · ${f.mime_type}`}
            >
              <FileText className="w-3 h-3" aria-hidden />
              <span className="max-w-[160px] truncate">{f.filename}</span>
              <span className="text-[#8c8f85]">{fmtSize(f.size)}</span>
              <button
                type="button"
                onClick={() => void onRemove(f.file_id)}
                disabled={disabled}
                className="hover:text-red-600 disabled:opacity-40"
                aria-label="移除附件"
              >
                <X className="w-3 h-3" aria-hidden />
              </button>
            </span>
          ))}
        </div>
      )}
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={disabled || busy || uploading}
        className="p-2 rounded-lg text-[#8c8f85] hover:text-[#565e71] hover:bg-white/60 disabled:opacity-30 transition-colors"
        title="附加文件 (≤50MB)"
        aria-label="附加文件"
      >
        {busy || uploading ? (
          <Loader2 className="w-4 h-4 animate-spin" aria-hidden />
        ) : (
          <Paperclip className="w-4 h-4" aria-hidden />
        )}
      </button>
      <input
        ref={inputRef}
        type="file"
        className="hidden"
        onChange={handlePick}
        disabled={disabled}
      />
    </>
  );
}
