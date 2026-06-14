/**
 * Cite-2 — CitationButton + CitationPopover wiring tests.
 *
 * The popover queries the policy-graph store for `attachments` so it
 * can render the source filename. We seed a tiny store with one
 * attachment row and assert:
 *   - badge hidden when citations.length === 0
 *   - clicking the badge opens a popover with one card per citation
 *   - the resolved attachment filename shows up in the card heading
 */

import { useEffect } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Attachment, Citation } from "../../store";
import { CitationButton } from "../CitationButton";

function attachment(id: string, filename: string): Attachment {
  return {
    id,
    scene_id: "sc_1",
    filename,
    mime_type: "text/plain",
    size_bytes: 42,
    sha256: "deadbeef",
    uploaded_at: "2026-04-28T00:00:00Z",
  };
}

function citation(doc_id: string, snippet: string, note?: string): Citation {
  return { doc_id, snippet, ...(note ? { note } : {}) };
}

function SeedStore({ attachments }: { attachments: Attachment[] }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    store.setState({
      activeSceneId: "sc_1",
      attachments: new Map(attachments.map((a) => [a.id, a])),
    });
  }, [attachments, store]);
  return null;
}

function renderWithStore(ui: React.ReactNode, attachments: Attachment[] = []) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <SeedStore attachments={attachments} />
        {ui}
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("CitationButton", () => {
  it("renders nothing when there are no citations", () => {
    const { container } = renderWithStore(<CitationButton citations={[]} />);
    // The component returns null in the empty case; the root container
    // should therefore be empty (only the seeder's React fragment, which
    // renders nothing visible).
    expect(container.querySelector("button")).toBeNull();
  });

  it("opens the popover with one card per citation when clicked", async () => {
    const user = userEvent.setup();
    const citations = [
      citation("att_a", "财政部 2024 年补贴 12 亿"),
      citation("att_a", "受益人口 87 万", "需复核"),
    ];
    renderWithStore(<CitationButton citations={citations} />, [
      attachment("att_a", "保障方案.txt"),
    ]);

    // Popover starts closed.
    expect(screen.queryByRole("dialog", { name: /原文引用列表/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: /引用原文|查看.*原文引用/ }));

    const dialog = await screen.findByRole("dialog", { name: /原文引用列表/ });
    // List should show one item per citation.
    const items = within(dialog).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    // Source filename resolved via attachments map.
    expect(within(dialog).getAllByText("保障方案.txt")).toHaveLength(2);
    // Snippet preview rendered.
    expect(
      within(dialog).getByText(/财政部 2024 年补贴 12 亿/),
    ).toBeInTheDocument();
    // Note rendered when present.
    expect(within(dialog).getByText(/备注：需复核/)).toBeInTheDocument();
  });

  it("falls back to a doc-id stub when the attachment is unknown", async () => {
    const user = userEvent.setup();
    const citations = [citation("att_missing", "残留引用")];
    renderWithStore(<CitationButton citations={citations} />);

    await user.click(screen.getByRole("button", { name: /引用原文|查看.*原文引用/ }));

    const dialog = await screen.findByRole("dialog", { name: /原文引用列表/ });
    expect(within(dialog).getByText(/附件 att_miss/)).toBeInTheDocument();
    // The "expand" button is disabled when the attachment is unavailable.
    expect(
      within(dialog).getByRole("button", { name: /源附件不可用/ }),
    ).toBeDisabled();
  });

  it("shows the badge count", () => {
    renderWithStore(
      <CitationButton
        citations={[
          citation("att_a", "a"),
          citation("att_a", "b"),
          citation("att_a", "c"),
        ]}
      />,
      [attachment("att_a", "f.txt")],
    );
    expect(screen.getByRole("button")).toHaveTextContent("3");
  });
});
