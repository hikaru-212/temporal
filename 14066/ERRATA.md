# Errata

The original reports are frozen and were not edited. This file lists the accepted corrections to them. **The reports
in this package already use the corrected values.** Archive locations are given in [EVIDENCE.md](EVIDENCE.md).

## 1. Corrections accepted at closure

| # | Original statement | Correction | Effect |
|---|---|---|---|
| CL1 | Final validation report, sec. 8: the fix reacquires the shard in milliseconds, and no recovery step can obviously be shortened | **Too strong.** If the lock is released during the backoff, recovery takes about another 0.6 s ([C27](EVIDENCE.md#c27)) | The decision not to optimize stays. Shortening the backoff had already been considered |
| CL2 | Re-entry condition 4: reacquiring takes hundreds of ms although the lock is free | The known backoff wait is not new evidence. The condition needs a delay outside the backoff, or proof of real impact in production | Clarifies the condition |
| CL3 | Re-entry condition 5: clearly different behavior at higher concurrency | The blocking at concurrency 8 is a known result, not new evidence | Clarifies the condition |
| CL4 | Checksums of the archive | 20 files were in no manifest; 19 of them had their first checksum recorded at closure. Some old `.sha256` files are historical snapshots and do not match by design | Limits what the checksums prove |
| CL5 | Some early status documents of the archive | Outdated. The closure index gives the current state | None on results |

## 2. Review package (E1 to E6)

| # | Original statement | Correction |
|---|---|---|
| E1 | Fault clear to dispatch was 828 ms for the 8 s hold | **1,710 ms** [1,688, 1,729]. 828 ms belongs to the 3 s hold |
| E2 | Write path cited as `context_impl.go`, about lines 280–295 | `CreateWorkflowExecution` is at **575–593**. The described mechanism is right |
| E3 | Slowest SDK request: 8,847 ms against 7,073 ms in the baseline | The baseline value is **7,075 ms**. 7,073 ms is the raw client |
| E4 | Derivation of "1.8 to 1.9 s longer" | The figures are the paired differences: **+1,803 ms** (CI 1,612 to 2,189) for 8 s and **+1,946 ms** (CI 1,819 to 2,094) for the release in backoff |
| E5 | "130/137 SDK requests ended with `DeadlineExceeded`" | These are the **baseline and fix counts**, not 130 of 137 |
| E6 | Concurrency-8 p99 difference on shard 2: raw clients only, +52.9 ms | The SDK difference is larger: **+61.4 ms** (CI 1.8 to 75.0). Still inconclusive (3 processes, disturbance on the host) |

## 3. Discrepancies recorded earlier (P1 to P7)

| # | Discrepancy |
|---|---|
| P1 | Early documents describe stage 11B as final and refer to issue #14003. The defect is filed as #14066, with PR #14067 |
| P2 | The archive's root manifest does not cover the later stages. Those have their own manifests |
| P3 | Two environment files record Go 1.25.8, the version of the shell. The binaries embed Go 1.27.4 |
| P4 | The reproduction command of Step B lacks its arguments. It must read only the per-process logs |
| P5 | A list of "unrelated" host processes also contains processes of the study itself |
| P6 | "12 kinds of tampering" includes one control that was added in an amendment. No checker output on the tampered files exists |
| P7 | A plain count of `--- FAIL` in the matrix logs gives 87/40/0, because it includes parent tests. The leaf scenarios give **77/32/0** |

## 4. Phase 1

| # | Original statement | Correction |
|---|---|---|
| H1 | The gate violation is "the case that the plan registered in advance" | The limit and the stop rule were set in advance. That this check would fail, and why, was decided afterwards |
| H2 | "Registered in advance" | A local record: lock file at 10:01:07 UTC, first process at 10:02:27 UTC. No external timestamp |
| H3 | List of possible follow-up tests | Omitted a high-load test at concurrency 8 |

## 5. Decision framework

| # | Original statement | Correction |
|---|---|---|
| D1 | Backlog converges in the tested range | Shown for 3 s and 5.4 s holds. The 8 s data at concurrency 1 end before clearance (censored) |
| D2 | A recovery attempt takes 5 s, and the shard stops after 5 minutes | With concurrency above 1 it first waits for writes in progress. After 5 minutes a new context starts; there is no overall limit |
| D3 | No self-amplifying loop in one shard | Only the loop through database writes is excluded |
| D4 | No data on consecutive faults | Two earlier data sets have them |
| D5 | Clearance "not observed" in 3 of 8 events | Includes 2 events that ended in the last 60 ms |
| D6 | Clearance times with a service rate of 79.5/s only | Replaced by a range of service rates |
| D7 | No demonstrated stability risk | In simulation, sustained uncertain writes with partly failing recovery caused many timeouts ([C41](EVIDENCE.md#c41)) |
| D8 | 5.45 s of refused traffic per event as a general value | A special case ([C21](EVIDENCE.md#c21)). It is not a conservative estimate |

## 6. Final validation

| # | Item | Correction |
|---|---|---|
| V1 | Stop rule for the healthy period | The 1% limit was taken over from a 60 s period without adjustment ([C51](EVIDENCE.md#c51)). The verdicts stay as they are |
| V2 | First run of the synthetic controls: 3 mismatches | The expected values of the synthetic cases were wrong. The judging program and the gate were not changed. Corrected before the lock |
| V3 | Order of raw and SDK arrivals in model and harness | Differs ([C53](EVIDENCE.md#c53)). The locked predictions were not changed |

## 7. This package

Values that differ from the originals only because of the calculation:

| Item | Original | This package |
|---|---|---|
| Wait after a release in backoff | "512 to 639 ms". This is the range of the four per-process medians in Step B (median 569 ms), not of single events | The dataset lists single events: 456 to 650 ms in Step B and Phase 1 together. The plain median of the 8 Step B events is 593.6 ms |
| "3 to 6 ms" from release to recovery | Rounded | 70 valid events without a release in backoff: 69 took 2.5 to 6.0 ms (8 of them below 3 ms), one Step B event took 22.6 ms |
| Denominator at 50/s | 3,075 requests, including 2 s before the fault | The dataset counts from the faulted request on: 2,922 raw, 2,925 SDK |

## 8. Corrections after the review of edition 1 (I1 to I8)

Edition 1 of this package was reviewed by a separate AI agent. [ADJUDICATION.md](ADJUDICATION.md) records the decision on every
proposed correction. These corrections also affect the original reports, which stay as they are:

| # | Original statement | Correction |
|---|---|---|
| I1 | Step B report, sec. 4: the effect is limited to the faulted shard. Decision framework, sec. 11.1, and edition 1: no spread observed | True for errors only. The slowest requests of the other shard took longer near the refusals, at all three loads ([C70](EVIDENCE.md#c70)). The cause is UNVERIFIED |
| I2 | Decision framework, sec. 8.4: rating "acceptable within the tested range" (one shard, about 25% load). It names one observation that would change the rating: latency of shard 2 related to the time of the fault | That relation has been observed. This package does not use the rating. The same table names "shard 2 affected" as a reason to look at isolation again; section 10.3 of the report says why the decision was still kept |
| I3 | "Slowest SDK success 8.8 s" (edition 1), next to 9.98 s for another load | 8.8 s is a median of medians, 9.98 s a maximum. The report now lists both statistics for every campaign; the slowest success at 20/s was 9.56 s ([C17](EVIDENCE.md#c17)) |
| I4 | 13.1% and 0.46% failures at 50/s, without the length of the window | These refer to 41 s windows. Of the requests that arrived during the hold, 67.3% and 2.3% failed ([C18](EVIDENCE.md#c18)) |
| I5 | "More than 5 s refuses about 5.4 s worth of traffic" (edition 1, README) | Measured at 5.4 and 8 s; the model reaches to about 10.9 s; more refusals are expected beyond ([C21](EVIDENCE.md#c21)) |
| I6 | "The refusals were accurate" (edition 1) | True for requests that never reached the store. The faulted request itself also received `Unavailable`, although its workflow was committed ([C72](EVIDENCE.md#c72)) |
| I7 | Edition 1: the third validation process was stopped | It completed all six events and was then judged invalid. The fourth process was not run ([C50](EVIDENCE.md#c50)) |
| I8 | Edition 1: retries do not add database writes; the Cassandra case is rare; a smaller blocking scope threatens the invariant | Narrowed to what was observed: no added *create* attempts ([C36](EVIDENCE.md#c36)); frequency not measured; additional proof obligations, not impossibility ([C56](EVIDENCE.md#c56)) |

No locked prediction, verdict or original measurement was changed.
