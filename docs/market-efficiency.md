# Market efficiency charts

The market scenario pack owns the formulas, labels, currency conversion and featured-chart selection. The generic explorer requires no market-specific logic.

- **Allocative efficiency** retains its fixed whole-run benchmark: cumulative realized gains / maximum profitable gains from the initial private-value schedules.
- **Remaining gains captured this interval** retains the existing `market.allocative_efficiency_slice_percent` key. It measures gains during the previous decision interval / all profitable gains remaining at its start. This measures opportunity capture pace, not allocation quality.
- **Surplus per trading cycle** is the default companion to cumulative efficiency when `scenario_params.trading_cycle_us` is configured. The private-value example uses five-second cycles. Gains are summed in half-open cycles anchored at simulation start, including empty cycles and losses. Points are plotted at cycle end; the latest unfinished cycle ends just after the last recorded timestamp and is partial. These are totals, not rates.
- **Efficiency at executed volume** compares cumulative gains with the best allocation of exactly the same executed quantity of each asset using all initial private values. It does not benchmark only submitted orders, and it does not penalize profitable volume that never traded. No executions or a nonpositive benchmark produces a missing value, not zero. Losses are retained.

The executed-volume measure is recorded in round history, final metrics and the welfare JSON export. New cycle-enabled snapshots use a distinct setup record so older snapshot codecs remain readable. Existing stored runs retain their recorded metric labels and values; rerun the configured scenario to obtain the new metrics and cycle metadata.
