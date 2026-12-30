# Reproducibility

## What can be reproduced

| Step | Needs | Command |
|---|---|---|
| Figures from the datasets | This package | `python3 -I scripts/figures.py` |
| Headline numbers, links, wording, claims | This package | `python3 -I scripts/verify_report.py` |
| Datasets from the original evidence | The private archive | `python3 -I scripts/extract.py EVIDENCE_ROOT` |
| Existence and checksums of the original evidence | The private archive | `python3 -I scripts/verify_report.py EVIDENCE_ROOT` |
| Layout check of the figures, with PNG previews | A DejaVu Sans font file | `python3 -I scripts/preview.py FONT.ttf OUTPUT_DIR` |
| Key results from selected original logs | The [maintainer evidence package](maintainer-evidence/) | `cd maintainer-evidence && python3 -I -B verify.py` |
| Selected representative experiments | The same package and Go; for the database experiments also Docker | See its [README](maintainer-evidence/README.md) |
| All other experiments | Harness, binaries and raw logs in the private archive; PostgreSQL 13.5 and Cassandra 5.0.9 | Not public |

Selected representative experiments are now reproducible through the maintainer evidence package. So far they were rerun
only on the host of the study. The complete historical experiment archive remains private. Not all Edition 2 experiments
can be reproduced from the public package.

Run the commands in the root of the package. `figures.py` and `extract.py` overwrite their outputs with identical
bytes; `sha256sum -c SHA256SUMS` confirms this.

## Datasets

Every dataset except `backlog_series.csv` has the columns `evidence_class` and `source`. `source` is a path in the
archive. `SOURCES.sha256` lists the checksums of all 42 source files.

| File | Content | Unit and denominator |
|---|---|---|
| `correctness_matrix.csv` | Failures in 148 scenarios | Leaf scenarios, not parent tests |
| `dispatch_outcomes.csv` | Committed faulted workflows and how many were not dispatched | Workflows. The window starts at the lock release; `window_of` says which workflows it covers |
| `fault_events.csv` | 186 lock-hold events of five campaigns | One row per event. Failed traffic = final failures of raw clients ÷ their arrival rate |
| `request_outcomes.csv` | What became of every request, per campaign, hold, version and client | Requests. `hold_arrivals`: arrived while the lock was held. `full_window`: all requests of the events. "Unfinished" is the state at the lock release. Faulted requests are in separate columns |
| `other_shard_latency.csv` | Requests of the shard without a fault, per event | ms. The window of 5.0 to 6.6 s after the faulted request is the same for both versions and empty for 3 s holds. It was chosen after the data were seen |
| `recovery_components.csv` | Parts of the recovery, Step A | ms. Median and range of per-process medians |
| `recovery_timeline.csv` | One 8 s event of the fix | ms after the request |
| `backlog_series.csv` | Unfinished requests on shard 1, 12 events. MEASURED | Requests, every 0.2 s. Columns: process, event, hold |
| `clearance_events.csv` | Backlog, service rate and clearance per event | Includes the invalid process V3-base, marked in `valid_for_verdict` |
| `calibration.csv` | Throughput, service rate, healthy latency | Requests/s; ms |
| `healthy_path.csv` | Paired comparisons without faults | See the `unit` column |
| `attempts.csv` | RPCs and store attempts per logical request | Requests that arrived during the hold, Step B |
| `instrumentation_io8.csv` | Overhead comparison at concurrency 8 | % of the value without instrumentation |
| `predictions.csv` | Locked predictions, ranges, observations, verdicts | s. Full precision as locked |
| `sensitivity_model.csv` | Clearance from the model | s. Model output, not data |
| `repeated_fault_model.csv` | Smallest safe gap between faults | s. Model output, not data |
| `level2_simulated_faults.csv` | Completion on a simulated store | % of requests |

No value was estimated to fill a gap. Empty cells mean "not applicable" or "not recorded".

## Locked files of the original study

SHA-256 of the files that fix the rules and predictions, as recorded at closure:

| File in the archive | SHA-256 |
|---|---|
| `decision-framework/phase2-pi/LOCK` | `3e659ad3139360a83e1777a616fd9013b11f0f951e5c33c36b93e5f30d5090af` |
| `decision-framework/phase2-cal/LOCK` | `6e83d150f35f22cc482976726b861e462cc785b9513d5f32adea0377334e5f81` |
| `decision-framework/phase2-cal/prediction/prediction.json` | `32d12a6b20dc4ff258c6dd3c962651009b5e0a0ef474832f88c925dc92eeb4ae` |
| `decision-framework/phase2-cal/prediction/PREDICTION-LOCK` | `5a0b0996d8c82489a205ceccf51f31d33e1f4dc6bc46e2007b5dd72b8870f9b4` |
| `decision-framework/phase2-val/LOCK` | `d3feaf22d4908a4f54704c9c2891dc1381498f1018e70a6eca2be6b5d8350d32` |
| `decision-framework/phase2-val/phase2-val-report.zh-TW.md` | `370e12111362bfc2d6b9d191915e9b0fa9f32bc2abcf51b34c1155a0b6e5380e` |

## Limits

- The checksums show that a file has not changed since its checksum was recorded. They do not prove when it was made.
- `verify_report.py` checks numbers, links and wording. It cannot judge whether an interpretation is right. Edition 1
  passed it with several misleading statements ([REVISIONS.md](REVISIONS.md)).
- `request_outcomes.csv` and `other_shard_latency.csv` were added in edition 2 from the same preserved logs. They are
  analyses after the fact, not registered measurements.
