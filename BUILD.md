# 构建发行版

产物与命令一览（在项目根目录执行）：

| 产物 | 命令 | 输出 | 说明 |
|---|---|---|---|
| 全部五类产物 | `npm run dist:all` | `dist/release/` | 依次构建双平台客户端、Android APK 和双平台服务端并汇总 |
| Linux 服务端 ELF | `npm run dist:server` | `dist/server/hades-arena-server` | PyInstaller 单文件，自带网页前端 + WebSocket |
| Linux 桌面客户端 | `npm run dist:linux` | `dist/client-linux/*.AppImage` | Electron AppImage（ELF 可执行） |
| Windows 服务端 .exe | `npm run dist:server:win` | `dist/server/hades-arena-server.exe` | wine 交叉构建：自动下载 Windows 嵌入式 Python + PyInstaller 并打包，Linux 上即可产出 |
| Windows 桌面客户端 .exe | `npm run dist:win`（在 Windows 上） | `dist/client-win/*-portable.exe` | electron-builder 打 portable；Linux 上构建需要 wine |
| Android APK | `npm run dist:android` | `android/app/build/outputs/apk/debug/app-debug.apk` | 需要 JDK 17+ 与 Android SDK（Android Studio） |

`npm run dist:all` 会生成并汇总：

- `dist/release/hades-arena-client-win.exe`
- `dist/release/hades-arena-client-linux.AppImage`
- `dist/release/hades-arena-android.apk`
- `dist/release/hades-arena-server-linux`
- `dist/release/hades-arena-server-win.exe`

可用 `npm run dist:all -- --dry-run` 只检查执行顺序，不启动实际构建。

## 通用前提

- 首次构建前安装依赖：
  ```bash
  npm install
  .venv/bin/python3 -m pip install pyinstaller
  ```
- Linux 服务端 ELF 可直接构建（PyInstaller 在本机运行即可，产物依赖 Python 版本对应的 glibc）。
- Windows **服务端 exe** 可用 `npm run dist:server:win` 在 Linux 上通过 wine 直接产出（首次会自动下载 Windows 嵌入式 Python 并安装 PyInstaller；如已有 wine 下的 Python，可设 `WINPY_EXE` 指向它）。
- Windows **桌面客户端 exe**（`npm run dist:win`）仍是 electron-builder 打 portable，建议在 Windows 机器上执行（Linux 交叉构建需要 wine + 稳定网络）。
- Android APK 需要 Android Studio（JDK 17+、Android SDK）。脚本会自动安装 Capacitor 依赖、生成 `android/` 工程并执行 `gradlew assembleDebug`。若需发布正式包可改用 `assembleRelease` 并配置签名。
- Android 真机连接局域网服务器时，`android/app/src/main/AndroidManifest.xml` 的 `<application>` 需加 `android:usesCleartextTraffic="true"`（默认禁止明文 ws://）。

## 运行方式

- 服务端二进制：`./dist/server/hades-arena-server`（可设环境变量 `PORT`，默认 8765）。
- 浏览器/手机：打开 `http://<服务器IP>:8765`。
- 桌面客户端：运行 AppImage / exe，连接 `ws://<服务器IP>:8765`。
