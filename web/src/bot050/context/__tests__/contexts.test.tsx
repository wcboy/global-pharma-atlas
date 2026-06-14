import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../ApiContext";
import { useApiClient } from "../apiContextValue";
import { useStore } from "zustand";
import { StoreProvider } from "../StoreContext";
import { usePolicyGraphStore } from "../policyGraphStoreContext";
import { ApiClient as ApiClient2 } from "../../api"; // alias to avoid name shadow

function ClientProbe() {
  const client = useApiClient();
  return <div data-testid="probe">{client instanceof ApiClient ? "yes" : "no"}</div>;
}

describe("ApiProvider / useApiClient", () => {
  it("supplies the configured client to descendants", () => {
    const client = new ApiClient({ baseUrl: "http://localhost:8050" });
    render(
      <ApiProvider client={client}>
        <ClientProbe />
      </ApiProvider>,
    );
    expect(screen.getByTestId("probe")).toHaveTextContent("yes");
  });

  it("throws when used outside ApiProvider", () => {
    // React swallows the throw + logs to console; suppress and assert via a wrapper.
    const ErrorProbe = () => {
      try {
        useApiClient();
        return <div>no-throw</div>;
      } catch (err) {
        return <div data-testid="err">{String(err)}</div>;
      }
    };
    render(<ErrorProbe />);
    expect(screen.getByTestId("err").textContent).toContain("ApiProvider");
  });
});

function StoreProbe() {
  const store = usePolicyGraphStore();
  const sceneCount = useStore(store, (s) => s.scenes.length);
  return <div data-testid="store-probe">scenes:{sceneCount}</div>;
}

describe("StoreProvider / usePolicyGraphStore", () => {
  it("supplies a store to descendants", () => {
    const client = new ApiClient2({ baseUrl: "http://localhost:8050" });
    render(
      <ApiProvider client={client}>
        <StoreProvider>
          <StoreProbe />
        </StoreProvider>
      </ApiProvider>,
    );
    expect(screen.getByTestId("store-probe")).toHaveTextContent("scenes:0");
  });

  it("throws when usePolicyGraphStore is called without StoreProvider", () => {
    const ErrorProbe = () => {
      try {
        usePolicyGraphStore();
        return <div>no-throw</div>;
      } catch (err) {
        return <div data-testid="store-err">{String(err)}</div>;
      }
    };
    render(<ErrorProbe />);
    expect(screen.getByTestId("store-err").textContent).toContain("StoreProvider");
  });
});
