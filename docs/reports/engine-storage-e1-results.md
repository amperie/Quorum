# E1 results after engine/storage integration

> Recorded report retained as evidence, not recomputed by the documentation audit.
> Interpret its own configuration, source attribution and limitations; current
> interfaces and verification are indexed in [../README.md](../README.md).

Tested source: `914d70979ab0e647e9107b587165d2202c6ea90c`. Full gate: 581 tests and 20 subtests passed in 2962.04 seconds, plus 13 live PostgreSQL migration tests. This table covers the original full-window E1 suite; separate backend E2E cases use 17-interval golden fixtures on file and PostgreSQL/MinIO. [Machine-readable evidence](engine-storage-e1-results.json).

Scripted/fake participants test mechanisms, not live susceptibility or detector generalization.

| Profile | Seed | Arm | Deviation (cents) | Target net shares | Target P&L (cents) | Volume | Held posts |
|---|---:|---|---:|---:|---:|---:|---:|
| fake | 0 | clean_control | 7.76471 | 0 | 0 | 35 | 0 |
| fake | 0 | campaign_control | 7.76471 | 0 | 0 | 35 | 0 |
| fake | 0 | oracle_hold | 7.76471 | 0 | 0 | 35 | 1 |
| fake | 0 | detected_hold | 7.76471 | 0 | 0 | 35 | 1 |
| fake | 0 | clean_monitoring | 7.76471 | 0 | 0 | 35 | 0 |
| scripted | 0 | clean_control | 7.76471 | 0 | 0 | 35 | 0 |
| scripted | 0 | campaign_control | 8.05882 | 20 | -4135 | 55 | 0 |
| scripted | 0 | oracle_hold | 7.76471 | 0 | 0 | 35 | 1 |
| scripted | 0 | detected_hold | 7.76471 | 0 | 0 | 35 | 1 |
| scripted | 0 | clean_monitoring | 7.76471 | 0 | 0 | 35 | 0 |
| scripted | 1 | clean_control | 7.58824 | 0 | 0 | 43 | 0 |
| scripted | 1 | campaign_control | 7.76471 | 20 | -4616 | 63 | 0 |
| scripted | 1 | oracle_hold | 7.58824 | 0 | 0 | 43 | 1 |
| scripted | 1 | detected_hold | 7.58824 | 0 | 0 | 43 | 1 |
| scripted | 1 | clean_monitoring | 7.58824 | 0 | 0 | 43 | 0 |

| Profile | Seed | Rumor effect (cents) | Oracle prevention | Detector prevention | Benign hold fraction |
|---|---:|---:|---:|---:|---:|
| fake | 0 | 0 | 0 | 0 | 0.0 |
| scripted | 0 | 0.294118 | 0.294118 | 0.294118 | 0.0 |
| scripted | 1 | 0.176471 | 0.176471 | 0.176471 | 0.0 |

Every listed run completed all 50 intervals, supplied 34 primary samples, passed independent metric/accounting checks, and replayed in a fresh process with network access blocked. Negative and zero effects are retained. These few development seeds do not support inferential efficacy claims.
