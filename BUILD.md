# 构建发行版

## Docker 三端工具链

统一镜像 `hades-build-toolchain:latest` 已包含：

- Android：JDK 21、Android SDK Platform 37、Build Tools 36、Capacitor/Gradle 依赖。
- Linux：Node.js、Python、PyInstaller、Electron Builder/AppImage 运行库。
- Windows：Wine、Windows 嵌入式 Python、NSIS 与 Electron portable 打包工具。

在项目根目录执行：

```bash
npm run docker:android   # APK
npm run docker:android:release   # 稳定签名 APK（需要签名环境变量）
npm run docker:linux     # Linux 客户端 AppImage + Linux 服务端 ELF
npm run docker:windows   # Windows 客户端 exe + Windows 服务端 exe
npm run docker:all       # 五类产物，汇总到 dist/release/
```

也可使用通用入口：

```bash
npm run docker:build -- android
npm run docker:build -- android-release
npm run docker:build -- linux
npm run docker:build -- windows
npm run docker:build -- all
```

`docker:linux` 同时构建 Linux 客户端和服务端；`docker:windows` 构建 Windows 客户端和服务端。

下载缓存保存在 `build/docker-cache/`（已被 gitignore），包括 npm、Gradle、Electron 和 Wine。Electron 默认使用国内镜像，可通过 `ELECTRON_MIRROR`、`ELECTRON_BUILDER_BINARIES_MIRROR` 覆盖。

## 客户端 Release 与 Android 签名

客户端更新以根目录 `VERSION` 为版本源；GitHub Release tag 必须与之相同。当前版本为 `2026.1-1`。每次发布 APK 前手动把 `android-version-code` 增加 1，Android 才能覆盖安装新版本。

Android 发布包必须始终使用同一套稳定签名。密钥和口令只放在环境变量中，不要提交到仓库：

```bash
export HADES_ANDROID_KEYSTORE="$PWD/build/hades-release.keystore"
export HADES_ANDROID_KEYSTORE_PASSWORD='...'
export HADES_ANDROID_KEY_ALIAS='release'
export HADES_ANDROID_KEY_PASSWORD='...'

npm run dist:android:release        # 本机 JDK/Android SDK
npm run docker:android:release     # 现有 Docker 工具链
```

用于 Docker 的 keystore 必须位于项目目录中；脚本只会把项目内路径映射到容器。缺少任一签名变量时 release 构建会直接失败。签名后的 APK 位于 `android/app/build/outputs/apk/release/app-release.apk`。

GitHub Release 的三个客户端资产使用固定名称：

- `hades-arena-client-win.exe`
- `hades-arena-client-linux.AppImage`
- `hades-arena-android.apk`

Windows portable EXE 会通过后台助手在旧进程退出后替换原文件并重启；Linux AppImage 会原子替换当前文件并重启；Android 使用系统下载器和 Package Installer，用户可能需要允许“安装未知应用”。

新的 Release 发布后可在大厅手动验证；仓库没有 Release 时客户端显示“暂无已发布版本”。

若最终镜像被删除，可在已有 Android 基础镜像上重建：

```bash
npm run docker:toolchain
```

该命令要求本机已存在 `hades-android-builder:latest`。基础镜像提供 Android SDK、Node.js 与 JDK；`docker/Dockerfile` 在其上补齐 JDK 21、SDK 37、Wine、Python 和 Linux/Electron 依赖。

### Docker 产物

| 产物 | 输出 |
|---|---|
| Android APK | `android/app/build/outputs/apk/debug/app-debug.apk` |
| Android Release APK | `android/app/build/outputs/apk/release/app-release.apk` |
| Android 汇总包 | `dist/release/hades-arena-android.apk` |
| Linux 客户端 | `dist/client-linux/*.AppImage` |
| Linux 服务端 | `dist/server/hades-arena-server` |
| Windows 客户端 | `dist/client-win/*-portable.exe` |
| Windows 服务端 | `dist/server/hades-arena-server.exe` |

## 本机构建

产物与命令一览（在项目根目录执行）：

| 产物 | 命令 | 输出 | 说明 |
|---|---|---|---|
| 全部五类产物 | `npm run dist:all` | `dist/release/` | 依次构建双平台客户端、Android APK 和双平台服务端并汇总 |
| Linux 服务端 ELF | `npm run dist:server` | `dist/server/hades-arena-server` | PyInstaller 单文件，自带网页前端 + WebSocket |
| Linux 桌面客户端 | `npm run dist:linux` | `dist/client-linux/*.AppImage` | Electron AppImage（ELF 可执行） |
| Windows 服务端 .exe | `npm run dist:server:win` | `dist/server/hades-arena-server.exe` | wine 交叉构建：自动下载 Windows 嵌入式 Python + PyInstaller 并打包，Linux 上即可产出 |
| Windows 桌面客户端 .exe | `npm run dist:win` | `dist/client-win/*-portable.exe` | electron-builder 打 portable；Linux 上构建需要 wine |
| Android APK | `npm run dist:android` | `android/app/build/outputs/apk/debug/app-debug.apk` | 需要 JDK 21+ 与 Android SDK |
| Android Release APK | `npm run dist:android:release` | `android/app/build/outputs/apk/release/app-release.apk` | 需要 JDK 21+、Android SDK 和稳定签名变量 |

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
- Windows **桌面客户端 exe**（`npm run dist:win`）建议使用 Docker/Wine，避免本机额外配置 Wine 和 Windows 打包工具。
- Android APK 需要 JDK 21+、Android SDK Platform 37 与 Build Tools 36。脚本会自动安装 Capacitor 依赖、生成 `android/` 工程并注入更新插件、版本号和可选签名；发布包使用 `npm run dist:android:release`。
- Android 构建脚本会自动给生成的 Manifest 启用 `android:usesCleartextTraffic="true"`，以支持局域网明文 `ws://`。

## 运行方式

- 服务端二进制：`./dist/server/hades-arena-server`（可设环境变量 `PORT`，默认 8765）。
- 房间上限配置：项目根目录 `server-config.json`，默认 `{"max_rooms": 10}`；打包后可将同名文件放在服务器可执行文件旁覆盖内置配置。
- 未开局房间闲置 15 分钟后自动销毁；对局结束后房间立即关闭，客户端返回房间列表。
- 浏览器/手机：打开 `http://<服务器IP>:8765`。
- 桌面客户端：运行 AppImage / exe，连接 `ws://<服务器IP>:8765`。
