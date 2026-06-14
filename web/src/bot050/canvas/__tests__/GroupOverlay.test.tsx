import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Group } from "../../store";
import { GroupOverlay } from "../GroupOverlay";

const group = {
  id: "grp_a",
  label: "Payment chain",
  member_node_ids: ["ent_a", "ent_b"],
  scene_ids: ["sc_1"],
  description: null,
  semantic_type: "process",
  source_refs: [],
  created_via: "manual",
  schema_version: 1,
  attributes: {},
  tags: [],
  extra: {},
  created_at: "2026-04-26T00:00:00Z",
  updated_at: "2026-04-26T00:00:00Z",
} as Group;

describe("GroupOverlay", () => {
  it("renders the group label and absolute bounds", () => {
    render(
      <GroupOverlay
        overlay={{ group, x: 10, y: 20, width: 300, height: 120, memberCount: 2 }}
      />,
    );

    const overlay = screen.getByLabelText("Group: Payment chain");
    expect(overlay).toHaveStyle({ left: "10px", top: "20px", width: "300px", height: "120px" });
    expect(screen.getByText("Payment chain")).toBeInTheDocument();
  });
});
