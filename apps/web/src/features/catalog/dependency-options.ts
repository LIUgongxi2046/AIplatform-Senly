import type { ValidateFunction } from "ajv";
import type { ToolingResourceIdentity } from "@senly/contracts/capabilities";
import type { CatalogDependencies } from "@senly/contracts/catalog";
import type { ViewContext } from "../../app/context";
import type { ApiClient } from "../../lib/api";
import { validator } from "../../lib/schema";
import { listSkills } from "../assets/api";
import { listDocuments } from "../knowledge/api";
import { readAll, scopeAllows } from "./api";

type ToolCandidate = {
  tool_id: string;
  resource_identity: ToolingResourceIdentity;
  mode: string;
  status: string;
  name: string;
  resource_scope: string;
  credential_ref: string;
};

const toolIdentity = validator<ToolingResourceIdentity>(
  "urn:senly:lld:capabilities:1.0.0",
  "ToolingResourceIdentity",
);

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const toolCandidates = ((value: unknown): value is { items: ToolCandidate[] } =>
  object(value) &&
  Array.isArray(value.items) &&
  value.items.every(
    (item: unknown) =>
      object(item) &&
      toolIdentity(item.resource_identity) &&
      typeof item.tool_id === "string" &&
      typeof item.mode === "string" &&
      typeof item.status === "string" &&
      typeof item.name === "string" &&
      typeof item.resource_scope === "string" &&
      typeof item.credential_ref === "string",
  )) as ValidateFunction<{ items: ToolCandidate[] }>;

export interface DependencyChoice {
  binding: CatalogDependencies[number];
  name: string;
  scope: string;
}

export interface ReadToolChoice extends DependencyChoice {
  toolId: string;
  credential: string;
}

interface KnowledgeChoice extends DependencyChoice {
  published: boolean;
}

export async function loadDependencyOptions(
  api: ApiClient,
  context: ViewContext,
  signal: AbortSignal,
) {
  const session = await api.session(signal);
  const can = (action: string, resource = context.organization_id) =>
    scopeAllows(session, context, resource, action);
  const [skills, knowledge, tools] = await Promise.all([
    can("skill.read")
      ? listSkills(api, { limit: 100 }, signal).then((page) => page.items)
      : [],
    can("knowledge.read")
      ? readAll((query) =>
          listDocuments(api, signal, {
            scope: "ENTERPRISE",
            cursor: new URLSearchParams(query).get("cursor"),
            limit: 100,
          }),
        )
      : [],
    can("tool.read")
      ? api
          .read("/api/v1/tooling/tools", toolCandidates, signal)
          .then((page) => page.items)
      : [],
  ]);
  return {
    skills: skills
      .filter(
        (skill) =>
          can("skill.read", skill.skill_id) && skill.status !== "Disabled",
      )
      .map(
        (skill): DependencyChoice => ({
          binding: { resource_id: skill.skill_id, version: skill.revision },
          name: skill.name,
          scope: skill.definition.allowed_roles.join("，"),
        }),
      ),
    knowledge: knowledge
      .filter(
        (doc) =>
          !["Revoked", "Deleted", "Rejected", "Failed"].includes(doc.status),
      )
      .map(
        (doc): KnowledgeChoice => ({
          binding: {
            resource_id: doc.doc_id,
            version: doc.published_version ?? doc.doc_version,
          },
          name: doc.title,
          scope: doc.department_label,
          published:
            doc.status === "Published" && doc.published_version !== null,
        }),
      ),
    tools: tools
      .filter((tool) => tool.mode === "Read" && tool.status !== "Disabled")
      .map(
        (tool): ReadToolChoice => ({
          binding: {
            resource_id: tool.resource_identity.resource_id,
            version: tool.resource_identity.resource_revision,
          },
          name: tool.name,
          scope: tool.resource_scope,
          toolId: tool.tool_id,
          credential: tool.credential_ref,
        }),
      ),
  };
}

export type DependencyOptions = Awaited<
  ReturnType<typeof loadDependencyOptions>
>;
