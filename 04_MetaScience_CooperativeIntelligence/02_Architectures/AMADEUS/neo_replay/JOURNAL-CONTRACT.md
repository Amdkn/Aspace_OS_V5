# Néo replay: boundary with the existing V5 journal

Evidence reviewed at master `2b79274eeeb4169b65003ab1e15dfc778872e887`: [Fiber Host Journal](../../../../01_Forkable/FKB00_Runtime/00_A0_Core/aspace-fiber-host/src/journal.ts), [recovery tests](../../../../01_Forkable/FKB00_Runtime/00_A0_Core/aspace-fiber-host/tests/recovery.spec.ts), and [Factory receipt schema](../../../../02_Factory/schemas/receipt.schema.json). This is a mapping for a future read-only adapter, not an active integration.

**Keep the existing Fiber Host journal as the execution record.** Néo's test event format is a projection, not a second journal of record. The Factory receipt is a separate result, not evidence that the external destination changed.

| Fiber Host observation | Néo projection | Fail-closed condition |
| --- | --- | --- |
| `invoke-start` | Candidate `start` for this request | Missing request/fiber identity or conflicting payload identity: quarantine the projection. |
| `invoke-complete` | Candidate `record` for a matched `start` | Completion never implies `accept`; an error or uncertain effect stays unresolved. |
| No matching completion, or `crash-recovery` | Open or uncertain | No new execution or implicit success. Resolve against the external destination first. |
| `rollback` or lease events | Context only | No automatic retry, and compensation must not be read as successful delivery. |
| Independent acceptance tied to the same request and exact observed result | Candidate `accept` | Factory verdict, process exit status, or an unverified digest alone is insufficient. |

The current Fiber Host reader skips malformed JSON lines and exposes no cryptographic ancestry for the sequence. An adapter seeking a proof must read only a separately authorized snapshot, identify gaps or conflicting IDs and reject ambiguous input rather than silently projecting it. Where the writer is active, a torn final line is a reason to retry a read later, not to drop earlier corruption. Do not interpret a lease token as an event identity or import it into a projection.

**First integration test:** use a synthetic snapshot only. One complete request stays `verifying` until a separately pinned acceptance is supplied; one interrupted request remains open; gaps or an interior malformed line block the projection. No production journal writes or dispatch.
