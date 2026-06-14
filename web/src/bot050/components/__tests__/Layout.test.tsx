import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { DeleteConfirmProvider } from "../DeleteConfirmBridge";
import { Layout } from "../Layout";

function renderLayout() {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <Layout />
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("Layout", () => {
  /** React Flow path: default prod engine is Sigma (lazy WebGL); layout tests assert RF DOM. */
  beforeEach(() => {
    vi.stubEnv("VITE_CANVAS_ENGINE", "xyflow");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("renders three named regions: left, canvas, right", () => {
    renderLayout();
    expect(screen.getByRole("complementary", { name: /left sidebar/i })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /canvas/i })).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: /right sidebar/i })).toBeInTheDocument();
  });

  it("mounts the M7 React Flow canvas empty state", () => {
    renderLayout();
    expect(screen.getByText(/Select or create a scene with relations/i)).toBeInTheDocument();
  });
});
