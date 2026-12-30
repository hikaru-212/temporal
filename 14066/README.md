# When a retry hides an uncertain write: Temporal Server study

What happens when a database write *may* have committed, its retry *definitely* fails, and only the second result is
reported? A workflow can exist, and its client can be told that it started, while its first task is not dispatched.

This package studies that defect in Temporal Server ([issue #14066](https://github.com/temporalio/temporal/issues/14066)),
its fix ([PR #14067](https://github.com/temporalio/temporal/pull/14067)), and what the fix costs.

**Author:** Yen-Hua Chen ([@hikaru-212](https://github.com/hikaru-212)), who also wrote the issue and the PR
([disclosure](README.md#disclosure)).

**Read:** [Report](REPORT.md) · [繁體中文報告](REPORT.zh-TW.md) · [Evidence ledger](EVIDENCE.md)

**Short on time:** the [maintainer evidence package](maintainer-evidence/) has the key results on one page, and checks them
offline against selected original logs:

```bash
cd maintainer-evidence && python3 -I -B verify.py
```

## Results

| Question | Result |
|---|---|
| **Correctness** | With lock-hold faults, 179 of 180 committed workflows were not dispatched in the observed window in the baseline, and 0 of 180 with the fix |
| **Normal operation** | About 2 ns per write; no slowdown beyond the A/A control on PostgreSQL |
| **Fault, 3 s lock hold** | No failures. Requests waited, about 1 s longer than in the baseline |
| **Fault, 5.4 and 8 s lock hold** | Clients without retry lost about 5.4 s worth of traffic per event. At 50 requests/s and 8 s, 404 of the 600 that arrived during the hold failed (67.3%; 13.1% of the full 41 s window) |
| **Go SDK clients** | Retries hid the refusals at 20 and 40/s, with a slowest success of 9.56 s of the 10 s budget. At 50/s, 14 of 603 failed (2.3%) |
| **Other shard** | No failed request, but short delays near the refusals: slowest request about 90 ms at 20/s, 267 ms at 50/s (median events). Cause unverified |

The baseline returned fewer errors in the same faults. That is not better: it reported success for workflows that were
not dispatched.

## Decision

**Keep the fix. Do not optimize it now.** The cost comes mainly from the time a database lock is held, and nothing shows how
often that happens in production. No alternative was tested, so none can be called safe. The report lists the evidence
that would reopen the question, and what must be observable first.

## Limits

- One ARM64 host, PostgreSQL 13.5, moderate load. **No production performance or capacity.** Production frequency is unknown,
  which does not mean rare.
- Only 1, 3, 5.4 and 8 s lock holds. A model reaches to about 10.9 s; beyond that it expects more refusals.
- **All six independent predictions of the recovery model are INCONCLUSIVE.** The model is not validated.
- The instrumentation check at concurrency 8 is a **FAIL**.
- MySQL and multi-node Cassandra were not tested.
- Selected representative experiments are now reproducible through the
  [maintainer evidence package](maintainer-evidence/). So far they were rerun only on the host of the study.
- The complete historical experiment archive remains private. Not all Edition 2 experiments can be reproduced from the
  public package.

## Contents

| File | Content |
|---|---|
| [REPORT.md](REPORT.md), [REPORT.zh-TW.md](REPORT.zh-TW.md) | Complete report. Section 1 is a one-page summary |
| [EVIDENCE.md](EVIDENCE.md) | 74 claims with class and original evidence |
| [ERRATA.md](ERRATA.md) | Accepted corrections |
| [REVISIONS.md](REVISIONS.md), [ADJUDICATION.md](ADJUDICATION.md) | Review by a separate AI agent, and its outcome |
| [REPRODUCIBILITY.md](REPRODUCIBILITY.md) | What can be reproduced, and how |
| [data/](data/), [figures/](figures/), [scripts/](scripts/) | 17 datasets, 10 figures, and the scripts that build and check them |
| [maintainer-evidence/](maintainer-evidence/) | One-page summary, offline check, selected original logs, and a reproducer. It has its own checksums and license notes |
| [LICENSE-CC-BY-4.0](LICENSE-CC-BY-4.0), [LICENSE-MIT](LICENSE-MIT) | License texts; see [Licenses](README.md#licensing) |

Check the package with Python 3, without further dependencies:

```bash
sha256sum --quiet -c SHA256SUMS && python3 -I scripts/verify_report.py
```

This check and `figures.py` need only this package. `extract.py`, and `verify_report.py` with an archive path, need the
private archive ([REPRODUCIBILITY.md](REPRODUCIBILITY.md)).

## Status

- **Research:** completed, closed with limitations on 2026-12-23.
- **Report:** edition 2, prepared for publication on 2026-12-29. [REVISIONS.md](REVISIONS.md) lists all changes.
- **Maintainer evidence package:** added on 2026-12-30. The data, conclusions and evidence classes of edition 2 are
  unchanged. Where its report and ledger say that the experiments and raw logs are not in the package, they describe
  edition 2 without this addition.

<a id="disclosure"></a>

## Authorship and AI assistance

This is an independent contributor research study by Yen-Hua Chen (@hikaru-212), the author of Temporal issue #14066 and
PR #14067. It is not an official Temporal engineering assessment. The conclusions are the author's responsibility.

AI tools assisted code analysis, experiment development, verification and report preparation. Separate AI agents reviewed
the evidence and the report. These automated reviews are not human peer review. The author reviewed and adjudicated the
findings and is responsible for the final conclusions.

<a id="licensing"></a>

## Licenses

Copyright (c) 2026 Yen-Hua Chen.

| Content | Files | License |
|---|---|---|
| Original reports and research documentation | All `*.md` files, `SHA256SUMS` | [CC BY 4.0](LICENSE-CC-BY-4.0) |
| Original figures and visualizations | `figures/*.svg` | [CC BY 4.0](LICENSE-CC-BY-4.0) |
| Original curated datasets | `data/*.csv`, `data/SOURCES.sha256` | [CC BY 4.0](LICENSE-CC-BY-4.0) |
| Original Python scripts and other executable code | `scripts/*.py` | [MIT](LICENSE-MIT) |

Third-party materials, if any, keep their original licenses and are not relicensed here. This includes the license texts
themselves. Temporal is a project of its own authors; this package cites its source code and claims no rights to it.
