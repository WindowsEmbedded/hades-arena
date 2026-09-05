# 原版 Hades' Star 蓝星回放格式（分析记录）

> 状态：待抓包。真实回放由官方服务器推给客户端；格式/压缩/加密未知。
> 本文件在 M1 抓到真实回放包后填写，作为转换器与注入匹配规则的唯一事实来源。

## 待确认清单（抓包后逐项填写）

- [ ] 打开蓝星回放时客户端请求了哪些 host/path（列表接口与数据接口是否分离）
- [ ] 请求体：回放 id / 鉴权形态（哪些头、是否签名）
- [ ] 响应体：压缩/加密方式、编码（JSON / protobuf / 自定义二进制）
- [ ] 回放内容语义：是否包含完整帧流，还是「开局配置 + 指令」由客户端重建
- [ ] 能表达的实体/机制：玩家舰船、武器/护盾/模组、缩圈、胜负、无人机/冥犬是否有对应类型
- [ ] 服务端错误/校验行为（伪造回放时客户端会如何报错）

## 本地中立格式（已实现）

服务器端每帧/指令录制为 gzip JSONL（见 `server/replay_rec.py`），
文件形如 `replays/<时间>-<match>.harena.jsonl.gz`，行类型：
`meta`（seed/地图/玩家/模组/冥犬难度）、`cmd`（按 tick 的指令）、
`frame`（10Hz 全量快照）、`end`（名次）。该格式是转换器的输入。

## 样本与夹具

原始抓包属于官方数据且含账号信息：原始 `captures/` 不入库；
匿名化后的最小夹具放在测试数据目录，供转换器做金标准比对。

## 抓取进展

- 已实现 `tools/wine_capture.py`（LD_PRELOAD 注入 wine 进程树）：记录客户端
  自定义加密后的**线格式收发全景**（JSONL，含时间/对端/方向/长度/内容预览），
  汇总用 `tools/analyze_wine_capture.py`。实测 Wine 下可捕获实际 TCP 载荷。
- 下一步：按全景数据定位“打开回放”时的大块下行报文，随后在客户端更高层
  （解密/协议解析处）hook 得到明文回放样本。

## 逆向报告关键结论（Hades' Star / Dark Nebula IL2CPP x86，GameAssembly.dll 哈希已核对）

- TCP 13990，帧 = [2 字节小端长度][AES 密文]，每连接 RSA 交换 AES key/IV。
- 回放消息：客户端请求 `LogicMessageAskForReplayData`(10063)；服务器下发
  `LogicMessagePartialReplayResponse`(20032)：`CompressedReplayData`(byte[] @+0xC) +
  `IsFinalChunk`(bool @+0x10)，由 `LogicMessageReplayResponseHandler.HandleMessage`
  在解密后逐片拼装（RVA 0x246B10；`ServerConnection.SetEncryptionKey` RVA 0x24A540）。
- 抓取工具：`tools/wine_replay_hook.py` 在 handler 入口落盘每一片
  `CompressedReplayData` 与 key/IV（备用），输出 `captures/replay/`。
- 下一步：把分片按序拼成完整压缩回放 → 识别压缩格式 → 解析回放结构。

## 无断点抓取（gdb 断点在 WoW64/IL2CPP 下不稳定时的替代）

- `tools/wine_memdump.py --pid <PID>`：ptrace attach → 读匿名堆 → detach，不改代码。
- `tools/analyze_memdump.py mem.bin mem.meta.json`：按 gzip/zstd/zlib/brotli 魔数
  与文本标记（replay/20032 等）列出候选内存位置。
- 用法时机：用 wine_capture 启动游戏 → 打开蓝星回放并停在内容处 → 立刻 memdump。

## 已捕获真实回放样本（2026-09-05，Blue Star）

- 传输链：13990 帧 → AES → `LogicMessagePartialReplayResponse`(20032) 分片 →
  handler 拼装 → `Compression.Decompress` 用 **ZipInputStream** 解压 → `LogicReplay.ctor`.
- 内存中的 ZIP：单个无名 entry，deflate；当前样本 entry 23099B / csize 7924B，
  内容含 `HSSV` 标记（偏移 0x1C）与玩家/星域名（如 Bukazoides、EHM-5610）。
- `LogicReplay` 字段：SolarSystemInitialStatus(byte[])、Commands(List<LogicCommand>)、
  ReplayVersion、NumSecondsForInitialFastforward、EndSubtick、SolarSystemId(long)、
  FirstSimulationSubtick、ReplayChecksums、TickChecksums。
- 提取命令：`python tools/extract_replay_from_memdump.py <mem.bin> --meta <meta.json>`
- 待办：解析 23099B 的结构（头部/命令区/校验区），映射到我们服务器的中立录制格式。

## 外层二进制结构（已由两份样本 + LogicReplay.Save 反汇编确认）

```
0   8B   SolarSystemId (LE long)
8   4B   ReplayVersion = 36
12  4B   EndSubtick（两样本 3682 / 3321）
16  4B   NumSecondsForInitialFastforward = 0
20  4B   InitialStatus 长度（17040 / 17328）
24  ..   FlatBuffers 初始星图：root=0x8C, identifier "HSSV", 根表 vtable 128/68/62 槽
```
- 指令/校验区紧随初始星图（两样本 6035 / 6105 B），开头疑似
  命令数(74/68)、某字典大小(60)、参与者数(5)；含玩家名 UTF-8 字符串。
- 解析工具：`python tools/replay_parse.py <bin> --dump-fb`
- 原版 Blue Star 固定 5 名玩家（回放参与者数=5，我们的服务端人数需按此对齐）。

## 路径3进度：最小可播放回放变体
- `tools/replay_edit.py`：不改命令流，仅把外层头 EndSubtick 调小生成档位
  （60/120/240/480…），使官方客户端“播一小段开局就结束”，用于先验证管线。
- 已生成 captures/replay/variants/endtick-{60,120,240,480}.bin（结构解析通过）。
- 验证前提：还需要把该文件作为真实回放数据注入官方客户端（见下一节）。
