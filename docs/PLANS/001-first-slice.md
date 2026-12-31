# 001: First slice

One run goes from proposal to result, and the sample shows how it got there.

- [x] Harness: one gate command, CI, Stop hook, invariant reviewer
- [x] Schema: samples, instruments, runs, approvals, sample events, results. Invariants as
      constraints, tests against a real PostgreSQL locally and in CI
- [ ] API: propose, approve, start, record a result. It must authenticate the caller: the
      database checks what an actor may do, not who is behind the connection
      - connect with a role that owns nothing, so it cannot switch the triggers off
      - `on conflict do nothing` on a busy instrument inserts zero rows without an error: do not
        report that as a start
      - decide: may a result be recorded before the run finishes, how is an approval withdrawn
- [ ] Agent access: an agent identity that can propose and read, and cannot approve
- [ ] UI: approval queue and sample history
- [ ] Demo: a scripted agent working on synthetic data

Out of scope until something needs it: real instrument drivers, multi-tenant accounts, a scheduler
that optimises the queue.
