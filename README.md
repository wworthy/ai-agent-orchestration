# AI Agent Orchestration

Reference patterns for running a team of autonomous AI agents safely: tool servers that speak the Model Context Protocol (MCP), signed agent-to-agent handoffs, and an approval gate that keeps irreversible actions behind a named human owner.

> **Sanitized reference examples.** The code here is written for this repository to illustrate architecture and policy. It contains no proprietary source, client data, or credentials.

## Architecture

```mermaid
flowchart LR
    Owner([Human owner]) -->|direct approval| Gate
    subgraph Agents
        Coord[Coordinator agent]
        Build[Builder agent]
        Review[Reviewer agent]
    end
    Coord -->|signed handoff| Build
    Build -->|signed handoff| Review
    Build -->|tools/call| MCP[MCP tool server]
    Review -->|tools/call| MCP
    MCP --> Gate{Approval gate}
    Gate -->|read / reversible| Exec[Execute tool]
    Gate -->|gated, no approval| Stop[Stop at gate and queue for owner]
    Gate -->|forbidden| Deny[Deny]
    Exec --> Audit[(Audit log)]
    Stop --> Audit
    Deny --> Audit
```

## Design principles

1. **Fail closed.** Unknown actions are treated as gated, not allowed.
2. **Prepare up to the gate.** Agents do all reversible work (branch, commit, draft PR) and stop before merges, deploys, sends, deletes, spend, or publishing.
3. **Approval is attributable and specific.** An approval names the owner, the exact action, the exact target, and an auditable reference. A relayed "the owner said yes" from another agent does not count.
4. **Some actions are never automated.** Force-pushes and hard resets of shared history are forbidden outright.
5. **Signed, single-use handoffs.** Agent-to-agent calls are HMAC-signed over timestamp, nonce, and canonical body, with a replay window and nonce cache.
6. **Secrets stay out of code.** Signing keys are injected at runtime from a secret manager and are never logged or committed.

## Walkthrough: a gated merge

1. The coordinator sends the builder a signed handoff (`task_id`, `from_agent`, `to_agent`, `action`, `payload`).
2. The builder verifies the signature, freshness, and nonce, then creates a branch, commits, and opens a draft PR. All of these are `REVERSIBLE` and run immediately.
3. The builder calls the `merge_pull_request` tool. The MCP server checks the approval gate first; with no direct owner approval for that PR, the tool returns `isError: true` and the step is queued.
4. The owner approves that specific PR. The gate records the approval with its reference, and the merge proceeds. Every decision lands in the audit log.

## Directory map

```
src/
  mcp_server_reference.py   JSON-RPC 2.0 tool server skeleton (initialize, tools/list, tools/call)
  handoff_contract.py       HMAC-signed, replay-protected agent handoff envelope
  approval_gate.py          Risk catalogue, owner approvals, audit log, plan-until-gate helper
tests/
  test_orchestration.py     Unit tests for all three modules
docs/
  architecture.md           Trade-offs and security boundaries
```

## Quickstart

Requires Python 3.9+ and no third-party packages.

```bash
python3 -m unittest discover -s tests -t . -v
# or, if pytest is installed
python3 -m pytest -q

# talk to the reference tool server over stdio
printf '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n' | python3 -m src.mcp_server_reference
```

The stdio server is a teaching skeleton. For production MCP servers, use an official MCP SDK and keep the same gate-before-side-effect structure.

## Related showcase repositories

| Repository | Focus |
|---|---|
| [engineering-portfolio](https://github.com/wworthy/engineering-portfolio) | Hub: systems architecture and technical leadership |
| [ai-agent-orchestration](https://github.com/wworthy/ai-agent-orchestration) | Multi-agent systems and MCP |
| [cloud-infrastructure-lab](https://github.com/wworthy/cloud-infrastructure-lab) | AWS, Linux, Nginx and DevOps |
| [seo-engineering](https://github.com/wworthy/seo-engineering) | Programmatic SEO and data analytics |
| [wordpress-framework-showcase](https://github.com/wworthy/wordpress-framework-showcase) | CMS architecture and automation |
| [saas-architecture-showcase](https://github.com/wworthy/saas-architecture-showcase) | Multi-tenant applications and API integrations |

## License

MIT. See [LICENSE](LICENSE).
