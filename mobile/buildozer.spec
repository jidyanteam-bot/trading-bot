[app]
title = Trading Signals
package.name = tradingsignals
package.domain = org.jidyan
source.dir = .
source.include_exts = py,png,kv,json
source.exclude_dirs = bin, .buildozer, __pycache__
version = 1.0.0
# pure-Python app: no numpy/pandas needed on the phone
requirements = python3,kivy,certifi,plyer,charset_normalizer==3.3.2
icon.filename = %(source.dir)s/icon.png
orientation = portrait
fullscreen = 0

android.permissions = INTERNET, ACCESS_NETWORK_STATE, POST_NOTIFICATIONS
android.api = 34
android.minapi = 24
# 64-bit ARM covers virtually every Android phone since ~2017
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 0
