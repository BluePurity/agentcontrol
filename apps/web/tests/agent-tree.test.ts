import { describe, expect, it } from "vitest";
import { buildAgentTree } from "@/lib/agent-tree";

const a = (id: string) => ({ id, agent_path: id });

describe("buildAgentTree", () => {
  it("nests configured sub-agents and lists runtime handoffs separately", () => {
    const tree = buildAgentTree(
      [a("root"), a("root/billing"), a("root/support"), a("refunds")],
      [
        { parent_agent_id: "root", child_agent_id: "root/billing", relation_type: "configured_sub_agent" },
        { parent_agent_id: "root", child_agent_id: "root/support", relation_type: "configured_sub_agent" },
        { parent_agent_id: "root/support", child_agent_id: "refunds", relation_type: "runtime_handoff" },
      ],
    );
    expect(tree.map((n) => n.agent.id)).toEqual(["refunds", "root"]);
    const root = tree[1];
    expect(root.children.map((n) => n.agent.id)).toEqual(["root/billing", "root/support"]);
    expect(root.children[1].handoffs.map((x) => x.id)).toEqual(["refunds"]);
  });

  it("does not loop on configured cycles", () => {
    const tree = buildAgentTree(
      [a("x"), a("y")],
      [
        { parent_agent_id: "x", child_agent_id: "y", relation_type: "configured_sub_agent" },
        { parent_agent_id: "y", child_agent_id: "x", relation_type: "configured_sub_agent" },
      ],
    );
    expect(tree.length).toBeGreaterThan(0);
    expect(tree[0].children[0].children).toEqual([]);
  });
});
