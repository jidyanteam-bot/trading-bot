import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mobile"))
sys.path.insert(0, os.path.dirname(__file__))

import binance_live as bl  # noqa: E402
import live_bot  # noqa: E402
from fake_binance import FakeBinance  # noqa: E402

BAR = [1000]


@pytest.fixture
def fake(monkeypatch):
    f = FakeBinance(usdt=100.0, price=50000.0)
    side = {"v": "HOLD"}

    def analyze(sym, market, mode, settings):
        p = f.price
        return {"symbol": sym, "side": side["v"], "price": p, "stop": p * 0.98, "target": p * 1.04,
                "bar_time": BAR[0], "confidence": 80}
    monkeypatch.setattr(live_bot.engine, "analyze", analyze)
    f.side = side
    yield f
    f.stop()


def bot(f, **cfg):
    b = live_bot.LiveBot(lambda: bl.Client(f.key, f.secret, testnet=False, base=f.url))
    b.start(live_bot.LiveConfig(symbols=["BTC/USDT"], **cfg))
    return b


def test_buys_once_per_signal_with_protection(fake):
    b = bot(fake, amount=10)
    fake.side["v"] = "BUY"
    ev = b.cycle({})
    assert any(e.startswith("Bought BTC/USDT") for e in ev) and len(fake.lists) == 1
    assert b.positions["BTC/USDT"]["list_id"] == 1
    b.cycle({})                                   # same candle, same signal: no second buy
    assert len(fake.lists) == 1 and b.day_trades == 1


def test_take_profit_fill_is_detected(fake):
    b = bot(fake, amount=10)
    fake.side["v"] = "BUY"
    b.cycle({})
    fake.side["v"] = "HOLD"
    fake.move_price(52500)                        # above target 52000
    ev = b.cycle({})
    assert any("take profit" in e for e in ev) and not b.positions, ev
    assert b.closed[-1]["pnl"] > 0 and b.day_pnl > 0


def test_sell_signal_exits_only_robot_position(fake):
    b = bot(fake, amount=10)
    fake.side["v"] = "BUY"
    b.cycle({})
    fake.bal["BTC"][0] += 0.01                    # the user's own coins
    BAR[0] += 60
    fake.side["v"] = "SELL"
    ev = b.cycle({})
    assert any("sell signal" in e for e in ev) and not b.positions
    assert 0.01 <= fake.bal["BTC"][0] < 0.01 + 1e-5   # user's coins untouched (only fee dust left)


def test_daily_loss_limit_stops_robot(fake):
    b = bot(fake, amount=10, daily_loss=0.1)
    fake.side["v"] = "BUY"
    b.cycle({})
    fake.side["v"] = "HOLD"
    fake.move_price(48000)                        # stop loss hit
    b.cycle({})
    ev = b.cycle({})
    assert not b.running and "daily loss" in b.stop_reason, ev


def test_limits_positions_and_trades(fake):
    b = bot(fake, amount=10, max_trades_day=1)
    fake.side["v"] = "BUY"
    b.cycle({})
    b.close_all()
    BAR[0] += 60
    ev = b.cycle({})
    assert not b.running and "trade limit" in b.stop_reason and len(fake.lists) == 1, ev


def test_invalid_key_stops_immediately(fake):
    b = live_bot.LiveBot(lambda: bl.Client("wrong", fake.secret, testnet=False, base=fake.url))
    with pytest.raises(bl.BinanceError):
        b.start(live_bot.LiveConfig(symbols=["BTC/USDT"]))


def test_withdrawal_key_refused():
    f = FakeBinance(withdrawals=True)
    try:
        b = live_bot.LiveBot(lambda: bl.Client(f.key, f.secret, testnet=False, base=f.url))
        with pytest.raises(bl.BinanceError, match="WITHDRAW"):
            b.start(live_bot.LiveConfig())
    finally:
        f.stop()


def test_state_roundtrip(fake):
    b = bot(fake, amount=12)
    fake.side["v"] = "BUY"
    b.cycle({})
    b2 = live_bot.LiveBot.from_dict(b.to_dict())
    assert b2.running and b2.cfg.amount == 12 and "BTC/USDT" in b2.positions
