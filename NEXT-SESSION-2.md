# 交接 2（领地/轨迹专项）2026-10-05

> 上一份 `NEXT-SESSION.md` 仍有环境/起服/协议信息，本文件只记**领地与轨迹**的新结论。

## 结论：轨迹线是**客户端本地画的**，我们的 `#17` 不是"长条领地"的来源
- 客户端服务器模式下 `CPlayerClient::OnSetPosition` 只把轨迹记进 `a1+740`；
  **画线是 `CPlayerClient::UpdateNodeValuation`**（`SetValuation(unit, valuation)`，本地画，非服务器模式/服务器模式都会画）。
- 因此现象"一走就长出**长条领地**"其实是**客户端把轨迹单元按 manor 的样式画出来了**——
  它应该用**线的 valuation（`constant.txt: InitLineRhythmID 3`）**，而现在看起来是用成了**领地/面积**的样式。
- `#17` 的 `+13`（`CManor::Init` 第 4 参）**很可能就是 unit 的 valuation（节奏/高度 ID），不是颜色**（颜色来自 manor entry）。
  → 想修"线像领地/穿越敌地杂糅/不随节奏跳动"，要先把 valuation 语义搞对，而不是继续调服务端几何。

## 客户端本地（离线）模式的正确语义（基类 `CPlayer::OnSetPosition` 0x343904）
1. 轨迹是**一条 CManorLine（有序链表）**，不是格子集合；
2. 逐步走，附近扫一圈（半径 `GetSimple32Property(9)`）：
   - 踩到自己线：若就是**当前线**（`== a1+360`）→ `vtable+104`（**回走退绕**）；否则 → `CManorLine::BreakOn`（**交叉闭环**）；
   - 收集敌人线/敌人角色做碰撞击杀；
3. 归属切换：新格是自己领地且旧格不是 → **EnterManor（回领地闭环）**；
   旧格是自己领地且新格不是 → **LeaveManor（起新线）** + `SetValuation(lineUnit, CSnakeConstant+24)`。

## 服务端现状（`server/field_server.py`）
- `advance()`：路径式轨迹（加尾/回退收尾/交叉闭环/回领地闭环/撞敌清线）+ 四向正交走线；
  踩线离尾端 ≤4 格视为"重复走位"忽略。
- `_fill_enclosed()`：墙 = 轨迹 + **自己领地**；闭环内**空格与敌格都转为己方**（可占领）。
- `send_manor_fill()`：`_squares_for()` 把填充区域分解为**正方形**，每块一条 `#17`（摊开在 `outbox`，主循环 10ms 一轮、每轮最多 24 条）。
- `check_ai_kills()`：填充覆盖占位 AI 出生格时发 `#3 [id][killer]`（真死）+ `#15 [u16 killer]`（提示）。
- Windows UDP 必须 `WSAIoctl(SIO_UDP_CONNRESET, FALSE)`（已加，否则 ICMP 会导致 recvfrom 抛 10054 并**丢数据报**）。

## 未解决
1. **"长条领地/提前闭合/回走不收线"**：按上面结论，根因在**客户端本地轨迹渲染的 valuation**，不是服务端几何；
   → 需要先确认 `SetValuation` 的取值语义（`#17 +13`、`InitLineRhythmID` vs `InitRhythmID`）。
2. **"加线/删线"F2C 未找到**：候选 `CManorLine::RemoveConnect`(0x33da48) / `CManorLineClient::AddUnit`(0x392ce4) /
   `CManorUnit::SetValuation`(0x33dc04) 的调用方与注册消息。
3. **占完敌地后人物卡住、敌方不死**：已加 `#3(id,killer)`，待实测。
4. **击杀提示**：`#15` 参数是 killer 还是 victim（`scene->vtable+256` 未确认）。

## 建议的下一步（二选一）
- **A（继续服务端）**：先解 `SetValuation`/`#17 +13` 的 valuation 语义 + 找到线增删消息，再重做轨迹同步；
- **B（改一处客户端，强烈建议评估）**：把 `CPlayerClient::OnSetPosition` 的 `IsServer()` 分支改为走基类
  （即服务器模式下也跑客户端自己那套圈地逻辑），服务端只转发 `C2F #4` + 处理死亡/分数。
  → 直接用客户端成熟实现，避开上述所有 RE 债。

## 最近提交（main）
`3fc6d95`(正方形分解) → `7899d16`/ctypes(WSAIoctl) → 路径式轨迹 → 四向走线 → 回滚 last_px →
"忽略近尾端踩线" → `#3(id,killer)` 击杀。`changelog.md` 需在下次补齐这些条目。
