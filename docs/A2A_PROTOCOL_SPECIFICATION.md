# TestForge Agent2Agent protocol specification

TestForge uses **Agent2Agent (A2A) v0.3.0** for interoperable, cross-process
agent discovery and task exchange. It also retains an internal message bus for
fast, typed coordination within a single hardening workflow. These are
deliberately distinct mechanisms, not competing implementations.

## Two Complementary Communication Layers

### Layer 1: Official A2A Wire Protocol

The public protocol is implemented in `testforge/a2a_protocol.py` and exposed
through the server's Agent Card endpoints: `/.well-known/agent-card.json`,
`/.well-known/agent.json`, and `/api/a2a/card`. The card declares TestForge's
identity, supported skills, transport details, and authentication expectations
so another A2A-capable system can discover it without knowing its internal
Python layout.

Requests use JSON-RPC-compatible envelopes and carry a stable task or
correlation identifier. A remote caller can request capabilities such as test
generation, mutant evaluation, critic review, or a final hardening summary.
The server validates payloads before they enter the workflow and returns a
structured success, failure, or progress response.

### Layer 2: In-Process FIPA Performative Bus

`testforge/a2a.py` provides the local coordination layer. It uses typed
**FIPA-ACL Envelopes** and performatives such as `REQUEST`, `INFORM`, `AGREE`,
`REFUSE`, and `FAILURE`. These envelopes are optimized for agents participating
in the same orchestrated job: the planner, generator, execution agent, critic,
reflection agent, and supervisor.

This layer is not advertised as the external A2A standard. It records sender,
recipient, correlation ID, payload, and trace context while keeping execution
inside the process boundary. The separation prevents UI labels and external
integrations from confusing a local performative with an official A2A wire
message.

### Layer 3: Distributed Cross-Process A2A Architecture

`testforge/a2a_distributed.py` extends the communication model across worker
processes. It supplies worker registration, capability routing, health-aware
fallback, and safe failure reporting. If a distributed worker is unavailable,
the supervisor keeps the lifecycle explicit and either routes work to an
eligible local handler or returns a terminal failure state; it never claims a
completed mutation result that was not evaluated.

## Lifecycle and observability

Each hardening task moves through created, queued, running, completed, failed,
cancelled, or timed-out lifecycle states. A2A messages preserve the job and
workflow IDs used by the blackboard, checkpoints, WebSocket telemetry, and
audit trail. A terminal status therefore means the same thing in the API,
frontend, and distributed worker path.

The protocol implementation favors explicit degradation: unavailable workers,
invalid messages, missing capabilities, and timeouts produce typed errors with
actionable reasons. The public Agent Card is discovery metadata only; source
code execution remains confined to TestForge's sandbox and its existing
security guardrails.

## Source map

- `testforge/a2a_protocol.py` — official A2A Agent Card schemas and helpers.
- `testforge/a2a.py` — local FIPA-style envelopes and message broker.
- `testforge/a2a_distributed.py` — worker registry, routing, and fallback.
- `server.py` — discovery endpoints and HTTP integration.
