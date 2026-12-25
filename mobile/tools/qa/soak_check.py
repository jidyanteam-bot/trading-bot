"""Continuous-use test: hammers the app for SOAK_SECONDS (scans, chart reloads, popups, screen switches, robot
running) and checks that memory, threads and saved files stay bounded. Run: xvfb-run -a python3 tools/qa/soak_check.py"""
import gc, os, sys, tempfile, threading, time, traceback
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from kivy.base import ExceptionHandler, ExceptionManager
ERRORS = []
class Catch(ExceptionHandler):
    def handle_exception(self, e):
        ERRORS.append(traceback.format_exc()[-600:])
        return ExceptionManager.PASS
ExceptionManager.add_handler(Catch())
from kivy.clock import Clock
from kivy.core.window import Window
import main, robot_runner

SECONDS = int(os.environ.get("SOAK_SECONDS", 300))
OUT = tempfile.mkdtemp(prefix="soak_") + "/"
app = main.SignalsApp()
SAMPLES = []


def rss_mb():
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS"):
                return int(line.split()[1]) / 1024


def files_kb():
    tot = 0
    for root, _, names in os.walk(app.data_dir):
        tot += sum(os.path.getsize(os.path.join(root, n)) for n in names if os.path.exists(os.path.join(root, n)))
    return tot / 1024


def close_all():
    for w in list(Window.children):
        if hasattr(w, "dismiss"):
            w.dismiss(animation=False)


def driver():
    yield 5
    close_all()
    app.r_amount = "1"
    app.robot_start()                       # robot trades in its thread the whole time
    t0, i = time.time(), 0
    actions = [lambda: app.refresh(), lambda: (app.go("chart"), app.load_chart()),
               lambda: app.open_settings_popup(), lambda: app.open_asset_picker("chart"),
               lambda: app.open_method_picker("robot"), lambda: app.manual_record(),
               lambda: app.set_market("binance" if app.market == "pocket" else "pocket"),
               lambda: app.set_mode("scalp" if app.mode == "standard" else "standard"),
               lambda: app.go(main.SCREENS[i % len(main.SCREENS)]), lambda: app._history_ui(),
               lambda: app.set_language("ar" if i % 20 == 0 else "en") if i % 10 == 0 else None]
    while time.time() - t0 < SECONDS:
        for a in actions:
            try:
                a()
            except Exception:
                ERRORS.append(traceback.format_exc()[-500:])
            yield 0.25
            close_all()
        i += 1
        if i % 3 == 0:
            gc.collect()
            SAMPLES.append((round(time.time() - t0), round(rss_mb(), 1), threading.active_count(), round(files_kb(), 1),
                            len(gc.get_objects())))
    app.robot_stop()
    yield 2
    gc.collect()
    SAMPLES.append((round(time.time() - t0), round(rss_mb(), 1), threading.active_count(), round(files_kb(), 1),
                    len(gc.get_objects())))
    warm = SAMPLES[min(3, len(SAMPLES) - 1)]
    last = SAMPLES[-1]
    st = robot_runner.read_state(app.data_dir)
    res = [("PASS" if not ERRORS else "FAIL", f"{i} rounds of {len(actions)} actions in {SECONDS}s, no exception", ERRORS[:2]),
           ("PASS" if last[1] - warm[1] < 60 else "FAIL", f"memory after warm-up {warm[1]} MB → {last[1]} MB", ""),
           ("PASS" if last[2] <= warm[2] + 4 else "FAIL", f"threads {warm[2]} → {last[2]}", ""),
           ("PASS" if last[4] < warm[4] * 1.3 else "FAIL", f"python objects {warm[4]} → {last[4]}", ""),
           ("PASS" if last[3] < 2048 else "FAIL", f"saved files {last[3]} KB", ""),
           ("PASS" if len(st.get("log", [])) <= robot_runner.LOG_LINES else "FAIL", "robot log bounded", len(st.get("log", [])))]
    with open(OUT + "res.txt", "w") as f:
        f.write("\n".join(" | ".join(map(str, r)) for r in res) + "\n\nt(s) rss(MB) threads files(KB) objects\n" +
                "\n".join(" ".join(map(str, s)) for s in SAMPLES))
    print("results in", OUT)
    app.stop()


gen = driver()


def step(dt):
    try:
        Clock.schedule_once(step, next(gen))
    except StopIteration:
        pass


Clock.schedule_once(step, 0)
app.run()
