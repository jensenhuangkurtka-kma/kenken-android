[app]
title = KenKen
package.name = kenken
package.domain = org.example
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0
requirements = python3,kivy
orientation = portrait
fullscreen = 0
android.permissions = WRITE_EXTERNAL_STORAGE
android.api = 31
android.minapi = 21
android.ndk = 25b
# Явно указываем стабильную версию build-tools, чтобы Buildozer не пытался
# установить предрелизный пакет 38.0.0rc2
android.build_tools_version = 37.0.0
# Запрещаем Buildozer автоматически обновлять SDK-компоненты
android.skip_update = True
android.accept_sdk_license = True
android.archs = arm64-v8a

[buildozer]
log_level = 2
warn_on_root = 0
