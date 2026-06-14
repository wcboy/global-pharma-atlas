import { createContext, useContext } from "react";

export interface SessionControl {
  signOut?: () => void;
}

export const SessionControlContext = createContext<SessionControl>({});

export function useSessionControl(): SessionControl {
  return useContext(SessionControlContext);
}
