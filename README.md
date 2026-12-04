# Hades Arena

仿 **Hades' Star 蓝星（Blue Star）** 的多人太空对战：Electron/浏览器 Canvas 前端 + Python asyncio 权威模拟后端。数值取自 [userxinos.github.io/HadesSpace](https://userxinos.github.io/HadesSpace)（蓝星 15 级口径，射程/半径按项目约定 ÷10）。

## 功能

**对战框架**
- 多房间服务器：客户端可浏览房间、创建房间、用 6 位房间号精确搜索，并通过弹窗确认加入或观战；房间名称允许重复。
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

**客户端更新**：Windows、Linux AppImage 和 Android 会自动检查 GitHub 最新 Release，并可从大厅查看更新说明、下载并启动系统安装流程；浏览器网页版不提供该入口。

## 快速开始

依赖：Node.js、Python 3.10+；桌面端需 Electron。

```bash
npm install                         # 前端依赖（typescript / electron）
python3 -m venv .venv               # Python 虚拟环境
.venv/bin/pip install websockets    # 后端依赖
npm start                           # 构建前端并启动：Python 服务器 + Electron 主窗口
```

启动后在大厅输入昵称、选择武器/护盾/无人机/战斗模组并连接，然后创建房间或从列表/房间号搜索进入。创建者为房主，可设置人数（2–8）、冥犬难度并开始对战。房间在未开局且闲置 15 分钟后自动销毁；对局结束后也会关闭。「+ 本地测试窗口」会快速加入现有未开局房间，没有时创建新房间。

昵称在连接期间全局唯一（忽略大小写、全角/半角差异）；连续 15 分钟没有操作会自动断开并释放昵称。

服务器默认最多同时存在 10 个房间，可在项目根目录的 `server-config.json` 修改：

```json
{
  "max_rooms": 10
}
```

打包后的服务器优先读取可执行文件旁的 `server-config.json`。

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
- `server/main.py`：多房间 WebSocket 管理、房间号搜索、生命周期与独立对局循环；同一端口同时提供静态网页（`http://IP:8765`）。
- `src/*.ts`：Canvas 渲染 + 输入 + HUD，Electron 或浏览器均可运行。
- 服务端每 tick 广播全量快照与事件，前端据此插值渲染。

## 打包发行

- 使用统一 Docker 工具链构建 Android、Linux、Windows：`npm run docker:all`。
- 一次生成全部五个产物：`npm run dist:all`，最终文件统一写入 `dist/release/`。
- 服务端单文件：Linux `npm run dist:server`（ELF）、Windows `npm run dist:server:win`（wine 交叉构建 .exe）。
- 桌面客户端：`npm run dist:linux`（AppImage）、`npm run dist:win`（portable exe）。
- Android APK：`npm run dist:android`（需 JDK 21+ 与 Android SDK）。
- 详见 [BUILD.md](BUILD.md) 与 [ANDROID.md](ANDROID.md)。

## 客户端 Release

- `VERSION` 是桌面端和 Android 更新比较的唯一版本源；发布前修改它，并让 GitHub Release tag 使用相同版本（例如 `2026.1-2`）。
- 每次发布 APK 前把 `android-version-code` 增加 1，并使用同一稳定签名构建：`npm run dist:android:release`。
- Release 需上传固定资产名：`hades-arena-client-win.exe`、`hades-arena-client-linux.AppImage`、`hades-arena-android.apk`。
- 客户端通过 GitHub `releases/latest` 检查更新；没有 Release、网络失败和当前已是最新版本都会在大厅显示对应状态。
- 签名变量与 Docker 发布的完整步骤见 [BUILD.md](BUILD.md)。

## 测试

```bash
.venv/bin/python3 -m unittest discover -s tests -v   # 服务端单元/集成测试（266 个）
npm run build                                        # TypeScript 编译
npm run test:update                                 # Release 解析、版本比较和资产选择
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
