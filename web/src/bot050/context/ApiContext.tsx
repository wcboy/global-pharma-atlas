import type { ReactNode } from "react";
import type { ApiClient } from "../api";
import { ApiContext } from "./apiContextValue";

export interface ApiProviderProps {
  client: ApiClient;
  children: ReactNode;
}

export function ApiProvider({ client, children }: ApiProviderProps) {
  return <ApiContext.Provider value={client}>{children}</ApiContext.Provider>;
}
