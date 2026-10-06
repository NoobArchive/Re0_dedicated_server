# 交接 4（2026-10-06 深夜更新）—— 计分/结算/技能/经验全通；领地架构问题待根治

> 前一版见 `NEXT-SESSION-3.md`。本文件是**最新状态**，新会话请以本文件为准。
> 今日所有改动均已提交（作者 `re0-dev <me@mizukoud.icu>`）。

## 0. 今日完成的（全部已提交）

### 服务端计分（原版复刻）
- **方案B 下客户端在服务器模式不计分**（IDA 证实：`CPlayerClient::NotifyRhythm` 对 roomType 非 {0,3,6}
  只发 `C2F #8`、不调 `CPlayer::NotifyRhythm`；`CPlayerClient::KilledByPlayer` 同理）→ **计分本就该服务端做**。
- 体积 = 客户端上报的真实领地格数 `CPlayer:GetManor():GetNodeCount()`（`@SCORE` 的 `pNode`）。
- 连击/最高连击 = 服务端按 `C2F #8` 复刻 `CPlayer::NotifyRhythm`（`val==Fault(3)` 清零，否则 +1，每次 `+= GetRatioByCount(combo)`）。
- 击杀分 = 每次 `@ENEMYOUT` `+400`（`CPrizeConfig::GetPrize(4)`）；总分 `CalAllScore = 击杀+体积+连击`。
- 数值表见 §3。

### 结算闭环 + 一局接一局
- Field 写 `saves/field_result_<account>.json` → World 轮询 → **W2C #27 `CNotifyBalanceFinished`**。
- ⚠️ **`#27` 字段顺序**：客户端先读 **两个 u32 计数**（`nBattleInfoCount`、`nSettlementTeamCount`），
  **之后**才读 `battleInfo` 数组、再读 `teams` 数组。写错顺序会让三种结算全坏（踩过）。
- `battleInfo`（击杀明细）是结算「击杀次数」的来源（不是 `StruScore.nKillCount`）。
- **每局状态重置**：`FieldSession` 同 conv 多局复用 → `_reset_match_state()` 必须在 **`C2F #0` 处理最前面**
  （放到 join 之后会把刚建好的经验地块/经验/等级又清掉，踩过）。

### 技能（完整闭环）
- **C2F #10 = 技能使用**：`[10][u16 skillID][u8 level][u16 x][u16 y][u16 tx][u16 ty][u32]`
  （坐标是 logic 像素；**skillID 在前 u16、level 在后 u8**——布局错了会表现为"CD 清不掉/不能重复用"）。
- **F2C #19 `CF2C_UseSkill`** = `[19][u8 objectID][u8 level][u16 skillID]` → 广播给其他人看动作。
- **F2C #20 `CF2C_NotifyCooldownDone`** = `[20][u16 skillID]` → `ClearSkillCooldown` + `PostEndCooling`。
  **技能键默认 disabled，只有 `#20` 能启用**（开局发一次；每次 CD 到点再发）。
- **`#11 CF2C_NotifyPlayerData` 的 `+8` = 主动技能等级**（写 `fightcalc+36`；`CPlayer::UseSkill` 缺省等级取它；
  不填 → `GetSkill(id,0)` 找不到 → 放不出）。`+9` 传 skillID。
- CD 用 **`config/skill/skilllevel.txt` 的 `nCD`**；
  ⚠️ `constant.txt` 的 `SkillCD/SkillSpeed/SkillTime` 是**旧单技能（只有冲刺）时代的残留，不要用**。
- 升级**不要**补 `#20`（会瞬间清 CD → 短间隔升级时技能效果叠加）。

### 经验地块（服务端驱动）
- **F2C #25 `CF2C_NotifyExpManorCreate`** = `[25][u32 count][count×u16 id][count×u32 pos]`，
  pos = logic 像素 `(i16 x,i16 y)` → `CGameScene::CreatExpUnit(id,pos)`（模型 15）。**unit id 由服务端指定**。
- **F2C #26 `CF2C_NotifyCollideExpUnit`** = `[26][u16 itemObjID][u8 playerID]` → 吸附特效 + `CItem::OnCircle`（移除）。
- 服务端：铺 60 颗（id 1000+）→ 每 200ms 判 "玩家距 ≤`PickExpRange`(3) 格" **或** "水晶格被自己领地覆盖（3×3 实心）"
  → 发 `#26` + `+100`（`ExpManorGainExp`）→ 按 **`explevel.txt` 的 `wholeExp`** 升级 → 推 `#23 prop6=Exp / prop7=Level`。
- 经验**不在** `CItem::OnCircle` 里（那只 `SetState(3)`）——所以必须服务端给。

### HUD / 对局中提示
- **F2C #23 `CF2C_NotifyPropertyChange`** = `[23][u8 propIndex][u32 value]` → 对**本机 director** `SetSimple32Property` →
  HUD 刷新。用于推 `prop1=击杀数`、`prop5=最高连击`、`prop6=Exp`、`prop7=Level`、`prop16=击杀分`。
- **F2C #16 `CNotifyTeamOut`** = `[16][u8 color]` → 出局横幅（并连带排行榜「该队已出局」）。

### 队伍 / 重生
- 每队 2 人：`A1`(你) `A2` / `B1` `B2` / `C1` `C2`（objectID 1/4、2/5、3/6；`TEAM_NAMES`、`TEAM_MEMBER_OIDS`）。
- **重生 B**（`constant.txt Rebirth=3000`）：死亡 → 3s 重生 CD → 到点服务端重发 `#2`(+`#11`+`#20`) 复活。
  敌方 AI 同样 3s 重生；**已出局的队伍不再重生**。
- **出局判定**：只有"该队全员同时死亡"才判该队出局（发 `#16`）；两个敌队都出局 → 完胜结算。
- 重生点：`_safe_spawn(team)` —— 队伍出生点 ±10 格（`Teambattlerebornsaferange`）内找仍属于自己的格。
- **已停用** `check_ai_kills()`（原来服务端按"填充覆盖 AI 出生点"自判死 → 幽灵领地会误判灭队/排行榜归 0）。

### 客户端 .so 补丁（见客户端仓库 CHANGELOG/README）
- `CPlayerClient::OnSetPosition` @ `0x395d36`：`50 b9`(CBNZ) → `00 bf`(NOP)（方案B：服务器模式走本地圈地）。
- `CItemClient::OnCircle` @ **`0x391cb6`**：`7b b9`(CBNZ) → `00 bf`(NOP)；`OnFreeCircle` @ **`0x391ce4`**：`0b b9` → `00 bf`
  （服务器模式也能本地拾取）。
- 当前 md5：**`55d6d4a0657444f099f0db29bf94a192`**。
- 客户端 `gamemain/CGameMainLua.lua` 的 `OnUpdateWnd` 每秒上报 `@SCORE`（11 字段：`s*`=`GetScoreInfo`、`p*`=simple32+`GetNodeCount()`）与 `@RHYTHM`。
  ⚠️ 服务端模式下 `GetScoreInfo`/`eSPT32_*` **全 0**，只有 **`GetManor():GetNodeCount()`** 有效。

## 1. ★下一步重点：根治"服务端领地"（架构级）

### 现状与症状
服务端 `TERRITORY` 是它自己从稀疏 `C2F`（`#2` 移动 / `#3` 位置流 / `#4` 地块）**重算**出来的，
与客户端本地圈地（方案B）**经常不一致**，表现为：
- **单格宽"幽灵长条"**、斜角/快速转向时更严重；
- 由此引发 **远程/弹道式吃水晶**、**幻影灭队（排行榜归 0 / 该队已出局）**、甚至**概率性断连**；
- 分数本身**已不受影响**（用客户端上报的 `pNode`）。

### 根治方案（已确认可行，待实现）
**让客户端上报领地变化**，服务端 `TERRITORY` 变成"抄写"而非"猜测"：
- 挂接点（`libShellClient.so`）：**`CManor::OnNewAddUnit` `0x33d990`**、**`CManor::OnRemoveUnit` `0x33e138`**、
  `CManor::AddManorUnit` `0x33e424`（都是 native；Lua 侧**没有**枚举格子的 API，只有 `GetNodeCount()`）。
- 做法：在 `.so` 里给上述函数加 **trampoline / code cave**，格子增减时发一条小消息（建议复用 `C2F #7 CSendScriptedCmd`，
  例如 `@CELL <x> <y> <+/-1>`；也可批量）。
- 收效：幽灵长条/斜角/远程拾取/幻影灭队**全部消失**；多客户端时 `#4`/**击杀/水晶/结算/重生的领地判定全部变准**。
- 这是**实打实的代码补丁**（不是两字节 NOP），工作量中等偏上，**建议单开一轮做**。
- 有了它之后，服务端 `CLIENT_AUTHORITATIVE`/`check_ai_kills` 之类的"自算"逻辑可以全部删掉。

## 2. 协议速查（今日新增/确认）

### C2F
| ID | 名称 | 结构 |
| --- | --- | --- |
| 0 | QueryJoinRoom | u64 account, u32 keyLow, u32 keyHigh, i8 enableAI, i16 headIcon |
| 2 | SendMoveToMsg | 15B（pos/target，logic 像素） |
| 3 | 位置/时间同步 | `[3][u16 x][u16 y][u32 t]`（logic 像素，~0.4s；**服务端用它更新玩家格坐标**） |
| 4 | UpdateNodeValuation | `[4][u8 x][u8 y][u8 valuation]` |
| 7 | CSendScriptedCmd | `[7][u16 len][utf8]`（`@SELFOUT`/`@ENEMYOUT <oid>`/`@SCORE`/`@RHYTHM` 都走这里） |
| 8 | NotifyRhythm | `[8][u8 valuation 0..3]`（每次节奏判定；Fault=3） |
| 9 | CheckConnect | 空 |
| 10 | UseSkill | `[10][u16 skillID][u8 level][u16 x][u16 y][u16 tx][u16 ty][u32]` |

### F2C（原生，静态长度见 `docs/field-protocol.md`）
`#1` AnswerJoinRoomSucceed / `#2` NotifyPlayerCreate(222B) / `#4` MoveTo / `#8` CreateGolds /
`#11` NotifyPlayerData(101B，`+8`=技能等级) / `#14` NotifySysScore / `#16` NotifyTeamOut /
`#17` NotifyManorCreate / `#18` CheckConnectReply / `#19` UseSkill / `#20` NotifyCooldownDone /
`#23` NotifyPropertyChange / `#25` NotifyExpManorCreate / `#26` NotifyCollideExpUnit /
`#27` NotifyExpFreeCircle / `#30` NotifyAddEquipPassiveSkill

### `ESimple32PropertyType`（`CRegisterShellCommon::RegisterFunction` `0x3715aa` 的 `RegistConstant`）
`0=PickUpCoin, 1=KillCount, 4=DeathCount, 5=MaxComboCount, 6=Exp, 7=Level, 13=MaxAreaScore, 16=KillScore, 18=ComboScore`

## 3. 配置（`_agent-sandbox/gx_dump/`，服务端直接从这儿读）

| 文件 | 用途 | 关键列 |
| --- | --- | --- |
| `config/prize.txt` | 计分表 | `Perfect/Excellent/Ordinary/Fault_Area=3/2/1/0`；`BitAim_Count=400`（=击杀分）；连击分 `≤10→0,≤40→3,≤70→5,≤100→7,>100→9` |
| `config/explevel.txt` | **对局内等级** | `curExp`(200/400/…) / `wholeExp`(0/200/600/1200/2000/3000/4200/5600/7200/9000) / **`addSpeed`**(每级+8) / `rebirthExpRatio` / `dropitemmin,max`(死亡掉落数) |
| `config/resource/skill.txt` | 技能定义 | **`nExpMatchLevel1..10` = 角色等级→技能等级** `1,2,2,3,3,4,5,6,6,6`（角色8级=技能6 Max）；`nCurLV1..6`=10/30/90/270/540/2000 |
| `config/skill/skilllevel.txt` | 技能等级表 | `nID nAIRandom nLevel szEffect nCD nMagic1..6(ID/Time/Param1..4)`；技能6 CD=15000 |
| `config/constant.txt` | 常量 | `Rebirth=3000`、`ExpManorCount=60`、`ExpManorGainExp=100`、`ExpManorSpace=3`、`PickExpRange=3`、`Teambattlerebornsaferange=10`、`Diamondinitialspeed=200`（技能键的 `SkillCD/SkillSpeed/SkillTime` **已废弃**） |
| `config/mapitem.txt` | 掉落物模型 | 0=金币、15=经验盒（`role/ani/jingyanhezi.ans`） |

### Magic（博客 https://blog.mizukoud.icu/games/rp/technical-overview/#v3）
技能 = 执行最多 6 个 Magic。`1`速度 / `3`视野 / `4`击杀积分加成 / `5`圈地积分加成 / `6`节奏积分加成 /
`7`范围击杀 / `8`拾取范围 / `9`轨迹固化 / `10`死亡禁锢 / `11`影分身 / `12`隐身 /
`14`被击败方掉落数 / `15/16/17/18`判定型积分加成 / `20`冷却缩减。
**战斗怒火(skill 6) = Magic 1(速度)+3(视野)+4(击杀积分加成)**——目前 1/3 客户端生效，4 未体现（计分在服务端）。

## 4. 剩余 TODO
- [ ] **★客户端上报领地变化**（§1，含 `.so` 钩子）→ 然后删掉服务端自算领地；
- [ ] **死亡掉落 + 领地拾取**：按 `explevel.txt` 的 `dropitemmin/max` 产出掉落物，击杀方领地覆盖也应拾取；
- [ ] **Magic 落实**（至少 4 击杀积分加成 / 8 拾取范围 / 20 冷却缩减），由 `skilllevel.txt` 的 `nMagicXxx` 参数驱动；
- [ ] **多客户端联机验证**（目前只测过单机；`#14`/`#4`/击杀/结算都应按 objectID 区分）；
- [ ] 技能等级变化时的 `#11 +8` 刷新（角色升级 → 技能等级提升；现靠 `#23 Level` 触发客户端侧计算）；
- [ ] 把 `.so` 补丁流程/产物归档到客户端仓库（已有 CHANGELOG/README，`.so` 本体在 `V3-1.3.3/native_Gamma/`）。

## 5. 环境 / 运维（不变）
- 主机 WLAN `192.168.31.225`；设备 MuMu `192.168.31.247:5555`。
- 端口 version `18080/tcp`、World `15062/tcp`、Field `15063/udp`。
- **必须用带 Private 放行规则的 python**：`D:\ai\svc-fusion\project\.conda\python.exe`（msys64 的只有 Public 规则）。
  三个服务各自一个后台任务；**opencode 被关掉时后台任务会一起死**，重进后记得重拉。
- 服务端工作目录 `V3-1.3.3\Re0_dedicated\Re0_dedicated_server`；日志在 `_agent-sandbox-network\{version,world,field}.log`。
- **MT 改包**（4 条目必须同一 edit session）：scene/character/gamemain `.r` + `libShellClient.so`；
  MT MCP 若没注册进工具目录，可直连 JSON-RPC `http://192.168.31.247:8787/mcp`。
  改过 `.r` 必须删 `…/files/cache/*ShellClientLua%F2{scene,character,gamemain}%F2*.r`。
- 设备加载 `/data/app/*/com.shandagames.bop*/lib/arm/libShellClient.so`，安装后核对 md5。
