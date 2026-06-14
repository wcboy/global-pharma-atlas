import { useEffect, useMemo } from "react";
import "./styles.css";
import { ApiClient } from "./api";
import { configureApiRuntime, DEFAULT_BOT050_API_BASE } from "./api/runtime";
import { SessionControlProvider } from "./auth/sessionContext";
import { DeleteConfirmProvider } from "./components/DeleteConfirmBridge";
import { Layout } from "./components/Layout";
import { ApiProvider } from "./context/ApiContext";
import { StoreProvider } from "./context/StoreContext";
import { usePolicyGraphStore } from "./context/policyGraphStoreContext";

export interface PolicyGraphPanelProps {
  /** Base URL for the BOT050 backend API (e.g., "http://127.0.0.1:8050"). */
  apiBaseUrl?: string;
  /** JWT from POST /api/auth/login when multi-user mode is enabled. */
  accessToken?: string | null;
  /** Clears persisted session and returns user to the login gate (set from shell). */
  onSignOut?: () => void;
}

function PolicyGraphBootstrapper() {
  const store = usePolicyGraphStore();

  useEffect(() => {
    void store.getState().loadScenes();
  }, [store]);

  return null;
}

/**
 * Top-level component for the BOT050 policy graph panel.
 *
 * Composes:
 *   - ApiProvider (supplies ApiClient bound to apiBaseUrl)
 *   - StoreProvider (creates Zustand store closing over the client)
 *   - Layout (3-column placeholder shell)
 *
 * Canvas internals + interactive flows arrive in M7-M9.
 */
export function PolicyGraphPanel({
  apiBaseUrl = DEFAULT_BOT050_API_BASE,
  accessToken = null,
  onSignOut,
}: PolicyGraphPanelProps) {
  // Sec-3: when the backend gates /api/* on a bearer token, clients
  // pass it via the VITE_BOT050_API_TOKEN env var at build time. The
  // header is omitted when the env var is unset, preserving the local
  // single-user no-auth flow. Multi-user mode uses `accessToken` instead.
  const client = useMemo(() => {
    const viteToken = (import.meta as { env?: Record<string, string | undefined> }).env
      ?.VITE_BOT050_API_TOKEN;
    const bearer =
      typeof accessToken === "string" && accessToken.length > 0 ? accessToken : viteToken ?? null;
    configureApiRuntime({
      baseUrl: apiBaseUrl,
      getBearer: () => bearer ?? null,
    });
    return new ApiClient({
      baseUrl: apiBaseUrl,
      defaultHeaders: bearer ? { Authorization: `Bearer ${bearer}` } : undefined,
    });
  }, [accessToken, apiBaseUrl]);
  // Container-locked outer shell: h-full + relative inherit sizing from
  // whichever parent the host gives us (viewport in standalone mode, a
  // chrome-trimmed flex slot when embedded inside BOT003). overflow-hidden
  // prevents wheel-scroll on a sidebar from chaining up to the document and
  // growing the page taller than the slot (which would push the canvas/
  // toolbar out of view). `relative` is the positioning context for
  // Layout.tsx's `absolute`-positioned editing toolbar / IssuesPanel /
  // IssuePreview — see Layout.tsx for the rationale.
  return (
    <div className="bot050-root relative h-full w-full overflow-hidden">
      <ApiProvider client={client}>
        <SessionControlProvider value={{ signOut: onSignOut }}>
          <StoreProvider>
            <DeleteConfirmProvider>
              <PolicyGraphBootstrapper />
              <Layout />
            </DeleteConfirmProvider>
          </StoreProvider>
        </SessionControlProvider>
      </ApiProvider>
    </div>
  );
}
