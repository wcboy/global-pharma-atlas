import { createContext, useContext } from "react";
import { isDeleteConfirmSilenced } from "../lib/deleteConfirmStorage";

export type DeleteConfirmRequest = {
  title: string;
  body: string;
  confirmLabel?: string;
};

export type DeleteConfirmContextValue = {
  requestDeleteConfirm: (req: DeleteConfirmRequest) => Promise<boolean>;
};

export const DeleteConfirmContext = createContext<DeleteConfirmContextValue | null>(null);

let bridgeRequest: ((req: DeleteConfirmRequest) => Promise<boolean>) | null = null;

export function setDeleteConfirmBridge(handler: ((req: DeleteConfirmRequest) => Promise<boolean>) | null): void {
  bridgeRequest = handler;
}

/**
 * Imperative entry for hooks/effects that cannot consume React context
 * (rare). Prefer {@link useDeleteConfirm} in components.
 */
export function requestDeleteConfirm(req: DeleteConfirmRequest): Promise<boolean> {
  if (isDeleteConfirmSilenced()) return Promise.resolve(true);
  if (bridgeRequest) return bridgeRequest(req);
  return Promise.resolve(window.confirm(`${req.title}\n\n${req.body}`));
}

export function useDeleteConfirm(): DeleteConfirmContextValue {
  const ctx = useContext(DeleteConfirmContext);
  if (!ctx) {
    throw new Error("useDeleteConfirm must be used under DeleteConfirmProvider");
  }
  return ctx;
}
