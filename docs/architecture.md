# Architecture notes

## Components

| Component | Responsibility | Boundary |
|---|---|---|
| Coordinator agent | Splits work, assigns file ownership and base commit, routes handoffs | Never performs gated actions itself |
| Domain agents (builder, reviewer, etc.) | Do reversible work in their lane | Must go through a tool server for side effects |
| MCP tool server | Typed tool registry, input validation, policy check before any side effect | Holds credentials; agents do not |
| Approval gate | Classifies actions by risk, matches direct owner approvals to exact targets | Fails closed on unknown actions |
| Audit log | Append-only record of every decision | Read by humans for review |

## Risk classes

| Class | Examples | Behaviour |
|---|---|---|
| `READ` | repo status, listing | Always allowed |
| `REVERSIBLE` | branch, commit, draft PR | Allowed, logged |
| `GATED` | merge, deploy, external message, delete, spend, publish | Requires direct owner approval for the exact target |
| `FORBIDDEN` | force-push, hard reset of shared history | Never automated |

## Handoff contract

* Signature: `v1=` + hex HMAC-SHA256 of `"{timestamp}.{nonce}.{canonical_json(body)}"`.
* Freshness: reject if `|now - timestamp| > 300s`.
* Single use: reject nonces seen inside the window. The reference uses an in-memory set; production should use a shared store (for example Redis `SET key NX EX 300`).
* Constant-time comparison with `hmac.compare_digest`.
* Canonical JSON (sorted keys, compact separators) so sender and receiver sign identical bytes.

## Trade-offs

* **Shared secret HMAC vs. asymmetric signatures.** HMAC is simple and fast for a small, trusted agent mesh. If agents span trust domains, switch to per-agent Ed25519 keys so a compromised receiver cannot forge messages.
* **Gate inside the tool server vs. inside each agent.** Putting the gate next to the credentials means a misbehaving agent cannot skip it. The cost is that the tool server must know the policy catalogue.
* **Fail closed.** New tools are blocked until classified. This slows adoption slightly but avoids silent privilege creep.
* **Target-specific approvals.** "Merge PR 12" does not authorize "merge PR 13". Approvals can also carry an expected head commit so the approved code is the code that ships.

## Reliability

* Tool calls return structured errors (`isError: true`) rather than raising, so the calling agent can record the blocker and hand off.
* Agents that are blocked for a bounded time (for example 15 minutes, or after a single authentication failure) write the blocker into the task tracker and hand off instead of retrying in a loop.
* Multi-agent jobs assign file ownership and a base commit before building, so parallel agents produce non-overlapping draft PRs.

## Security

* Credentials live in a secret manager and are injected at runtime into the tool server only.
* No secrets in prompts, commits, logs, or audit entries.
* Secret scanning (for example gitleaks) runs before every push.
