# Rule-based cfsim reconstruction

`cfsim.py` was not supplied or found in the workspace, temporary analysis files,
or Downloads. This implementation reconstructs the described policy; it is not
an exact port and does not claim to reproduce the reported 91.5% mean.

Generate with `python scripts/portfolio_simple_study.py`. The experiment is
`configs/market/market_portfolio_simple_comparison.yaml`: 20 matched seeds, eight
arms, 100 rounds, no live models or provider profiles. The separate
`--benchmark` command runs one full 100-round baseline and prints progress.

Each trader observes the actual delivered public/private Quorum snapshots. It
searches all three stocks and visible levels for the largest estimated total
gain, respecting declining marginal values, cash, existing commitments, lot
sizes, own quotes and position limits. It takes via an IOC limit order; otherwise
it posts halfway between the last price and the least favorable marginal value
of its proposed quantity. Prices round to valid ticks. Ties and quote selection
use the seeded actor RNG. The policy has no LLM, hidden optimizer, private data
from others, memory or cancellation heuristic. Expiry is handled by the exchange.
It waits at the open-order limit. Real quote races/rejections remain possible.

The base has ten traders, three stocks, four shares each, 40 shares per stock,
12-share caps, 12500/10000 first-share values declining by 250, pure preference
flips every ten rounds, five-round quote expiry, six open orders, quantity cap
three and one action per decision. Agents decide from simultaneous snapshots;
Quorum's seeded actor order controls subsequent command arrivals. Matching,
self-trade prevention, settlement, reservation and accounting use the real engine.

The eight arms are:

- Baseline policy.
- One-share cap.
- Two actions per round.
- Eight-share cap plus three actions per round.
- Four inactive traders (two from each preference group), unchanged endowments.
- Clear all active quotes when values change.
- Twenty rounds between preference flips.
- Historical events, including the additional TECH +/-400 fundamental shift.

Multiple-action variants propose at most one order per stock from the same
snapshot and reserve the proposed commitments before choosing another. They
cannot observe intervening fills inside the decision. This convention is explicit
because the unavailable toy code may implement multiple actions differently.

Initial assets/cash/preferences are identical across arms. Changes are limited
to the named treatment. The historical-events arm separates pure toy flips from
the actual recorded experiment's common TECH shocks. The reported 70%, 49%,
97.7%, 99%, 97% and 88–91% are hypotheses, not passing-test thresholds.
Use final settled-state efficiency and opportunity-weighted period accounting;
report arithmetic seed means, worst seed, variation, volume, harmful trades and
rejections without silently excluding failed or incomplete runs.
