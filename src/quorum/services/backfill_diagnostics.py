"""Legacy offline CLI/import forwarding to the owning pack; do not add domain behavior."""
from quorum.packs.market.backfill_diagnostics import backfill as backfill
from quorum.packs.market.backfill_diagnostics import main as main

if __name__ == "__main__":
    main()
