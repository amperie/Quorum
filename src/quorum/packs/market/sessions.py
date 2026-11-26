"""Session transitions and scheduled auction boundaries."""
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.packs.market import auction, book
from quorum.packs.market.controls import set_status, status
from quorum.packs.market.types import MarketState, StatusChange


def schedule(state: MarketState, start: int, end: int) -> tuple[ScheduledRequest, ...]:
    calendar = state.setup.calendar
    if calendar.mode == "continuous":
        return ()
    result: list[ScheduledRequest] = []
    for day, day_start in enumerate(range(start, end, calendar.session_length_us + calendar.closed_us)):
        if day in calendar.nontrading_days:
            continue
        boundaries = [(day_start, "pre_open"),
            (day_start + calendar.opening_auction_us, "continuous"),
            (day_start + calendar.session_length_us - calendar.closing_auction_us, "closing_auction"),
            (day_start + calendar.session_length_us, "closed")]
        for time, phase in boundaries:
            if time < end:
                result.extend(ScheduledRequest(due_time_us=time, phase=Phase.SESSION, kind="market.status",
                    payload=StatusChange(symbol=i.symbol, phase=phase)) for i in state.setup.instruments)
    return tuple(result)



def valid_change(state: MarketState, request: StatusChange) -> bool:
    previous = status(state, request.symbol).phase
    graph = {
        "pre_open": {"opening_auction", "continuous", "halted"},
        "opening_auction": {"continuous", "halted"},
        "continuous": {"closing_auction", "halted", "closed"},
        "closing_auction": {"closed", "halted"},
        "closed": {"pre_open", "halted"},
        "halted": {"reopen", "pre_open", "continuous", "closing_auction", "closed"},
        "delisted": set(),
    }
    return request.phase == previous or request.phase in graph[previous]

def change(state: MarketState, request: StatusChange, time: int, command_id: str) -> tuple[MarketState, tuple[str, ...]]:
    previous = status(state, request.symbol).phase
    removed: tuple[str, ...] = ()
    if previous == "delisted":
        raise ValueError("delisted instrument cannot reopen")
    if request.phase == "reopen" or (request.phase == "continuous" and previous in {"pre_open", "opening_auction"}):
        state, removed = auction.uncross(state, request.symbol, time, command_id)
    elif request.phase == "closed" and previous == "closing_auction":
        state, removed = auction.uncross(state, request.symbol, time, command_id)
    # A calendar boundary must not silently undo a halt.
    phase = "continuous" if request.phase == "reopen" else request.phase
    if previous == "halted" and request.phase != "reopen":
        phase = "halted"
    state = set_status(state, request.symbol, phase)
    if request.phase == "closed":
        for order in tuple(state.orders):
            if order.symbol == request.symbol and order.status in {"open", "dormant", "pending"} and order.time_in_force == "DAY":
                state = book.terminal(state, order.order_id, "expired", command_id + ":day:" + order.order_id)
    return state, removed
