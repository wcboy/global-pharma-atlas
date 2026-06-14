import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { armDeleteSilenceMinutes, isDeleteConfirmSilenced } from "../lib/deleteConfirmStorage";
import {
  DeleteConfirmContext,
  setDeleteConfirmBridge,
  type DeleteConfirmContextValue,
  type DeleteConfirmRequest,
} from "./deleteConfirmContext";

export type { DeleteConfirmRequest } from "./deleteConfirmContext";

type Resolver = (ok: boolean) => void;

export function DeleteConfirmProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [req, setReq] = useState<DeleteConfirmRequest | null>(null);
  const [silenceNext, setSilenceNext] = useState(false);
  const silenceNextRef = useRef(false);
  const resolverRef = useRef<Resolver | null>(null);

  const finish = useCallback((ok: boolean) => {
    if (ok && silenceNextRef.current) armDeleteSilenceMinutes(5);
    silenceNextRef.current = false;
    setOpen(false);
    setReq(null);
    setSilenceNext(false);
    const r = resolverRef.current;
    resolverRef.current = null;
    r?.(ok);
  }, []);

  const requestDeleteConfirmInner = useCallback((r: DeleteConfirmRequest) => {
    if (isDeleteConfirmSilenced()) return Promise.resolve(true);
    silenceNextRef.current = false;
    setSilenceNext(false);
    setReq(r);
    setOpen(true);
    return new Promise<boolean>((resolve) => {
      resolverRef.current = resolve;
    });
  }, []);

  const ctx = useMemo(
    (): DeleteConfirmContextValue => ({
      requestDeleteConfirm: requestDeleteConfirmInner,
    }),
    [requestDeleteConfirmInner],
  );

  useEffect(() => {
    setDeleteConfirmBridge(requestDeleteConfirmInner);
    return () => {
      setDeleteConfirmBridge(null);
    };
  }, [requestDeleteConfirmInner]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") finish(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, finish]);

  return (
    <DeleteConfirmContext.Provider value={ctx}>
      {children}
      {open && req ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-confirm-title"
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/45 backdrop-blur-sm"
          onClick={(e) => {
            if (e.target === e.currentTarget) finish(false);
          }}
        >
          <div className="w-[min(440px,92vw)] rounded-lg border border-black/10 bg-white p-4 shadow-xl dark:border-white/10 dark:bg-slate-900">
            <h2 id="delete-confirm-title" className="text-sm font-semibold text-red-800 dark:text-red-300">
              {req.title}
            </h2>
            <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed opacity-90">{req.body}</p>
            <label className="mt-3 flex cursor-pointer items-center gap-2 text-xs opacity-80">
              <input
                type="checkbox"
                className="rounded border-slate-300"
                checked={silenceNext}
                onChange={(e) => {
                  silenceNextRef.current = e.target.checked;
                  setSilenceNext(e.target.checked);
                }}
              />
              5 分钟内不再提示删除确认
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded-md border border-black/10 px-3 py-1.5 text-xs hover:bg-slate-50 dark:border-white/10 dark:hover:bg-slate-800"
                onClick={() => finish(false)}
              >
                取消
              </button>
              <button
                type="button"
                className="rounded-md bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700"
                onClick={() => finish(true)}
              >
                {req.confirmLabel ?? "确认删除"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </DeleteConfirmContext.Provider>
  );
}
