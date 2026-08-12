# Hades Arena

仿 Hades' Star 蓝星（Blue Star）风格的多人对战 MVP：Electron + TypeScript + Canvas 前端，Python asyncio + WebSocket 后端。

## 功能

- PvP 自由混战，2–8 人（蓝星标准 5 人），每人 1 艘 7 级战斗舰。
- 蓝星六边形星区地图（中心 + 3 圈，共 37 个星区，边长 1900 AU）。
- 拖拽设路径点队列移动；武器自动索敌开火。
- 三种 15 级武器：火炮（Battery）、大型火炮（Mass Battery）、激光（Laser），数值取自 HadesSpace wiki（蓝星口径）。
- 主窗口可一键开启本地测试窗口，多窗口联机测试。

## 运行

```bash
npm install                 # 安装 electron / typescript
python3 -m venv .venv       # 创建 Python 虚拟环境
.venv/bin/pip install websockets   # 安装 Python WebSocket 库
npm start                   # 启动 Python 服务器 + Electron 主窗口
```

在主页大厅里输入昵称、选择武器并连接；第一个连接的是房主，可设置目标人数并开始对战。
点击「+ 本地测试窗口」可再开一个自动加入的窗口（玩家2、玩家3…）。

## 操作

- 鼠标从自己的船拖拽到目标点：设置路径点（可连续拖拽排队）。
- 双击自己的船：清空路径。
- 武器自动索敌，无需手动操作。

## 测试

```bash
.venv/bin/python3 -m unittest discover -s tests -v   # 服务端单元测试
```
