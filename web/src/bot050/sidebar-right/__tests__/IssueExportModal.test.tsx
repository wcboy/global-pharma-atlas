import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import type { Issue } from "../../store";
import { IssueExportModal } from "../IssueExportModal";

function issue(overrides: Partial<Issue> = {}): Issue {
  return {
    id: "iss_a",
    scene_id: "sc_1",
    label: "处方流转受阻",
    severity: "high",
    status: "open",
    description: null,
    anchored_entity_ids: [],
    anchored_relation_ids: [],
    source_doc_ids: [],
    source_refs: [],
    resolution_notes: null,
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    solutions: [],
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
    ...overrides,
  } as Issue;
}

const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

beforeEach(() => {
  mockFetch.mockReset();
});
afterEach(() => {
  vi.restoreAllMocks();
});

function renderModal(opts: {
  issues: Issue[];
  onClose?: () => void;
  triggerDownload?: (blob: Blob, filename: string) => void;
}) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  const onClose = opts.onClose ?? vi.fn();
  return {
    onClose,
    ...render(
      <ApiProvider client={client}>
        <StoreProvider>
          <IssueExportModal
            sceneId="sc_1"
            issues={opts.issues}
            onClose={onClose}
            triggerDownload={opts.triggerDownload}
          />
        </StoreProvider>
      </ApiProvider>,
    ),
  };
}

function blobResponse(body: string, headers: Record<string, string>): Response {
  return new Response(body, { status: 200, headers });
}

describe("IssueExportModal", () => {
  it("defaults to docx + all-issues and exports the whole scene", async () => {
    mockFetch.mockResolvedValueOnce(
      blobResponse("FAKE-DOCX", {
        "content-type":
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "content-disposition":
          "attachment; filename=\"issues-sc_1-20260502.docx\"; filename*=UTF-8''%E5%9C%BA%E6%99%AF.docx",
      }),
    );
    const trigger = vi.fn();
    const { onClose } = renderModal({
      issues: [issue()],
      triggerDownload: trigger,
    });

    fireEvent.click(screen.getByRole("button", { name: /导出并下载/ }));

    await waitFor(() => expect(trigger).toHaveBeenCalledTimes(1));
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("/api/issues/export?");
    expect(url).toContain("scene_id=sc_1");
    expect(url).toContain("format=docx");
    expect(url).not.toContain("issue_ids=");

    // RFC 5987 filename* takes precedence over plain filename
    const [, filename] = trigger.mock.calls[0];
    expect(filename).toBe("场景.docx");
    expect(onClose).toHaveBeenCalled();
  });

  it("sends issue_ids when scope=select with checked issues", async () => {
    mockFetch.mockResolvedValueOnce(
      blobResponse("a,b,c", {
        "content-type": "text/csv; charset=utf-8",
        "content-disposition": 'attachment; filename="issues.csv"',
      }),
    );
    const trigger = vi.fn();
    renderModal({
      issues: [issue(), issue({ id: "iss_b", label: "支付端拒赔", severity: "medium" })],
      triggerDownload: trigger,
    });

    fireEvent.click(screen.getByLabelText(/CSV/));
    fireEvent.click(screen.getByLabelText(/选择问题/));
    // Select only the second issue
    fireEvent.click(screen.getByLabelText(/支付端拒赔/));

    fireEvent.click(screen.getByRole("button", { name: /导出并下载/ }));

    await waitFor(() => expect(trigger).toHaveBeenCalledTimes(1));
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("format=csv");
    expect(url).toContain("issue_ids=iss_b");
  });

  it("exports offline interactive scene snapshot html with the selected layout", async () => {
    mockFetch.mockResolvedValueOnce(
      blobResponse("<!doctype html>", {
        "content-type": "text/html; charset=utf-8",
        "content-disposition": "attachment; filename=scene.html",
      }),
    );
    const trigger = vi.fn();
    renderModal({
      issues: [issue()],
      triggerDownload: trigger,
    });

    fireEvent.click(screen.getByLabelText(/HTML 场景快照/));
    expect(screen.getByText(/离线交互/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/全量审阅版/));
    fireEvent.click(screen.getByRole("button", { name: /导出并下载/ }));

    await waitFor(() => expect(trigger).toHaveBeenCalledTimes(1));
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("/api/scenes/sc_1/export?");
    expect(url).toContain("format=html");
    expect(url).toContain("layout=detailed");
    expect(url).not.toContain("/api/issues/export");
  });

  it("export button is disabled when scope=select and nothing is checked", () => {
    renderModal({ issues: [issue()] });
    fireEvent.click(screen.getByLabelText(/选择问题/));
    expect(screen.getByRole("button", { name: /导出并下载/ })).toBeDisabled();
  });

  it("translates SOFFICE_UNAVAILABLE 503 into a Chinese remediation message", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error_code: "SOFFICE_UNAVAILABLE",
          message: "LibreOffice binary not found on PATH",
          details: {},
          request_id: "rid",
        }),
        { status: 503, headers: { "content-type": "application/json" } },
      ),
    );
    const trigger = vi.fn();
    const { onClose } = renderModal({
      issues: [issue()],
      triggerDownload: trigger,
    });
    fireEvent.click(screen.getByRole("button", { name: /导出并下载/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("LibreOffice");
    expect(trigger).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("backdrop click closes modal but is suppressed while busy", async () => {
    // Long-pending fetch to keep the modal in busy state during the click test
    let resolve!: (value: Response) => void;
    mockFetch.mockReturnValueOnce(new Promise<Response>((r) => (resolve = r)));
    const { onClose } = renderModal({ issues: [issue()] });

    const dialog = screen.getByRole("dialog");
    // Backdrop click before busy → closes
    fireEvent.click(dialog);
    expect(onClose).toHaveBeenCalledTimes(1);

    // Trigger export → busy
    fireEvent.click(screen.getByRole("button", { name: /导出并下载/ }));
    fireEvent.click(dialog); // should be ignored while busy
    expect(onClose).toHaveBeenCalledTimes(1);

    // Cleanup pending promise so React can settle
    resolve(
      blobResponse("x", {
        "content-type": "text/csv",
        "content-disposition": "attachment; filename=x.csv",
      }),
    );
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(2));
  });
});
