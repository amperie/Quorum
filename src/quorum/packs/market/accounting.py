"""Balanced movements between available and reserved account resources."""
from dataclasses import replace

from quorum.packs.market.types import Account, Instrument, JournalEntry, MarketState, Posting


def balances(accounts: tuple[Account, ...], instruments: tuple[Instrument, ...] = ()) -> dict[tuple[str, str, str], int]:
    result = {}
    for a in accounts:
        result[a.account_id, "cash", "available"] = a.cash - a.reserved_cash
        result[a.account_id, "cash", "reserved"] = a.reserved_cash
        result[a.account_id, "cash", "receivable"] = a.cash_receivable
        result[a.account_id, "cash", "payable"] = -a.cash_payable
        result[a.account_id, "cash", "debt"] = -a.margin_debt
        result[a.account_id, "cash", "loan_receivable"] = a.loan_receivable
        for p in a.positions:
            result[a.account_id, "shares:" + p.symbol, "available"] = p.quantity - p.reserved
            result[a.account_id, "shares:" + p.symbol, "reserved"] = p.reserved
            result[a.account_id, "shares:" + p.symbol, "receivable"] = p.receivable
            result[a.account_id, "shares:" + p.symbol, "payable"] = -p.payable
            result[a.account_id, "shares:" + p.symbol, "borrowed"] = -p.borrowed
            result[a.account_id, "shares:" + p.symbol, "lent"] = p.lent
    for instrument in instruments:
        result["__issuance", "shares:" + instrument.symbol, "issued"] = -instrument.issued_shares
    return result


def update_accounts(state: MarketState, accounts: tuple[Account, ...], transaction_id: str,
                    instruments: tuple[Instrument, ...] | None = None) -> MarketState:
    instruments = state.instruments if instruments is None else instruments
    before, after = balances(state.accounts, state.instruments), balances(accounts, instruments)
    if before.keys() != after.keys():
        raise ValueError("account topology changed")
    postings = tuple(Posting(account_id=a, asset=s, bucket=b, amount=after[a, s, b] - before[a, s, b])
                     for a, s, b in sorted(before) if after[a, s, b] != before[a, s, b])
    for asset in {p.asset for p in postings}:
        if sum(p.amount for p in postings if p.asset == asset):
            raise ValueError("unbalanced journal")
    if any(v > 0 if key[2] in {"payable", "issued", "debt", "borrowed"} else v < 0 for key, v in after.items()):
        raise ValueError("negative available or reserved resources")
    if not postings:
        return replace(state, accounts=accounts, instruments=instruments)
    if any(j.transaction_id == transaction_id for j in state.journal):
        raise ValueError("duplicate journal transaction")
    return replace(state, accounts=accounts, instruments=instruments, journal=state.journal +
                   (JournalEntry(transaction_id=transaction_id, postings=postings),))


def assert_journal(state: MarketState) -> None:
    expected = balances(state.setup.accounts, state.setup.instruments)
    def invalid(key: tuple[str, str, str], value: int) -> bool:
        return value > 0 if key[2] in {"payable", "issued", "debt", "borrowed"} else value < 0
    negative = {key for key, value in expected.items() if invalid(key, value)}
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
            if invalid(key, expected[key]):
                negative.add(key)
            else:
                negative.discard(key)
        if negative:
            raise ValueError("journal implies negative availability")
    if expected != balances(state.accounts, state.instruments):
        raise ValueError("journal does not reconcile to accounts")
