[app]
title = TRADE FALCONS
# package id kept so the update installs over the previous version and keeps its data
package.name = tradingsignals
package.domain = org.jidyan
source.dir = .
source.include_exts = py,png,jpg,kv,json,ttf
source.exclude_dirs = bin, .buildozer, __pycache__, tools
version = 1.10.0
# pure-Python app: no numpy/pandas needed on the phone
requirements = python3,kivy,certifi,plyer,charset_normalizer==3.3.2
icon.filename = %(source.dir)s/icon.png
presplash.filename = %(source.dir)s/presplash.png
android.presplash_color = #030A1C
orientation = portrait
fullscreen = 0

# background robot: Android foreground service that survives closing the app
services = Robot:robot_service.py:foreground:sticky:foregroundServiceType=dataSync
android.permissions = INTERNET, ACCESS_NETWORK_STATE, POST_NOTIFICATIONS, FOREGROUND_SERVICE, FOREGROUND_SERVICE_DATA_SYNC, WAKE_LOCK, REQUEST_IGNORE_BATTERY_OPTIMIZATIONS
android.api = 34
android.minapi = 24
# 64-bit ARM covers virtually every Android phone since ~2017
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 0
