import { isPolicyToolEntity as isPolicyToolEntityBase } from "../store/policyTools";
import type { Entity, Issue, Relation } from "../store/types";

export const NONE_POLICY_TOOL_SECTION_ID = "__none_policy_tool__";
export const NONE_POLICY_TOOL_LABEL = "无";
export const VIRTUAL_POLICY_TOOL_SECTION_PREFIX = "__policy_tool_label__:";

export interface PolicyToolIssueSection {
  id: string;
  label: string;
  policyTool: Entity | null;
  issues: Issue[];
  isUnmatched: boolean;
}

interface PolicyToolSectionRef {
  id: string;
  label: string;
  policyTool: Entity | null;
}

export function isPolicyToolEntity(entity: Entity): boolean {
  return isPolicyToolEntityBase(entity);
}

export function buildPolicyToolIssueSections(input: {
  entities: ReadonlyMap<string, Entity>;
  relations: ReadonlyMap<string, Relation>;
  issues: Issue[];
}): PolicyToolIssueSection[] {
  const policyTools = Array.from(input.entities.values()).filter(isPolicyToolEntity);
  const sections = policyTools.map((tool): PolicyToolIssueSection => ({
    id: tool.id,
    label: tool.label,
    policyTool: tool,
    issues: [],
    isUnmatched: false,
  }));
  const sectionById = new Map(sections.map((section) => [section.id, section]));
  const toolByLabel = new Map(policyTools.map((tool) => [tool.label, tool]));
  const unmatched: Issue[] = [];

  for (const issue of input.issues) {
    const refs = policyToolRefsForIssue(issue, input.entities, input.relations, toolByLabel);
    if (refs.length === 0) {
      unmatched.push(issue);
      continue;
    }
    for (const ref of refs) {
      let section = sectionById.get(ref.id);
      if (!section) {
        section = {
          id: ref.id,
          label: ref.label,
          policyTool: ref.policyTool,
          issues: [],
          isUnmatched: false,
        };
        sections.push(section);
        sectionById.set(ref.id, section);
      }
      section.issues.push(issue);
    }
  }

  if (unmatched.length > 0) {
    sections.push({
      id: NONE_POLICY_TOOL_SECTION_ID,
      label: NONE_POLICY_TOOL_LABEL,
      policyTool: null,
      issues: unmatched,
      isUnmatched: true,
    });
  }

  return sections;
}

function policyToolRefsForIssue(
  issue: Issue,
  entities: ReadonlyMap<string, Entity>,
  relations: ReadonlyMap<string, Relation>,
  toolByLabel: ReadonlyMap<string, Entity>,
): PolicyToolSectionRef[] {
  const persisted = persistedPolicyToolRefsForIssue(issue, entities, toolByLabel);
  if (persisted !== null) return persisted;

  const fromRelations = new Map<string, PolicyToolSectionRef>();
  for (const relationId of issue.anchored_relation_ids) {
    const relation = relations.get(relationId);
    if (!relation) continue;
    addPolicyToolEntityRef(fromRelations, entities.get(relation.src_id));
    addPolicyToolEntityRef(fromRelations, entities.get(relation.dst_id));
  }
  if (fromRelations.size > 0) return Array.from(fromRelations.values());

  const fromEntities = new Map<string, PolicyToolSectionRef>();
  for (const entityId of issue.anchored_entity_ids) {
    addPolicyToolEntityRef(fromEntities, entities.get(entityId));
  }
  return Array.from(fromEntities.values());
}

function persistedPolicyToolRefsForIssue(
  issue: Issue,
  entities: ReadonlyMap<string, Entity>,
  toolByLabel: ReadonlyMap<string, Entity>,
): PolicyToolSectionRef[] | null {
  const values = stableStringList(issue.attributes?.policy_tools);
  if (values.length === 0) return null;
  const refs = new Map<string, PolicyToolSectionRef>();
  for (const value of values) {
    if (value === NONE_POLICY_TOOL_LABEL) continue;
    const entityById = entities.get(value);
    if (entityById) {
      if (isPolicyToolEntity(entityById)) {
        addPolicyToolEntityRef(refs, entityById);
      } else {
        const virtualRef = virtualPolicyToolLabelRef(entityById.label);
        refs.set(virtualRef.id, virtualRef);
      }
      continue;
    }
    const toolByExactLabel = toolByLabel.get(value);
    if (toolByExactLabel) {
      addPolicyToolEntityRef(refs, toolByExactLabel);
      continue;
    }
    const virtualRef = virtualPolicyToolLabelRef(value);
    refs.set(virtualRef.id, virtualRef);
  }
  return Array.from(refs.values());
}

function stableStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return Array.from(new Set(value.map((item) => String(item).trim()).filter(Boolean)));
}

function addPolicyToolEntityRef(out: Map<string, PolicyToolSectionRef>, entity: Entity | undefined): void {
  if (!entity) return;
  if (isPolicyToolEntity(entity)) out.set(entity.id, policyToolEntityRef(entity));
}

function policyToolEntityRef(entity: Entity): PolicyToolSectionRef {
  return {
    id: entity.id,
    label: entity.label,
    policyTool: entity,
  };
}

function virtualPolicyToolLabelRef(label: string): PolicyToolSectionRef {
  return {
    id: `${VIRTUAL_POLICY_TOOL_SECTION_PREFIX}${label}`,
    label,
    policyTool: null,
  };
}
