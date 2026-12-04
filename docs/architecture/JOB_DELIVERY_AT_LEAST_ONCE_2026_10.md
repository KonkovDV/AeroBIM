<!-- claims-lint: allow-file reason="Job delivery honesty; at-least-once; Checkpoint GO; customer_go false" -->
---
title: "Analyze job delivery — at-least-once"
status: active
version: "1.1.0"
last_updated: "2026-12-04"
---

# Analyze jobs: at-least-once, not exactly-once

Production HTTP only publishes. `aerobim.worker` executes. The queue is one
Redis stream, `aerobim:analyze:stream`, read through the consumer group
`workers` (`backend/src/aerobim/infrastructure/adapters/redis_analyze_job_queue.py`).

| Step | Redis | Rule |
| --- | --- | --- |
| Publish | `SET payload NX`, `XADD`, `SADD live` in one WATCH/MULTI transaction | One live delivery per job id. An identical replay publishes nothing; a different payload under the same id fails closed |
| Reserve | `XREADGROUP … >` | The entry stays in the group's pending list until the job is terminal |
| Finish | `XACK`, `XDEL`, `DEL payload`, `SREM live` | Only after the job store reports a terminal status |
| Recover | `XAUTOCLAIM` of entries idle longer than the recovery interval | The claimed entry is acknowledged when the job is terminal, published again when the job is `QUEUED`, and left pending while a live lease holds it |
| Retry | `XACK` + `XDEL` + `XADD` under WATCH | Two workers that recover the same job publish one new delivery |

The job store keeps leases, heartbeats and fencing tokens. A second claim or a
second commit is rejected there, so a duplicate delivery does not produce a
second report. Poison workers move the job to `JobStatus.DEAD_LETTER` after the
retry budget (lease exhausted or retries > 3). The job record is retained and
visible via API polling and UI (`dead_letter` terminal status).

## One child process per job

The worker runs each reserved job in a fresh child process started with
`spawn`. The child builds its own DI container and runs the job runner. A crash,
a leak or a native fault inside IFC parsing ends the child, not the worker. The
child's heartbeat dies with it; the delivery stays pending, the lease lapses,
and recovery publishes the job again or sends it to `DEAD_LETTER`.

| Variable | Default | Effect |
| --- | --- | --- |
| `AEROBIM_WORKER_ISOLATION` | `process` | `inline` runs jobs in the worker process, as before |
| `AEROBIM_WORKER_JOB_TIMEOUT_SECONDS` | `0` (no limit) | A child still running at the limit is terminated, then killed; lease recovery takes over |
| `AEROBIM_WORKER_RECOVERY_SECONDS` | `15` | Recovery interval and the idle time before `XAUTOCLAIM` claims a delivery |

This is process isolation inside the worker container. It is not a formally
verified sandbox and not a microVM per job.

## Upgrade from the list queue

The previous queue used `BLMOVE` between `aerobim:analyze:ready` and
`aerobim:analyze:processing`. Every recovery pass moves entries left in those
lists onto the stream, oldest first, without publishing a job twice. A
producer still on the old code during a rolling upgrade loses nothing; the
lists empty on the next pass.

## Honesty

- Delivery: **at-least-once**. Do not claim exactly-once or «доставлено в СОД».
- `DEAD_LETTER` ≠ silent drop; operators must inspect and requeue/cancel explicitly.
- No second broker (RabbitMQ/outbox) is required for this honesty surface.

Checkpoint `GO`; `customer_go` false.
