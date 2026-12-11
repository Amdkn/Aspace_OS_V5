# Néo — deterministic replay (ADR-007 prototype)

One offline stream, one mission. A synthetic lifecycle is replayed from
serialized receipts. The replay is deterministic and read-only: it rejects
divergent or conflicting receipts, prevents closure without caller-approved
evidence, and supports a caller-pinned head to detect truncation.

Run from this directory: `python -m unittest -v test_replay`.

This is not a worker, an authorization service, or an SSM implementation.
It neither produces nor independently verifies real-world proof. It assumes
an independently obtained evidence allowlist and head pin when those checks
are applicable. It does not write a durable journal, send messages, dispatch
agents, or execute the actions it models.
