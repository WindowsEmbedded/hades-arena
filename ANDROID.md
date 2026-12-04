# Android 适配说明

游戏前端是纯 Web（canvas + DOM），Android 上有两种玩法：

## 方式一：手机浏览器 / PWA（推荐，最快）

1. 在一台电脑上启动服务器：
   ```bash
   npm run build
   .venv/bin/python3 server/main.py
   ```
   服务端现在同时提供网页和 WebSocket：`http://<电脑IP>:8765` 打开页面，`ws://<电脑IP>:8765` 对战。

2. 手机和电脑连同一个局域网，浏览器打开 `http://<电脑IP>:8765`。
   - 页面会自动把服务器地址预填成 `ws://<电脑IP>:8765`，直接点“连接”即可。
   - 建议 Chrome 菜单“添加到主屏幕”，可像 App 一样全屏运行（PWA）。

### 手机操作
- 单指拖动：平移视角 / 拖拽选目的地 / 点击选中目标
- 双指捏合：缩放
- 左下角“详情”按钮 = F1（需先选中目标），右下角“范围”按钮 = 按住 Alt 显示全场攻击范围
- “启航/确认/取消”按钮 = F2 / 确认 / ESC（F3）

## 方式二：打包成 APK（推荐使用 Docker）

项目提供三端构建镜像，不需要在本机安装 Android Studio：

```bash
npm run docker:android
```

APK 输出：`android/app/build/outputs/apk/debug/app-debug.apk`。镜像使用 JDK 21、Android SDK Platform 37、Build Tools 36，并缓存 Gradle/npm 下载。

### Android 自更新与发布签名

- 大厅中的“检查更新”使用 GitHub 最新 Release，并通过 Android `DownloadManager` 下载固定的 `hades-arena-android.apk`。
- 下载完成后通过 FileProvider 打开系统 Package Installer；首次安装前可能需要在系统设置中允许本应用“安装未知应用”。
- 新旧 APK 必须使用同一稳定签名，否则系统会拒绝覆盖安装。发布前把根目录 `android-version-code` 增加 1；版本展示来自 `VERSION`。

```bash
export HADES_ANDROID_KEYSTORE="$PWD/build/hades-release.keystore"
export HADES_ANDROID_KEYSTORE_PASSWORD='...'
export HADES_ANDROID_KEY_ALIAS='release'
export HADES_ANDROID_KEY_PASSWORD='...'

npm run dist:android:release        # 本机
npm run docker:android:release     # Docker；keystore 必须位于项目目录
```

Release APK 输出为 `android/app/build/outputs/apk/release/app-release.apk`；上传到 GitHub Release 时改名为 `hades-arena-android.apk`。

## 方式三：本机构建 APK（Capacitor）

在电脑上（需要 Node.js、JDK 21+ 和 Android SDK Platform 37 / Build Tools 36）：
```bash
npm run dist:android   # 自动安装 Capacitor、生成 android/ 工程并构建 app-debug.apk
```
- APK 输出：`android/app/build/outputs/apk/debug/app-debug.apk`
- 首次后如需修改原生工程可 `npx cap open android` 用 Android Studio 打开。
- 构建脚本会在生成的 `AndroidManifest.xml` 中自动启用 `android:usesCleartextTraffic="true"`，用于连接局域网明文 `ws://`。

对战仍需要一个运行 Python 服务器的电脑（或公网服务器），手机端连接它的 `ws://IP:8765`。

## 注意
- 电脑防火墙需放行 8765 端口（TCP，HTTP 与 WebSocket 共用）。
- 局域网对战默认明文 ws://；如需公网，建议用 wss（例如反代 + TLS）。
