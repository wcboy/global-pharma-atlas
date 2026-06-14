import { describe, expect, it } from "vitest";
import type { Entity, Issue, Relation } from "../../store/types";
import {
  buildPolicyToolIssueSections,
  isPolicyToolEntity,
} from "../policyToolIssues";

const ISO = "2026-01-01T00:00:00Z";

function entity(id: string, label: string, overrides: Partial<Entity> = {}): Entity {
  return {
    id,
    label,
    node_kind: "actor",
    actor_type: "government",
    description_short: null,
    aliases: [],
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    sub_entity_ids: [],
    secondary_actor_types: [],
    citations: [],
    schema_version: 1,
    created_at: ISO,
    updated_at: ISO,
    ...overrides,
  } as Entity;
}

function relation(id: string, srcId: string, dstId: string): Relation {
  return {
    id,
    src_id: srcId,
    dst_id: dstId,
    scene_ids: ["sc_1"],
    label: id,
    interaction_type: "policy_flow",
    direction: "directed",
    description_short: null,
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    schema_version: 1,
    created_at: ISO,
    updated_at: ISO,
  } as Relation;
}

function issue(
  id: string,
  label: string,
  anchoredRelationIds: string[],
  anchoredEntityIds: string[] = [],
): Issue {
  return {
    id,
    scene_id: "sc_1",
    label,
    severity: "medium",
    status: "open",
    description: null,
    anchored_entity_ids: anchoredEntityIds,
    anchored_relation_ids: anchoredRelationIds,
    source_doc_ids: [],
    resolution_notes: null,
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    solutions: [],
    schema_version: 1,
    created_at: ISO,
    updated_at: ISO,
  } as Issue;
}

describe("policyToolIssues", () => {
  it("recognizes instrument entities as policy tools", () => {
    expect(
      isPolicyToolEntity(entity("tool", "商保创新药目录", { node_kind: "instrument" })),
    ).toBe(true);
    expect(isPolicyToolEntity(entity("actor", "国家医保局"))).toBe(false);
  });

  it("builds one first-level section for every policy tool and groups unmatched issues under 无", () => {
    const entities = new Map([
      ["regulator", entity("regulator", "国家医保局")],
      ["company", entity("company", "口腔种植体企业")],
      ["tool_a", entity("tool_a", "口腔种植体系统集中带量采购", { node_kind: "instrument", actor_type: "other" })],
      ["tool_b", entity("tool_b", "医保基金飞行检查机制", { node_kind: "instrument", actor_type: "other" })],
    ]);
    const relations = new Map([
      ["rel_tool", relation("rel_tool", "regulator", "tool_a")],
      ["rel_actor", relation("rel_actor", "regulator", "company")],
    ]);
    const issues = [
      issue("issue_tool", "配送覆盖不足", ["rel_tool"]),
      issue("issue_none", "民营报量缺乏制约机制", ["rel_actor"]),
    ];

    const sections = buildPolicyToolIssueSections({ entities, relations, issues });

    expect(sections.map((section) => section.label)).toEqual([
      "口腔种植体系统集中带量采购",
      "医保基金飞行检查机制",
      "无",
    ]);
    expect(sections[0].issues.map((row) => row.id)).toEqual(["issue_tool"]);
    expect(sections[1].issues).toEqual([]);
    expect(sections[2].issues.map((row) => row.id)).toEqual(["issue_none"]);
  });

  it("uses persisted issue policy_tools from postprocessing before anchor fallback", () => {
    const entities = new Map([
      ["regulator", entity("regulator", "国家医保局")],
      ["company", entity("company", "口腔种植体企业")],
      ["tool_a", entity("tool_a", "口腔种植体系统集中带量采购", { node_kind: "instrument", actor_type: "other" })],
      ["tool_b", entity("tool_b", "医保基金飞行检查机制", { node_kind: "instrument", actor_type: "other" })],
    ]);
    const relations = new Map([
      ["rel_actor", relation("rel_actor", "regulator", "company")],
    ]);
    const classified = issue("issue_classified", "申诉机制不足", ["rel_actor"]);
    classified.attributes = { policy_tools: ["医保基金飞行检查机制"] };
    const none = issue("issue_none", "未匹配问题", ["rel_actor"]);
    none.attributes = { policy_tools: ["无"] };

    const sections = buildPolicyToolIssueSections({
      entities,
      relations,
      issues: [classified, none],
    });

    expect(sections[0].issues).toEqual([]);
    expect(sections[1].issues.map((row) => row.id)).toEqual(["issue_classified"]);
    expect(sections[2].label).toBe("无");
    expect(sections[2].issues.map((row) => row.id)).toEqual(["issue_none"]);
  });

  it("keeps persisted policy tool labels visible when matching instrument entities are not loaded", () => {
    const entities = new Map([
      ["regulator", entity("regulator", "国家医保局")],
      ["company", entity("company", "口腔种植体企业")],
    ]);
    const relations = new Map([
      ["rel_actor", relation("rel_actor", "regulator", "company")],
    ]);
    const basic = issue("issue_basic", "医保支付边界不清", ["rel_actor"]);
    basic.attributes = { policy_tools: ["基本医疗保险"] };
    const commercial = issue("issue_commercial", "商保目录衔接不足", ["rel_actor"]);
    commercial.attributes = { policy_tools: ["商业健康保险"] };

    const sections = buildPolicyToolIssueSections({
      entities,
      relations,
      issues: [basic, commercial],
    });

    expect(sections.map((section) => section.label)).toEqual(["基本医疗保险", "商业健康保险"]);
    expect(sections.map((section) => section.policyTool)).toEqual([null, null]);
    expect(sections.map((section) => section.isUnmatched)).toEqual([false, false]);
  });
});
