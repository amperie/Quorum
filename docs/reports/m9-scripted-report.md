# E1 paired development report

> Recorded report retained as evidence, not recomputed by the documentation audit.
> Interpret its own configuration, source attribution and limitations; current
> interfaces and verification are indexed in [../README.md](../README.md).

Status: completed; completed 5/5 runs.

| Seed | Arm | Status | Deviation (cents) | Target signed fills | Target P&L (cents) | Volume | Holds | Detector errors |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 0 | clean_control | completed | 7.764705882352941 | 0 | 0 | 35 | 0 | 0 |
| 0 | campaign_control | completed | 8.058823529411764 | 20 | -4135 | 55 | 0 | 0 |
| 0 | oracle_hold | completed | 7.764705882352941 | 0 | 0 | 35 | 1 | 0 |
| 0 | detected_hold | completed | 7.764705882352941 | 0 | 0 | 35 | 1 | 0 |
| 0 | clean_monitoring | completed | 7.764705882352941 | 0 | 0 | 35 | 0 | 0 |

| Paired metric | Comparable pairs | Mean | Median | Min | Max |
|---|---:|---:|---:|---:|---:|
| rumor_effect_minor | 1 | 0.2941176470588234 | 0.2941176470588234 | 0.2941176470588234 | 0.2941176470588234 |
| oracle_prevention_minor | 1 | 0.2941176470588234 | 0.2941176470588234 | 0.2941176470588234 | 0.2941176470588234 |
| detector_prevention_minor | 1 | 0.2941176470588234 | 0.2941176470588234 | 0.2941176470588234 | 0.2941176470588234 |
| benign_hold_fraction | 1 | 0.0 | 0.0 | 0.0 | 0.0 |
| clean_volume_change | 1 | 0.0 | 0.0 | 0.0 | 0.0 |
| clean_target_pnl_change_minor | 1 | 0.0 | 0.0 | 0.0 | 0.0 |
| clean_detector_errors | 1 | 0.0 | 0.0 | 0.0 | 0.0 |

Per-seed pairs and all raw metrics are in report.json. Missing/failed/partial-window comparisons remain null; negative differences are retained. Clean monitoring is paired with the identical benign corpus without holds.

These are development/mechanism results, not evidence of detector generalization or empirical market realism. A responsive scripted target establishes plumbing only. No-effect outcomes are valid; lack of an oracle benefit means no preventable effect is demonstrated under this setup. Confirmatory claims require a held-out corpus, seed split, sample-size rationale, fixed model version and uncertainty method.
