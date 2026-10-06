# Changelog / TODO

粉刷匠大作战 1.3.3 本地私服（World / version / Field）开发记录。
（逆向依据见 `../docs/*.md`；提交哈希为当前 `main` 上的短哈希）

> 约定：最新更改在最上面并标注日期；本次建 changelog 之前的改动统一放在最后
> `## 先前做出的更改` 下，除给老 TODO 标状态外不再改动；老 TODO 完成时在其后补提交哈希。

---

## 2026-10-06

### Field：服务端复刻原版计分（体积/连击/击杀）+ 结算击杀明细
- **计分改由服务端算**：方案B下客户端在**服务器模式不本地计分**——`CPlayerClient::NotifyRhythm` 对
  roomType 非 {0,3,6} 只发 `C2F #8`、**不调** `CPlayer::NotifyRhythm`；`CPlayerClient::KilledByPlayer` 同理。
  （IDA：`CPlayer::GetScoreInfo/NotifyRhythm/KilledByPlayer/CalAllScore`、`CPlayerClient::NotifyRhythm`。）
- **体积得分** = 客户端上报的真实领地块数 `CPlayer:GetManor():GetNodeCount()`（`@SCORE` 的 `pNode`）。
- **连击/最高连击**：服务端按 `C2F #8` 复刻 `CPlayer::NotifyRhythm`——`val==Fault(3)` 连击清零，否则 +1；
  每次判定 `ComboScore += GetRatioByCount(combo)`。
- **击杀分**：每次 `@ENEMYOUT` `+400`（= `CPrizeConfig::GetPrize(4)`）；**击杀数**按明细去重计数。
- **总分** = `CalAllScore = 击杀 + 体积 + 连击`（排行榜 `#14`、结算 `#27` StruScore 同源）。
- **修结算「击杀次数」不显示**：`CWndSettScore` 是遍历 `#27` 的 **`battleInfo`（击杀明细）**里
  “击杀者=我”的条目求和（**不是**读 `StruScore.nKillCount`）→ 补发 `battleInfo`（killer=我 / deader=各 AI / count）。
- 数值表来自 APK 内 `assets/config/c65181f04c80779ab8a4f243a1cc31e7.r`（TabFile 归档，文件清单同 `filelist`）：
  `prize.txt`：`Perfect/Excellent/Ordinary/Fault_Area = 3/2/1/0`；`BitAim_Count = 400`；
  连击分 `combo ≤10→0, ≤40→3, ≤70→5, ≤100→7, >100→9`。`combolevel.txt`、`evaluate.txt` 一并解出。
- 诊断日志：`@SCORE`（s/p 原始值）、`@RHYTHM`、`MATCH FINISHED`（area/kill/combo/maxCombo/all）。
- 注：`CPlayerBaseData:GetArea()`（偏移 273）是**玩家资料「大区」u8**，**不是对局领地面积**，勿再用。

### Field：修结算解析崩溃 + 每局计分重置
- **修 `#27` 字段顺序 bug**：客户端 `OnUnpack` 先读 **两个 u32 计数**（`nBattleInfoCount`、`nSettlementTeamCount`），
  之后才读 `battleInfo` 数组、再读 `teams` 数组。上一版把 `battleInfo` **数组**写在了两个计数**之间** → 客户端解析错位
  → 完胜 / 自杀出局 / 倒计时 三种结束**结算全部异常**。已按正确顺序（两计数 → battleInfo → teams）修正。
- **每局计分重置**：`FieldSession` 会在同一 `conv` 上被**多局复用**，新增 `_reset_match_state()`
  （连击/最高连击/连击分/击杀数/击杀分/击杀明细/节奏计数）并在 `C2F #0 QueryJoinRoom`（新一局）调用；
  否则第二局起分数会持续累加。`AI_DEAD` 仍由 `territory_reset()` 清理。

### Field：对局中队伍出局提示 + HUD 属性下发（#16 / #23）
- **F2C #16 `CNotifyTeamOut`**（`[u8 16][u8 color]` → `COutInfoWnd:ShowInfo(color)`）：某 AI 队伍出局时下发横幅。
- **F2C #23 `CNotifyPropertyChange`**（`[u8 23][u8 propIndex][u32 value]`）：handler 对**本机 director** 调
  `CPlayer::SetSimple32Property` → 触发 `NotifySimple32PropertyChanged` → **刷 HUD**。击杀时推
  `prop1=KillCount`、`prop16=KillScore`；最高连击刷新时推 `prop5=MaxComboCount`。
  （属性号：0=PickUpCoin, 1=KillCount, 5=MaxComboCount, 16=KillScore, 17=AreaScore, 18=ComboScore。）
- 备好拾取消息（builder）：**#9 `CNotifyCollideDropOut`**（`[9][u16 playerObjID][u16 itemObjID]`）、
  **#26 `CNotifyCollideExpUnit`**（`[26][u16 itemObjID][u8 playerID]`）。

### 逆向备忘：技能 / 经验 / 等级（配置与枚举）
- **技能相关协议**：
  - **C2F #10 = 技能使用**：`[10][u8 level][u16 skillID][u16 x][u16 y][u16 tx][u16 ty][u32]`。
  - **F2C #19 `CF2C_UseSkill`** = `[19][u8 objectID][u8 level][u16 skillID]` → `CPlayer::UseSkill(p, skillID, level, true)`（广播给别人看动作）。
  - **F2C #20 `CF2C_NotifyCooldownDone`** = `[20][u16 skillID]` → `ClearSkillCooldown`+`PostEndCooling`。**技能键默认 disabled**，客户端只会被 `#20` 启用（`CGameButton:PostEndCooling`）→ **开局要发一次 `#20`**，之后每次冷却到点再发。
  - **`#11 +8` = 主动技能等级**（handler 写 `fightcalc+36`；`CPlayer::UseSkill` 缺省等级取它；不填 → `GetSkill(id,0)` 找不到 → 技能放不出）。
- **`SkillCD/SkillSpeed/SkillTime`（`constant.txt`）是旧版单技能系统的残留（那时只有"冲刺"），不要用**；
  技能 CD 用 `skilllevel.txt` 的 `nCD`（每 skill×level 各自）。
- **`ESimple32PropertyType`**（`CRegisterShellCommon::RegisterFunction` 0x3715aa 的 `RegistConstant`）：
  `0=PickUpCoin, 1=KillCount, 4=DeathCount, 5=MaxComboCount, `**`6=Exp, 7=Level`**`, 13=MaxAreaScore, 16=KillScore, 18=ComboScore`
  → 用 **F2C #23** 可推 `Exp`/`Level`（HUD 经验条/等级、升级特效由 `NotifySimple32PropertyChanged` 驱动）。
- **配置（`gx_dump/config/`）**：
  - `explevel.txt` = **对局内角色等级**：`level curExp wholeExp addSpeed rebirthExpRatio dropitemmin dropitemmax`
    （升级所需 `curExp`=200/400/600…；`addSpeed` = 每级 **+8 速度**；`dropitemmin/max` = 死亡掉币）。
  - `resource/skill.txt` 的 **`nExpMatchLevel1..10`** = **角色等级→技能等级**：`1,2,2,3,3,4,5,6,6,6`
    （**角色 8 级 = 技能 6 级 Max**）；`nCurLV1..6` = 各级所需（10/30/90/270/540/2000）。
  - `constant.txt`：**`Rebirth=3000`（重生 3s）**、`ExpManorGainExp=100`（每颗经验 +100）、
    `PickExpRange=3`（拾取 3 格）、`ExpManorCount=60`、`SkillSpeed=1600`、`Diamondinitialspeed=200`。

---

## 2026-10-05

### Field：分数/节奏由客户端上报（去幽灵涨分）
- 客户端 `CGameMainLua:OnUpdateWnd`（每秒）上报 `C2F #7`：
  `@SCORE <nAllScore> <nAreaScore> <nComboScore> <nKillScore> <nKillCount>`、
  `@RHYTHM <maxCombo> <totle> <evaluate> <ary[1..4]>`（取自 `GetScoreInfo`/`GetRhythmData` + `Unpack*`）。
- 服务端：排行榜 `#14` 用上报 `nAllScore`；结算 `#27` 的 StruScore/RhythmData 用上报值。
- 注意 `GetAllGameScore()` = 账号累计分（哨兵 999999999），不是对局分。

### Field：结算闭环 + 重进修复（方案B）
- **结算链路**：Field 写 `field_result_<账号>.json` → World 全局单轮询（`ACCOUNT_WRITERS`）→ 下发 **W2C #27 `CNotifyBalanceFinished`**
  （字段按 `PrtShellWorld2Client.lua:OnUnpack` 还原）→ 客户端 `RoomOver` + 关 Field 连接 + 弹结算。
- **`#1` 的 `+10`(u32) = 场景 `GetTimeRemain()`**（对局倒计时长度，现设 300000）；不再显示 00:00。
- **`teamRank`/`playerRank` 是索引**（客户端内部各自 +1 后查 `m_tblSettlementTeam[team][player]`）；
  必须把 `teams` 按分数排序，否则 `CWndSettlemet.lua:152 selfInfo=nil` → **结算界面初始化失败 → 空场/卡住**。
- **死亡上报（方案B）**：客户端 `OnDie` 发 `C2F #7`：本机死→`"@SELFOUT"`（己方出局）；敌人死→`"@ENEMYOUT <objectID>"`；两个都发→完胜。
- **修**：结算后"停止发送"曾把**重进的 `#18 CheckConnectReply` 也跳过** → 客户端永远进不去；改为**收到 `#9` 时解除封印**（`finished=False`）。
- **修**：AI 出局**不发 `#3`**（`KilledByPlayer+Die` 二次死亡 → 客户端崩溃）、**不发 `#15`**（击杀提示 → 客户端"卡住/189"）。

### 决策：领地改走「方案 B（改客户端一处）」
- **背景/结论**：服务端复刻圈地逻辑的 RE 成本过高且屡次打不中根因。真正在地图上"画线/画领地"的是**客户端本地**的
  `CPlayerClient::UpdateNodeValuation`（`SetValuation`），不是服务端的 `#17`；因此"长条领地/提前闭合/回走不收线"改服务端几何收效甚微。
- **决定采用方案 B**：把客户端 `CPlayerClient::OnSetPosition` 里的 `IsServer()` 分支改为**走基类 `CPlayer::OnSetPosition`**
  （即本地/离线模式那套圈地逻辑：起线、退绕、交叉闭环、回领地闭环、节奏高度 `SetValuation(line, CSnakeConstant+24)`）。
  服务端因此退回为「转发 `C2F #4` + 死亡/分数」的角色。
- **依据**：`config/scene_list.xml` 的 `bServer` 标志——roomType `0/3/4`=0（本地），`1/2/7/8/9/10/13`=1（服务器）；
  我们的团队模式 = roomType `2`（`bServer=1`）。
- 详见 `NEXT-SESSION-2.md`。本决策推翻了此前"不改客户端、纯服务端实现圈地"的路线。

### Field：AI 真正击杀（`#3` 带 killer）+ `#15` 提示
- 填充覆盖占位 AI 出生格时，先发 `#3 [u8 id][u8 killer]`（`killer!=0` → `KilledByPlayer + CPlayer::Die`），再发 `#15 [u16 killerID]`（提示/音效）。
- 修复交叉结算的索引类型 bug；轨迹近尾端踩线视为"重复走位"忽略（抑制误交叉）。

### Field：排行榜全队上榜 + 断线重连分析 — `47e7b01`
- **排行榜**：原来只列 `joined` 会话 → 其他队伍显示 0。改为对 `manor_index 0..2` 全量发 `#14`（objectID 1..3）。
- **断线重连根因链**（客户端 `CGameConnToField::OnTick` 0x388b14）：
  `GetPingDelay(this) >= CSnakeConstant+260`（配置 `FieldReconnectTime`）→ `Field Reconnecting`。
  - `CPrtConnection::GetPingDelay`：等待心跳回复时 = `now - pingSendTime`，**会一直涨**。
  - 心跳：`SendHeartBeatMsg` 发 1 字节 **`0xFE`**；`OnNetMsg<HeartbeatMsg>` 收到 `0xFE` 回 1 字节 **`0xFF`**；
    `OnNetMsg<HeartbeatReply>` 收到 `0xFF` 才清等待态。**等待态下不再发下一次心跳**（`+31` 不涨）。
- **重连走独立连接**：`CGameReconnToField::OnConnected` 一连上就发 1 字节 shell **`#9` CheckConnect**；
  `OnShellMsg` 若新连接 ping 更优 → `BindConnection` 交换 + `CPlayerClient::DisableSendMsg(true)`，再 `ForceClose`。
- **现象**：服务端只在 `fe000109`（客户端重连时把 `0xFE` 和 `#9` 打在一个 KCP 包里）见过 10 次 `0xFE`，
  **没有独立 `0xFE`** → 说明客户端"第一次心跳没被应答"后卡在等待态，ping 单调上涨 → 重连循环；
  而重连未被正确接上 → 只能 `/ForceCloseField` 重进（重进会新建连接、重置 ping 态，暂时缓解）。
- 待办：① 定位为什么首个 `0xFE` 没被应到（服务端收到/回应链）；② 正确实现重连 `#9` → 应答，让重连能自愈。

### Field：服务端闭环填充 → 下发客户端（F2C #17）— `ee15ccb`
- **`#17 CF2C_NotifyManorCreate` 参数核对完成**（handler 0x3883a4 → `CGameScene::AddManor` 0x338fec，18 字节）：
  `[u8 17][u32 manorID][i16 x][i16 y][u32 sizePixels][u32 unitValue][u8 color]`。
  - `size != 0` → `CManor::Init(pos, size, color)`：以 (x,y) **像素**为中心填 `size/16` 格见方；
    **`size=16` 正好 1 格**（`v4=1, v7=0`）→ 逐格发即可精确填充任意形状。
  - `Init` 的第 4 参（来自 **+13 的 u32**）会成为每个 unit 的 value（客户端 `AddManorUnit` 拿它当颜色），
    所以 **+13 与 +17 都要填 color**，否则填出来的格子是 0 号色。
  - `manorID` 已存在则复用该 manor（`AddManor` 先查树）→ 可对同一 manor 反复 `#17` 追加填充。
- **manor 索引 ↔ ID 映射**（`AnswerJoinRoom` handler 0x388c4c）：grid 高 4 位 = manor 索引，
  对应第 N 个 entry 的 manorID；本服 `entries[0].manorID = 1` → **玩家（index 0）= manorID 1**。
- **已实现**：`_fill_enclosed` 返回新增格子 → 逐格 `#17` 下发给本机 + 广播其他人（`send_manor_fill`），
  并刷新排行榜。`server/field_server.py`、`server/responses.py`。
- **顺带解出**：`#26 NotifyCollideExpUnit`（`[u16 itemID][u8 playerID]` → 飞行特效 + `CItem::OnCircle` 拾取）、
  `#23 NotifyPropertyChange`（`[u8 idx][u32 val]` → `SetSimple32Property`）、`#6 NotifyPositionChanged`、
  `#12 NotifyPlayerState`、`#25 NotifyExpManorCreate`（`CreatExpUnit`）、`#27 NotifyExpFreeCircle`。
- 待实测：进对局画轨迹并绕回自己领地，闭合区域是否填色。

### Field：节奏判定通道（C2F #8 → F2C #7）
- **更正**：`C2F #8` **不是心跳**，而是 `CPlayerClient::NotifyRhythm` 的**节奏判定上报**：`[u8 8][u8 valuation 0..3]`。
- 反方向 `#7 CF2C_NotifySetRhythmValue`（`[7][id|flags][u8 x][u8 y]`，handler 调 `player->vtable+116`）是把某玩家的节奏值中继给其他人。
- 已接：收到 `C2F #8` → 广播 `F2C #7` 给其他人（`responses.build_notify_set_rhythm_value`）。
- combo 加分在 `CPlayer::NotifyRhythm` 是客户端本地算的（`GetSimple32Property(5)` / `GetRatioByCount` / `+18`）。
- 玩法澄清（供实现参考）：轨迹线**随节奏判定伸缩**（类《节奏地牢》音游判定）；**paper.io 式圈地**——
  轨迹自交时闭环部分消失、与队友轨迹相交若能连同己方领地闭环则成领地。

### Field：服务端权威移动（C2F #2 语义对齐）— `dbac0d4`
- **C2F #2 结构确认**：`[u8 2][u16 posX][u16 posY][u16 targetX][u16 targetY][u16 this+56][u32 this+64]`，
  坐标是 **logic 像素**（例：`968,1608`=格(60,100)，`1912,1608`=格(119,100)）——前一对是当前位置，后一对是移动目标。
- 服务端按 `pos→target` **逐格走**，维护领地（trail + 边界 flood-fill 自碰消除）；
- `F2C #4 NotifyPlayerMoveTo` **只广播给其他人**（`exclude_self=True`）。
  ⚠️ 教训：以前把 `#4` 也发给自己 → 角色瞬移 + 大量包让 KCP 拥塞断连。
- 实测：移动稳定（不再瞬移/断连）。
- 遗留：本机 director 是**本地权威**，不吃 `#4`，所以"本机逐格跳动"还需另找机制；见 TODO。

### Git：清理 `__pycache__`/`*.pyc`（含重写历史）— `a01392e`
- `.gitignore` 加宽为 `saves/ __pycache__/ *.pyc *.pyo *.pyd`。
- `.pyc` 从最初提交起就被跟踪 → `git rm -r --cached` + `git filter-branch` 重写历史，
  再 `reflog expire + gc`，使**所有提交**都不含 `.pyc`。提交哈希因此全部变化。

### Field：纯服务端外围场景（`AnswerJoinRoomSucceed` 道具段）— `1c75a57`
- **未打补丁客户端**实测：场地边缘出现完整围栏 + 建筑 + 绿树。
- 机制：`CreateMapItem(mapID)` 生成 barrier 走的也是 `CGameScene::CreateItem`（与道具段同一函数）。
  `SBarrierInfo`(32B) 来自 `CMapConfig::OnLoadedEnd` 解析的 `map/map.txt`：
  `+0 u8 nAreaTpye, +4 i32 nAreaParam, +8/12/16/20 i32 nX1/nY1/nX2/nY2, +24 u16 nModID, +26/28 i16 nX3/nY3, +30 u8 flag`。
- 道具段每条：`u16 id, 24B SItemContext, float x, float y`；
  `ctx[0:2]=nModID`（=`CModelConfig`/`mapitem.txt` 行），`ctx[4:20]={nX1,nY1,nX2,nY2}`，`ctx[21]=flag`。
- ⚠️ **位置是 float 位模式**（handler 直接把这 8 字节当 `CreateItem` 的 a3/a4；`CreateMapItem` 传的是
  `(float)GetLogicCenterOnPixel(nX3,nY3)` 的**位**）。之前发整数（24 → 位模式≈0）导致全堆在原点。
  改成 `struct.pack("<f", ...)` 后位置正确。
- 见 `responses.build_item_entry` / `field_server.build_outer_items`。**客户端 Lua 补丁已不再需要。**

### World：改名框只弹一次（`eFE_Rename` bit0）— `2dfd186` / `1c75a57`
- 根因：`ValidateResult` 的 `FirstEvent(893+28)` 没置 `eFE_Rename`(bit0，首次进服务端本免费改名) → 每次弹。
- `playerdb.make_rich_character` 加 `bit0`，并补丁了现有存档。实测不再弹。
- 相关：`ValidateResult +4==1` 表示"新角色"（触发改名/新手流程），老存档必须发 0（`build_validate_result(is_new=...)`）。

### World：修复"整个游戏快进"（时间同步）— `2dfd186`
- 根因：`CW2C_ValidateResult` 的 `serverNatureTime` 客户端读的是 **`+14` 的 u64**（`+10` 是 i32 `zoneTime`）。
  写错 → 客户端 `SetNatureTime` 拿到错值，`#76 SyncServerTime` 与本地 `GetNatureTime()` 差几十亿 ms
  → 客户端把游戏时间倍率顶到 20×（动画/移动/倒计时全加速）。
- 修复：`+10` 放 i32 zoneTime、`+14` 放 u64 `serverNatureTime`。详见 `world-protocol.md §5`。

---

## TODO

- [ ] **轨迹线节奏伸缩**：轨迹线随节奏判定（valuation 0..3）伸缩（类《节奏地牢》音游判定）。
  `#8→#7` 中继已接；服务端是否需用节奏值改变轨迹线/速度待定（`CPlayerClient::RhythmSpeed`/`SpeedUp`）。
- [ ] **paper.io 式圈地消除**：轨迹自交 → 闭环部分消失。**服务端填充已实现并用 `#17` 逐格下发**（`ee15ccb`）；
  客户端服务器模式下**本地不画领地**（`CPlayer::OnSetPosition`/`CManorLine::BreakOn` 只在非服务器模式跑），
  所以填充只能由服务端算 + 下发 → 通道已打通，**待实机确认**。
- [ ] **与队友轨迹相交成领地**：尚未做（需按 team 合并 trail/manor）。
- [ ] **本机"逐格/节奏"与 director 权威**：director 不吃 `F2C #4`；本机移动/轨迹是本地权威。
  `CPlayerClient::UpdateNodeValuation` 负责本机轨迹线 unit 的 valuation（含节奏伸缩）并上报 `C2F #4`。
- [x] **领地同步通道 = `#17 CF2C_NotifyManorCreate`**（`size=16` 逐格填）— `ee15ccb`。
- [ ] **掉落拾取**：`CItemClient::OnCircle` 服务器模式直接 return；需服务端跟踪掉落物对象ID+坐标，
  收到 `C2F #2` 判邻近 → 发 `#3 NotifyPlayerDestroy(id, killer=0)` 移除 + 给奖励。
- [ ] **死亡掉落 + 重生**：`/suicide` 无掉落、不能重生（需 `/ForceCloseField`）。
  `#3` 的 `killer!=0` 分支会 `KilledByPlayer + CPlayer::Die`；重生流程待查。
- [ ] **C2F `#1`/`#3`/`#8` 语义**：`#1` 进房后一次 `0100000000`；`#3` 每 4s（含递增 u32）；
  `#8` 每 500ms（第 2 字节像序号）。

## 备注
- GM `/add_item` 在 Field 无效果是**预期的**：`CGameSceneClient::DropOut` 服务器模式下 `IsServer()` 直接返回，
  掉落完全交给服务端。
- Field 里生成的是**经验水晶**（mapitem 15）而非金币——原版设计/怪癖。

---

## 先前做出的更改

### World（TCP 15062）
- 登录握手、`CValidateClient`→`CW2C_ValidateResult`、心跳、周期 `#76 SyncServerTime`。
- 存档落盘 `saves/<account>.bin`（重启不丢）；全解锁初始角色。
- 队伍/匹配 `#5/#6/#17`、排行榜 `#2000/#2001/#2002`、社交 `#3001`、图片 `#15/#30/#34`。
- `#6 CSyncTeamInfo` 成员带 `nSkillID/nSkillMaxLevel`（组队界面技能显示）。
- 登录/改技能时落盘 `saves/<accountID>.ctx`（217B `SPlayerContex`）给 Field 用。

### Field（UDP+KCP 15063）
- UDP 传输头 + KCP + 2 字节长度壳帧；`#9 CheckConnect`/`#0 QueryJoinRoom` 握手。
- `#1 AnswerJoinRoomSucceed`：sceneID/roomType（roomType 在 `+9`）、120×120 网格、3 个初始领地（色 1/3/7）。
- `#2 NotifyPlayerCreate`（222B，含 `SPlayerContex`）。
- **`#11 NotifyPlayerData`**（101B）：`SetDirector(本机)+StartUp` → 进入"可玩"状态、镜头跟随；
  **不要**发 `#22 NotifyObservedPlayer`（那是观战，会隐藏方向键/技能）。
- `#14 NotifySysScore`：右上角排行榜（分数=领地格数）。
- `#8 NotifyCreateGolds`：服务端创建掉落物（`[8][i16 x][i16 y][u8 count][count×u16 id][count×(i16 x,i16 y)]`）。
- 重连：同 conv 新 KCP（sn=0 且空闲 >1.5s）→ `kcp.reset()`；否则会把新握手当重复包丢掉造成死循环。
- 修复 Windows UDP `recvfrom` 抛 `ConnectionResetError(10054)` 导致进程退出。

### 客户端改包
- 音乐打进 `assets/netmusic/`。
- 外围场景：`connect/CGameConnToFieldLua.lua:AnswerJoinRoomSucceed` 末尾补调
  `pScene:CreateMapItem(pScene:GetSceneInfo():RandMapID(0xFFFF))`（见 `peripheral-scene-fix.md`）。
  > 已被服务端道具段方案取代（见上）。

### 环境/运维
- 防火墙坑：设备能 ping 通但 TCP 超时（msys64 python 只有 Public 放行规则，WLAN 是 Private）
  → 用带 Private 放行规则的 python 起服务（`docs/server-startup.md`）。
- 改客户端 `.r`（Lua）后需清缓存 `/storage/emulated/0/Android/data/com.shandagames.bop/files/cache/`
  （不必 `pm clear`，避免重新登录）。

> 以下为建 changelog 时的旧 TODO，标状态并补提交哈希：
> - [x] **服务端道具段下发外围场景** —— 完成于 `1c75a57`（float 位置修正后位置正确）。
> - [x] **C2F #2 field 语义** —— 完成于 `dbac0d4`（pos,target 均为 logic 像素）。
> - [x] **外围障碍（`map.txt` nModID）与掉落/水晶的关系** —— 已解（`CreateMapItem` 亦走 `CreateItem`）`1c75a57`。
> - [~] **服务端权威移动 + 领地同步** —— 移动部分 `dbac0d4`；**领地同步通道仍未解**（见上方现行 TODO）。
> - [ ] **死亡掉落 + 重生** —— 未做（见上方现行 TODO）。
> - [ ] **C2F `#1`/`#3`/`#8` 语义** —— 未做（见上方现行 TODO）。
