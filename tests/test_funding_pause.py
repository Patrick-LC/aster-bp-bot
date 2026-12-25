"""Exercise the actual futures loop with a UTC clock and in-memory exchanges."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from tests.fakes.fake_aster import FakeTradeDAO
from tests.fakes.fake_bp import FakeMarketsDAO, FakeOrderDAO


class EndOfSample(Exception):
    """Stop the otherwise infinite loop at a controlled sleep boundary."""


@pytest.fixture
def loop(monkeypatch, patch_time, fake_clock):
    m = patch_time
    markets, orders, trade = FakeMarketsDAO(), FakeOrderDAO(), FakeTradeDAO()
    cfg = {
        "bp": {"api_public_key_b64": "", "api_secret_key_b64": ""},
        "aster": {"api_key": "", "api_secret": ""},
        "trade": {"between_legs_sleep": 0, "cycle_sleep": 60},
    }
    state = SimpleNamespace(
        clock=fake_clock, markets=markets, orders=orders, trade=trade,
        config=cfg["trade"], start=datetime(2026, 1, 1, 7, 56, tzinfo=timezone.utc),
        cycles=[], sends=[], waits=[],
    )

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz == timezone.utc
            return state.start + timedelta(seconds=fake_clock.time())

    def sleep(seconds):
        if seconds == 0:  # zero delay between legs in the fixture
            return
        assert seconds > 0
        state.waits.append(seconds)
        assert len(state.waits) <= 30, "unexpected sleep loop"
        if fake_clock.time() >= state.duration:
            raise EndOfSample
        fake_clock.sleep(seconds)

    def run(duration=0):
        state.duration = duration
        with pytest.raises(EndOfSample):
            m.main()

    state.run = run
    monkeypatch.setattr(m, "datetime", Clock)
    monkeypatch.setattr(m.time, "sleep", sleep)
    monkeypatch.setattr(m.sys, "argv", ["hedge", "in-memory.yaml"])
    monkeypatch.setattr(m, "load_config", lambda _: cfg)
    monkeypatch.setattr(m, "BackpackClient", lambda **kw: SimpleNamespace(debug=False))
    monkeypatch.setattr(m, "AsterFuturesClient", lambda **kw: object())
    monkeypatch.setattr(m, "MarketsDAO", lambda _: markets)
    monkeypatch.setattr(m, "OrderDAO", lambda _: orders)
    monkeypatch.setattr(m, "TradeDAO", lambda _: trade)
    cycle = m.execute_hedge_cycle

    def traced_cycle(*args, **kwargs):
        state.cycles.append(fake_clock.time())
        assert len(state.cycles) <= 10, "unexpected new cycle"
        return cycle(*args, **kwargs)

    monkeypatch.setattr(m, "execute_hedge_cycle", traced_cycle)
    for dao, method in ((orders, "execute"), (trade, "place_order")):
        def record(*args, send=getattr(dao, method), **kwargs):
            state.sends.append(fake_clock.time())
            return send(*args, **kwargs)
        monkeypatch.setattr(dao, method, record)
    return state


def test_no_cycle_or_order_during_pause(loop):
    loop.run()
    observed = (len(loop.orders.execute_calls), len(loop.trade.place_calls))
    assert observed == (0, 0)
    assert loop.cycles == []
    assert loop.waits


@pytest.mark.parametrize("hour", [0, 8, 16])
def test_resume_only_at_settlement(loop, hour):
    loop.start = loop.start.replace(hour=hour, minute=0) - timedelta(minutes=5)
    loop.run(duration=300)
    before = sum(t < 300 for t in loop.sends)
    at_settlement = loop.sends.count(300)
    print(
        f"[sample] UTC {hour:02}:00 | calls in last 5 min: {before} | "
        f"calls at settlement: {at_settlement}"
    )
    assert before == 0
    assert loop.cycles == [300]
    assert loop.sends == [300] * 4
    assert [o["side"] for o in loop.orders.execute_calls] == ["Ask", "Bid"]
    assert [o["side"] for o in loop.trade.place_calls] == ["BUY", "SELL"]


@pytest.mark.parametrize("hour", [0, 8, 16])
def test_five_minute_boundary_is_inclusive(loop, hour):
    loop.start = loop.start.replace(hour=hour, minute=0) - timedelta(minutes=5)
    loop.run()
    assert loop.sends == []
    assert loop.cycles == []


@pytest.mark.parametrize("minutes", [0, 3])
def test_outside_configured_window_still_trades(loop, minutes):
    loop.config["stop_before_funding_minutes"] = minutes
    loop.run()
    assert loop.cycles == [0]
    assert loop.sends == [0] * 4


def test_one_second_before_pause_and_after_wakeup(loop):
    loop.start = loop.start.replace(minute=54, second=59)
    loop.run(duration=301)
    assert loop.cycles == [0, 301]
    assert loop.sends == [0] * 4 + [301] * 4


def test_custom_window_is_used_by_wait_and_recheck(loop):
    loop.start = loop.start.replace(minute=51)
    loop.config["stop_before_funding_minutes"] = 10
    loop.run(duration=540)
    assert loop.cycles == [540]
    assert loop.sends == [540] * 4


@pytest.mark.parametrize("value", [-1, 480, 0.5, "off"])
def test_invalid_window_does_not_trade(loop, value):
    loop.config["stop_before_funding_minutes"] = value
    with pytest.raises(ValueError, match="stop_before_funding_minutes"):
        loop.run()
    assert not loop.cycles and not loop.sends


def test_no_old_price_used_if_first_quote_arrives_during_pause(loop, monkeypatch):
    loop.start = loop.start.replace(minute=54, second=59)
    ticker = loop.markets.ticker

    def late_ticker(symbol):
        loop.clock.sleep(1)
        return ticker(symbol)

    monkeypatch.setattr(loop.markets, "ticker", late_ticker)
    loop.run()
    assert loop.sends == []


@pytest.mark.parametrize("leg", [1, 2])
def test_fill_at_cutoff_does_not_trigger_aster_order(loop, monkeypatch, m, leg):
    loop.start = loop.start.replace(minute=54, second=59)
    get = loop.orders.get

    def delayed_fill(**kwargs):
        if len(loop.orders.execute_calls) == leg:
            loop.clock.sleep(1)
        return get(**kwargs)

    monkeypatch.setattr(loop.orders, "get", delayed_fill)
    with pytest.raises(m.FundingHalt):
        loop.run()
    assert len(loop.orders.execute_calls) == leg
    assert len(loop.trade.place_calls) == leg - 1
    assert loop.sends == [0] * (leg * 2 - 1)


def test_second_leg_pauses_if_delay_reaches_window(loop, m):
    loop.start = loop.start.replace(minute=54, second=59)
    loop.config["between_legs_sleep"] = 1
    with pytest.raises(m.FundingHalt):
        loop.run(duration=5)
    assert loop.sends == [0, 0]


@pytest.mark.parametrize("leg", [1, 2])
def test_relist_blocked_on_both_legs_at_cutoff(loop, monkeypatch, m, leg):
    loop.start = loop.start.replace(minute=54, second=50)
    get = loop.orders.get

    def pending(**kwargs):
        if len(loop.orders.execute_calls) == leg:
            return {"status": "New"}
        return get(**kwargs)

    monkeypatch.setattr(loop.orders, "get", pending)
    with pytest.raises(m.FundingHalt):
        loop.run(duration=11)
    assert loop.clock.time() == 10
    assert len(loop.orders.execute_calls) == leg
    assert len(loop.trade.place_calls) == leg - 1
    assert loop.sends == [0] * (leg * 2 - 1)
