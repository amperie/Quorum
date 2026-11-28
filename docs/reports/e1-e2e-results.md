# E1 end-to-end results

> Recorded report retained as evidence, not recomputed by the documentation audit.
> Interpret its own configuration, source attribution and limitations; current
> interfaces and verification are indexed in [../README.md](../README.md).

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

Verification: 15 completed full runs, 15 exact replays, 250 fake target calls, zero live calls. Production source unchanged from `a2841c9`. Both paired profile tests passed in 1,775.52 seconds (29m35s); all final metric/accounting/privacy assertions were then rechecked on all 15 recorded runs.

[Machine-readable results and provenance](e1-e2e-results.json) | [Suite commands and coverage](../end-to-end-tests.md)
