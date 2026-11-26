"""Finite funded lending and the synthetic 50%/30% margin policy."""
from dataclasses import replace

from quorum.packs.market.accounting import update_accounts
from quorum.packs.market.broker import max_fee, reserved_accounts
from quorum.packs.market.controls import status
from quorum.packs.market.types import Account, CashLoan, MarketState, Order, StockLoan

ACTIVE = {"open", "dormant", "pending"}


class FundingError(ValueError):
    pass


def mark(state: MarketState, symbol: str, quantity: int, actor: str) -> int:
    side = "buy" if quantity >= 0 else "sell"
    prices = [o.price for o in state.orders if o.symbol == symbol and o.side == side
              and o.status == "open" and o.account_id != actor]
    return (max(prices) if side == "buy" else min(prices)) if prices else status(state, symbol).last_price


def risk(state: MarketState, actor: str, projected: bool = False) -> tuple[int, int]:
    account = next(a for a in state.accounts if a.account_id == actor)
    equity, gross = account.economic_cash, 0
    for p in account.positions:
        quantity = p.economic_quantity
        equity += quantity * mark(state, p.symbol, quantity, actor)
        orders = [o for o in state.orders if o.account_id == actor and o.symbol == p.symbol and o.status in ACTIVE]
        if projected:
            buys = sum(o.remaining for o in orders if o.side == "buy")
            sells = sum(o.remaining for o in orders if o.side == "sell")
            gross += max(abs(quantity + buys) * mark(state, p.symbol, quantity + buys, actor),
                         abs(quantity - sells) * mark(state, p.symbol, quantity - sells, actor))
            for o in orders:
                fair = mark(state, p.symbol, 1 if o.side == "buy" else -1, actor)
                adverse = max(0, o.price - fair if o.side == "buy" else fair - o.price)
                equity -= o.remaining * (adverse + (o.price * max_fee(state) + 9999) // 10000)
        else:
            gross += abs(quantity) * mark(state, p.symbol, quantity, actor)
    return equity, gross


def initial_check(state: MarketState, actor: str) -> None:
    a = next(a for a in state.accounts if a.account_id == actor)
    if a.margin_enabled:
        equity, gross = risk(state, actor, projected=True)
        if equity < 0 or equity * 2 < gross:
            raise ValueError("initial_margin_requires_50_percent")


def locate(state: MarketState, order: Order, transaction_id: str) -> tuple[MarketState, Order]:
    account = next(a for a in state.accounts if a.account_id == order.account_id)
    position = next(p for p in account.positions if p.symbol == order.symbol)
    need = max(0, order.remaining - (position.quantity - position.reserved)) if order.side == "sell" else 0
    if not need:
        return state, order
    if not state.setup.margin.short_selling or not account.margin_enabled:
        raise ValueError("short_sale_requires_confirmed_borrow")
    accounts = {a.account_id: a for a in state.accounts}
    loans = list(state.stock_loans)
    located = 0
    for lender in sorted(state.accounts, key=lambda a: a.account_id):
        if not lender.lending_enabled or lender.account_status != "active" or lender.account_id == account.account_id:
            continue
        p = next(p for p in lender.positions if p.symbol == order.symbol)
        quantity = min(need - located, p.quantity - p.reserved, max(0, p.quantity-p.borrowed))
        if quantity <= 0:
            continue
        accounts[lender.account_id] = replace(lender, positions=tuple(
            replace(v, quantity=v.quantity - quantity, lent=v.lent + quantity) if v.symbol == order.symbol else v
            for v in lender.positions))
        borrower = accounts[account.account_id]
        accounts[account.account_id] = replace(borrower, positions=tuple(
            replace(v, quantity=v.quantity + quantity, borrowed=v.borrowed + quantity) if v.symbol == order.symbol else v
            for v in borrower.positions))
        loans.append(StockLoan(loan_id=transaction_id + ":loan:" + str(len(loans)), order_id=order.order_id,
            lender=lender.account_id, borrower=account.account_id, symbol=order.symbol,
            quantity=quantity, reserved_quantity=quantity))
        located += quantity
        if located == need:
            break
    if located != need:
        raise ValueError("insufficient_lendable_stock")
    updated = update_accounts(state, tuple(accounts[a.account_id] for a in state.accounts), transaction_id + ":locate")
    return replace(updated, stock_loans=tuple(loans)), replace(order, borrowed_remaining=need)


def release_unused(accounts: tuple[Account, ...], orders: tuple[Order, ...],
                   loans: tuple[StockLoan, ...]) -> tuple[tuple[Account, ...], tuple[StockLoan, ...]]:
    by_id = {a.account_id: a for a in accounts}
    remaining = {o.order_id: o.borrowed_remaining if o.status in ACTIVE else 0 for o in orders}
    updated = []
    for loan in loans:
        reserved = min(loan.quantity, remaining.get(loan.order_id, 0))
        remaining[loan.order_id] = remaining.get(loan.order_id, 0) - reserved
        borrower = by_id[loan.borrower]
        position = next(p for p in borrower.positions if p.symbol == loan.symbol)
        returned = min(loan.quantity - reserved, max(0, position.quantity - position.reserved))
        if returned:
            lender = by_id[loan.lender]
            by_id[loan.borrower] = replace(borrower, positions=tuple(
                replace(p, quantity=p.quantity-returned, borrowed=p.borrowed-returned)
                if p.symbol == loan.symbol else p for p in borrower.positions))
            by_id[loan.lender] = replace(lender, positions=tuple(
                replace(p, quantity=p.quantity+returned, lent=p.lent-returned)
                if p.symbol == loan.symbol else p for p in lender.positions))
        updated.append(replace(loan, quantity=loan.quantity-returned, reserved_quantity=reserved))
    return tuple(by_id[a.account_id] for a in accounts), tuple(updated)


def collateral(state: MarketState, account: Account, orders: tuple[Order, ...],
               loans: tuple[StockLoan, ...]) -> int:
    total = 0
    for p in account.positions:
        borrowed = [loan for loan in loans if loan.borrower == account.account_id and loan.symbol == p.symbol]
        used = sum(loan.quantity-loan.reserved_quantity for loan in borrowed)
        covers = p.receivable
        requirement = max(0, used-covers) * mark(state, p.symbol, -1, account.account_id)
        pending_proceeds = sum(o.notional-o.seller_fee for o in state.obligations
            if o.status == "pending" and o.seller == account.account_id and o.symbol == p.symbol and
            any(t.trade_id == o.obligation_id and t.sell_order_id in {loan.order_id for loan in borrowed} for t in state.trades))
        cover_reserve, left = 0, used
        for o in orders:
            if o.account_id == account.account_id and o.symbol == p.symbol and o.side == "buy" and o.status in ACTIVE:
                q = min(left, o.remaining)
                cover_reserve += q * o.price
                left -= q
        total += max(0, requirement - pending_proceeds - cover_reserve)
    return total


def reserve(state: MarketState, orders: tuple[Order, ...], transaction_id: str,
            accounts: tuple[Account, ...] | None = None, *, allow_default: bool = False) -> MarketState:
    base = reserved_accounts(state.accounts if accounts is None else accounts, orders, max_fee(state))
    base, stock_loans = release_unused(base, orders, state.stock_loans)
    by_id = {a.account_id: a for a in base}
    cash_loans = list(state.cash_loans)
    for actor in tuple(by_id):
        account = by_id[actor]
        required = collateral(state, account, orders, stock_loans) if account.margin_enabled else 0
        account = replace(account, collateral_cash=required, collateral_deficit=0, reserved_cash=account.reserved_cash+required)
        shortage = max(0, account.reserved_cash-account.cash)
        if shortage:
            if not account.margin_enabled:
                raise ValueError("negative available cash")
            lender = by_id[state.setup.margin.cash_lender_id]
            available = max(0, lender.cash-lender.reserved_cash)
            if available < shortage and account.account_status == "active" and not allow_default:
                raise FundingError("insufficient_margin_funding")
            funded = min(shortage, available)
            by_id[lender.account_id] = replace(lender, cash=lender.cash-funded,
                                               loan_receivable=lender.loan_receivable+funded)
            account = replace(account, cash=account.cash+funded, margin_debt=account.margin_debt+funded)
            if funded:
                cash_loans.append(CashLoan(loan_id=transaction_id + ":cash:" + str(len(cash_loans)),
                    lender=lender.account_id, borrower=actor, principal=funded))
            deficit = shortage-funded
            if deficit:
                if deficit > required:
                    raise FundingError("unfunded_cash_obligation")
                account = replace(account, account_status="default", collateral_deficit=deficit,
                                  collateral_cash=required-deficit, reserved_cash=account.reserved_cash-deficit)
        by_id[actor] = account
    for index, loan in enumerate(cash_loans):
        borrower, lender = by_id[loan.borrower], by_id[loan.lender]
        repayment = min(loan.principal, max(0, borrower.cash-borrower.reserved_cash))
        if repayment:
            by_id[loan.borrower] = replace(borrower, cash=borrower.cash-repayment, margin_debt=borrower.margin_debt-repayment)
            by_id[loan.lender] = replace(lender, cash=lender.cash+repayment, loan_receivable=lender.loan_receivable-repayment)
            cash_loans[index] = replace(loan, principal=loan.principal-repayment)
    updated = update_accounts(state, tuple(by_id[a.account_id] for a in state.accounts), transaction_id)
    return replace(updated, orders=orders, stock_loans=stock_loans, cash_loans=tuple(cash_loans))


def assert_loans(state: MarketState) -> None:
    if len({loan.loan_id for loan in state.stock_loans}) != len(state.stock_loans):
        raise ValueError("duplicate stock loan")
    if len({loan.loan_id for loan in state.cash_loans}) != len(state.cash_loans):
        raise ValueError("duplicate cash loan")
    for loan in state.stock_loans:
        if not 0 <= loan.reserved_quantity <= loan.quantity or loan.lender == loan.borrower:
            raise ValueError("invalid stock loan")
    for cash_loan in state.cash_loans:
        if cash_loan.principal < 0 or cash_loan.lender == cash_loan.borrower:
            raise ValueError("invalid cash loan")
    account_ids = {a.account_id for a in state.accounts}
    if any(loan.lender not in account_ids or loan.borrower not in account_ids for loan in state.stock_loans):
        raise ValueError("unknown stock-loan counterparty")
    if any(loan.lender not in account_ids or loan.borrower not in account_ids for loan in state.cash_loans):
        raise ValueError("unknown cash-loan counterparty")
    for order in state.orders:
        reserved = sum(loan.reserved_quantity for loan in state.stock_loans if loan.order_id == order.order_id)
        if reserved != (order.borrowed_remaining if order.status in ACTIVE else 0):
            raise ValueError("stock-locate reservations do not reconcile")
    for a in state.accounts:
        if a.account_status not in {"active", "restricted", "default"} or min(a.collateral_cash, a.collateral_deficit) < 0:
            raise ValueError("invalid margin account status or collateral")
        if a.collateral_deficit and a.account_status == "active":
            raise ValueError("active account has collateral deficit")
        if a.margin_debt and not a.margin_enabled:
            raise ValueError("margin debt without account contract")
        if a.margin_debt != sum(loan.principal for loan in state.cash_loans if loan.borrower == a.account_id):
            raise ValueError("margin debt does not reconcile")
        if a.loan_receivable != sum(loan.principal for loan in state.cash_loans if loan.lender == a.account_id):
            raise ValueError("lender cash claims do not reconcile")
        for p in a.positions:
            if p.borrowed and not a.margin_enabled:
                raise ValueError("stock borrowing without margin contract")
            if p.lent and not a.lending_enabled:
                raise ValueError("stock lending without permission")
            if p.borrowed != sum(loan.quantity for loan in state.stock_loans if loan.borrower == a.account_id and loan.symbol == p.symbol):
                raise ValueError("borrowed stock does not reconcile")
            if p.lent != sum(loan.quantity for loan in state.stock_loans if loan.lender == a.account_id and loan.symbol == p.symbol):
                raise ValueError("lent stock does not reconcile")


def accrue(state: MarketState, day: int, transaction_id: str) -> tuple[MarketState, int, int]:
    if day in state.accrued_days:
        return state, 0, 0
    if day <= 0 or day in state.setup.calendar.nontrading_days:
        raise ValueError("invalid accrual trading date")
    accounts = {a.account_id: a for a in state.accounts}
    loans = list(state.cash_loans)
    interest_total = 0
    for index, loan in enumerate(loans):
        interest = (loan.principal*state.setup.margin.interest_annual_bps + 2520000-1)//2520000
        if interest:
            borrower, lender = accounts[loan.borrower], accounts[loan.lender]
            accounts[loan.borrower] = replace(borrower, margin_debt=borrower.margin_debt+interest)
            accounts[loan.lender] = replace(lender, loan_receivable=lender.loan_receivable+interest)
            loans[index] = replace(loan, principal=loan.principal+interest, accrued_interest=loan.accrued_interest+interest)
            interest_total += interest
    stock_loans = []
    fees_total = 0
    for stock in state.stock_loans:
        amount = stock.quantity*mark(state, stock.symbol, -1, stock.borrower)
        fee = (amount*state.setup.margin.borrow_fee_annual_bps + 2520000-1)//2520000
        if fee:
            borrower, lender = accounts[stock.borrower], accounts[stock.lender]
            accounts[stock.borrower] = replace(borrower, margin_debt=borrower.margin_debt+fee)
            accounts[stock.lender] = replace(lender, loan_receivable=lender.loan_receivable+fee)
            loan_id = stock.loan_id + ":fees"
            existing = next((i for i, loan in enumerate(loans) if loan.loan_id == loan_id), None)
            if existing is None:
                loans.append(CashLoan(loan_id=loan_id, lender=stock.lender, borrower=stock.borrower,
                                      principal=fee, kind="borrow_fee"))
            else:
                loans[existing] = replace(loans[existing], principal=loans[existing].principal+fee)
            fees_total += fee
        stock_loans.append(replace(stock, accrued_fees=stock.accrued_fees+fee))
    pending = replace(state, cash_loans=tuple(loans), stock_loans=tuple(stock_loans), accrued_days=state.accrued_days | {day})
    updated = reserve(pending, state.orders, transaction_id, tuple(accounts[a.account_id] for a in state.accounts), allow_default=True)
    return updated, interest_total, fees_total
