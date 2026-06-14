import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "./api";
import { PolicyGraphPanel } from "./PolicyGraphPanel";

function mockListScenes() {
  return vi.spyOn(ApiClient.prototype, "listScenes").mockResolvedValue([] as never);
}

beforeEach(() => {
  vi.stubEnv("VITE_CANVAS_ENGINE", "xyflow");
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
});

describe("PolicyGraphPanel", () => {
  it("renders the 3-column layout shell", () => {
    mockListScenes();
    render(<PolicyGraphPanel apiBaseUrl="http://localhost:8050" />);
    expect(screen.getByRole("complementary", { name: /left sidebar/i })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: /canvas/i })).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: /right sidebar/i })).toBeInTheDocument();
  });

  it("uses the default apiBaseUrl and mounts the M7 canvas", () => {
    mockListScenes();
    render(<PolicyGraphPanel />);
    expect(screen.getByText(/Select or create a scene with relations/i)).toBeInTheDocument();
  });

  it("loads scenes when mounted", async () => {
    const listScenes = mockListScenes();

    render(<PolicyGraphPanel apiBaseUrl="http://localhost:8050" />);

    await waitFor(() => {
      expect(listScenes).toHaveBeenCalled();
    });
  });
});
