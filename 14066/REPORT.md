# Performance and Recovery Characterization of Persistence Write Uncertainty in Temporal Server

**Correctness, Availability, Recovery Dynamics, and Engineering Trade-offs**

| | |
|---|---|
| Author | Yen-Hua Chen ([@hikaru-212](https://github.com/hikaru-212)), also the author of the issue and the PR |
| Subject | Temporal Server [issue #14066](https://github.com/temporalio/temporal/issues/14066) and [PR #14067](https://github.com/temporalio/temporal/pull/14067) |
| Baseline | `498fe258b86612f1001b8aebc0567997ab634265` |
| Fix | `08149f44e7f652ec3b47761f057b6e7f4cf0258e` |
| Study status | Closed with limitations, 2026-12-23 |
| Revision | 2, after a technical review by a separate AI agent ([REVISIONS.md](REVISIONS.md)) |
| Languages | English, [繁體中文](REPORT.zh-TW.md) |

This is an independent contributor research study, not an official Temporal engineering assessment. AI tools assisted the
work; the author is responsible for the conclusions ([disclosure](README.md#disclosure)). This report does
not track the current state of the issue and the PR.

**How to read the claims.** Each claim links to the [evidence ledger](EVIDENCE.md), for example
[C06](EVIDENCE.md#c06), and has one of five classes: MEASURED, SOURCE-CONFIRMED, INFERRED, ANALYTICAL (model output)
or UNVERIFIED. The original evidence is a private archive. This package contains compact datasets extracted from it.

---

## 1. Executive Summary

Temporal Server retries failed database writes. If the first attempt of a write *may* have committed and the second
attempt *definitely* failed, the baseline reports only the second result. The history shard then treats the whole write
as failed and stops tracking its task. A workflow can exist, and the client can be told that it started, while its
first workflow task is not dispatched.

The fix keeps the uncertainty. The shard then reacquires itself before it reads past the task. This restores the
invariant, but the whole shard waits while it reacquires.

| Question | Finding | Section |
|---|---|---|
| Is the defect real, and does the fix restore the invariant? | **Yes, in every condition tested.** With lock-hold faults, 179 of 180 committed workflows were not dispatched in the observed window in the baseline, and 0 of 180 in the fix ([C06](EVIDENCE.md#c06)). This is not a universal proof | 2 |
| Does the fix slow down normal operation? | No meaningful slowdown was detected: about 2 ns per write ([C13](EVIDENCE.md#c13)), and nothing beyond the A/A control on PostgreSQL ([C15](EVIDENCE.md#c15)) | 4 |
| What does it cost during a fault? | With a 3 s lock hold, requests only waited. With 5.4 and 8 s holds, clients without retry lost about 5.4 s worth of traffic per event ([C16](EVIDENCE.md#c16)). At 50/s and 8 s that was 404 of the 600 requests that arrived during the hold (67.3%), or 13.1% of the whole 41 s event window ([C18](EVIDENCE.md#c18)) | 5 |
| Does it affect other shards? | No request of the other shard failed. Its slowest requests did take longer, close to the refusals: about 90 ms at 20/s, 208 ms at 40/s and 267 ms at 50/s. The cause is UNVERIFIED ([C70](EVIDENCE.md#c70)) | 5 |
| What determines the cost? | The time the old transaction holds its database lock. Reacquiring itself takes 3 to 4 ms ([C25](EVIDENCE.md#c25)), except when the lock is released during a backoff ([C27](EVIDENCE.md#c27)) | 6 |
| Does higher I/O concurrency change the result? | Yes. At concurrency 8 the baseline's other requests kept running; the fix still stopped the whole shard ([C28](EVIDENCE.md#c28)) | 6 |
| Can the recovery time be predicted? | **Not established.** All six independent predictions are INCONCLUSIVE ([C49](EVIDENCE.md#c49)) | 9 |
| What should be done? | Keep the fix. Do not optimize it now ([C55](EVIDENCE.md#c55)) | 10–12 |

**The fix is not free of availability cost.** The baseline returned fewer errors in the same faults. That does not make
it better: it reported success for workflows that were not dispatched.

**Not established:** production performance, sustainable capacity, how often the defect occurs in production, lock holds
longer than 8 s, and behavior on MySQL or multi-node Cassandra ([C61](EVIDENCE.md#c61), [C62](EVIDENCE.md#c62)).

---

## 2. Background and Correctness Invariant

*Question: is the defect real, and does the fix restore the invariant?*

### 2.1 Background

- A **history shard** owns a set of workflows. It has a **RangeID**, stored in the database. Every write is conditional
  on the RangeID, so raising it fences off older writes.
- Starting a workflow writes the workflow and its first **task** in one transaction. Each task has an ordered key.
- A **queue reader** scans tasks in key order and dispatches them. Its upper limit must stay below every task that may
  still appear. For that, the shard tracks the keys of **pending** writes ([C02](EVIDENCE.md#c02)).
- A **retry client** wraps the persistence layer and repeats failed writes.

A write attempt has three possible outcomes: committed, definitely not committed, and **uncertain**. A connection that
breaks during COMMIT is uncertain: the server does not know whether the database applied the transaction.

### 2.2 The defect

![Correctness failure and repaired invariant](figures/01-correctness-failure-and-invariant.svg)

*Figure 1. Sequence of the defect and of the fix. Schematic, from source (C01 to C06).*

1. Attempt 1 is uncertain.
2. Attempt 2 definitely fails, for example because of rate limiting or a failed condition.
3. The retry client returns only the error of attempt 2 ([C01](EVIDENCE.md#c01), SOURCE-CONFIRMED).
4. The shard removes the pending key ([C02](EVIDENCE.md#c02)).
5. The reader's limit moves past the key. If attempt 1 commits afterwards, its task lies behind the reader.

Step 5 explains the missing dispatch. It fits the source and all measurements, but no test observed the reader
directly, so it is INFERRED ([C05](EVIDENCE.md#c05)).

A client can still receive success. A later retry of the request finds the workflow that attempt 1 created, recognizes
its own request ID and reports the workflow as started ([C65](EVIDENCE.md#c65)).

### 2.3 The invariant and the fix

> **Invariant.** The task key of a write that may have committed stays tracked until the shard has a new RangeID. The
> queue reader must not pass an unresolved task.

The fix ([C03](EVIDENCE.md#c03), [C04](EVIDENCE.md#c04), SOURCE-CONFIRMED):

- The retry client remembers an uncertain attempt. If the last attempt then fails definitely, it returns an error that
  still means "possibly committed". This applies to all five writes that carry tasks.
- Callers can read the last attempt's error, so their error handling does not change.
- The shard keeps the key and reacquires itself. With the new RangeID, the old write is either visible or can no longer
  commit. The queues are then notified.

One case stays definite: `ShardOwnershipLostError`. The argument has two halves ([C10](EVIDENCE.md#c10)):

- The RangeID has already changed, so an older write can no longer commit *afterwards*.
- If attempt 1 committed *before* the change, this shard context stops. It cannot store a newer reader position, because
  that write is conditional on the old RangeID. The next owner starts from the last stored position.

### 2.4 Evidence of correctness

| Test | Baseline | Candidate A (rejected) | Fix | Claim |
|---|---|---|---|---|
| 148 scenarios: failures | 77 | 32 | **0** | [C07](EVIDENCE.md#c07) |
| 14 mutations of the fix: caught | n/a | n/a | 14 | [C07](EVIDENCE.md#c07) |
| PostgreSQL 13.5, commit delayed, retry rate-limited | not dispatched within 15 s | dispatched | dispatched | [C08](EVIDENCE.md#c08) |
| Cassandra 5.0.9, create request arrives late, after a condition failure and a deletion | run exists, not dispatched | **run exists, not dispatched** | late write rejected, no run exists | [C08](EVIDENCE.md#c08) |

Candidate A treated condition failures as final. The Cassandra case shows that this is not enough. It needs a delayed
request that spans a deletion. It disproves an assumption. How often it happens in practice was not measured.

The performance experiments give a second, separate set of outcomes. All faulted workflows below were committed:

| Campaign (lock-hold faults) | Concurrency | Baseline: not dispatched | Fix: not dispatched | Baseline window |
|---|---|---|---|---|
| Step A | 1 | 90 of 90 | 0 of 90 | 10 s |
| Step B | 1 | 24 of 24 | 0 of 24 | 22.7 to 128.6 s |
| Phase 1 | 1 | 12 of 12 | 0 of 12 | 22.7 to 120.3 s |
| Phase 1 | 8 | 24 of 24 | 0 of 24 | 22.7 to 118.6 s |
| Instrumentation comparison | 8 | 16 of 16 | 0 of 16 | 12.5 to 59.1 s |
| Calibration | 1 | 8 of 8 | 0 of 8 | 74.9 to 137.9 s |
| Final validation | 1 | 5 of 6 | 0 of 6 | 42.0 to 212.1 s |
| **Total** | | **179 of 180** | **0 of 180** | |

MEASURED ([C06](EVIDENCE.md#c06)). The total was formed afterwards from campaigns with different windows. One further
baseline process was invalid and is not counted; its outcome was 6 of 6 not dispatched.

### 2.5 What this does not show

- **No universal proof.** Zero failures were observed in the tested conditions.
- **Not "permanently lost".** "Not dispatched" refers to the observed window. Three baseline workflows were dispatched
  later: two after a shard reload, and one about 7 s after its request ([C09](EVIDENCE.md#c09)). Permanence is
  UNVERIFIED ([C59](EVIDENCE.md#c59)).
- **The defect needs a certain order of events.** If attempt 1 had already committed or aborted, both versions
  dispatched all 60 workflows in Step A ([C12](EVIDENCE.md#c12)).
- **Injected parts.** The connection loss was real. In the lock-hold faults, the rejection of attempt 2 was injected.
- **Behavior outside the scope.** Some older behavior at the edge of this defect is unchanged and was not studied: how a
  Cassandra "overloaded" answer to a single attempt is classified, and the trimming of history nodes after a failed
  condition. One side effect of the fix: a create whose uncertain attempt is followed by a failed condition or rate
  limiting now writes an error log entry ([C74](EVIDENCE.md#c74)).
- **No link to an incident.** The study did not establish that this defect caused issue #14003
  ([C60](EVIDENCE.md#c60)).

An audit by a separate AI agent (not human peer review) rated the root cause PASS, and fix correctness, evidence validity, performance and availability,
and PR readiness PASS WITH LIMITATIONS ([C11](EVIDENCE.md#c11)).

---

## 3. Experimental Methodology and Environment

### 3.1 Fault model

A TCP proxy between server and database controls when the COMMIT of one selected write is delivered.

| Fault | What happens | Second attempt |
|---|---|---|
| Reply lost | Database commits, the reply is dropped | Real condition failure |
| Immediate abort | Transaction rolls back | Injected rate limiting |
| **Lock held for D seconds** | The connection to the server breaks. The transaction stays open and keeps its row lock for D seconds, then commits | Injected rate limiting |
| Outage | PostgreSQL is unreachable | Real connection error |

D was 1, 3 or 8 s in Step A. In the load campaigns it was 3, 5.4 or 8 s. In the 5.4 s case the release falls into the
recovery backoff. **D is an input. It does not describe how long locks are held in production**, which is unknown.

### 3.2 Campaigns

| Campaign | Purpose | Size | Load on the faulted shard |
|---|---|---|---|
| Level 1 | Cost of the code path | 20 pairs | microbenchmark |
| Level 2 | Behavior on a simulated store | 10 processes per version | 200/s |
| Level 3, Step A | Recovery time on PostgreSQL | 420 events | 20/s |
| Level 3, Step B | Effects on users | 20 processes | 20/s |
| Phase 1 | Concurrency 1 and 8 | 6 processes, 72 events | 20/s |
| P/I | Effect of the instrumentation | 8 processes, 32 events | 40/s |
| Calibration | Service rate, choice of load | 4 processes, 16 events | 40/s |
| Final validation | Test of locked predictions | 3 of 4 planned processes | 50/s |

Half of the shard's requests came from **raw** gRPC clients without retry, half from the **Go SDK**, which retries
within a budget of 10 s per call.

### 3.3 Terms

| Term | Meaning |
|---|---|
| Hold | Time the old transaction keeps its row lock |
| Acquiring | State of a shard while it obtains a new RangeID. It serves no requests |
| Concurrency | Setting `history.shardIOConcurrency`. Default 1; Cassandra always uses 1 |
| Seconds of failed traffic | Final failures ÷ arrival rate of the same client type. **Not an outage duration** |
| Failed, unfinished | *Failed*: the client received a final error. *Unfinished*: no answer yet at the stated time; the request can still succeed or fail |
| Hold arrivals, full window | Requests that arrived while the lock was held; all requests of an event, including healthy time before and after |
| Clearance time | From recovery until at most 4 requests are unfinished for 1 s |
| λ, μ | Arrival rate; rate at which the shard finishes requests after recovery |

### 3.4 Environment

One ARM64 host with 6 CPUs. PostgreSQL 13.5, one node, 1 GB memory, on 2 CPUs; Temporal Server test cluster with
2 shards on 4 CPUs. Go 1.27.4, Go SDK 1.51.0. Database, server and load generator shared the host
([C69](EVIDENCE.md#c69)).

**These are not production numbers.** They support comparisons of the two versions on one machine.

### 3.5 Rules

- Correctness checks came first. A run with a violated check was stopped, kept and reported.
- Metrics, limits and stop conditions were fixed before each formal run. The proof is a local record, not an external
  timestamp.
- Failed and invalid runs were kept. No limit was relaxed after a result.
- Percentages name their denominator. Latencies say whether they are a median or the slowest single request.
- Statistics are per process where possible. Most campaigns are small, so intervals are wide.

---

## 4. Healthy-Path Performance

*Question: does the fix slow down writes that succeed at once?*

![Healthy-path performance](figures/04-healthy-path.svg)

*Figure 4. Paired differences, fix minus baseline, with 95% confidence intervals. MEASURED.*

| Level | Metric | Baseline | Fix | Difference (95% CI) |
|---|---|---|---|---|
| Microbenchmark | Retry client, AddHistoryTasks | 69.6 ns | 71.7 ns | +2.37 ns (1.82 to 2.65) |
| Microbenchmark | Retry client, UpdateWorkflowExecution | 70.0 ns | 71.9 ns | +1.90 ns (1.53 to 2.10) |
| Microbenchmark | Shard AddTasks | 1,884 ns | 1,868 ns | −0.5 ns (−51 to 60) |
| Simulated store, 200/s | p99 | 3.19 ms | 3.19 ms | −0.001 ms (−0.008 to 0.003) |
| PostgreSQL | p50 | 17.2 ms | 17.0 ms | −0.2 ms (−0.9 to 0.1) |
| PostgreSQL | p99 | 20.0 ms | 19.7 ms | +0.1 ms (−0.4 to 0.6) |
| PostgreSQL | Throughput of one shard | 79.5/s | 79.9/s | +0.5/s (0.0 to 0.8) |

Differences are medians of paired differences, so they need not equal the difference of the two columns.

- The 2 ns are repeatable, but negligible next to a database write, which takes milliseconds ([C13](EVIDENCE.md#c13)). No
  allocation is added.
- On PostgreSQL there was no slowdown beyond the A/A control, two runs of the *same* version: −0.8 ms (p50), −0.7 ms
  (p99) and +0.4/s. The throughput difference of +0.5/s is slightly larger than the control's, but it favors the fix, and
  the intervals overlap ([C15](EVIDENCE.md#c15)).
- On the simulated store, p99 at 200 requests/s did not change ([C14](EVIDENCE.md#c14)).

**Finding.** No meaningful slowdown was detected. This is not a proof of equality, and it says nothing about hosts or
loads that were not tested.

---

## 5. Fault-Induced Availability Cost

*Question: what do clients see while the fix restores the invariant?*

![Fault duration and availability cost](figures/05-fault-duration-and-availability.svg)

*Figure 5. Failed traffic of clients without retry, and slowest successful SDK request, by lock hold. MEASURED.
Dots are medians of events; "max" is the slowest event. The right panel pools the two campaigns at 20/s and concurrency 1
that section 5.2 lists separately.*

### 5.1 The timeout of `UpdateShard`

`UpdateShard`, the write that obtains the new RangeID, must wait for the old transaction's lock. One call has an I/O
timeout of 5 s by default (`history.shardIOTimeout`).

**Five seconds is the timeout of this one call. It is not a general limit of availability.** Requests wait from the start
of the hold, and a caller with a shorter deadline fails earlier, in both versions: for a 1 s deadline and a 3 s hold, 1.45 s
of traffic had no success in time in the baseline and 2.6 s in the fix ([C30](EVIDENCE.md#c30)).

| Lock hold | Fix: raw clients | Fix: SDK clients | Baseline |
|---|---|---|---|
| None | Shard unavailable for 3 to 4 ms | same | not affected |
| 3 s | Wait, no failures | Wait, no failures | Shorter wait, no failures |
| 5.4 s | **5.5 s** of failed traffic | All succeeded after retry | Wait, no failures |
| 8 s | **5.35 to 5.5 s** of failed traffic | See 5.2 and 5.3 | Wait, no failures |

MEASURED ([C16](EVIDENCE.md#c16), [C25](EVIDENCE.md#c25)). Values are campaign medians per event.

After the timeout, the shard waits in a backoff of about 0.9 s before it tries again. The server's own retry of a client
request ends sooner, so requests that arrived in about the first 5.4 s are refused with "shard status unknown". At 50/s all
raw refusals came 406 to 851 ms after the timeout ([C66](EVIDENCE.md#c66)).

**How far this result reaches.** Only 5.4 and 8 s were measured. A model extends it to holds between about 5 and 10.9 s:
requests that arrive during the second `UpdateShard` wait again, so a longer hold does not add refusals. At about 10.9 s
(5 s timeout + 0.9 s backoff + 5 s timeout) the second call would time out as well. For longer holds the model expects
further refusals, about 21 s worth of traffic for a 20 s hold, and it expects the baseline's own calls to time out and to
start the same recovery. This is ANALYTICAL and was not tested. It assumes the default timeout, clients without retry and
deadlines of at least 5 s ([C21](EVIDENCE.md#c21)). The value of 5.45 s in earlier documents is a special case of this model, not a
conservative estimate.

**What a refusal means.** None of the refused raw requests had reached the store, so none had been committed ([C19](EVIDENCE.md#c19)).
This does not hold for the request whose own write was uncertain: in all 51 fix events with a hold of 5.4 or 8 s, its first
RPC also failed with `Unavailable`, although its workflow was committed ([C72](EVIDENCE.md#c72)). The affected client was always an SDK client, which
retried. A client without retry would have received an error for a workflow that exists. **An error does not prove that the
workflow was not created.**

### 5.2 SDK clients: latency

Slowest successful SDK request per event, 8 s hold:

| Load, concurrency | Events | Fix: median event | Fix: slowest | Baseline: median event | Baseline: slowest | Claim |
|---|---|---|---|---|---|---|
| 20/s, 1 (Step B) | 8 | 8.79 s | **9.50 s** | 7.06 s | 7.18 s | [C17](EVIDENCE.md#c17) |
| 20/s, 1 (Phase 1) | 4 | 9.05 s | **9.56 s** | 7.10 s | 7.16 s | [C17](EVIDENCE.md#c17) |
| 20/s, 8 (Phase 1) | 8 | 8.04 s | 8.13 s | 0.04 s | 0.76 s | [C17](EVIDENCE.md#c17) |
| 40/s, 8 (P/I) | 8 | 8.39 s | 8.43 s | 0.05 s | 0.07 s | [C17](EVIDENCE.md#c17) |
| 50/s, 1 (final validation) | 3 | 9.89 s | **9.98 s** | 7.20 s | 7.20 s | [C18](EVIDENCE.md#c18) |

MEASURED; events are per version. The SDK hides refusals by retrying, but its budget is 10 s per call ([C68](EVIDENCE.md#c68)). At
concurrency 1 the slowest success was already within 0.5 s of that budget at 20/s. At 50/s some calls exceeded it (5.3).
"The SDK recovers everything" is only true together with a hold time and a load.

### 5.3 What became of the requests

A failure rate depends on which requests are counted. The table follows the requests of the three 8 s events at 50/s:

| 50/s, 8 s hold, three events | Fix, raw | Fix, SDK | Baseline, raw | Baseline, SDK |
|---|---|---|---|---|
| Arrived during the hold | 600 | 603 | 600 | 603 |
| Succeeded before the release | 0 | 0 | 70 | 70 |
| Failed before the release | 404 | 0 | 0 | 0 |
| Unfinished at the release | 196 | 603 | 530 | 533 |
| … of these, succeeded later | 196 | 589 | 530 | 533 |
| … of these, failed later | 0 | 14 | 0 | 0 |
| **Final failures, % of hold arrivals** | **67.3%** | **2.3%** | 0% | 0% |
| Arrived in the full window of 41 s | 3,075 | 3,075 | 3,075 | 3,075 |
| Final failures, % of the full window | 13.1% | 0.46% | 0% | 0% |

MEASURED, one process per version ([C18](EVIDENCE.md#c18), [C71](EVIDENCE.md#c71)). Faulted requests are not included; one of the three faulted SDK requests
of the fix also expired, although its workflow was committed and dispatched ([C22](EVIDENCE.md#c22)).

- **During the hold the fix completed none of these requests.** The 196 raw and 589 SDK requests that succeeded did so
  after the release.
- **The full window dilutes the rate.** Its length was a choice of the test. The next table shows this: the share of failed
  hold arrivals hardly changes, while the share of the full window falls as the window grows.

| Raw clients, fix, 8 s hold | Final failures, hold arrivals | Final failures, full window | Window per event |
|---|---|---|---|
| Step B, 20/s, concurrency 1 | 435 of 640 (68.0%) | 436 of 832 (52.4%) | 10.3 s |
| Phase 1, 20/s, concurrency 1 | 218 of 320 (68.1%) | 218 of 416 (52.4%) | 10.3 s |
| Phase 1, 20/s, concurrency 8 | 431 of 640 (67.3%) | 431 of 832 (51.8%) | 10.3 s |
| P/I, 40/s, concurrency 8 | 853 of 1,280 (66.6%) | 853 of 2,664 (32.0%) | 16.7 s |
| Final validation, 50/s, concurrency 1 | 404 of 600 (67.3%) | 404 of 3,075 (13.1%) | 41.0 s |

### 5.4 Fewer errors are not a better result

At 50/s with an 8 s hold, the baseline had no failed request. In the same process, it told all six faulted clients that
their workflow had started, and five of those workflows were not dispatched in the observed window
([C06](EVIDENCE.md#c06), [C18](EVIDENCE.md#c18)).

### 5.5 Effect on the other shard

The second shard had no fault and received 20 requests/s. Slowest of its requests that ended 5.0 to 6.6 s after the
faulted request, holds of 5.4 and 8 s:

| Load on the faulted shard | Campaign, concurrency | Events | Fix: median (range) | Baseline: median (range) |
|---|---|---|---|---|
| 20/s | Step B, 1 | 16 | 92 ms (68 to 361) | 19 ms (16 to 266) |
| 20/s | Phase 1, 1 | 8 | 91 ms (83 to 95) | 18 ms (16 to 22) |
| 20/s | Phase 1, 8 | 16 | 86 ms (77 to 99) | 30 ms (17 to 46) |
| 40/s | P/I, 8 | 8 | 208 ms (182 to 224) | 17 ms (16 to 46) |
| 50/s | Final validation, 1 | 3 | 267 ms (251 to 278) | 18 ms (17 to 20) |

MEASURED ([C70](EVIDENCE.md#c70)); an analysis after the fact, with the window chosen after the data were seen. Three statements must be kept apart:

- **Errors: isolated in these tests.** No request of the other shard failed in any event ([C19](EVIDENCE.md#c19)).
- **Latency: not isolated.** In 50 of 51 events the slowest request arrived 338 to 398 ms after the `UpdateShard`
  timeout, shortly before the refusals. The effect was larger in the campaigns with more load. It was short: at 50/s, 5 or 6 of 820 requests per
  event took more than 100 ms, and the median stayed at about 15 ms.
- **Cause: UNVERIFIED.** Both shards shared one server process, one host, one database and one load generator. The match in
  time does not show which of them caused the delay, or whether it would occur with separate hosts.

Step B also has slow requests at other times, in both versions. An early document of this study
concluded that only the faulted shard is affected. That is corrected in the [errata](ERRATA.md) (I1, I2).

### 5.6 When both attempts are uncertain

If PostgreSQL is unreachable, both attempts are uncertain, and the baseline reacquires the shard as well. No difference
between the versions was detected, apart from backoff jitter ([C20](EVIDENCE.md#c20)). The fix uses an existing
recovery path; it takes this path in more cases.

---

## 6. Shard-Level Blocking and Recovery Mechanism

*Question: what determines the recovery time, and what is blocked meanwhile?*

### 6.1 Recovery timeline

![Shard recovery timeline](figures/02-shard-recovery-timeline.svg)

*Figure 2. One 8 s event of the fix at 50 requests/s. MEASURED, a single event.*

- Task writes take a shared lock on the shard's database row. `UpdateShard` needs an exclusive lock on the same row,
  so it waits until the old transaction ends ([C23](EVIDENCE.md#c23)).
- This wait has a purpose. When it ends, the outcome of the old write is known.
- Meanwhile no new request reaches the database. Writes first wait for an I/O slot and the shard lock, which
  `UpdateShard` holds; they are refused once the lock is free and the shard is still Acquiring. Reads of workflow state are
  refused at once ([C24](EVIDENCE.md#c24)).

| Component | Value | n | Claim |
|---|---|---|---|
| Reacquire, no lock conflict | 3.3 ms (reply lost), 3.8 ms (abort) | 30 each | [C25](EVIDENCE.md#c25) |
| Release to recovery, `UpdateShard` waiting | 3.5 to 3.6 ms (medians) | 30 per hold | [C25](EVIDENCE.md#c25) |
| First `UpdateShard`, 8 s hold | timeout after 5,002 ms, 30 of 30 | 30 | [C26](EVIDENCE.md#c26) |
| Backoff after the timeout | 884 ms (827 to 945) | 30 | [C26](EVIDENCE.md#c26) |
| **Release to recovery, release during the backoff** | **569 ms** (512 to 639) | 8 | [C27](EVIDENCE.md#c27) |

Values in parentheses are the range of the per-process medians, not of single events. Single events with a release in the
backoff took 456 to 650 ms (20 events of Step B and Phase 1).

**Finding.** The main cost is the wait for the database lock and the backlog that builds up meanwhile.

**Qualification.** "Reacquiring takes only milliseconds" holds when `UpdateShard` is already waiting. If the lock is
released during the backoff, the shard stays unavailable for about another 0.6 s, although the database is ready. An
earlier version of this study overstated the point ([ERRATA](ERRATA.md), CL1).

### 6.2 Limits of the recovery loop

- Before it renews the RangeID, the shard waits for its writes in progress. This wait has no timeout of its own
  ([C31](EVIDENCE.md#c31)). It exists in both versions. In one baseline event it took up to 782 ms and violated a check
  of the study; the violation was kept ([C33](EVIDENCE.md#c33)).
- One recovery loop gives up after 5 minutes. A new shard context then starts over, so there is no overall limit
  ([C32](EVIDENCE.md#c32)).

### 6.3 Blocking scope and I/O concurrency

![Blocking scope](figures/03-blocking-scope.svg)

*Figure 3. Share of other requests on the shard that finished within 500 ms while the lock was held. MEASURED.*

| Concurrency | Hold | Baseline: done within 500 ms | Fix: done within 500 ms | Baseline: other writes committed | Fix |
|---|---|---|---|---|---|
| 1 | 3 s | 31.7% | 0% | 18 | 0 |
| 1 | 5.4 s | 16.2% | 0% | 16.5 | 0 |
| 1 | 8 s | 11.6% | 0% | 17.5 | 0 |
| 8 | 3 s | 100% | 16.7% | 59 | 0 |
| 8 | 5.4 s | 100% | 0% | 107 | 0 |
| 8 | 8 s | 100% | 5% | 159 | 0 |

MEASURED, medians per event ([C28](EVIDENCE.md#c28), [C29](EVIDENCE.md#c29)). The fix's 16.7% and 5% are requests that
arrived shortly before the release. They are not progress during the hold.

- **Concurrency 1 (default).** The baseline stalls too, because its next attempt soon occupies the only slot.
- **Concurrency 8.** The baseline loses one slot and keeps working. The fix must fence the whole shard.
- **The baseline is not immune.** Its shard can also stall when a periodic `UpdateShard` meets the held lock. This
  happened in 3 of 36 baseline events of Phase 1 ([C34](EVIDENCE.md#c34)). They are too few to estimate a rate.
- For callers with a 1 s deadline and an 8 s hold, the extra cost of the fix was 0.3 s of traffic at concurrency 1
  (8.6 against 8.3 s) and 7.0 s at concurrency 8 (7.0 against 0 s) ([C30](EVIDENCE.md#c30)). The deadline was applied
  afterwards to measured latencies; the clients themselves had 10 s.

The baseline's progress at concurrency 8 does not measure spare capacity. Most of the 8 slots were unused.

### 6.4 The expensive case needs two conditions

The long stall needs a lock that is still held *and* a second attempt that is rejected at once, for example by rate
limiting. Otherwise the second attempt usually waits for the same lock, and both versions behave alike. This is
INFERRED, for PostgreSQL and workflow starts only ([C35](EVIDENCE.md#c35)). The server cannot tell the cheap from the
expensive case at that moment, so it cannot recover "only when needed".

---

## 7. Backlog Dynamics and Load Sensitivity

*Question: how fast does the shard return to normal, and what does that depend on?*

### 7.1 Observed backlog

![Backlog and recovery](figures/06-backlog-and-recovery.svg)

*Figure 6. Unfinished requests in the 12 events of the two valid validation processes, at 50 requests/s. MEASURED.*

| Hold | Version | Unfinished at recovery | Refused before | Clearance time |
|---|---|---|---|---|
| 3 s | Baseline | 106, 129, 149 | 0 | 4.3 to 5.9 s |
| 3 s | Fix | 151 in each event | 0 | 5.9 to 6.4 s |
| 8 s | Baseline | 349 to 357 | 0 | 13.1 to 14.6 s |
| 8 s | Fix | 266 to 267 | **134 to 135** | 10.4 to 11.4 s |

MEASURED, three events per row, one process per version ([C38](EVIDENCE.md#c38)).

**A shrinking backlog is not useful completion.** After an 8 s hold the fix clears sooner partly because it refused
about 135 requests per event. That is lost work, not higher efficiency.

### 7.2 Sensitivity to arrival and service rate

![Rate sensitivity](figures/07-rate-sensitivity.svg)

*Figure 7. Clearance time from the model (lines) and measured events (rings). ANALYTICAL and MEASURED.*

A single-writer model describes the drain: the backlog shrinks at μ − λ. When μ comes close to λ, small changes have
large effects. For the fix, an 8 s hold and 50 arrivals/s, the model gives 10.1 s at 75.5/s, 14.3 s at 68.0/s and
17.1 s at 64.9/s ([C39](EVIDENCE.md#c39)). These are scenarios, not confidence intervals, and the model has not passed
independent validation (section 9).

μ > λ supports convergence only under the model's assumptions and after the fault has ended. It does not demonstrate
sustainable capacity.

### 7.3 Repeated faults

If faults repeat faster than the shard can drain, backlog can accumulate although each single fault recovers. The model
gives the smallest safe gap between recovery and the next fault:

> g\* = (λS − R) ÷ (μ − λ)

S is the stall per fault and R the number of refused requests that do not come back. For an 8 s hold with half of the
traffic retrying, g\* is about 2 s at 25% load, 6 s at 50% and 20 s at 75% (μ = 75.5/s). ANALYTICAL
([C40](EVIDENCE.md#c40)); repeated lock-hold faults were not tested on a real database ([C63](EVIDENCE.md#c63)).

A simulation shows that this matters. In 5% of the writes, an uncertain attempt was followed by a definite failure, *and*
every fifth `UpdateShard` call failed in a fixed pattern. The fix finished only 31.5% of the requests in the window and spent
68.4% of the time Acquiring; the baseline finished 99.4% ([C41](EVIDENCE.md#c41), simulated store). The rates are
assumptions chosen to stress the mechanism. The simulated shard was already close to saturation: the baseline's p99 was
274 ms. The baseline finishes more because it does not recover the uncertain writes.

### 7.4 Do retries amplify the load?

| Layer, 5.4 s hold, fix | Per logical SDK request |
|---|---|
| RPCs sent | 2.00 |
| Create attempts that reached the store | 1.00 |

MEASURED ([C36](EVIDENCE.md#c36)). The refused attempts did not reach the persistence layer: none of the 3,437 finally refused raw
requests of all campaigns had a store attempt ([C19](EVIDENCE.md#c19)). So the retries of these requests did not add create attempts.

**This is not proof that the total database load is not amplified.** The ratio counts only workflow creation by the tested
requests. It leaves out `UpdateShard` calls, reads, new connections and work of other components. A loop in which refusals
cause more creates is not possible for one shard, because refusals happen before the store. Loops through CPU and RPC
load, through other database operations, or through many shards at once are UNVERIFIED ([C37](EVIDENCE.md#c37)).

---

## 8. Instrumentation Validation and Measurement Limitations

*Question: can the measurements be trusted?*

The later campaigns used binaries with extra recording (I). Plain binaries (P) have none.

### 8.1 Validation of the instrumentation

The recorder, the checks and the assignment of lock waits to transactions passed five tests, after two stops and two
corrections. All 17 lock waits in those runs were assigned one to one ([C42](EVIDENCE.md#c42)). The recorder does not
guarantee that every late operation is detected ([C45](EVIDENCE.md#c45)).

### 8.2 Overhead at concurrency 8: FAIL

![Instrumentation overhead](figures/08-instrumentation-overhead.svg)

*Figure 8. Difference between binaries with and without instrumentation. MEASURED.*

**The comparison failed.** The baseline's healthy p50 was 5.1% higher with instrumentation, above the locked limit of
5% ([C43](EVIDENCE.md#c43)). The pooled estimate was +3.8% (−0.5 to +8.3), which is inconclusive. All fault and
recovery metrics passed. The limit was not relaxed, and later work does not turn this result into a pass.

Consequence: absolute healthy latencies of instrumented binaries must not be read as those of plain binaries.

### 8.3 Concurrency 1: a screening only

The calibration included one process pair per version. Without instrumentation the service rate was 2.8% and 4.1%
higher, and the clearance time 8.6% and 7.0% shorter ([C44](EVIDENCE.md#c44)). These differences lay inside a screening
range that was only used to choose the load. **This is not an equivalence test**; with one pair, the cause cannot be
attributed to the instrumentation.

### 8.4 Other limitations

- One host. Load generator, server and database shared it.
- Few processes per condition. Events in one process are not independent.
- Requests were workflow starts only. Clearance does not include queue tasks.
- In Step B and Phase 1, "waiting for the shard lock", "waiting for a slot" and "retrying in the server" could not be
  separated. The later instrumented binaries recorded lock waits, slot waits and handler time per shard, but not per
  request, and this report does not analyze them.

---

## 9. Model Calibration and Independent Prediction Validation

*Question: does the model predict new events?*

### 9.1 Calibration

| Process | Closed-loop throughput, two runs | Service rate μ (median) | Clearance, 3 s hold (median) |
|---|---|---|---|
| Baseline, instrumented | 72.5, 74.5/s | 72.8/s | 2.60 s |
| Baseline, plain | 74.4, 75.6/s | 74.9/s | 2.38 s |
| Fix, instrumented | 75.1, 74.1/s | 72.6/s | 3.69 s |
| Fix, plain | 74.8, 75.3/s | 75.6/s | 3.43 s |

MEASURED at 40 arrivals/s ([C46](EVIDENCE.md#c46)). On these data the measured clearance was 3.4 to 7.2% longer than the
model's. This is a description, not a validation, because the model used the service rates of the same events
([C47](EVIDENCE.md#c47)).

### 9.2 Locked predictions and observations

Six predictions for 50 arrivals/s, with accepted ranges, were locked before the validation runs
([C48](EVIDENCE.md#c48)). The rule required two valid processes per version.

![Locked predictions and observations](figures/09-predictions-and-observations.svg)

*Figure 9. Locked predictions (ANALYTICAL) and observed events (MEASURED).*

| Quantity | Version | Prediction | Accepted range | Observed median, one process, 3 events | Events inside | **Verdict** |
|---|---|---|---|---|---|---|
| Clearance, 3 s hold | Baseline | 4.463 s | 3.124 to 5.802 | 4.994 s | 2 of 3 | **INCONCLUSIVE** |
| Clearance, 3 s hold | Fix | 6.377 s | 4.464 to 8.290 | 6.330 s | 3 of 3 | **INCONCLUSIVE** |
| Clearance, 8 s hold | Baseline | 15.422 s | 10.795 to 20.049 | 13.652 s | 3 of 3 | **INCONCLUSIVE** |
| Clearance, 8 s hold | Fix | 11.349 s | 7.944 to 14.753 | 10.567 s | 3 of 3 | **INCONCLUSIVE** |
| Failed raw traffic, 8 s hold | Baseline | 0 s | exactly 0 | 0 s | 3 of 3 | **INCONCLUSIVE** |
| Failed raw traffic, 8 s hold | Fix | 5.45 s | 5.15 to 5.75 | 5.40 s | 3 of 3 | **INCONCLUSIVE** |

**All six results are INCONCLUSIVE** ([C49](EVIDENCE.md#c49)). Each version has only one valid process and three of the
six required events per row. That most events lie inside the ranges is descriptive. It is not a pass, and the model
counts as **not independently validated** ([C58](EVIDENCE.md#c58)).

### 9.3 Why the validation stopped

The third process, a baseline process, completed all six of its events. It was then judged invalid, because it had violated
the limit for its healthy period, which came before any fault: more than 4 requests were unfinished for 1.77% of the time;
the limit was 1% ([C50](EVIDENCE.md#c50)). A stall of about
140 ms on both shards had started an episode of about 340 ms. A brief stall of the host or the database is likely
(INFERRED); its cause is UNVERIFIED. As the locked rule demanded, the campaign ended there. The fourth process was not run.

**The stop condition had a design weakness.** The 1% limit came from the calibration, where the healthy period lasted
60 s. It was applied to a 20 s period without adjustment, so the tolerated time fell from about 600 to 200 ms
([C51](EVIDENCE.md#c51)). In a 60 s period the same episode would have been about 0.6%. The rule was locked, so the
verdicts stand.

### 9.4 Known limits of the model

- **Periodic `UpdateShard`.** Shards also renew their row periodically. In two baseline events this periodic write met
  the held lock early. These events started the drain with 22% and 41% more backlog than the model, and one of them is
  the event outside its range. The coincidence is MEASURED, the cause INFERRED ([C52](EVIDENCE.md#c52)). The model has
  no such term and underestimates these events.
- **Service rate.** Below 67.5/s (fix) or 68.0/s (baseline) the clearance leaves the accepted range
  ([C54](EVIDENCE.md#c54)).
- **Arrival order.** Model and harness order raw and SDK arrivals differently. With the harness's order, the model's own
  output for the fix at 8 s would be 11.418 s instead of 11.349 s, and 5.42 s instead of 5.48 s of refused traffic. The locked
  prediction of 5.45 s is neither of the two: it is the midpoint of the analytical formula ([C53](EVIDENCE.md#c53)). The locked
  values were not changed.
- **Not covered:** hold times other than 3 and 8 s, other loads, concurrency above 1, repeated faults, queue tasks.

The model is suitable for rough estimates in this environment only.

---

## 10. Engineering Decision Framework

*Question: what follows for the fix?*

![Engineering decision and re-entry framework](figures/10-decision-and-reentry.svg)

*Figure 10. Decisions, re-entry conditions, required observability and proof obligation. Schematic.*

### 10.1 Seven quantities that must not be mixed

| Quantity | What it means here | Observation | What it does *not* say |
|---|---|---|---|
| **Durable correctness** | A committed task is dispatched | 0 of 180 undispatched in the fix, 179 of 180 in the baseline | Nothing about speed. No universal proof |
| **Resource occupancy** | Shard lock and I/O slot are held | Whole shard, for the time of the lock | Free slots are not spare capacity |
| **Retry pressure** | Extra attempts per request | Up to 2.00 RPCs per SDK request, 1.00 create attempts at the store | Not the arrival rate; not the total database load |
| **Arrival rate** | New logical requests | 20 to 50/s in the load campaigns | Not affected by refusals |
| **Useful logical completion** | Requests that really succeeded | Fix, 50/s, 8 s: of the requests that arrived during the hold, 0 succeeded before the release; 32.7% of raw and 97.7% of SDK requests succeeded in the end. Full 41 s window: 86.9% and 99.5% | Not the backlog reduction; not dispatch |
| **Availability** | Requests answered in time | About 5.4 s of raw traffic refused per hold of 5.4 or 8 s | Not an outage duration; not valid for longer holds |
| **Recovery time** | Time until the shard serves again, and until the backlog is gone | Usually 2.5 to 6.0 ms after the release (one of 70 events 22.6 ms), or about 0.6 s in backoff; then 10 to 11 s of clearance after an 8 s hold at 50/s | Not a capacity |

Occupancy, retry pressure and arrival rate are separate problems with separate remedies. This principle comes from a design
record of another project of the author ([Compass, ADR 0031](https://github.com/hikaru-212/streaming-system-compass/blob/9b6a2ac48823b6e29ff8582aef0005ae1d22d047/docs/adr/0031_separate_resource_occupancy_retry_and_arrival_protection.md), on separating resource occupancy, retry and arrival protection). Only this distinction and its form of evidence
review were adopted. None of its architectural conclusions were transferred to Temporal.

### 10.2 Decision 1: keep the correctness fix

- The baseline can confirm a workflow whose first task is then not dispatched. The client cannot notice this, and no
  error is reported.
- A refused request is visible, and a client can retry it. It does not tell the client that the workflow was not created
  ([C72](EVIDENCE.md#c72)).
- So the errors and the missing dispatch are not two values on one scale. Fewer errors cannot compensate for a wrong
  confirmation.
- The healthy path has no meaningful cost, and the recovery path existed before the fix.

### 10.3 Decision 2: no optimization now

- **No demonstrated need.** Nothing shows that production has long lock holds together with rejected retries often
  enough to matter ([C61](EVIDENCE.md#c61)).
- **The cost comes mainly from the database lock**, not from the recovery code.
- **Most options would move the cost** from errors to waiting. A smaller blocking scope could reduce it, but it creates
  additional proof obligations. It was not shown to be impossible ([C56](EVIDENCE.md#c56)).
- **No option was tested.** None may be called safe or low-risk on the evidence of this study.

This decision does not depend on the prediction model, so the INCONCLUSIVE results do not affect it. It is not a
statement that the fix is acceptable in every production environment, or that the defect is rare in production.

**The effect on the other shard is an open point.** It caused no failure, stayed below 0.4 s and touched few requests, and
its cause is unknown (5.5). An earlier decision framework of this study had named such an observation as a
reason to look at isolation again ([errata](ERRATA.md), I2). The decision was kept as a judgment: no failures, few requests,
no known cause to act on, and no production evidence. It does not show that isolation is unnecessary.

### 10.4 Guidance by deployment

| Condition | Effect of the fix | Suggestion |
|---|---|---|
| Locks released before the `UpdateShard` timeout (5 s by default) | No failures for callers with a deadline of 10 s (measured at 3 s). The slowest request took about 1 s longer (concurrency 1, [C67](EVIDENCE.md#c67)). Callers with short deadlines can fail | Compare with the shortest caller deadline |
| Locks may exceed 5 s, all clients retry for at least 10 s | Few or no final errors up to 8 s, depending on load. Longer holds not tested | Find out how long locks are held. Database limits are an unvalidated candidate (section 11) |
| Locks may exceed 5 s, some callers do not retry | About 5.4 s of their traffic is refused per event at 5.4 and 8 s; more expected beyond about 10.9 s (model) | Compare with the error budget; consider retries that tolerate an existing workflow |
| PostgreSQL, concurrency above 1 | Whole shard stops, where the baseline would lose one slot | Be aware of the difference before raising the setting |
| MySQL, Cassandra | Performance under faults not tested | No statement possible |

INFERRED from the measurements in sections 5 and 6. No suggestion was tested.

---

## 11. Optimization Alternatives and Trade-offs

*Question: what could be done, and what would have to be proved first?*

**None of these was implemented or measured.** All are unvalidated candidates. The assessments are INFERRED from the evidence
above ([C56](EVIDENCE.md#c56)).

### 11.1 Changes to the recovery

| Alternative | Possible benefit | Risk or cost | Open proof obligation | Assessment |
|---|---|---|---|---|
| Shorter first recovery backoff | Removes part of the wait of about 0.6 s; may turn refusals into waiting | More `UpdateShard` calls in an outage; more requests near the 10 s budget | Effect on outages and on SDK timeouts | Only with evidence of need |
| Higher `history.shardIOTimeout` (existing setting) | Requests wait instead of being refused, for somewhat longer holds | Shard lock held longer; affects all shard I/O | Effect on other shard operations | Only with evidence of need |
| Notification when recovery completes | None measured: queues are already notified, and the state changes within ms | Managing the waiting requests | Queue notification semantics | Not recommended: no matching problem |
| Wait until the caller's deadline instead of refusing | Fewer errors for clients without retry | Waiting requests occupy memory and slots; errors become latency | Error classification stays correct | Only with evidence of need |
| Combine retries of the same workflow | None measured: 1.00 create attempts per request at the store | State shared between requests | Safety of uncertain writes | Not recommended |
| Reduce retry amplification | Fewer RPCs (up to 2.00 per request now) | Recovery is noticed later | Error classification stays correct | Only if RPC limits come under pressure |
| Isolate shared resources per shard | Might protect other shards | Connections reserved but unused | Which shared resource causes the delay (5.5), and that it matters in production | No spread of errors; latency spread observed, cause unknown. Only with evidence of need |
| Refuse early: check the shard state before waiting for slot and lock | Callers learn sooner; might avoid the burst of refusals after the timeout | Refuses requests that now succeed after waiting, for example with a 3 s hold; more retries | Total errors over all hold times; state can change between check and write | Unvalidated candidate |
| Limit the wait for writes in progress before `UpdateShard` | Bounds a wait that has no timeout today, in both versions ([C31](EVIDENCE.md#c31), [C33](EVIDENCE.md#c33)) | Writes still in progress would meet a new RangeID | What happens to those writes and their task keys | Unvalidated candidate; separate from this defect |
| **Smaller blocking scope** | Could reduce the shard-wide stall | Writes proceed while the RangeID is unresolved | **Additional safety proof**: RangeID fencing, reader safety, task tracking | Not without strong need *and* proof. Not shown to be impossible |

**Why the blocking scope is hard to reduce.** To know that the old write can no longer commit, the shard raises its
RangeID. That needs an exclusive lock on the row that the old transaction still holds. With this way of fencing, the shard
has to wait for that transaction. Another way of fencing would need its own proof; this study did not look for one.

### 11.2 Observability, errors and database limits

| Alternative | Possible benefit | Risk or cost | Open proof obligation | Assessment |
|---|---|---|---|---|
| Count writes that end as "possibly committed", and the recoveries they start | Would show how often this happens (12.5) | A code change; labels per shard can be expensive | That it counts every path, and its overhead | Unvalidated candidate; answers the main open question |
| Database limit for idle transactions, for example `idle_in_transaction_session_timeout`; TCP keepalive | Could shorten the hold itself, the main driver of the cost | Also ends other transactions of the same kind; the uncertain write is then rolled back | That it acts in the real failure; effect on other work | Unvalidated candidate |
| Database `lock_timeout` | Makes a *waiting* statement fail sooner | Does not end the transaction that holds the lock; may add recovery attempts | Whether it helps at all | Unvalidated candidate |
| A separate error for "not executed" | Callers could tell a refusal from an unknown outcome | Changes the interface. Must not be sent when an earlier attempt of the same request is uncertain ([C72](EVIDENCE.md#c72)) | That the server knows about every earlier attempt | Unvalidated candidate |

### 11.3 Comparison contract

For any later candidate:

1. The main control is the current fix, not the baseline.
2. Correctness comes first: uncertain writes stay uncertain, keys stay tracked, fencing holds, the reader does not pass
   unresolved tasks, queue notification and error classification are kept, and the regression tests pass.
3. Report both sides: errors avoided, and waiting, RPCs, `UpdateShard` calls and latency of *other* shards added.
4. Use the same denominator: requests that arrive during the fault. Give rates of a longer window only in addition, with its
   length. Report failed requests and requests that are still unfinished separately. Give the slowest request, not only
   medians.
5. Include an A/A control. The difference must exceed it. Check the overhead of instrumented binaries before using
   absolute values.
6. State the target deployment, the smallest useful improvement and the condition for giving up beforehand.

---

## 12. Limitations and Re-entry Conditions

### 12.1 Not established

| Topic | Claim |
|---|---|
| Accuracy of the model | [C58](EVIDENCE.md#c58) |
| Whether undispatched baseline workflows stay so permanently | [C59](EVIDENCE.md#c59) |
| Whether the defect caused issue #14003 | [C60](EVIDENCE.md#c60) |
| Production frequency, lock durations, performance, sustainable capacity | [C61](EVIDENCE.md#c61) |
| MySQL, multi-node Cassandra, multi-cluster replication | [C62](EVIDENCE.md#c62) |
| Repeated faults on a real database, long-term stability | [C63](EVIDENCE.md#c63) |
| Equivalence of instrumented and plain binaries at concurrency 1 | [C64](EVIDENCE.md#c64) |
| Hold times other than those tested (1, 3, 5.4, 8 s), including the model for up to 10.9 s and beyond | [C16](EVIDENCE.md#c16), [C21](EVIDENCE.md#c21) |
| Cause of the slow requests on the other shard | [C70](EVIDENCE.md#c70) |
| Effect of any alternative in section 11 | [C56](EVIDENCE.md#c56) |

### 12.2 Results that must be kept as they are

- The instrumentation comparison at concurrency 8 is a **FAIL**.
- The comparison at concurrency 1 is a screening, not an equivalence test.
- All six predictions are **INCONCLUSIVE**.
- One check failed in Phase 1, and the violation stays on record.
- The stop condition of the final validation had a design weakness.

### 12.3 Lessons on method

- **Changing an observation window changes a percentage limit.** This mistake ended the validation early.
- **Calibration is not validation.** A model that fits its own calibration data within 7% has not predicted anything yet.
- **A percentage needs its denominator.** The first edition of this report gave 13.1% where 67.3% of the affected requests
  had failed.
- **Zero errors is not isolation.** The other shard had no errors, but its latency changed.
- **Measure the instrument.** The overhead comparison failed, which would have gone unnoticed otherwise.
- **The decision sets the necessary precision.** The decisions here do not need a validated clearance model.

### 12.4 Re-entry conditions

The study is closed. It should be reopened only on **new evidence** of at least one of these ([C57](EVIDENCE.md#c57)):

1. Production shows frequent `UpdateShard` timeouts, repeated on the same shard within a short time.
2. Refusals or SDK timeouts during recovery violate a real service objective.
3. The production service rate after recovery is close to or below the arrival rate.
4. A shard needs hundreds of milliseconds or more to reacquire although the lock is free. *The known backoff wait does
   not count, unless it proves relevant in production.*
5. Behavior is clearly different on MySQL, on Cassandra or at higher concurrency. *The blocking at concurrency 8 is
   already known and does not count.*

Any optimization must first prove that it does not reintroduce "committed but not dispatched".

### 12.5 What must be observable first

The conditions refer to production, but the existing signals show them only in part ([C73](EVIDENCE.md#c73), SOURCE-CONFIRMED; no signal
was tried in a deployment):

| Condition | Visible today | Missing |
|---|---|---|
| 1. `UpdateShard` timeouts | `persistence_latency` and `persistence_error_with_type` for the operation `UpdateShard`; the log entry "Error acquiring shard" with the shard ID | The metrics have no shard label and mix periodic updates with recoveries |
| 2. Refusals and SDK timeouts | Service errors by type; errors on the client side | "Shard status unknown" is a plain `Unavailable`. Its cause is not recorded |
| 3. Service rate and arrivals after a recovery | Request counts and latencies per service | Rates per shard after a recovery |
| 4. Slow reacquisition | Time between the log entries of one shard | A metric for its duration; the time when the database lock was released |
| 5. Other platforms | The same signals | The same gaps |

- **The sequence itself is not counted.** Metrics are recorded for each attempt, inside the retry client. They do not show
  that an uncertain attempt was followed by a definite failure.
- **Logs give a lower bound only.** With the fix, the logged error contains "an earlier attempt may have committed". Some paths
  do not log it, and the baseline has no such text.
- So an absence of reports is not evidence that the defect is rare. A dedicated counter is a candidate (11.2); it was not
  built or tested here.

---

## 13. Reproducibility and Evidence Index

| File | Content |
|---|---|
| [EVIDENCE.md](EVIDENCE.md) | 74 claims with class and original evidence; claims that cannot be traced completely |
| [ERRATA.md](ERRATA.md) | Accepted corrections to the original reports |
| [REVISIONS.md](REVISIONS.md), [ADJUDICATION.md](ADJUDICATION.md) | Review by a separate AI agent, decision on each proposed correction, and changes |
| [REPRODUCIBILITY.md](REPRODUCIBILITY.md) | What can be reproduced, and how |
| [data/](data/) | Compact datasets, each row with its source; checksums of the source files |
| [figures/](figures/), [scripts/](scripts/) | Figures, and the scripts that generate and check everything |
| [SHA256SUMS](SHA256SUMS) | Checksums of this package |
| [LICENSE-CC-BY-4.0](LICENSE-CC-BY-4.0), [LICENSE-MIT](LICENSE-MIT) | Licenses; the [README](README.md#licensing) maps them to the files |

- **Reproducible from this package:** all figures, and the headline numbers in the tables.
- **Reproducible only with the private archive:** the extraction of the datasets.
- **Not reproducible from this package:** the experiments. Harness, binaries and raw logs are in the archive.

| Figure | Subject | Kind |
|---|---|---|
| 1 | Correctness failure and invariant | Schematic from source |
| 2 | Recovery timeline | Measured, one event |
| 3 | Blocking scope | Measured |
| 4 | Healthy path | Measured; one panel on a simulated store |
| 5 | Fault duration and availability | Measured |
| 6 | Backlog | Measured, descriptive |
| 7 | Rate sensitivity | Model lines and measured events |
| 8 | Instrumentation overhead | Measured |
| 9 | Predictions and observations | Model and measured |
| 10 | Decision and re-entry | Schematic |
