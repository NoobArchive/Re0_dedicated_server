# 交接 4（计分/结算/HUD 完成；技能·掉落·重生 待续）2026-10-06

> 前一版见 `NEXT-SESSION-3.md`。本文件只记**最新进展与下一步**。

## 0. 本轮已完成（均已提交，作者 `re0-dev <me@mizukoud.icu>`）
- **服务端计分复刻**（方案B下客户端服务器模式**不本地计分**，计分本就该服务端做）：
  - 体积 = 客户端真实领地 `CPlayer:GetManor():GetNodeCount()`（`C2F #7 @SCORE` 的 `pNode`）。
  - 连击/最高连击 = 服务端按 `C2F #8` 复刻 `CPlayer::NotifyRhythm`（`val==Fault(3)` 清零，否则 +1；每次 `+= GetRatioByCount(combo)`）。
  - 击杀分 = 每次 `@ENEMYOUT` `+400`（`CPrizeConfig::GetPrize(4)`）；总分 = `CalAllScore = 击杀+体积+连击`。
- **结算**：`#27` 字段顺序修正（**先两个 u32 计数**：battleInfoCount、settlementTeamCount，再 battleInfo 数组、再 teams）；
  补 `battleInfo`（击杀明细）→ 结算「击杀次数/击杀列表」。
- **每局重置**：`FieldSession` 同 conv 多局复用 → `_reset_match_state()`（在 `C2F #0` 调）。
- **F2C #16 `CNotifyTeamOut`**（`[16][u8 color]`）：AI 队伍出局横幅（并连带 `CWndMainRank2.m_bOut` → 排行榜「该队已出局」）。
- **F2C #23 `CNotifyPropertyChange`**（`[23][u8 prop][u32 val]` → 对本机 `SetSimple32Property`）：推 `1=KillCount`、`16=KillScore`、`5=MaxComboCount` → **HUD 击杀数/最高连击**。
- **数值表来源**：APK 内 `assets/config/c65181f04c80779ab8a4f243a1cc31e7.r`（TabFile 归档；`filelist_1.3.3.4.7.r` 给成员名）。
  `prize.txt` = `Perfect/Excellent/Ordinary/Fault_Area=3/2/1/0`、`BitAim_Count=400`、连击分 `≤10→0,≤40→3,≤70→5,≤100→7,>100→9`。

## 1. 下一步（用户点的三项）

### 1.1 技能使用（进行中）
- **现状**：按技能键**服务端收不到任何 C2F**（`field.log` 只有 `unhandled C2F #1`=进房一次、`#3`≈0.4s 的位置/时间流
  `[3][u16 x][u16 y][u32 t]`）。→ 说明**技能按钮没被真正初始化**。
- ctx（`saves/<account>.ctx`）里 **`+18 i16 skillID=6`、`+174 u8 skillMaxLevel=6`**，玩家是有技能的。
- `#11 CF2C_NotifyPlayerData` 会调 `InitSkillButton`；其字段 `+9 u32 skill` 我们**一直传 0**（`build_notify_player_data(skill_value=0)`），
  且 handler 里 `InitSkillButton` 的参数疑似取自玩家对象字段（`player+246`、`player+45`）而非 `+9`。
- **待办**：① 确认 `#2`（SPlayerContex）里 skillID 是否真的落到玩家对象上；② 反 `OnMsgCommand<CF2C_NotifyPlayerData>`（`0x38a250`）全文，
  搞清 `+9` 与 `InitSkillButton` 的参数；③ 让按钮可用后再抓**技能 C2F**，据其广播 **F2C #19 `CF2C_UseSkill`** / **#20 `CF2C_NotifyCooldownDone`**。

### 1.2 掉落拾取
- 掉落由**服务端** `#8 NotifyCreateGolds` 生成（客户端服务器模式不生成）。
- 拾取消息已解：**F2C #9 `CNotifyCollideDropOut`** = `[9][u16 playerObjID][u16 itemObjID]`（`AddFlyEffect`+`OnCollideDropOut`）；
  **F2C #26 `CNotifyCollideExpUnit`** = `[26][u16 itemObjID][u8 playerID]`（`AddFlyEffect`+`CItem::OnCircle`）。builder 已就绪。
- **待办**：搞清**客户端 item 的对象 ID 分配**（`CGameScene::CreateItem`→对象工厂 `vtable+200`，ID 存于 `GetCharacterByID` 的
  u16 键树 `scene+117`）。玩家的 ID 是服务端 `#2` 指定的 1/2/3；item ID 客户端自增，需要逆向或实测对齐。
  对齐后：服务端跟踪掉落物坐标，玩家 `C2F #2` 邻近 → 发 `#9`/`#26` 拾取。

### 1.3 死亡/重生（用户选 **B：原版**）
- 规则：死后进入**重生倒计时**、到点复活；只有「**全队同时死亡且无人处于重生中**」才判该队出局。
- 客户端：`CWanfaServer:OnDestroyObject`（director 销毁）→ `m_nRebirthSec = CSnakeConstant:GetRebirth()/1000`，
  `m_tickRebirth` 每秒 `OnRebirth` 显示 `fsj_chongshengdaojishi.gui`，到 0 停（**不自动复活**）。
- **待办**：确认**复活由服务端驱动**（大概率是倒计时后服务端重发 `#2 NotifyPlayerCreate`（+ `#11`？）或某状态消息），
  并取 `CSnakeConstant::GetRebirth()` 的值；把 `@SELFOUT` 从"直接出局"改成"进入重生 CD"，仅在全队同时死亡时 `_finish_match`。

## 2. 已知小坑 / 备注
- `CPlayerBaseData:GetArea()`（偏移 273）是**玩家资料「大区」u8**，**不是对局领地面积**。
- 客户端服务端模式下：`GetScoreInfo` / `GetSimple32Property(16/17/18/1/5)` 全 0（客户端不计分），只有
  `GetManor():GetNodeCount()` 有效。要刷 HUD 用 **F2C #23**。
- MT MCP 若未注册进工具目录，可直接 **JSON-RPC** 调 `http://192.168.31.247:8787/mcp`（`initialize`→`tools/list`→`tools/call`），
  打包 4 条目（scene/character/gamemain `.r` + `libShellClient.so`）必须**同一 edit session**。
- 三服务启动见 `docs/server-startup.md`；主机 WLAN `192.168.31.225`，设备 `192.168.31.247:5555`。
