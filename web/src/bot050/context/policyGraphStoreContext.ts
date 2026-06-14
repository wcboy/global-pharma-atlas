import { createContext, useContext } from "react";
import type { PolicyGraphStore } from "../store";

export const StoreContext = createContext<PolicyGraphStore | null>(null);

export function usePolicyGraphStore(): PolicyGraphStore {
  const store = useContext(StoreContext);
  if (!store) {
    throw new Error("usePolicyGraphStore must be called inside <StoreProvider>");
  }
  return store;
}
