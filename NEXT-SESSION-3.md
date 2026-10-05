# 交接 3（方案 B / 结算 / 卡住-189）2026-10-05 深夜

> 前一版见 `NEXT-SESSION-2.md`（轨迹是客户端本地、valuation 语义）。
> 本文件记**最新架构、APK 补丁流程、当前 bug 与下一步**。

## 0. 当前架构（重要）
- **方案 B 已在客户端固化**：`libShellClient.so` 在 `CPlayerClient::OnSetPosition`(0x395d36) 把
  `CBNZ R0, loc_395D4E` 改成 **NOP**，使**服务器模式也走本地基类 `CPlayer::OnSetPosition`**（本地圈地/退绕/闭环/填充）。
- **服务端**（`server/field_server.py`）：
  - `SEND_MANOR_FILL=False`（不再下发 `#17`，画面全归客户端）；
  - `CLIENT_AUTHORITATIVE=False` → 服务端**仍自算领土用于分数/击杀**（不下发画面）；
  - `FILL_CAP=600`：单次闭环 > 600 格（沿边界圈场）**不写分数**，但**击杀判定用未截断候选集**；
  - `MATCH_LIMIT_MS=300000`（倒计时）→ 写 `saves/field_result_<account>.json`；
  - AI 出局：**只发 `#15`（提示），不发 `#3`**（`#3` 会造成"二次死亡"崩溃）。
- **结算**：Field 写 `field_result_<account>.json` → **World 全局单轮询**（`ACCOUNT_WRITERS` 注册表）→ 下发
  **W2C #27 `CNotifyBalanceFinished`**（`responses.build_notify_balance_finished`）→ 客户端 `RoomOver` + 关 Field 连接 + 弹结算。
  - ✅ 已实测：手动放结果文件 → World 发 #27 → 客户端 `CNotifyBalanceFinished:OnUnpack` + `CWndBalance`。
- **已确认**：`#1 AnswerJoinRoomSucceed` 的 **`+10`(u32) = 场景 `GetTimeRemain()`**（倒计时长度，现设 300000）。

## 1. 客户端 APK 补丁流程（已固化，重装不丢）
用 MT MCP（Home=`/storage/emulated/0/MT2/mcp`）：
1. 把补丁文件推到 Home：`scene_patched.r`（包内 Lua）与 `libShellClient.patched.so`。
2. `mt_apk_open("re0_1.3.3.apk", temporary=false)` → workspaceId；
3. `mt_apk_edit_open(workspaceId)` → editSessionId；
4. `mt_file_copy_workspace_entry(direction="local_to_edit_session", overwrite=true, locator="zip_entry:<path>", localPath="<Home>/<file>")`
   替换：`assets/misc/ShellClientLua/scene/16dd14d9cabad62744c59a38c6f14db4.r` 与 `lib/armeabi-v7a/libShellClient.so`；
5. `mt_apk_build(sign=true, outputName="re0_1.3.3_patched.apk", overwrite=true)` → `pm install -r`。
- `.r` 格式 = `[u32 len][payload]`；打包用 `Gamma引擎相关/gamma_formats.py r-unpack/r-pack`。
- 设备实际加载 `/data/app/.../lib/arm/libShellClient.so`（armeabi-v7a），补丁版 md5 `0fd9e6fd9bbcbd5f9d436c8a2f109ea2`。
- **客户端资源缓存在 `/sdcard/Android/data/com.shandagames.bop/files/cache/<URL编码的url>`；启动会按 filelist 重新解压覆盖**，
  所以直接覆盖缓存**无效**，必须改包。

## 2. 当前未解 bug
1. **"卡住/189"**：方向键/技能全失效；**主动技能 LV 从"无数值"变 LV189**。出现时机**不固定**（有时对方并未被灭、排行榜两队仍 169/169）。
   ← 下一个重点。怀疑与"AI 死亡/结算/拆线"相关，但不完全等价。
2. **结算 → 拆线崩溃**：倒计时到点触发结算后，客户端 **`SIGSEGV code2 fault 0xdead1005`（释放后使用）**，
   发生在 `CGSocket::Release`（关 Field 连接）时。`#27` 的字段/时序可能有问题。
3. **Field 无"第一滴血/击杀/出局"全场广播**：本地无尽模式有（图 2）。
   原因：引擎调 `CGameSceneClientLua:OnPlayerKill` 时**受害者已被销毁** → `player2 == nil` → 函数第 113 行直接 return。
   触发顺序问题（引擎应在销毁前回调）。Lua 已加 nil 保护（防 `:131` 报错），但**广播仍不显示**。
4. **`/suicide` 已确认可用**：击杀者=自己（可用于测试"队伍出局"）。
5. **技能使用未实现**（服务端）。
6. 队伍出局规则（用户确认）：**全员同时死亡、且此时无人处于"等待重生 CD"** → 该队出局、结束游戏；出局需在对局中提示（`#16 NotifyTeamOut`）。

## 3. 关键提交（main）
… → `FILL_CAP 解耦击杀判定` → `只发#15不发#3(修二次死亡崩溃)` → `重进重置finished` →
`World 全局单轮询+ACCOUNT_WRITERS` → `Lua OnPlayerKill nil 保护 + version 服下发/data/` → `MT 改包(固化方案B+Lua)`。

## 4. 下一步建议
1. **先定位"卡住/189"**：它比结算更影响体验。用 `/suicide`、单 AI 击杀等**最小复现**，同时抓 logcat 全量 NDK_LOG +
   客户端 Lua 报错；确认是"AI 销毁"、"结算"还是"某条 F2C"引起。
2. **结算/拆线崩溃**：核对 `#27` 字段（尤其 `settlementTeamCount`/`nBattleInfoCount`/字符串长度）；
   并考虑 `_finish_match` 后**Field 立刻停止对该 session 发送**以避开拆线竞态。
3. **全场广播**：需让引擎在"销毁受害者之前"回调 `OnPlayerKill`，或由服务端在合适的时机补发（可能要逆向回调点）。
4. 技能、掉落拾取、重生、队伍出局提示。
