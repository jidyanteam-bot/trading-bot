import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mobile"))
sys.path.insert(0, os.path.dirname(__file__))

import binance_live as bl  # noqa: E402
import secure_store  # noqa: E402
from fake_binance import FakeBinance  # noqa: E402


@pytest.fixture
def fake():
    f = FakeBinance()
    yield f
    f.stop()


def client(f, testnet=False, **kw):
    return bl.Client(kw.get("key", f.key), kw.get("secret", f.secret), testnet=testnet, base=f.url)


def test_connect_checks_signature_and_permissions(fake):
    p = client(fake).connect()
    assert p["can_trade"] and not p["withdrawals"] and p["checked"]
    with pytest.raises(bl.BinanceError) as e:
        client(fake, secret="wrong").connect()
    assert e.value.code == -1022 and "secret" in bl.explain(e.value)
    with pytest.raises(bl.BinanceError) as e:
        client(fake, key="other").connect()
    assert e.value.code == -2015


def test_key_that_can_withdraw_is_refused():
    f = FakeBinance(withdrawals=True)
    try:
        with pytest.raises(bl.BinanceError) as e:
            client(f).connect()
        assert "WITHDRAW" in str(e.value)
    finally:
        f.stop()


def test_buy_places_protective_oco(fake):
    c = client(fake)
    c.connect()
    r = c.buy_protected("BTC/USDT", 20, stop=49000, target=52000, max_order=50)
    assert r["protected"] and r["qty"] > 0 and abs(r["spent"] - 20) < 0.1
    oco = fake.lists[-1]
    assert oco["side"] == "SELL" and oco["abovePrice"] == "52000" and oco["belowStopPrice"] == "49000"
    assert float(oco["quantity"]) <= 20 / 50000 * 0.999 + 1e-9          # fee in BTC deducted
    assert len(c.open_orders("BTC/USDT")) == 2


def test_limits_and_rules_are_enforced(fake):
    c = client(fake)
    c.connect()
    with pytest.raises(bl.BinanceError, match="above your limit"):
        c.buy_protected("BTC/USDT", 30, 49000, 52000, max_order=25)
    with pytest.raises(bl.BinanceError, match="minimum"):
        c.buy_protected("BTC/USDT", 3, 49000, 52000, max_order=25)
    with pytest.raises(bl.BinanceError, match="Not enough"):
        c.buy_protected("BTC/USDT", 500, 49000, 52000, max_order=1000)
    with pytest.raises(bl.BinanceError, match="no longer fit"):
        c.buy_protected("BTC/USDT", 10, 51000, 52000, max_order=25)
    assert not any(p == "/api/v3/order" for _, p, _ in fake.calls)         # nothing was bought


def test_sell_all_cancels_protection_first(fake):
    c = client(fake)
    c.connect()
    c.buy_protected("BTC/USDT", 20, 49000, 52000, max_order=50)
    r = c.sell_all("BTC/USDT")
    assert r["qty"] > 0 and fake.bal["BTC"][0] < 1e-5 and not fake.orders
    with pytest.raises(bl.BinanceError, match="No BTC"):
        c.sell_all("BTC/USDT")


def test_rounding_helpers():
    assert bl.fmt_dec(bl.floor_step(0.000399, "0.00001")) == "0.00039"
    assert bl.fmt_dec(bl.round_tick(52000.126, "0.01")) == "52000.13"


def test_secure_store_roundtrip(tmp_path):
    assert secure_store.load(str(tmp_path)) is None
    secure_store.save(str(tmp_path), {"key": "a", "secret": "b", "testnet": True})
    assert secure_store.load(str(tmp_path))["secret"] == "b"
    assert oct(os.stat(tmp_path / secure_store.FILE).st_mode)[-3:] == "600"
    secure_store.clear(str(tmp_path))
    assert secure_store.load(str(tmp_path)) is None


def test_pasted_key_with_spaces_and_bad_input():
    f = FakeBinance()
    try:
        c = bl.Client(" " + f.key[:30] + "\n" + f.key[30:] + " ", f.secret + "\n", testnet=False, base=f.url)
        assert c.connect()["can_trade"]
        with pytest.raises(bl.BinanceError) as e:
            bl.Client("", "", testnet=False, base=f.url).account()
        assert e.value.code == -2
        with pytest.raises(bl.BinanceError) as e:
            bl.Client("مفتاح", f.secret, testnet=False, base=f.url).account()
        assert e.value.code == -2014
    finally:
        f.stop()


def test_unreachable_server_is_a_network_error():
    c = bl.Client("k", "s", testnet=False, base="http://127.0.0.1:9", timeout=2)
    with pytest.raises(bl.BinanceError) as e:
        c.account()
    assert e.value.code == -1 and "Network error" in bl.explain(e.value)


def test_wrong_phone_clock_and_kept_alive_connection():
    f = FakeBinance(usdt=50)
    try:
        c = bl.Client(f.key, f.secret, testnet=False, base=f.url)
        c.offset_ms = -120_000                    # phone clock 2 minutes behind
        p = c.connect()                           # resyncs once and succeeds
        assert p["can_trade"] and p["orders"] == [] and abs(c.offset_ms) < 5000
        for _ in range(5):                        # repeated refreshes on the kept-alive connection
            snap = c.snapshot()
        assert snap["balances"][0]["asset"] == "USDT"
    finally:
        f.stop()


def test_buy_is_never_sent_twice_on_a_dropped_connection(monkeypatch):
    f = FakeBinance(usdt=100)
    try:
        c = bl.Client(f.key, f.secret, testnet=False, base=f.url)
        import http.client
        real = http.client.HTTPConnection.getresponse
        state = {"n": 0}

        def flaky(self):
            if self._method == "POST":
                state["n"] += 1
                raise http.client.RemoteDisconnected("dropped")
            return real(self)
        monkeypatch.setattr(http.client.HTTPConnection, "getresponse", flaky)
        with pytest.raises(bl.BinanceError) as e:
            c.buy_protected("BTC/USDT", 10, 49000, 52000, 25)
        assert e.value.code == -1 and state["n"] == 1 and "may have been placed" in e.value.msg
    finally:
        f.stop()


def test_diagnose_report(monkeypatch):
    f = FakeBinance(usdt=10)
    try:
        monkeypatch.setattr(bl, "LIVE", f.url)
        monkeypatch.setattr(bl, "TESTNET", "http://127.0.0.1:9")          # testnet unreachable
        orig = bl.Client.__init__

        def init(self, key, secret, testnet=True, base=None, timeout=10):
            orig(self, key, secret, testnet, base if base and "data-api" not in base else (f.url if base else None), 2)
        monkeypatch.setattr(bl.Client, "__init__", init)
        rep = {step: (good, detail) for step, good, detail in bl.diagnose(f.key, f.secret)}
        assert rep["Internet"][0] and rep["Binance (real)"][0] and not rep["Binance Testnet"][0]
        assert rep["Key format"][0] and rep["Key on real Binance"][0] and not rep["Key on Testnet"][0]
        rep = {step: (good, detail) for step, good, detail in bl.diagnose("short", "x")}
        assert not rep["Key format"][0] and "Key on real Binance" not in rep
    finally:
        f.stop()
