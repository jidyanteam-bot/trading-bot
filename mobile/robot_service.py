"""Android foreground service: keeps the demo robot trading while the app is
closed or the screen is off. Started by main.py (ServiceRobot.start), stops
itself when the robot is stopped and no trade is open.

Declared in buildozer.spec:
    services = Robot:robot_service.py:foreground:sticky:foregroundServiceType=dataSync
"""
import os
import time

from jnius import autoclass, cast

import i18n
import lab
import pocket
from i18n import tr
from robot_runner import Runner

PythonService = autoclass("org.kivy.android.PythonService")
PythonActivity = autoclass("org.kivy.android.PythonActivity")
Context = autoclass("android.content.Context")
Intent = autoclass("android.content.Intent")
PendingIntent = autoclass("android.app.PendingIntent")
NotificationManager = autoclass("android.app.NotificationManager")
NotificationChannel = autoclass("android.app.NotificationChannel")
Builder = autoclass("android.app.Notification$Builder")
PowerManager = autoclass("android.os.PowerManager")
JString = autoclass("java.lang.String")
Uri = autoclass("android.net.Uri")
BigTextStyle = autoclass("android.app.Notification$BigTextStyle")
ClipData = autoclass("android.content.ClipData")

service = PythonService.mService
ctx = service.getApplicationContext()
manager = cast("android.app.NotificationManager", ctx.getSystemService(Context.NOTIFICATION_SERVICE))
ICON = ctx.getApplicationInfo().icon
DATA_DIR = os.environ.get("ANDROID_PRIVATE") or ctx.getFilesDir().getAbsolutePath()
STATUS_ID = 1                       # = getServiceId(): replaces the foreground notification
STATUS_CHANNEL = "org.kivy.p4a1"    # channel created by PythonService for service id 1
TRADES_CHANNEL = "robot_trades"
manager.createNotificationChannel(
    NotificationChannel(TRADES_CHANNEL, JString("Robot trades"), NotificationManager.IMPORTANCE_DEFAULT))

_open_app = PendingIntent.getActivity(ctx, 0, Intent(ctx, PythonActivity),
                                      PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)
_next_id = [100]
POCKET_CHANNEL = "pocket_sync"
manager.createNotificationChannel(       # heads-up: the trade has to be copied within seconds
    NotificationChannel(POCKET_CHANNEL, JString("Pocket Option one-tap sync"), NotificationManager.IMPORTANCE_HIGH))
_view = Intent(Intent.ACTION_VIEW, Uri.parse(pocket.URL))
_view.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
_open_pocket = PendingIntent.getActivity(ctx, 1, _view, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)


def _copy(text):
    try:
        cm = cast("android.content.ClipboardManager", ctx.getSystemService(Context.CLIPBOARD_SERVICE))
        cm.setPrimaryClip(ClipData.newPlainText(JString("signal"), JString(text)))
        return True
    except Exception:  # noqa: BLE001 — the notification still shows the full trade
        return False


def _builder(channel, title, text):
    b = Builder(ctx, channel)
    b.setContentTitle(JString(title))
    b.setContentText(JString(text))
    b.setSmallIcon(ICON)
    b.setContentIntent(_open_app)
    return b


def _view_intent(url):
    if url not in _views:
        v = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        v.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        _views[url] = PendingIntent.getActivity(ctx, 1, v, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)
    return _views[url]


_views = {}


def notify(title, text, pocket=None, valid=60, url=None):
    i18n.sync(DATA_DIR)                       # follow the language chosen in the app
    if pocket:                                # one-tap sync: tap opens Pocket Option, trade already copied
        copied = _copy(pocket)
        b = _builder(POCKET_CHANNEL, tr(title), pocket)
        body = pocket + "\n" + tr("Tap to open Pocket Option — the trade is copied." if copied
                                   else "Tap to open Pocket Option.")
        b.setStyle(BigTextStyle().bigText(JString(body)))
        b.setContentIntent(_view_intent(url) if url else _open_pocket)
        b.addAction(ICON, JString(tr("Open app")), _open_app)
        b.setTimeoutAfter(int(valid * 1000))      # a late entry is a different trade: remove it
        b.setCategory(JString("reminder"))
        b.setAutoCancel(True)
        _next_id[0] = 100 + (_next_id[0] - 99) % 50
        manager.notify(_next_id[0], b.build())
        return
    b = _builder(TRADES_CHANNEL, tr(title), tr(text))
    b.setAutoCancel(True)
    _next_id[0] = 100 + (_next_id[0] - 99) % 50       # keep at most 50 in the shade
    manager.notify(_next_id[0], b.build())


def status(robot, live=None):
    i18n.sync(DATA_DIR)
    t = robot.open
    if live is not None and live.running and not t:
        env = "Testnet" if live.testnet else "LIVE"
        title = tr("Binance robot running ({env})", env=env)
        text = tr("Positions {n} · today {pnl} USDT · trades {t}", n=len(live.positions),
                  pnl=f"{live.day_pnl:+.2f}", t=live.day_trades)
        b = _builder(STATUS_CHANNEL, title, text)
        b.setOngoing(True)
        b.setOnlyAlertOnce(True)
        manager.notify(STATUS_ID, b.build())
        return
    if t:
        title = f"{tr(t.direction)} {tr(lab.METHOD_TITLES.get(t.method, t.method))} · {t.asset} ${t.stake:.2f}"
    elif robot.running:
        title = tr("Demo robot scanning for a signal")
    else:
        title = tr("Demo robot stopping")
    text = tr(f"Balance ${robot.equity():,.2f} · session {robot.session_pnl:+.2f} · {robot.session_trades} trades")
    b = _builder(STATUS_CHANNEL, title, text)
    b.setOngoing(True)
    b.setOnlyAlertOnce(True)
    if t:                                   # Android draws a live countdown to expiry
        b.setWhen(int(t.due * 1000))
        b.setUsesChronometer(True)
        b.setChronometerCountDown(True)
        b.setShowWhen(True)
    manager.notify(STATUS_ID, b.build())


def main():
    data_dir = DATA_DIR
    pm = cast("android.os.PowerManager", ctx.getSystemService(Context.POWER_SERVICE))
    lock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, JString("TradingSignals:robot"))
    lock.acquire()
    try:
        runner = Runner(data_dir, notify=notify, status=status)
        status(runner.robot, runner.live)
        runner.loop(exit_when_idle=True)
    finally:
        if lock.isHeld():
            lock.release()
        time.sleep(0.2)


main()
