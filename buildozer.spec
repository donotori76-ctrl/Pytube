[app]
title = PyTube
package.name = pytube
package.domain = org.pytube
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,json
version = 0.2

requirements = python3,kivy==2.3.0,requests,urllib3,certifi,charset-normalizer,idna,ffpyplayer

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.build_tools = 34.0.0
android.archs = arm64-v8a
android.accept_sdk_license = True
android.uses_cleartext_traffic = True

[buildozer]
log_level = 2
warn_on_root = 1
