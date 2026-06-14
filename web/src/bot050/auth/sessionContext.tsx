import type { ReactNode } from "react";
import { SessionControlContext, type SessionControl } from "./sessionControl";

export type { SessionControl } from "./sessionControl";

export function SessionControlProvider({
  value,
  children,
}: {
  value: SessionControl;
  children: ReactNode;
}) {
  return <SessionControlContext.Provider value={value}>{children}</SessionControlContext.Provider>;
}
