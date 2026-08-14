# 构建发行版

产物与命令一览（在项目根目录执行）：

| 产物 | 命令 | 输出 | 说明 |
|---|---|---|---|
| Linux 服务端 ELF | `npm run dist:server` | `dist/server/hades-arena-server` | PyInstaller 单文件，自带网页前端 + WebSocket |
| Linux 桌面客户端 | `npm run dist:linux` | `dist/desktop/Hades Arena-*.AppImage` | Electron AppImage（ELF 可执行） |
| Windows 服务端 .exe | `npm run dist:server`（在 Windows 上） | `dist/server/hades-arena-server.exe` | PyInstaller 不跨平台，需在 Windows 上执行 |
| Windows 桌面客户端 .exe | `npm run dist:win`（在 Windows 上） | `dist/desktop/Hades Arena-*-portable.exe` | electron-builder 打 portable；Linux 上构建需要 wine |
| Android APK | `npm run dist:android` | `android/app/build/outputs/apk/debug/app-debug.apk` | 需要 JDK 17+ 与 Android SDK（Android Studio） |

## 通用前提

- 首次构建前安装依赖：
  ```bash
  npm install
  .venv/bin/python3 -m pip install pyinstaller
  ```
- Linux 服务端 ELF 可直接构建（PyInstaller 在本机运行即可，产物依赖 Python 版本对应的 glibc）。
- Windows 两个产物都建议在 **Windows 机器**上构建（`npm install` 后执行相应命令）；在 Linux 上交叉构建 Windows 需要 wine，且 GitHub 下载容易超时。
- Android APK 需要 Android Studio（JDK 17+、Android SDK）。脚本会自动安装 Capacitor 依赖、生成 `android/` 工程并执行 `gradlew assembleDebug`。若需发布正式包可改用 `assembleRelease` 并配置签名。
- Android 真机连接局域网服务器时，`android/app/src/main/AndroidManifest.xml` 的 `<application>` 需加 `android:usesCleartextTraffic="true"`（默认禁止明文 ws://）。

## 运行方式

- 服务端二进制：`./dist/server/hades-arena-server`（可设环境变量 `PORT`，默认 8765）。
- 浏览器/手机：打开 `http://<服务器IP>:8765`。
- 桌面客户端：运行 AppImage / exe，连接 `ws://<服务器IP>:8765`。
