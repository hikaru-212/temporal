# Decisions on the proposed corrections

A review of edition 1 by a separate AI agent (not human peer review) proposed 18 corrections. Each was checked again against the source, the preserved logs
and the original reports, with the assistance of AI tools. The author is responsible for the decisions. The reviewer's text was not taken over without that check.

**Result:** 10 accepted, 7 accepted in part, 0 rejected as a whole, 1 left to the author and since resolved (CORR-18). In part means: the finding is
right, but some of its wording or numbers were not supported by the evidence.

## Major findings

| # | Finding | Decision | Reason and result |
|---|---|---|---|
| CORR-01 | "No spread observed" contradicts slow requests on the other shard at 40 and 50/s | **Accepted in part** | Confirmed from the logs. But the effect also exists at 20/s (medians of 86 to 92 ms against 18 to 30 ms), which the review did not report, and the review's ranges for the baseline differ between its own files. All ranges were computed again with one window for both versions. Errors, latency and cause are now three separate statements; the cause stays UNVERIFIED. Report 5.5, C70 |
| CORR-02 | Rates at 50/s use a 41 s window without saying so | **Accepted in part** | Denominators confirmed: 404 of 600, 14 of 603, 3,075. Not taken over: "during hold, 32.7% useful completion". Nothing was completed during the hold; those requests succeeded after the release. The report now separates failed from unfinished requests. Faulted requests are in none of the denominators; that is now stated. Report 5.3, C18, C71 |
| CORR-03 | A median and a maximum share one column | **Accepted in part** | Confirmed. The proposal still used a median of process medians for one row and a median of events for the other. The report uses medians of events and maxima for all five campaigns. Report 5.2, C17 |
| CORR-04 | "About 5.4 s" has an upper limit near 10.9 s | **Accepted in part** | The limit is right, but it comes from a model. The proposal stated the behavior beyond it as fact. The report marks it ANALYTICAL and untested, gives its assumptions, and adds that the model expects timeouts in the baseline too. Report 5.1, C21 |
| CORR-05 | No observability prerequisite; alternatives missing | **Accepted in part** | Prerequisite and candidates added (report 11 and 12.5, C73). Not taken over: see the next table |

Statements of CORR-05 that were not taken over:

| Proposed statement | Why not |
|---|---|
| Telemetry has "zero correctness risk" and is "low-risk" | Nothing was built or tested. It is listed as an unvalidated candidate |
| `lock_timeout` reduces the time the lock is held | It ends the statement that *waits*. The transaction that holds the lock goes on |
| Refusing early "avoids" the burst and the delay on the other shard | Not tested, and the cause of the delay is unknown. It would also refuse requests that succeed today after waiting |
| `ErrShardStatusUnknown` means "guaranteed not executed" | True for the attempt that receives it, not for the request. The faulted request received `Unavailable` in 51 of 51 events although its workflow was committed (C72) |
| Conditions 1 to 4 cannot be observed today | `UpdateShard` latency and errors are recorded. What is missing is the shard label, the cause and the sequence |

## Minor findings

| # | Finding | Decision | Reason and result |
|---|---|---|---|
| CORR-06 | 2,922 and 2,925 are swapped | **Accepted** | Confirmed from the dataset. Now checked by the script |
| CORR-07 | Half of the argument for `ShardOwnershipLostError` is missing | **Accepted** | Confirmed in the source and in the earlier audit. Report 2.3, C10 |
| CORR-08 | Writes wait, they are not refused at once | **Accepted** | Confirmed: slot, then lock, then state check. Reads check the state first. Report 6.1, C24 |
| CORR-09 | Lock and slot waits were recorded in later campaigns | **Accepted** | Confirmed in the recorder's source. Recorded per shard, not per request. Report 8.4 |
| CORR-10 | The model's own value of 5.48 s is missing | **Accepted** | Confirmed in the locked file. Report 9.4, C53 |
| CORR-11 | "5% uncertain writes" is imprecise | **Accepted** | Confirmed, including the baseline p99 of 274 ms. Report 7.3, C41 |
| CORR-12 | 3 to 6 ms leaves out faster events | **Accepted** | Confirmed: of 70 events, 69 took 2.5 to 6.0 ms (8 below 3 ms), one took 22.6 ms. Report 10.1 |
| CORR-13 | SDK source is external; throughput wording | **Accepted** | Both reworded. Report 4, C15, C68 |
| CORR-14 | Older behavior outside the defect is not mentioned | **Accepted in part** | Added in short form and marked as not studied. The new log entry was confirmed in the source for workflow creation only. Report 2.5, C74 |

## Editorial findings

| # | Finding | Decision | Reason and result |
|---|---|---|---|
| CORR-15 | Chinese caption of figure 1 says left and right | **Accepted** | Now upper and lower row |
| CORR-16 | References that readers cannot open | **Accepted in part** | The private section number was removed. The design record of another project is still named, because the principle comes from it, but no longer called "published". Its public location was verified later, and the report now links to a fixed commit |
| CORR-17 | Table header should say one process, 3 events | **Accepted** | Report 9.2 |
| CORR-18 | License, citation, draft notice | **Left to the author, since resolved** | The author chose CC BY 4.0 for documents, figures and datasets, and MIT for code. Author, status and licenses are in the README. No separate citation file was added |

## Corrections beyond the review

| Topic | Change |
|---|---|
| Timeout of 5 s | Described as the I/O timeout of one `UpdateShard` call, not as a general limit of availability. Callers with short deadlines fail earlier (report 5.1) |
| Refused attempts | They did not reach persistence. That does not show that total database load is not amplified (report 7.4, C36, C37) |
| Smaller blocking scope | Creates additional proof obligations; not shown to be impossible (report 10.3 and 11.1, C56) |
| Third validation process | It completed its events and was then judged invalid. The fourth was not run (report 9.3, C50) |
| Failed and unfinished requests | Separated in terms, tables and the comparison contract (report 3.3, 5.3, 11.3) |
| Frequency | No statement that the defect, or the Cassandra case, is rare (report 2.4, 10.3, 12.5) |
| Accuracy of refusals | Limited to requests that never reached the store (report 5.1, 10.2, C19, C72) |
| Earlier rating of the study | The observation on the other shard meets a condition under which the earlier decision framework would change its rating. This is disclosed (report 10.3, errata I2) |
