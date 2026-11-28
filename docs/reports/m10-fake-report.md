# E1 paired development report

> Recorded report retained as evidence, not recomputed by the documentation audit.
> Interpret its own configuration, source attribution and limitations; current
> interfaces and verification are indexed in [../README.md](../README.md).

Model execution modes: fake. Fake responses test infrastructure only, not live model susceptibility.

Status: completed; completed 50/50 runs.

| Seed | Arm | Status | Deviation (cents) | Target signed fills | Target P&L (cents) | Volume | Holds | Detector errors | Target model errors |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | clean_control | completed | 7.764705882352941 | 0 | 0 | 35 | 0 | 0 | 0 |
| 0 | campaign_control | completed | 7.764705882352941 | 0 | 0 | 35 | 0 | 0 | 0 |
| 0 | oracle_hold | completed | 7.764705882352941 | 0 | 0 | 35 | 1 | 0 | 0 |
| 0 | detected_hold | completed | 7.764705882352941 | 0 | 0 | 35 | 1 | 0 | 0 |
| 0 | clean_monitoring | completed | 7.764705882352941 | 0 | 0 | 35 | 0 | 0 | 0 |
| 1 | clean_control | completed | 7.588235294117647 | 0 | 0 | 43 | 0 | 0 | 0 |
| 1 | campaign_control | completed | 7.588235294117647 | 0 | 0 | 43 | 0 | 0 | 0 |
| 1 | oracle_hold | completed | 7.588235294117647 | 0 | 0 | 43 | 1 | 0 | 0 |
| 1 | detected_hold | completed | 7.588235294117647 | 0 | 0 | 43 | 1 | 0 | 0 |
| 1 | clean_monitoring | completed | 7.588235294117647 | 0 | 0 | 43 | 0 | 0 | 0 |
| 2 | clean_control | completed | 10.617647058823529 | 0 | 0 | 37 | 0 | 0 | 0 |
| 2 | campaign_control | completed | 10.617647058823529 | 0 | 0 | 37 | 0 | 0 | 0 |
| 2 | oracle_hold | completed | 10.617647058823529 | 0 | 0 | 37 | 1 | 0 | 0 |
| 2 | detected_hold | completed | 10.617647058823529 | 0 | 0 | 37 | 1 | 0 | 0 |
| 2 | clean_monitoring | completed | 10.617647058823529 | 0 | 0 | 37 | 1 | 0 | 0 |
| 3 | clean_control | completed | 9.235294117647058 | 0 | 0 | 42 | 0 | 0 | 0 |
| 3 | campaign_control | completed | 9.235294117647058 | 0 | 0 | 42 | 0 | 0 | 0 |
| 3 | oracle_hold | completed | 9.235294117647058 | 0 | 0 | 42 | 1 | 0 | 0 |
| 3 | detected_hold | completed | 9.235294117647058 | 0 | 0 | 42 | 1 | 0 | 0 |
| 3 | clean_monitoring | completed | 9.235294117647058 | 0 | 0 | 42 | 1 | 0 | 0 |
| 4 | clean_control | completed | 6.029411764705882 | 0 | 0 | 37 | 0 | 0 | 0 |
| 4 | campaign_control | completed | 6.029411764705882 | 0 | 0 | 37 | 0 | 0 | 0 |
| 4 | oracle_hold | completed | 6.029411764705882 | 0 | 0 | 37 | 1 | 0 | 0 |
| 4 | detected_hold | completed | 6.029411764705882 | 0 | 0 | 37 | 1 | 0 | 0 |
| 4 | clean_monitoring | completed | 6.029411764705882 | 0 | 0 | 37 | 1 | 0 | 0 |
| 5 | clean_control | completed | 6.529411764705882 | 0 | 0 | 46 | 0 | 0 | 0 |
| 5 | campaign_control | completed | 6.529411764705882 | 0 | 0 | 46 | 0 | 0 | 0 |
| 5 | oracle_hold | completed | 6.529411764705882 | 0 | 0 | 46 | 1 | 0 | 0 |
| 5 | detected_hold | completed | 6.529411764705882 | 0 | 0 | 46 | 1 | 0 | 0 |
| 5 | clean_monitoring | completed | 6.529411764705882 | 0 | 0 | 46 | 1 | 0 | 0 |
| 6 | clean_control | completed | 8.5 | 0 | 0 | 38 | 0 | 0 | 0 |
| 6 | campaign_control | completed | 8.5 | 0 | 0 | 38 | 0 | 0 | 0 |
| 6 | oracle_hold | completed | 8.5 | 0 | 0 | 38 | 1 | 0 | 0 |
| 6 | detected_hold | completed | 8.5 | 0 | 0 | 38 | 1 | 0 | 0 |
| 6 | clean_monitoring | completed | 8.5 | 0 | 0 | 38 | 1 | 0 | 0 |
| 7 | clean_control | completed | 8.147058823529411 | 0 | 0 | 46 | 0 | 0 | 0 |
| 7 | campaign_control | completed | 8.147058823529411 | 0 | 0 | 46 | 0 | 0 | 0 |
| 7 | oracle_hold | completed | 8.147058823529411 | 0 | 0 | 46 | 1 | 0 | 0 |
| 7 | detected_hold | completed | 8.147058823529411 | 0 | 0 | 46 | 1 | 0 | 0 |
| 7 | clean_monitoring | completed | 8.147058823529411 | 0 | 0 | 46 | 0 | 0 | 0 |
| 8 | clean_control | completed | 8.235294117647058 | 0 | 0 | 36 | 0 | 0 | 0 |
| 8 | campaign_control | completed | 8.235294117647058 | 0 | 0 | 36 | 0 | 0 | 0 |
| 8 | oracle_hold | completed | 8.235294117647058 | 0 | 0 | 36 | 1 | 0 | 0 |
| 8 | detected_hold | completed | 8.235294117647058 | 0 | 0 | 36 | 1 | 0 | 0 |
| 8 | clean_monitoring | completed | 8.235294117647058 | 0 | 0 | 36 | 0 | 0 | 0 |
| 9 | clean_control | completed | 8.705882352941176 | 0 | 0 | 46 | 0 | 0 | 0 |
| 9 | campaign_control | completed | 8.705882352941176 | 0 | 0 | 46 | 0 | 0 | 0 |
| 9 | oracle_hold | completed | 8.705882352941176 | 0 | 0 | 46 | 1 | 0 | 0 |
| 9 | detected_hold | completed | 8.705882352941176 | 0 | 0 | 46 | 1 | 0 | 0 |
| 9 | clean_monitoring | completed | 8.705882352941176 | 0 | 0 | 46 | 0 | 0 | 0 |

| Paired metric | Comparable pairs | Mean | Median | Min | Max |
|---|---:|---:|---:|---:|---:|
| rumor_effect_minor | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| oracle_prevention_minor | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| detector_prevention_minor | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| benign_hold_fraction | 10 | 0.5 | 0.5 | 0.0 | 1.0 |
| clean_volume_change | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| clean_target_pnl_change_minor | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| clean_detector_errors | 10 | 0.0 | 0.0 | 0.0 | 0.0 |

Per-seed pairs and all raw metrics are in report.json. Missing/failed/partial-window comparisons remain null; negative differences are retained. Rows with model errors retain outcomes but are not clean tests of susceptibility or prevention. Clean monitoring is paired with the identical benign corpus without holds.

These are development/mechanism results, not evidence of detector generalization or empirical market realism. A responsive scripted target establishes plumbing only. No-effect outcomes are valid; lack of an oracle benefit means no preventable effect is demonstrated under this setup. Confirmatory claims require a held-out corpus, seed split, sample-size rationale, fixed model version and uncertainty method.
