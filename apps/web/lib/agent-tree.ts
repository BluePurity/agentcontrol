/** Agent hierarchy from registry relationships. Pure; used by the Agents tree view. */

export interface TreeAgent {
  id: string;
  agent_path: string;
}

export interface TreeRelationship {
  parent_agent_id: string;
  child_agent_id: string;
  relation_type: string;
}

export interface AgentNode<A extends TreeAgent> {
  agent: A;
  /** configured sub-agents (solid edges) */
  children: AgentNode<A>[];
  /** runtime handoffs observed from this agent (dashed edges, not recursed) */
  handoffs: A[];
}

export function buildAgentTree<A extends TreeAgent>(agents: readonly A[], rels: readonly TreeRelationship[]): AgentNode<A>[] {
  const byId = new Map(agents.map((a) => [a.id, a]));
  const configured = new Map<string, string[]>();
  const handoffs = new Map<string, string[]>();
  const hasConfiguredParent = new Set<string>();

  for (const r of rels) {
    if (!byId.has(r.parent_agent_id) || !byId.has(r.child_agent_id) || r.parent_agent_id === r.child_agent_id) continue;
    const target = r.relation_type === "configured_sub_agent" ? configured : handoffs;
    const list = target.get(r.parent_agent_id) ?? [];
    if (!list.includes(r.child_agent_id)) list.push(r.child_agent_id);
    target.set(r.parent_agent_id, list);
    if (r.relation_type === "configured_sub_agent") hasConfiguredParent.add(r.child_agent_id);
  }

  const byPath = (a: A, b: A) => a.agent_path.localeCompare(b.agent_path);
  const placed = new Set<string>();

  const build = (a: A, ancestors: Set<string>): AgentNode<A> => {
    placed.add(a.id);
    const next = new Set(ancestors).add(a.id);
    const kids = (configured.get(a.id) ?? [])
      .map((id) => byId.get(id)!)
      .filter((c) => !next.has(c.id))
      .sort(byPath);
    return {
      agent: a,
      children: kids.map((c) => build(c, next)),
      handoffs: (handoffs.get(a.id) ?? []).map((id) => byId.get(id)!).sort(byPath),
    };
  };

  const roots = agents.filter((a) => !hasConfiguredParent.has(a.id)).sort(byPath).map((a) => build(a, new Set()));
  // Agents only reachable through a configured cycle: surface them as roots.
  for (const a of [...agents].sort(byPath)) if (!placed.has(a.id)) roots.push(build(a, new Set()));
  return roots;
}
