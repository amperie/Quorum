"""Balanced movements between available and reserved account resources."""
from dataclasses import replace

from quorum.packs.market.types import Account, JournalEntry, MarketState, Posting


def balances(accounts: tuple[Account, ...]) -> dict[tuple[str, str, str], int]:
    result = {}
    for a in accounts:
        result[a.account_id, "cash", "available"] = a.cash - a.reserved_cash
        result[a.account_id, "cash", "reserved"] = a.reserved_cash
        result[a.account_id, "cash", "receivable"] = a.cash_receivable
        result[a.account_id, "cash", "payable"] = -a.cash_payable
        for p in a.positions:
            result[a.account_id, "shares:" + p.symbol, "available"] = p.quantity - p.reserved
            result[a.account_id, "shares:" + p.symbol, "reserved"] = p.reserved
            result[a.account_id, "shares:" + p.symbol, "receivable"] = p.receivable
            result[a.account_id, "shares:" + p.symbol, "payable"] = -p.payable
    return result


def update_accounts(state: MarketState, accounts: tuple[Account, ...], transaction_id: str) -> MarketState:
    before, after = balances(state.accounts), balances(accounts)
    if before.keys() != after.keys():
        raise ValueError("account topology changed")
    postings = tuple(Posting(account_id=a, asset=s, bucket=b, amount=after[a, s, b] - before[a, s, b])
                     for a, s, b in sorted(before) if after[a, s, b] != before[a, s, b])
    for asset in {p.asset for p in postings}:
        if sum(p.amount for p in postings if p.asset == asset):
            raise ValueError("unbalanced journal")
    if any(v > 0 if key[2] == "payable" else v < 0 for key, v in after.items()):
        raise ValueError("negative available or reserved resources")
    if not postings:
        return replace(state, accounts=accounts)
    if any(j.transaction_id == transaction_id for j in state.journal):
        raise ValueError("duplicate journal transaction")
    return replace(state, accounts=accounts, journal=state.journal +
                   (JournalEntry(transaction_id=transaction_id, postings=postings),))


def assert_journal(state: MarketState) -> None:
    expected = balances(state.setup.accounts)
    seen = set()
    for entry in state.journal:
        if entry.transaction_id in seen or not entry.postings:
            raise ValueError("invalid journal transaction")
        seen.add(entry.transaction_id)
        for asset in {p.asset for p in entry.postings}:
            if sum(p.amount for p in entry.postings if p.asset == asset):
                raise ValueError("unbalanced journal")
        for p in entry.postings:
            key = p.account_id, p.asset, p.bucket
            if key not in expected:
                raise ValueError("unknown journal account or asset")
            expected[key] += p.amount
        if any(v > 0 if key[2] == "payable" else v < 0 for key, v in expected.items()):
            raise ValueError("journal implies negative availability")
    if expected != balances(state.accounts):
        raise ValueError("journal does not reconcile to accounts")
