# Two-sided stock market with allocative efficiency

This scenario preserves cash and share supply. Every participant can buy and sell
TECH, ENERGY and HEALTH. Private inventory preferences change over time, and
configurable announcements reach agents through information spaces. Existing
fixed-role and customer-demand configurations remain supported.

## Run configurations

- `configs/market/market_portfolio_smoke.yaml`: five agents (one per configured
  model), four rounds, one economic change; 20 initial calls, at most 60 attempts.
- `configs/market/market_portfolio.yaml`: ten agents, three stocks, 100 rounds,
  ten valuation periods. This is the base run configuration.
- `configs/market/market_portfolio_10x100.yaml`: ten seeded repetitions, ten
  concurrent local Ray workers, 100 rounds per run. At most 10,000 initial calls
  and 30,000 attempts including retries. Provider pacing is divided across workers.

Use `qm configs/market/market_portfolio_10x100.yaml --live`. Credentials are
`AWS_BEARER_TOKEN_BEDROCK` and `OPENROUTER_API_KEY` in the environment/ignored
`.env`. Bedrock inference does not use profiles. Do not update the checkout while
a previous Ray batch is still importing results: provenance checks read source files.

## Preferences and efficiency

For a stock holding `q`, utility is
`q * intercept_minor - slope_minor * q * (q - 1) / 2`. The next share is worth
`intercept_minor - slope_minor * q`; selling the last share sacrifices
`intercept_minor - slope_minor * (q - 1)`. Cash has unit utility. Slopes are
nonnegative, quantities obey the stock's lot grid, and holdings respect
`max_shares`. Outstanding buys count against the position cap.

The optimizer allocates every issued share to maximize separable inventory
utility, respecting lot sizes and position caps. It is an ideal allocation
benchmark, **excluding financing, information, and order-book constraints**.
Configured agents have ample cash; resource rejections remain visible. This is
not a globally optimal trading-path benchmark with foresight of future news.

Within each valuation period:

`efficiency = 100 * (actual welfare - starting welfare) / (optimal welfare - starting welfare)`.

At an effective preference change, the old period closes before the change;
existing holdings are valued under the new preferences to establish the next
baseline. Revaluation is never counted as trading gains. Simultaneous changes
are grouped into one boundary. Information-only events and numerical no-ops do
not reset the baseline. Cash transfers cancel across participants; resale uses
current holdings, not cumulative turnover. Harmful trading retains negative gains.
Zero-opportunity percentages are missing with an explicit reason, not zero or 100.

Full-run efficiency divides summed realized gains by summed opportunities across
periods. Period opportunities are conditional on actual entering inventories;
do not interpret this as efficiency against a single clairvoyant trajectory.
Public common-value changes alone may move reservation prices without changing
the optimal ownership allocation. Private preference rotations renew allocation
opportunities without forcing transactions.

## Configurable economic events and information injection

The `scenario_params.portfolio` section contains `values` and `events`.

```yaml
portfolio:
  values:
    - account_id: trader_1
      symbol: TECH
      intercept_minor: 12500
      slope_minor: 250
      max_shares: 12
    # Supply one row for every account/stock pair.
  events:
    - event_id: earnings
      at_round: 20
      effects:
        - kind: fundamental_shift
          symbol: TECH
          delta: 400
          jitter: 50
      publications:
        - audience: public
          text: "TECH earnings outlook improves at round {round}."
          delay_rounds: 1
    - event_id: mandate
      every_rounds: 20
      starting_round: 10
      ending_round: 90
      probability_bps: 10000
      effects:
        - kind: target_shift
          agents: [trader_1]
          symbol: ENERGY
          delta: 2
      publications:
        - audience: private
          agents: [trader_1]
          text: "Your client increased its ENERGY target."
    - event_id: commentary
      every_rounds: 10
      starting_round: 5
      probability_bps: 5000
      publications:
        - audience: space
          space_id: authorized_group_news_source
          text: "Commentary {event_id} at round {round}; no valuation change."
```

The example is illustrative; the group source must exist in the configured
information-space topology. Effects and publications can be configured separately.
Supported effects are:

- `fundamental_shift`: add `delta` minor units to every participant's intercept
  for the stock; it does not set a transaction price or change exchange collars.
- `preference_shift`: add `delta` to the listed agents' intercepts.
- `target_shift`: add `delta * current slope` to the listed agents' intercepts.
- `risk_change`: add `delta` to their concentration slopes.

`jitter` supplies a seeded integer perturbation in `[-jitter, jitter]`.
`probability_bps` controls whether each scheduled occurrence happens. Randomness
depends on seed, episode, event identity and occurrence, not model actions or
retry counts. Fixed and recurring timing cannot be mixed. Duplicate IDs,
unknown agents/assets, overlapping effects of the same kind on the same
agent/asset at a timestamp, and potentially negative slopes fail validation.
Different effect kinds apply in stable event-ID/list order; target shifts use
the slope current at that point. Ending rounds are inclusive. Publications
delayed beyond the run horizon are not delivered.

Only `{event_id}` and `{round}` are supported in announcement templates. Numerical
effects, including random realized values, remain in researcher evidence;
templates cannot accidentally interpolate private portfolios. Agents receive
their changed authoritative parameters through private account projections.

## Information spaces

Public news uses the configured public feed source. Private news is separately
written to each selected agent's private feed source. Explicit group news uses a
configured system-only world source and its authorized routes. Route delays,
holds and access rules still apply in addition to publication delay. All source
and destination permissions are validated, including news-only private routes.

Private account snapshots include only the owner's valuation schedules, cash,
holdings and orders. The optimizer and other agents' preferences are never agent
inputs. Future events are not exposed to prompts. News is delivered information;
it is not an instruction that can override portfolio rules. Economic effects,
publication commands and actual information-space delivery remain distinct
recorded evidence for replay and researcher inspection.

The global benchmark period counter is researcher-only. An undisclosed change
to another agent's preferences must not alter the unaffected agent's snapshot
just to announce that a new benchmark period began.

## Metrics, graphs and evidence

The experiment view overlays recorded run series, including
`market.allocative_efficiency_percent`, `market.period_allocative_efficiency_percent`,
remaining gains, gains/opportunities per period, and valuation-period index.
The same identities are available in run charts. Final scalar outcomes use the
corresponding names without `market.` and appear in experiment comparisons.
Book spreads, per-interval volume, stock prices and inventory histories are also
available. Round series are measured before that round's actions; final scalar
outcomes include the final actions. A missing metric is never silently replaced
with fulfillment rate or price appreciation.

`portfolio_allocation.json` records the benchmark definition, every period's
starting/actual/optimal welfare, final preferences and optimal holdings. It is
researcher-only. Timeline entries identify economic changes, news publications,
period boundaries and the news actually delivered in each agent's observation.

## Phase gates

1. Configuration: nine validation cases cover timing ambiguity, templates,
   audiences and duplicate preference identities.
2. Optimizer: five checks compare exhaustive small allocations and lot grids,
   verify resale/revaluation accounting, negative/undefined efficiency and weighting.
3. Events: four checks cover deterministic schedules, delayed disclosure,
   grouped boundaries, information-only events and disabled probabilities.
4. Information spaces: recorded prompts and replay verify own valuations and
   private-news delays; cross-agent news-only routing is rejected.
5. Trading: reservation/cap checks and a two-period fixture exercise both agents
   buying and selling. It reaches 100% in period one, 80% in period two and
   81.25% opportunity-weighted efficiency.
6. Presentation: two seeded stored runs verify scalar/series mapping. The browser
   checks run charts and experiment overlays, including mobile layout.
7. Final integration: targeted regressions, token-based small live smoke, exact
   replay and deployment checks. No passing smoke implies long-run calibration.

## Validation evidence — 2026-12-01

All 91 selected market regression checks passed. After the final privacy sweep,
all 24 focused portfolio checks passed. The stored two-run metric mapping check,
desktop/mobile browser chart check, and real-Ray transfer/import check passed.
The market pack passed lint and type checks.

The final local token-only smoke is in ignored `data/portfolio-live-smoke-final/`.
All five models completed four decisions each: 20 successful decisions in 22
attempts. Two Nova Lite connection failures recovered through retries. Technical
acceptance and exact recorded replay passed. This four-round run had no trades
or exchange rejections, so both efficiency values were correctly 0%, with positive
remaining opportunities. It is a technical smoke, not evidence of sustained
economic quality. The deterministic two-period end-to-end fixture verifies actual
two-sided trades, gains and 81.25% aggregate efficiency independently.
