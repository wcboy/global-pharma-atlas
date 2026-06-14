import { useMemo, type ReactNode } from "react";
import { createPolicyGraphStore } from "../store";
import { useApiClient } from "./apiContextValue";
import { StoreContext } from "./policyGraphStoreContext";

export interface StoreProviderProps {
  children: ReactNode;
}

export function StoreProvider({ children }: StoreProviderProps) {
  const client = useApiClient();
  const store = useMemo(() => createPolicyGraphStore(client), [client]);
  return <StoreContext.Provider value={store}>{children}</StoreContext.Provider>;
}
