# Hades Arena

仿 **Hades' Star 蓝星（Blue Star）** 的多人太空对战：Electron/浏览器 Canvas 前端 + Python asyncio 权威模拟后端。数值取自 [userxinos.github.io/HadesSpace](https://userxinos.github.io/HadesSpace)（蓝星 15 级口径，射程/半径按项目约定 ÷10）。

## 功能

**对战框架**
- PvP 自由混战，2–8 人（蓝星标准 5 人），每人 1 艘 7 级战斗舰。
- 蓝星六边形星区地图：中心 + 3 圈共 37 个星区，六边形旋转 90°；小行星带（中心星区 3 个、其余每区 4–6 个）作为路径点。
- 缩圈机制：20s 缩一次共 11 次，第 10 次缩到半径 60AU，第 11 次清空全场；红色闪烁圆预告下一次范围，圈外小行星消失、舰船淘汰。
- 移动：拖拽/点选目的地（F2 确认、F3/ESC 取消），航行中可免确认追加路径点；显示航线、预计耗时与剩余时间。

**武器模组**（索敌、多目标、换目标延迟、导弹拦截）
- 火炮、大型火炮（多目标）、激光（3s/6s 升档）、密集弹幕、双重激光、脉冲（12s 一击 AoE）、达特发射器、火箭发射器（含压制伤害、最小射程）、链式射线（攻击/支援链接）。
- 导弹有血量可被拦截/击毁，爆炸与压制范围按 wiki ÷10。

**护盾模组**：阿尔法（无敌）、脉冲（移动加速 + 脉冲伤害）、防爆（AoE 减伤圈）、奥米加、运动（移动中减伤）、再生、同盟（保护友方）。

**无人机模组**（2 个槽位）：
维修（到期/被毁瞬间回血）、诱饵（嘲讽）、火箭（发射可拦截导弹）、链式射线、激光炮塔、无人机小队（6 架）、德尔塔（前摇传送）、冥犬（敌我不分）。无人机按正常船舰参与索敌/受击，可被同盟护盾保护、武器增幅器增益。

**战斗模组**（4 个槽位，共 14 种）：
电磁脉冲、单枪匹马、固若金汤、瞬间传送、武器增幅器、命中注定、屏障、报仇雪恨、捆绑、德尔塔火箭、奥米加火箭、放缓时间、远程炸弹、信仰之跃。

**冥犬（Cerberus）**：哨兵、守卫、巨型舰、拦截者（巡逻全图）、轰炸舰、凤凰舰、风暴舰；房主可开关并按难度生成。

**交互/表现**：底部 HUD（生命/护盾/模组图标与冷却、点击激活）、F1 目标详情弹窗、选中目标的攻击目标金色虚线、射程圆（选中显示 / Alt 全图）、缩放平滑无抖动、舰船贴图染色（己方天蓝 `#80D8FB`、敌方 `#FF608E`、冥犬 `#FEAFCD`）。

## 回放：服务器录制 + 原版 Hades' Star 注入（实验）

- **服务端中立录制**：大厅房主勾选「保存回放」后开战，服务端每局用固定 seed 运行，
  把指令与 10Hz 快照写入 `replays/<时间>-<match>.harena.jsonl.gz`（gzip JSONL，
  含元数据/指令/帧/名次，目录与保留数量可用 `HS_REPLAY_DIR` / `HS_REPLAY_KEEP` 配置）。
- **原版蓝星回放工具链（开发中）**：目标是把录制对局转成原版 Hades' Star 客户端
  能播放的真实蓝星回放，并在 Steam 客户端打开回放时通过本地代理注入。真实回放
  格式未知，先用录制代理抓包确定：

  ```bash
  pip install -r tools/requirements-replay.txt   # cryptography（生成CA）+ mitmproxy（解密）
  python tools/replay_proxy.py --init-ca         # 立即生成 ~/.hades-proxy/ 下的 CA（不依赖 mitmproxy 首启）
  python tools/replay_proxy.py --mode record --port 8899  # 开代理，信任证书后原版播放一次真实回放
  python tools/analyze_captures.py captures               # 汇总请求，定位回放接口
  python tools/replay_proxy.py --mode inject --match "<回放路径片段>" --replay <本地回放文件>
  ```

  record/inject 启动时会自动确保证书存在（缺失即生成）；Windows 上把
  `~/.hades-proxy/mitmproxy-ca-cert.p12` 装入「受信任的根证书颁发机构」即可。

  抓包/格式进展见 [docs/replay-format.md](docs/replay-format.md)。

- **Wine 通用网络 hook（客户端自定义加密时）**：客户端不走系统代理、底层又是
  自定义加密时，代理抓不到明文，先用 hook 记录**线格式收发全景**（时间/方向/
  对端/大小/内容预览），定位回放下发发生在哪条连接、报文多大：

  ```bash
  python tools/wine_capture.py --build                         # 编译 hook（一次）
  python tools/wine_capture.py -- wine "/path/to/Steam.exe"    # 带 hook 启动（wine 整树生效）
  # 在游戏里打开一次真实蓝星回放，结束后用：
  python tools/analyze_wine_capture.py captures/wine/<会话>.jsonl
  ```

  自定义加密下这里记到的是密文；拿到“何时/多大/哪个对端”后，再决定在客户端
  哪一层 hook 拿解密后的回放数据。

- **解密后回放抓取（利用已有逆向 dump）**：逆向报告确认回放走
  `LogicMessagePartialReplayResponse`（ID 20032，含 `CompressedReplayData` 分片 +
  `IsFinalChunk`），由 `client_lib.LogicMessageReplayResponseHandler.HandleMessage`
  拼装；该函数在消息**解密后**才被调用。客户端已加载游戏后运行：

  ```bash
  注意：游戏必须用 `python tools/wine_capture.py -- wine ...` 启动
  （预加载会设置 PR_SET_PTRACER_ANY，否则本机 Yama ptrace_scope=1 拒绝 gdb 附加）。

  ```bash
  python tools/wine_replay_hook.py --hardware   # 硬件断点更稳；自动找 PID 并生成 gdb 脚本
  gdb -q -p <PID> -x captures/replay/hook.py
  (gdb) continue
  # 在游戏里打开一次真实蓝星回放；结束后 gdb 按 Ctrl+C，再输入 quit
  ```

  抓到的分片在 `captures/replay/partial_*.bin`（`events.jsonl` 记录顺序与
  `final` 标志），这是解密后的压缩回放数据，可离线拼装/解压，无需破解 AES。
  （gdb 若停在 `SIGUSR1` 属 Wine 内部信号：脚本已自动“不停止、透传”；
  若在信号提示符处，先输入 `handle SIGUSR1 nostop noprint pass` 再 `continue`。）


## 快速开始

依赖：Node.js、Python 3.10+；桌面端需 Electron。

```bash
npm install                         # 前端依赖（typescript / electron）
python3 -m venv .venv               # Python 虚拟环境
.venv/bin/pip install websockets    # 后端依赖
npm start                           # 构建前端并启动：Python 服务器 + Electron 主窗口
```

启动后在大厅输入昵称、选择武器/护盾/无人机/战斗模组并连接；第一个连接者为房主，可设置人数（2–8）、冥犬难度并开始对战。「+ 本地测试窗口」可再开自动加入的窗口进行多窗口联机测试。

**手机/浏览器直接玩**：启动 `npm run server` 后，局域网设备打开 `http://<服务器IP>:8765`（页面自动预填同机 WebSocket 地址），或「添加到主屏幕」作为 PWA 运行。

## 操作

**桌面**
- 左键拖拽空白：平移视角；滚轮：缩放；双击：复位视角。
- 从自己的船拖拽到小行星带：设目的地（首段需 F2 确认，已航行时直接追加）。
- F2 选择/确认目的地，F3 或 ESC 取消；F1 查看选中目标详情；按住 Alt 显示全场攻击范围。
- 点击舰船/导弹/无人机可选中查看；模组图标点击激活（部分模组再点地图选目标），悬停显示范围。

**手机**
- 单指拖动：平移/拖拽选点/点击选中；双指捏合：缩放。
- 左下「详情」= F1，右下「范围」= Alt 开关；底部启航/确认/取消按钮对应 F2/确认/ESC。

## 架构

- `server/game.py`：权威模拟（Tick 20Hz）——地图/缩圈、移动、索敌与伤害、导弹、护盾、无人机、战斗模组、冥犬 AI。
- `server/main.py`：WebSocket 大厅与对局循环；同一端口同时提供静态网页（`http://IP:8765`）。
- `src/*.ts`：Canvas 渲染 + 输入 + HUD，Electron 或浏览器均可运行。
- 服务端每 tick 广播全量快照与事件，前端据此插值渲染。

## 打包发行

- 服务端单文件：Linux `npm run dist:server`（ELF）、Windows `npm run dist:server:win`（wine 交叉构建 .exe）。
- 桌面客户端：`npm run dist:linux`（AppImage）、`npm run dist:win`（portable exe，建议在 Windows 上构建）。
- Android APK：`npm run dist:android`（需 JDK 17+ 与 Android SDK）。
- 详见 [BUILD.md](BUILD.md) 与 [ANDROID.md](ANDROID.md)。

## 测试

```bash
.venv/bin/python3 -m unittest discover -s tests -v   # 服务端单元测试（210 个）
npm run build                                        # TypeScript 编译
```

## 目录结构

```
server/            # Python 权威模拟 + WebSocket/HTTP 服务器
src/               # TypeScript 前端（Canvas 渲染、输入、HUD、大厅）
tests/             # 服务端单元测试
img/               # 舰船/导弹/模组贴图与图标（wiki 素材）
packaging/         # PyInstaller 打包 spec
scripts/           # 发行/图标/Android 构建脚本
electron/          # Electron 壳（主窗口/预加载）
out/               # tsc 编译产物（构建时生成，不入库）
dist/              # 发行产物（构建时生成，不入库）
