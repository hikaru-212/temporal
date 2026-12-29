# Evidence index and claim ledger

Every material claim in [REPORT.md](REPORT.md) and [REPORT.zh-TW.md](REPORT.zh-TW.md) carries an identifier such as
C20. This file says what each claim is, how strong it is, and where its original evidence is.

**The original evidence is not part of this package.** It is a private, frozen local archive (raw logs, binaries,
reports, mostly in Traditional Chinese). Paths below are relative to its root. A reader without the archive can check
the claims only against the compact datasets in [data/](data/), which were extracted from it by
[scripts/extract.py](scripts/extract.py).

## Evidence classes

| Class | Meaning |
|---|---|
| MEASURED | Recorded by a test or experiment. Holds for the stated conditions only |
| SOURCE-CONFIRMED | Read directly in the source at the baseline or fix commit |
| INFERRED | The best explanation of measurements or source, not observed directly |
| ANALYTICAL | Output of a model or formula. Not a measurement |
| UNVERIFIED | Not established by this study |

"Record" marks a decision or a review verdict. It is documented, but it is not a finding of any class above.

## Evidence sources

| ID | Content | Location in the archive |
|---|---|---|
| E01 | Real-database reproduction, candidates A and B | `scratchpad/temporal-14003-stage10-report.zh-TW.md`, `scratchpad/stage10-evidence/` |
| E02 | Final correctness matrix, mutation tests, regression runs | `stage11c/temporal-h8-stage11c-report.zh-TW.md`, `stage11c/logs/` |
| E03 | Performance levels 1 and 2 (microbenchmarks, simulated store) | `performance-review/level1-2-report.zh-TW.md`, `performance-review/results/tables.md` |
| E04 | Level 3, Step A: recovery time on PostgreSQL | `performance-review/level3/step-a-report.zh-TW.md`, `performance-review/level3/results/tables.md` |
| E05 | Level 3, Step B: user-visible effects under load | `performance-review/level3/step-b-report.zh-TW.md`, `performance-review/level3/results-b/tables.md` |
| E06 | Phase 1: concurrency 1 and 8 | `decision-framework/phase1/report.zh-TW.md`, `decision-framework/phase1/raw/` |
| E07 | Validation of the instrumentation (R1) | `decision-framework/phase2-r1d/phase2-r1d-report.zh-TW.md` |
| E08 | P/I comparison: with and without instrumentation | `decision-framework/phase2-pi/phase2-pi-report.zh-TW.md`, `decision-framework/phase2-pi/raw/main/judge.json` |
| E09 | Calibration | `decision-framework/phase2-cal/phase2-cal-report.zh-TW.md`, `decision-framework/phase2-cal/raw/main/report.json` |
| E10 | Locked predictions | `decision-framework/phase2-cal/prediction/prediction.json`, `decision-framework/phase2-cal/prediction/PREDICTION-LOCK` |
| E11 | Sensitivity analysis of the model | `decision-framework/phase2-cal-plan/sensitivity.txt`, `decision-framework/phase2-val-plan/check.txt` |
| E12 | Final independent validation | `decision-framework/phase2-val/phase2-val-report.zh-TW.md`, `decision-framework/phase2-val/raw/main/report.json` |
| E13 | Decision framework | `decision-framework/report.zh-TW.md` |
| E14 | Challenge and corrections to E13. **Where they disagree, E14 applies** | `decision-framework/challenge-response.zh-TW.md` |
| E15 | Errata | `performance-review/final-review-archive/ERRATA.md`, `decision-framework/phase1-handoff/corrections.zh-TW.md` |
| E16 | Review package, and audit by a separate AI agent | `performance-review/independent-review-package/CLAIMS.md`, `performance-review/independent-review-package/OPEN_QUESTIONS.md`, `performance-review/final-review-archive/independent-audit.zh-TW.md` |
| E17 | Closure index | `closure/H8-RESEARCH-CLOSURE.zh-TW.md`, `closure/CLOSURE-SHA256SUMS` |
| E18 | Source at the two commits | Public repository `temporalio/temporal`: baseline `498fe258b86612f1001b8aebc0567997ab634265`; fix `08149f44e7f652ec3b47761f057b6e7f4cf0258e` (branch of PR #14067) |

Source locations below are `path:lines` at the **fix commit** unless stated otherwise.

## Claim ledger

### Correctness

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c01"></a>C01 | In the baseline, the retry client returns only the error of the last attempt | SOURCE-CONFIRMED | E18: `common/persistence/persistence_retryable_clients.go` at the baseline commit; E16 `performance-review/independent-review-package/CLAIMS.md` sec. 1 | Fig. 1 |
| <a id="c02"></a>C02 | A definite error removes the pending task key; the queue reader's upper limit is the smallest pending key, or the next key to be assigned | SOURCE-CONFIRMED | E18: `service/history/shard/task_request_tracker.go:69–82`, `service/history/shard/task_key_manager.go:88` | Fig. 1 |
| <a id="c03"></a>C03 | The fix keeps the uncertainty for all five writes that carry tasks, and still gives callers the last attempt's error | SOURCE-CONFIRMED | E18: `common/persistence/persistence_retryable_clients.go:207–232`, `common/persistence/error_type.go:9–33` | Fig. 1 |
| <a id="c04"></a>C04 | An uncertain error makes the shard reacquire itself with a new RangeID; the queues are notified afterwards | SOURCE-CONFIRMED | E18: `service/history/shard/context_impl.go:1628–1677`, `acquireShard` in the same file | Fig. 1 |
| <a id="c05"></a>C05 | The task is not dispatched because the reader does not read a range again after passing it | INFERRED | E16 `performance-review/independent-review-package/CLAIMS.md` sec. 3 | Fig. 1 |
| <a id="c06"></a>C06 | Lock-hold faults, valid campaigns: the first workflow task was not dispatched in the observed window for 179 of 180 committed workflows in the baseline and 0 of 180 in the fix | MEASURED. Pooled after the fact; windows differ (10 to 212 s after the lock release) | E04 sec. 4; E05 sec. 2; E06 sec. 3; E08 `decision-framework/phase2-pi/raw/main/judge.json` and logs; E09 `decision-framework/phase2-cal/raw/main/report.json`; E12 sec. 4.1 | `data/dispatch_outcomes.csv` |
| <a id="c07"></a>C07 | Of 148 scenarios, the baseline failed 77, candidate A 32, the fix 0. All 14 mutations of the fix were caught | MEASURED | E02: `stage11c/logs/matrix-head.log`, `stage11c/logs/matrix-A.log`, `stage11c/logs/matrix-B.log`, `stage11c/logs/mutants.summary` | `data/correctness_matrix.csv` |
| <a id="c08"></a>C08 | The defect is reproducible on PostgreSQL 13.5 and single-node Cassandra 5.0.9. Candidate A has a counterexample on Cassandra; the fix passed all cases tested | MEASURED | E01 sec. 4 and 5: `scratchpad/stage10-evidence/pg-head.log`, `scratchpad/stage10-evidence/final-pg-B.log`, `scratchpad/stage10-evidence/cass-A.log`, `scratchpad/stage10-evidence/final-cass-B.log` | none |
| <a id="c09"></a>C09 | Some baseline workflows were dispatched later: one after a shard reload in each of Step B and Phase 1, and one about 7 s after the request in the final validation | MEASURED | E05 sec. 2; E06 sec. 3 and `decision-framework/phase1/output/posthoc.md` T3; E12 sec. 4.1 | `data/dispatch_outcomes.csv` |
| <a id="c10"></a>C10 | `ShardOwnershipLostError` can stay definite, because the RangeID has already changed. An older write can no longer commit afterwards. If attempt 1 committed before the change, this shard context stops; it cannot store a newer reader position, since that write is conditional on the old RangeID, and the next owner starts from the last stored position | SOURCE-CONFIRMED (SQL and Cassandra) | E18: `common/persistence/persistence_retryable_clients.go:226–229`, `service/history/shard/context_impl.go:1662–1666`; E16 `performance-review/final-review-archive/independent-audit.zh-TW.md` sec. 2.2 | none |
| <a id="c11"></a>C11 | Audit by a separate AI agent, not human peer review: root cause PASS; fix correctness, evidence validity, performance and availability, PR readiness PASS WITH LIMITATIONS | Record | E16 `performance-review/final-review-archive/independent-audit.zh-TW.md` | none |
| <a id="c74"></a>C74 | Neighboring behavior that the fix does not change and this study did not test: Cassandra "overloaded" becomes `ResourceExhausted` for a single attempt, and history nodes are trimmed after a failed condition. Side effect of the fix: a create that ends as "possibly committed" is logged as an error, also when the last attempt was a failed condition or rate limiting | SOURCE-CONFIRMED | E18: `common/persistence/nosql/nosqlplugin/cassandra/gocql/errors.go:40–47`, `common/persistence/execution_manager.go:326–338`, `service/history/workflow/transaction_impl.go:376–396`; E16 `performance-review/final-review-archive/independent-audit.zh-TW.md` sec. 2.3 | none |
| <a id="c12"></a>C12 | When the first write had already committed or aborted at once, both versions dispatched all 60 workflows within 10 s | MEASURED | E04 sec. 4 | none |
| <a id="c65"></a>C65 | The baseline's client can receive success: a later attempt meets the workflow that attempt 1 created and is matched by its request ID | MEASURED (Step B log), mechanism SOURCE-CONFIRMED | E16 `performance-review/final-review-archive/independent-audit.zh-TW.md` sec. 1.2 item 5; E05 sec. 4 | none |

### Healthy path

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c13"></a>C13 | The fix adds about 2 ns and no allocation to a successful task write in the retry client | MEASURED | E03 sec. 1 | `data/healthy_path.csv`, Fig. 4 |
| <a id="c14"></a>C14 | At 200/s on a simulated store, p99 did not change: −0.001 ms (95% CI −0.008 to 0.003) | MEASURED (simulated store) | E03 sec. 1 | `data/healthy_path.csv`, Fig. 4 |
| <a id="c15"></a>C15 | On PostgreSQL, p50, p99 and throughput show no slowdown beyond an A/A control. The throughput difference (+0.5/s, 0.0 to 0.8) is slightly larger than the control's (+0.4/s, −0.2 to 0.8), in favor of the fix | MEASURED | E04 sec. 6 and `performance-review/level3/results/tables.md` | `data/healthy_path.csv`, Fig. 4 |

### Availability

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c16"></a>C16 | With a 3 s hold no request failed in either version; requests waited. With 5.4 and 8 s holds the fix refused 5.35 to 5.5 s worth of non-retrying traffic (campaign medians); the baseline refused none. No other hold above 3 s was tested | MEASURED | E05 sec. 4; E06 sec. 5.2; E08 sec. 4; E09 sec. 2; E12 sec. 3 | `data/fault_events.csv`, Fig. 5 |
| <a id="c17"></a>C17 | At 20/s and 40/s all SDK requests succeeded after retry (faulted requests included). Slowest success per event with an 8 s hold: Step B median 8.79 s, maximum 9.50 s (baseline 7.06 and 7.18 s); Phase 1 at concurrency 1 median 9.05 s, maximum 9.56 s (7.10 and 7.16 s); at concurrency 8 maxima of 8.13 s (20/s) and 8.43 s (40/s) | MEASURED | E05 sec. 4, with erratum E3; E06 and E08 logs; recomputed per event (see errata I3) | `data/fault_events.csv`, Fig. 5 |
| <a id="c18"></a>C18 | At 50/s with 8 s holds, 404 raw and 14 SDK requests finally failed in the fix, none in the baseline. Of the requests that arrived during the hold: 404 of 600 raw (67.3%), 14 of 603 SDK (2.3%). Of the full windows of 41 s: 404 of 3,075 (13.1%), 14 of 3,075 (0.46%). Slowest SDK success: median 9.89 s, maximum 9.98 s (baseline 7.20 and 7.20 s) | MEASURED, one process per version | E12 sec. 4.2; hold arrivals recomputed from `decision-framework/phase2-val/raw/main/V1-fix.log` | `data/request_outcomes.csv`, `data/fault_events.csv` (see note 1) |
| <a id="c19"></a>C19 | None of the 3,437 finally refused raw requests of all campaigns had a store attempt, so none was committed. No request of the other shard failed in any event. This says nothing about the faulted request itself (C72) or about latency (C70) | MEASURED | E05 sec. 4; recomputed from the logs of E05, E06, E08 and E12 | `data/request_outcomes.csv`, `data/other_shard_latency.csv` |
| <a id="c20"></a>C20 | When PostgreSQL itself is unavailable, both versions reacquire the shard, and no difference was detected apart from backoff jitter | MEASURED | E05 sec. 6 | none |
| <a id="c21"></a>C21 | The formula "about 5.45 s = 5 s timeout + about 0.9 s backoff − about 0.45 s server retry" holds only for non-retrying callers with a deadline of at least 5 s, the default timeout, and holds between about 5 and 10.9 s. At about 10.9 s the second `UpdateShard` would time out too; for longer holds the model expects more refusals (about 21 s worth for a 20 s hold) and timeouts in the baseline as well. Measured only at 5.4 and 8 s | ANALYTICAL | E14 sec. 5; E13 sec. 7.1 and 8.3; E18: `service/history/shard/context_impl.go:2178` | none |
| <a id="c22"></a>C22 | A caller whose own request timed out cannot conclude that the workflow was not created: one faulted SDK request expired, yet its workflow was committed and dispatched | MEASURED | E12 sec. 4.2 | none |
| <a id="c66"></a>C66 | At 50/s, all raw refusals happened 406 to 851 ms after the `UpdateShard` timeout. Requests that arrived during the first `UpdateShard` failed their first call (800 of 800); none of the 650 that arrived from the second one on did | MEASURED | E12 sec. 5 (first part); E05 sec. 4 (second part) | none |
| <a id="c70"></a>C70 | With holds of 5.4 and 8 s, the slowest request of the other shard that ended 5.0 to 6.6 s after the faulted request took longer in the fix. Medians: 92, 91 and 86 ms at 20/s, 208 ms at 40/s, 267 ms at 50/s; baseline 17 to 30 ms. In 50 of 51 fix events it arrived 338 to 398 ms after the `UpdateShard` timeout | MEASURED (values and coincidence in time); cause UNVERIFIED | Recomputed from the logs of E05, E06, E08 and E12; E08 sec. 4 (rows on shard 2) | `data/other_shard_latency.csv` |
| <a id="c71"></a>C71 | At 50/s with 8 s holds, the fix completed none of the 600 raw and 603 SDK hold arrivals before the release. At the release 404 raw requests had failed, 196 raw and 603 SDK requests were unfinished; 196 and 589 of these succeeded later. Baseline: 70 of 600 and 70 of 603 succeeded before the release, the rest later | MEASURED, one process per version | Recomputed from `decision-framework/phase2-val/raw/main/V1-fix.log` and `decision-framework/phase2-val/raw/main/V2-base.log` | `data/request_outcomes.csv` |
| <a id="c72"></a>C72 | In all 51 fix events with a 5.4 or 8 s hold, the first RPC of the faulted request ended with `Unavailable`, although its workflow was committed and dispatched. All faulted clients were SDK clients; 50 of 51 succeeded after retry | MEASURED | E05 sec. 9 (Step B); recomputed from the logs of E05, E06, E08 and E12 | `data/request_outcomes.csv` |
| <a id="c67"></a>C67 | With a 3 s hold at concurrency 1, the slowest raw request took 983 ms longer in the fix (95% CI 877 to 1,056) | MEASURED | E05 sec. 5 | none |
| <a id="c68"></a>C68 | The Go SDK 1.51.0 limits one `ExecuteWorkflow` call, including retries, to 10 s | SOURCE-CONFIRMED in E05; the 10 s limit was also observed (C18) | E05 sec. 6 (file `internal/internal_utils.go:27` of the public Go SDK; it is in neither this package nor the archive). The version is in `go.mod` at the fix commit | none |

### Environment

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c69"></a>C69 | One ARM64 host with 6 CPUs; PostgreSQL 13.5 limited to 1 GB and 2 CPUs; binaries built with Go 1.27.4 | MEASURED | `performance-review/level3/db.sh`, `performance-review/level3/results-b/formal2/environment-resume.txt`, `decision-framework/phase2-val/raw/main/environment.txt`; erratum P3 | none |

### Blocking and recovery

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c23"></a>C23 | Task writes take a shared lock on the shard row, `UpdateShard` an exclusive one, so reacquiring waits for the old transaction | SOURCE-CONFIRMED; the wait is MEASURED | E18: `common/persistence/sql/sqlplugin/postgresql/shard.go:22–23`; E04 sec. 1 | Fig. 2 |
| <a id="c24"></a>C24 | While the shard is Acquiring, requests do not reach the store. Writes first wait for an I/O slot and the shard lock, which the recovery holds during `UpdateShard`, and are refused when they get the lock and the shard is still Acquiring. Reads such as `GetWorkflowExecution` check the state first and are refused at once | SOURCE-CONFIRMED | E18: `service/history/shard/context_impl.go:575–593`, `:846–852`, `:1257–1263` and `:2205–2207`; erratum E2 | Fig. 2 |
| <a id="c25"></a>C25 | Reacquiring took 3.3 to 3.8 ms without a lock conflict, and 3.5 to 3.6 ms after the release when `UpdateShard` was already waiting | MEASURED | E04 sec. 2 | `data/recovery_components.csv` |
| <a id="c26"></a>C26 | With an 8 s hold the first `UpdateShard` timed out after 5,002 ms in all 30 events, followed by a backoff of 884 ms (range of per-process medians 827 to 945) | MEASURED | E04 sec. 2 | `data/recovery_components.csv`, Fig. 2 |
| <a id="c27"></a>C27 | A lock released during the backoff adds 569 ms (range of per-process medians 512 to 639) before the shard recovers | MEASURED | E05 sec. 3; E06 sec. 5.1 (medians 571 and 589 ms) | `data/fault_events.csv` |
| <a id="c28"></a>C28 | At concurrency 8, at least 95.6% of the baseline's other requests finished within 500 ms during the hold, and other writes committed. In the fix no other write started while the shard was Acquiring | MEASURED | E06 sec. 4.1 and `decision-framework/phase1/output/posthoc.md` T4 | `data/fault_events.csv`, Fig. 3 |
| <a id="c29"></a>C29 | At concurrency 1 the baseline also stalls after about 1 s, because its next attempt occupies the only slot | MEASURED | E06 sec. 4.1 | `data/fault_events.csv`, Fig. 3 |
| <a id="c30"></a>C30 | For non-retrying callers with a 1 s deadline and an 8 s hold, traffic without success in time was 8.3 s (baseline) and 8.6 s (fix) at concurrency 1, and 0 and 7.0 s at concurrency 8. With a 3 s hold at concurrency 1 it was 1.45 s and 2.6 s. The deadline was applied afterwards to measured latencies | MEASURED | E06 sec. 5.2; E14 sec. 5.1 (3 s hold) | none |
| <a id="c31"></a>C31 | Before renewing the RangeID the shard waits for writes in progress. That wait has no timeout of its own, in both versions | SOURCE-CONFIRMED | E18: `service/history/shard/task_request_tracker.go:117–130`, `service/history/shard/context_impl.go:1291–1298`; E06 sec. 6.2 | none |
| <a id="c32"></a>C32 | One recovery loop gives up after 5 minutes. A new shard context then starts again, so there is no overall limit | SOURCE-CONFIRMED | E18: `service/history/shard/context_impl.go:2178`, `service/history/shard/controller_impl.go:222–268`; E14 sec. 8 | none |
| <a id="c33"></a>C33 | One Phase 1 check failed: 782 ms passed between the start of a baseline recovery and its first `UpdateShard` (limit 200 ms). The violation is kept | MEASURED | E06 sec. 6.2; `decision-framework/phase1/amendments.md`; E15 | none |
| <a id="c34"></a>C34 | A baseline shard can also stall when its periodic `UpdateShard` meets the held lock (3 of 36 baseline events in Phase 1) | MEASURED | E06 sec. 6.1 | none |
| <a id="c35"></a>C35 | The expensive case needs two conditions at once: the lock is still held, and the second attempt is rejected at once, for example by rate limiting | INFERRED (PostgreSQL, `StartWorkflowExecution`) | E13 sec. 4.3 | none |

### Load, backlog and retries

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c36"></a>C36 | Refused SDK requests were sent up to 2.00 times, but create attempts at the store stayed at 1.00 per logical request or below. The ratio does not count `UpdateShard`, reads or other database work | MEASURED | `decision-framework/output/recompute.md` | `data/attempts.csv` |
| <a id="c37"></a>C37 | In one shard, refusals cannot cause more create writes, because they happen before the store. Loops through CPU, RPCs, other database operations or many shards are not excluded, and total database load was not measured | SOURCE-CONFIRMED (first sentence), UNVERIFIED (rest) | E14 sec. 4.2 | none |
| <a id="c38"></a>C38 | After an 8 s hold at 50/s the fix cleared in 10.4 to 11.4 s and the baseline in 13.1 to 14.6 s, but the fix had refused 134 or 135 requests per event | MEASURED, one process per version, descriptive | E12 sec. 3 and 5 | `data/clearance_events.csv`, `data/backlog_series.csv`, Fig. 6 |
| <a id="c39"></a>C39 | Clearance time rises steeply as the service rate approaches the arrival rate | ANALYTICAL | E11 `decision-framework/phase2-cal-plan/sensitivity.txt` | `data/sensitivity_model.csv`, Fig. 7 |
| <a id="c40"></a>C40 | Repeated faults can accumulate backlog when the gap between them is shorter than g* = (λS − R) ÷ (μ − λ) | ANALYTICAL | E14 sec. 6; `decision-framework/output/repeated.md` | `data/repeated_fault_model.csv` |
| <a id="c41"></a>C41 | On a simulated store near saturation (baseline p99 274 ms), with an uncertain attempt followed by a definite failure in 5% of the writes and every fifth `UpdateShard` call failing, the fix finished 31.5% of requests in the window and spent 68.4% of the time Acquiring; the baseline finished 99.4% | MEASURED (simulated store) | E03 and `performance-review/results/tables.md`; E14 sec. 6.1 | `data/level2_simulated_faults.csv` |

### Measurement quality

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c42"></a>C42 | The instrumentation passed its validation (V1 to V5) after two stops and two corrections; all 17 lock waits were attributed one to one | MEASURED | E07 sec. 0 and 4; `decision-framework/phase2-r1/raw/STOPPED.txt`, `decision-framework/phase2-r1c/raw/STOPPED.txt` | none |
| <a id="c43"></a>C43 | P/I comparison at concurrency 8: **FAIL**. The baseline's healthy p50 was 5.1% higher with instrumentation; the locked limit was 5% | MEASURED | E08 sec. 0 and 3 | `data/instrumentation_io8.csv`, Fig. 8 |
| <a id="c44"></a>C44 | At concurrency 1 only a sensitivity screening exists: service rate +2.8% and +4.1% without instrumentation, clearance −8.6% and −7.0%, one process pair per version. It is not an equivalence test | MEASURED | E09 sec. 3 | `data/calibration.csv` |
| <a id="c45"></a>C45 | The recorder does not guarantee that every late operation is detected | SOURCE-CONFIRMED | E07 sec. 5 | none |

### Model and validation

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c46"></a>C46 | Calibration with instrumentation gave a median service rate of 72.8/s (baseline) and 72.6/s (fix), and an arrival rate of 50/s for the validation | MEASURED (rates), record (choice) | E09 sec. 2 and 3 | `data/calibration.csv` |
| <a id="c47"></a>C47 | On the calibration data, measured clearance was 3.4 to 7.2% longer than the model's | MEASURED against ANALYTICAL; same events, so not a validation | E09 sec. 4 | none |
| <a id="c48"></a>C48 | Six predictions and their accepted ranges were locked before the validation data existed | ANALYTICAL. The lock time is a local record without an external timestamp | E10 | `data/predictions.csv`, Fig. 9 |
| <a id="c49"></a>C49 | **All six results are INCONCLUSIVE.** Each version has one valid process; the rule requires two | Record (locked rule applied to MEASURED data) | E12 sec. 1 | `data/predictions.csv`, Fig. 9 |
| <a id="c50"></a>C50 | The third process completed its six events and was then judged invalid: more than 4 requests were unfinished for 1.77% of its healthy period (limit 1%), about 340 ms after a stall of about 140 ms. The campaign ended there; the fourth process was not run | MEASURED; the cause of the stall is UNVERIFIED | E12 sec. 2 | none |
| <a id="c51"></a>C51 | The 1% limit was carried over from a 60 s to a 20 s period, which cut the tolerated time from about 600 to 200 ms. This is a weakness of the validation design | Record | E12 sec. 2 | none |
| <a id="c52"></a>C52 | Two baseline events started the drain with 22% and 41% more backlog than the model. In both, a periodic `UpdateShard` waited for the held lock | MEASURED (coincidence in time); cause INFERRED | E12 sec. 5; `decision-framework/phase2-val/posthoc2.txt` | `data/clearance_events.csv`, Fig. 6 |
| <a id="c53"></a>C53 | Model and test harness order raw and SDK arrivals differently. For the fix at 8 s the model's own output would change from 11.349 to 11.418 s, and from 5.48 to 5.42 s of refused traffic. The locked value of 5.45 s is the midpoint of the analytical formula's range. The locked values were not changed | ANALYTICAL | E12 sec. 6; E10 (`raw_model`) | none |
| <a id="c54"></a>C54 | Below a service rate of 67.5/s (fix) or 68.0/s (baseline) the clearance would leave the accepted range | ANALYTICAL | E11 `decision-framework/phase2-val-plan/check.txt` | none |

### Decision

| ID | Claim | Class | Original evidence | Dataset, figure |
|---|---|---|---|---|
| <a id="c55"></a>C55 | Decision: keep the fix, do not optimize now | Record | E12 sec. 8; E17 sec. 1 | Fig. 10 |
| <a id="c56"></a>C56 | Most alternatives would turn refusals into waiting. A smaller blocking scope creates additional proof obligations for RangeID fencing, reader safety and task tracking; it was not shown to be impossible. All alternatives are unvalidated candidates | INFERRED. No alternative was implemented or measured | E13 sec. 3.3 and 11.1; E06 sec. 9.2; AI agent review of edition 1 (see [ADJUDICATION.md](ADJUDICATION.md)) | Fig. 10 |
| <a id="c73"></a>C73 | Existing metrics cannot count the sequence "uncertain, then definitely failed": they are recorded per attempt, inside the retry client. `UpdateShard` latency and errors are recorded, without a shard label. With the fix, logged errors contain "an earlier attempt may have committed", but not every path logs them | SOURCE-CONFIRMED. No signal was tried in a deployment | E18: `common/persistence/client/factory.go:212–218`, `common/persistence/persistence_metric_clients.go:188–200` and `:1419–1424`, `common/persistence/error_type.go:17–19`, `service/history/shard/context_impl.go:500–509`; E13 sec. 9 | Fig. 10 |
| <a id="c57"></a>C57 | Five re-entry conditions, and how the known backoff wait and the concurrency-8 blocking are to be read | Record | E12 sec. 8; E17 sec. 5 | Fig. 10 |

### Not established

| ID | Item | Class | Recorded in |
|---|---|---|---|
| <a id="c58"></a>C58 | ±30% accuracy of the model, with or without instrumentation | UNVERIFIED | E12 sec. 6 |
| <a id="c59"></a>C59 | Whether undispatched baseline workflows stay undispatched permanently | UNVERIFIED | E16 `performance-review/independent-review-package/OPEN_QUESTIONS.md` |
| <a id="c60"></a>C60 | Whether this defect caused the incident in issue #14003 | UNVERIFIED | E16; E17 sec. 3 |
| <a id="c61"></a>C61 | Production frequency, lock durations, performance and sustainable capacity | UNVERIFIED | E13 sec. 9; E17 sec. 3 |
| <a id="c62"></a>C62 | MySQL, multi-node Cassandra, multi-cluster replication | UNVERIFIED | E17 sec. 3 |
| <a id="c63"></a>C63 | Repeated faults on a real database, long-term stability | UNVERIFIED | E17 sec. 3 |
| <a id="c64"></a>C64 | Statistical equivalence of instrumented and plain binaries at concurrency 1 | UNVERIFIED | E09 sec. 3; E17 sec. 3 |

**Note 1.** The denominator 3,075 counts all shard-1 requests of the three events, including the 2 s before the
fault. `data/fault_events.csv` counts from the faulted request on, so its denominators are smaller (2,922 raw and
2,925 SDK). `data/request_outcomes.csv` holds both the hold arrivals and the full window. The failure counts, 404 and 14,
are the same in all three. Faulted requests are in none of these denominators; they are counted separately.

## Claims that cannot be traced completely

| Item | What is missing |
|---|---|
| First run of the calibration's synthetic controls | The full output of that failed run was not kept. The calibration report discloses it |
| "Registered before the run" (Phase 1, locked predictions) | Only local file times and checksums. No external timestamp or notary |
| "The checker caught all 12 tampered logs" (Step B) | The tampered inputs are preserved. No checker output on them exists |
| Aborted first formal run of Step B | Its first test harness and binaries were not kept. The run supports no claim |
| 19 analysis and report files of the decision framework (E13, E14 and their outputs) | Their checksums were first recorded at closure. That does not prove they were unchanged before |
| Reader behavior (C05) | Explains the measurements and matches the source, but no test observed the reader directly |

No claim in the reports depends on evidence that could not be found.
