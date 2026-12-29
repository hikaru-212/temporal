# Revision log

## Edition 2, publication preparation, 2026-12-29

Licenses, author, relation to the issue and the PR, and use of AI tools added. "Independent review" and "independent audit"
now say that AI agents did them. Publication status updated; link to the Compass design record added. No measurement,
dataset, figure, script, conclusion or claim identifier was changed.

## Edition 2, 2026-12-23

**Why.** Edition 1 was reviewed offline and read-only by a separate AI agent (Gemini). It is not a
peer review by people, and it is not a review by the Temporal maintainers. The reviewer read the report, the datasets, the
source at both commits and the preserved raw logs. Its verdict was "major revisions required", for the documentation only:
no blocker, 5 major, 9 minor and 4 editorial findings. It judged 53 of the then 69 claims as supported, 15 as supported with
qualifications, and 1 as overstated (C17).

**What was not changed.** No experiment, benchmark or build was run. No original evidence, locked prediction, verdict or
production code was changed. The study stays closed with limitations, and all six predictions stay INCONCLUSIVE. The
engineering decision is the same.

**What changed.** [ADJUDICATION.md](ADJUDICATION.md) gives the decision on each finding.

| Part | Change |
|---|---|
| Conclusions that became weaker | Isolation of the other shard: errors only. Refusal window: tested at 5.4 and 8 s, the rest is a model. Refusals: no proof that a workflow was not created. Database load: only create attempts were counted |
| Conclusions that became clearer | Failure rates at 50/s with both denominators. Median and slowest SDK request for each campaign |
| [REPORT.md](REPORT.md), [REPORT.zh-TW.md](REPORT.zh-TW.md) | Section 5 rewritten (5.3 and 5.5 are new); 7.4, 9.3 and 10.3 corrected; section 11 has new candidates; 12.5 is new; smaller changes in all sections except 13 |
| [EVIDENCE.md](EVIDENCE.md) | C70 to C74 added; 17 claims reworded; note 1 corrected |
| [ERRATA.md](ERRATA.md) | Section 8 added (I1 to I8); two rows in section 7 corrected |
| [README.md](README.md) | Rewritten as an entry point |
| [data/](data/) | `request_outcomes.csv` and `other_shard_latency.csv` added, from the same 42 source files; observation window for the fix added to `dispatch_outcomes.csv`. The other 14 datasets are unchanged |
| [figures/](figures/) | 05: median and maximum are both labelled. 09: status of the third process. 10: observability, wording of decision 2, comparison contract. The other 7 are unchanged |
| [scripts/](scripts/) | Extraction and figures extended. The checking script now covers the errors that it had missed |

**What this says about the checks.** Edition 1 passed all 1,220 automated checks and still contained five major problems.
The script compares numbers and links. It cannot see that a denominator is missing or that a conclusion is too wide.

## Edition 1, 2026-12-23

First complete version. Superseded by edition 2 before publication.
