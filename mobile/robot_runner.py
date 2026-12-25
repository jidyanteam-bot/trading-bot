"""Runs the demo robot. One executor at a time owns robot.json:
  - on Android: the background foreground-service (robot_service.py), alive even
    when the app is closed;
  - on desktop: a thread inside the app.
The UI never writes robot.json. It sends commands as small files in cmds/ and
reads robot.json to display the state. No Kivy imports here.
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
import uuid

import lab
import live_bot
import pocket
from robot import DemoRobot, RobotConfig

STATE_FILE = "robot.json"
CMD_DIR = "robot_cmds"
CYCLE_SECONDS = 15
LOG_LINES = 30


def _write_json(path: str, data) -> None:
    tmp = f"{path}.{uuid.uuid4().hex}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)          # atomic: readers never see half a file


def read_state(data_dir: str) -> dict:
    try:
        with open(os.path.join(data_dir, STATE_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_state(data_dir: str, state: dict) -> None:
    os.makedirs(data_dir, exist_ok=True)
    _write_json(os.path.join(data_dir, STATE_FILE), state)


def push_command(data_dir: str, cmd: str, **kw) -> None:
    d = os.path.join(data_dir, CMD_DIR)
    os.makedirs(d, exist_ok=True)
    _write_json(os.path.join(d, f"{time.time():.6f}_{uuid.uuid4().hex[:6]}.json"), {"cmd": cmd, **kw})


def robot_from_state(state: dict) -> DemoRobot:
    return DemoRobot.from_dict(state["robot"]) if state.get("robot") else DemoRobot()


def is_active(state: dict) -> bool:
    r = state.get("robot") or {}
    return bool(r.get("running") or r.get("open") or (state.get("live") or {}).get("running"))


def default_client_factory(data_dir: str):
    """Binance client from the encrypted key saved by the app (None if not connected)."""
    def make():
        import binance_live
        import secure_store
        creds = secure_store.load(data_dir)
        if not creds:
            return None
        return binance_live.Client(creds["key"], creds["secret"], testnet=bool(creds.get("testnet", True)))
    return make


class Runner:
    def __init__(self, data_dir: str, notify=None, status=None, client_factory=None):
        self.dir = data_dir
        self.notify = notify or (lambda title, msg, **kw: None)
        self.status = status or (lambda robot, live=None: None)
        self.models: dict = {}
        state = read_state(data_dir)
        self.robot = robot_from_state(state)
        self.settings = state.get("settings", {})
        self.log = state.get("log", [])
        self.last_cycle = 0.0
        self.live = live_bot.LiveBot.from_dict(state.get("live"), client_factory or default_client_factory(data_dir))

    # ---------------------------------------------------------------- state
    def save(self) -> None:
        write_state(self.dir, {"robot": self.robot.to_dict(), "settings": self.settings,
                               "log": self.log[:LOG_LINES], "heartbeat": time.time(), "pid": os.getpid(),
                               "live": self.live.to_dict()})

    def _log(self, line: str) -> None:
        self.log = [time.strftime("%H:%M:%S") + "  " + line] + self.log[:LOG_LINES - 1]

    # ---------------------------------------------------------------- commands
    def apply_commands(self) -> bool:
        d = os.path.join(self.dir, CMD_DIR)
        try:
            names = sorted(n for n in os.listdir(d) if n.endswith(".json") and not n.endswith(".tmp"))
        except OSError:
            return False
        changed = False
        for n in names:
            p = os.path.join(d, n)
            try:
                with open(p, encoding="utf-8") as f:
                    c = json.load(f)
            except (OSError, ValueError):
                c = {}
            try:
                os.remove(p)
            except OSError:
                pass
            changed |= self._apply(c)
        return changed

    def _apply(self, c: dict) -> bool:
        cmd = c.get("cmd")
        if cmd == "start":
            known = RobotConfig.__dataclass_fields__
            cfg = RobotConfig(**{k: v for k, v in c.get("cfg", {}).items() if k in known})
            self.settings = c.get("settings", self.settings)
            self.robot.start(cfg)
            self._log(f"Robot started — {lab.METHOD_TITLES.get(cfg.method, cfg.method)}, {cfg.expiry_min} min, "
                      f"{'auto asset' if cfg.asset == 'AUTO' else cfg.asset}")
            self.last_cycle = 0.0          # analyse right away
        elif cmd == "stop":
            self.robot.stop("stopped by you")
            self._log("Robot stopped by you" + (" — the open trade will still be settled" if self.robot.open else ""))
        elif cmd == "reset":
            self.robot.reset(float(c.get("balance", 1000.0)))
            self.log = []
        elif cmd == "live_start":
            known = live_bot.LiveConfig.__dataclass_fields__
            cfg = live_bot.LiveConfig(**{k: v for k, v in c.get("cfg", {}).items() if k in known})
            self.settings = c.get("settings", self.settings)
            try:
                self._event(self.live.start(cfg))
            except Exception as e:  # noqa: BLE001
                import binance_live
                self.live.stop(binance_live.explain(e))
                self._event(f"Binance robot stopped: {binance_live.explain(e)}")
        elif cmd == "live_stop":
            self.live.stop("stopped by you")
            self._log("Binance robot stopped by you" + (" — open positions keep their stop loss / take profit"
                                                         if self.live.positions else ""))
            if c.get("close"):
                for e in self.live.close_all():
                    self._event(e)
        elif cmd == "settings":
            self.settings = c.get("settings", self.settings)
            if self.settings.get("halal"):
                self._halal_filter()
        else:
            return False
        return True

    def _halal_filter(self) -> None:
        """Halal mode switched on while a robot runs: it keeps going on the halal assets only."""
        r = self.robot.cfg
        wl = [a for a in r.watchlist if pocket.is_halal(a)] or [x.strip() for x in pocket.HALAL_DEFAULT.split(",")]
        if wl != list(r.watchlist) or (r.asset != "AUTO" and not pocket.is_halal(r.asset)):
            r.watchlist = wl
            if r.asset != "AUTO" and not pocket.is_halal(r.asset):
                r.asset = "AUTO"
            if self.robot.running:
                self._log("Halal mode: robot now trades halal assets only")
        lc = self.live.cfg
        syms = [x for x in lc.symbols if pocket.is_halal(x)]
        if syms != list(lc.symbols):
            if not syms and self.live.running:
                self.live.stop("halal mode: no halal coin left in the list")
            lc.symbols = syms or [x.strip() for x in pocket.HALAL_DEFAULT_BINANCE.split(",")]
            if self.live.running:
                self._log("Halal mode: Binance robot now trades halal coins only")

    # ---------------------------------------------------------------- trading cycle
    def due(self, now: float) -> bool:
        if not (self.robot.running or self.robot.open):
            return False
        if now - self.last_cycle >= CYCLE_SECONDS:
            return True
        # just after a 1-minute candle closes
        return int(now) % 60 == 3 and now - self.last_cycle > 2

    def cycle(self) -> list:
        r = self.robot
        self.last_cycle = time.time()
        assets = {r.open.asset} if r.open else set()
        if r.running:
            assets |= set(r.cfg.watchlist if r.cfg.asset == "AUTO" else [r.cfg.asset])
        def one(a):
            try:
                return lab.analyze(a, r.cfg.method, r.cfg.mode, r.cfg.expiry_min, self.settings, self.models)
            except Exception as e:  # network, parsing, …
                return {"error": str(e)[:120]}
        names = sorted(assets)
        with ThreadPoolExecutor(max_workers=max(1, min(6, len(names)))) as ex:     # all assets at once
            sigs = dict(zip(names, ex.map(one, names)))
        events = r.step(sigs)
        errs = [f"{a}: {s['error']}" for a, s in sigs.items() if "error" in s]
        if errs and not events:
            self._log("Data error — " + errs[0])
        for e in events:
            self._log(e)
            if e.startswith("Opened") and r.open and self.settings.get("pocket_sync", True):
                t = r.open        # one-tap sync: the notification opens Pocket Option with the trade copied
                self.notify("Copy to Pocket Option", e,
                            pocket=pocket.signal_text(t.asset, t.direction, r.cfg.expiry_min, t.stake),
                            valid=max(20, min(60, r.cfg.expiry_min * 30)),
                            url=self.settings.get("pocket_url") or pocket.URL)
            elif self.settings.get("notify", True):
                self.notify("Demo robot", e)
        return events

    def _event(self, line: str) -> None:
        self._log(line)
        if self.settings.get("notify", True):
            self.notify("Binance robot", line)

    def tick(self, now: float | None = None) -> bool:
        """One pass: commands, then a trading cycle when due. Returns True if state changed."""
        now = now or time.time()
        changed = self.apply_commands()
        if self.due(now):
            self.cycle()
            changed = True
        if self.live.due(now):
            for e in self.live.cycle(self.settings):
                self._event(e)
            changed = True
        if changed:
            self.save()
            self.status(self.robot, self.live)
        return changed

    def loop(self, should_continue=lambda: True, exit_when_idle: bool = False) -> None:
        self.save()
        idle_since = None
        while should_continue():
            try:
                self.tick()
            except Exception as e:  # never let one bad cycle kill the service
                self._log(f"Robot error: {str(e)[:100]}")
                self.save()
            if exit_when_idle:
                if self.robot.running or self.robot.open or self.live.active():
                    idle_since = None
                else:
                    idle_since = idle_since or time.time()
                    if time.time() - idle_since > 5:   # let a quick re-start command arrive
                        return
            time.sleep(1)
