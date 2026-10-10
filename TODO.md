# TODO（服务端）

> 维护规则同 `changelog.md`：**只加不减**；错误/过时的条目**保留并加注记**；完成时标 `[x]` 并补提交哈希。
> 最新条目在最上面。状态记号：`[ ]` 未做 ｜ `[~]` 进行中/部分 ｜ `[x]` 已完成。

---

## 2026-10-09 

- [x] **预备窗满员提前关窗**：`_mm_flush_after_window(delay)` 支持即时关窗；`C2W_START_MATCH_TEAM` 里队列达
  `len(_mm_policy_order())=6` → cancel 计时器并立即 flush（不必等满 10s）。仅新匹配生效，需重启 World。
- [x] 服务端自行获取时间创建日志：当前 server-startup.md 中的示例依赖 pwsh Get-Date
  服务端设定为工作目录 /logs/<服务端类型>/<服务端类型>_yyyyMMdd_HHmmss.log
  可以设计为添加参数来自定义日志存储位置，类似更改前的行为，而非仅可重定向 stdout
  ▸ 完成（`b6a449a`）：`server/logging_setup.py`（stdout + 文件；默认 `logs/<类型>/<类型>_yyyyMMdd_HHmmss.log`；
    `--log-file` / `--log-dir` 可自定义）；三服 `main()` 接线并打印 `日志文件: <路径>`；
    `docs/server-startup.md` §1/§3 已同步（去掉 shell 重定向示例）。
- [x] **`--team-split` 真人分边开关**（`870c2ab`）：默认同队（A1/A2）；开 `--team-split` / `RE0_TEAM_SPLIT=1`
  → 一人一队（两人 = A1 vs B1），便于测真人互杀。用户决策：默认同队、开关分边。
- [~] **World 预备窗 + roster**（`2ee2da6`）：World 聚合 `MATCH_PREP_WINDOW=10s` → **同时**下发 `#4 CFieldInfo`
  + 写 `saves/match_roster.json`（`坑位→账号`，策略 `_mm_policy_order()`，支持 `RE0_TEAM_SPLIT`）；
  Field 新局 `load_match_roster()` **按名单分配坑位**（缺失/过期回退旧逻辑）。冒烟 case20。
  遗留：① 满员(6)提前关窗（现固定 10s）→ **已做**（`_mm_flush_after_window(delay=0)`，队列达容量即关窗）；
  ② 名单用 `account_id`（非数字账号待与 Field 口径对齐）；
  ③ `MatchMode`（按模式分边/人数/时长）；④ 名单未列出的坑位=占位 AI（沿用现逻辑，需实机核对）。
- [x] **开局后不收人 + 无空位踢人提示**（`59764ea`）：Field 进场准入（名单内 / 本局进过 / 重连 → 放行；
  否则 `#10 NotifyFieldKick` 拒绝并弃用"顶替 AI"）；World roster 只填 6 坑、溢出收 `CNotifyKick`。
  实机确认预备窗/名单/同时进场 ✓（`#17 …当前 N 人` → `roster slots={…}` → 同时 `#4`）。
  ⚠️ 首版 notifyType 填了非法 `0xA00E` → 空文本 + 非 MessageBox（见下条修正）。
- [x] **踢人提示修正**（`b6bde3b`）：`CKickMsgConfig` = `config/login_err_msg.xml`（type **1..61**，
  desc=文本ID）；改 `43=eVRT_ServerOverload`（`2000002a`）。**World `CNotifyKick`=MessageBox（首选）**、
  Field `#10`=HideMsg 气泡+断线（兜底）。Field 落盘 `saves/field_state.json`，World 预备窗结束读它 →
  对局中/爆满直接 `CNotifyKick(43)` 拒绝（不再让客户端连到 Field 才收 #10）。待实机验证 MessageBox 文案。
  ⚠️ 首版 busy 检测因 `field_state.json` 时间戳用了 32 位 `now_ms()` 被 World 误判过期（见下条）。
- [x] **真人队伍归属 + 状态文件时钟**（`aaa1ca4`）：`ctx_with_team()` 改写存档 ctx 的 `SPC_TEAM_ID`
  （修 team-split 下 B 队真人显示 A 队色 / 排行榜 A 队并成 3 人分）；`epoch_ms()` 用于跨进程时间戳
  （修 World 把"对局中"误判为空闲）；`load_match_roster` 新鲜度同步。冒烟移 `server/selftest/`（23 例）。
- [ ] 待办：`CKickMsgConfig`（`login_err_msg.xml`）若要显示**原文**"玩家太多了…"（dictionary `0000a00e`）
  需重打包客户端配置（把某 type 的 `desc` 指到 `0000a00e`）；现用 `43` → "服务器当前在线人数已达上限…"。
  ▸ 2026-10-09 用户：现 HideMsg 方式可接受（"保险"），暂不重打包。
- [x] **真人击杀清轨迹线 + 撞敌方轨迹线击杀**（`77bf8e8`）：`#3` 死者本人 Die / 其余（含击杀方）`id,0`
  清线；服务端权威 `_check_trail_kill`（撞敌方轨迹 → **线主死**，击杀归本机；同队不杀）。待实测。
- [x] **重生归属 + "范围杀" + 灭队结算**（`15a8d9b`）：`respawn` 用 `ctx_with_team` 写回队伍归属；
  死亡/重生清 `trail(_set)`（修"残留格被踩→在敌人旁走就杀"的范围杀）；被灭队真人**立即**出局结算；
  `settlement_type==2` 且未出局 → 强制完胜（rank 1）。自测 25 例。**待实测四项**。
- [x] **撞线击杀"远端误杀"修复**：轨迹不再朝 `C2F #2` 的 target **预走**（target=滑动目标，非已到达），
  改为沿"上一位置→当前位置"补格（`_prev_cell`）；死亡/重生置空。**待实测：转向不再误杀、贴线切割生效**。
  ✔ 用户实测通过（转向不再误杀 + 贴线切割生效）。
- [x] **击杀动画+清线两段式 + 真人同格对撞双亡**：`_kill_broadcast`（Die 给所有人含击杀方 → 700ms 后
  补 destroy 清尸体/轨迹/领地）；`check_collide_kills()`（不同队真人同格 → 互杀双亡）。自测 26 例。
  **待实测：击杀方能看到死亡动画；对撞双方同死**。
  ▸ 2026-10-09：动画 ✔；对撞"擦身不死/随机" → 改 `_check_player_collide`（逐格判同格/对穿），自测 27 例。
- [x] **遗留：轨迹固化（Magic9）击杀敌方仍是"直接清除"**（无死亡动画，历史问题）——已修 `eee6387`：
  该路径统一 `_kill_broadcast`（Die 动画 + 延迟 destroy），并让延迟清线带上 `skip`。
- [~] **★两真人重合同屏崩溃（native SIGSEGV）符号化**（用户：因已实现撞线杀人，旧复现路径失效，但可先逆向）：
  崩溃 `signal 11 / SEGV_MAPERR / fault addr 0xe / null deref`，线程 **NativeThread**；
  bop/bili 两包 PC = `d9bec823` / `d9bcf823`（**同一函数**，基址差 0x20000）；`#00 <unknown>`（PC 落在
  **匿名可执行区**，非 `libShellClient.so` 文件段——Gamma 保护/JIT 区，符号需先定位该匿名段基址）。
  tombstone：`/data/tombstones/tombstone_15`（已 `adb root`，`adb forward tcp:8787 tcp:8787` 已复位）。
  下一步：从 tombstone 完整 maps 定位 `d9bec823` 所属匿名段 → 对照 `native_Gamma/libShellClient.so.i64` 反查。
  ▸ 2026-10-09 续（已解析 `tombstone_15` 全 3134 个映射）：**`d9bec823` 不属于任何已映射段**
  （附近 `d99f3000-d9aa3fff` 是 `[anon:Mem_0x10001000]`，下一段从 `da1ba000` 起）→ 崩溃点在**匿名/已解映射段**。
  ▸ 证据：maps 里出现整套 **`/system/lib/arm/nb/…`**（`nb`=native bridge）+ x86 OAT → 本模拟器（HUAWEI Draco）
  用 **Intel Houdini 做 ARM→x86 翻译**。现场字节 `de 17 8b 30 b7 ff 50 03 …`、`eax=0xe`、`fault addr 0xe`
  → 典型**翻译后 x86 代码**里的空指针间接调用。**= 崩溃位于 Houdini 翻译缓存**，无法直接用 IDB 符号化。
  ▸ 可选路线：① 换**真 ARM 设备/模拟器**复现（PC 会落在 `libShellClient.so` 文件段，IDB 可直接查）；
  ② 用 Houdini 的 code-cache 映射表（`/data/local/tmp` 下的 houdini 调试接口，工作量大）；
  ③ 客户端对该路径打补丁/钩子规避。
- [~] **★两真人重合同屏 → 双方客户端立刻崩溃**（已由撞线/对撞击杀先行规避，旧复现路径失效；
  详细符号化结论见上方 `[~]` 条目）。
- [x] **空地对撞"随机死一个"**：逐格判定顺序改为**对撞优先于撞线**（对方当前格必然在其 `trail_set`，
  先判撞线会只杀线主）。自测 case30（源码顺序断言）。**实机确认（2026-10-10 用户）：空地正面对撞双方同死 ✓**。
  ▸ 2026-10-10 追加：**静止豁免**（对方 >`COLLIDE_MOVE_WINDOW_MS`=1.2s 无位移上报 → 不算对撞；
  修"进入对方领地、从站着不动的对方身上经过 → 双方均死 + 受害者客户端崩溃"；与"经过 AI"表现对齐）。
  自测 case37。见 changelog 同日"对撞静止豁免"条目。
- [x] 对战表情：出场/击杀/死亡。~~当前商城页没有正确实现设置，Field 显示的已装备表情也是错误的~~
  ▸ 2026-10-09 已修：① Field `SPlayerContex` 表情改**按槽位**下发（原来压缩排列 → 错位）；
  ② World 处理 `#45 BuyBattleFace`（回 `#50` + 回推块 10）/ `#46 UseBattleFace`（**同类内独占**，旧实现全局独占）；
  ③ `#1 NotifyPropertyChanged(block 10)` 回推让客户端 `UpdateFromServer` 刷新（商城界面即时生效）；
  ④ 客户端 overlay `CWndBattleFaceItem:OnClickUse` 本地同步（可选，`#1` 已能刷新）；等长回封 `.r` 并已打包安装
  （`re0_1.3.3_face{,_bili}.apk`）。自测 29 例。**待实测：出场/击杀/死亡三类各自生效、同类换装互斥**。
- [ ] 真人限时赛实施：nRoomType=1,该模式没有大匹配队列，存在“组建队伍”（算上自己，限时3人，团战四人，目前未实现，见下文）开始游戏立刻带你的“队伍”进 Field（队伍仅限于进 Field 的小队列使用，这个模式完全是solo），在该场达到人数上限时允许新玩家进场
  见 config/scene_list.xml
  开场有伴随开局的3个 AI 数量，随后逐渐增加新的 AI，直到本场真的满人（在达到nLimitAi之前便达到nMaxCount）
  需要考虑在濒近满人时极端情况下（新真人玩家进场和 AI生成时间完全重合）的处理
  该模式倒计时与团战不同
  被杀时领地消除（应该直接就实施了）
  出局条件仅有：没有复活时可以用的地皮空位，预估生成的初始领地失败
  当前实现情况中开始限时模式会进入团战匹配队列并实际进团战模式 (nRoomType=2)
  ▸ **2026-10-10 首版（FFA）**：World 按 `CCreateTeam.nType=eMRT_Limit` 分派 → 写 `saves/field_mode.json` +
  立刻 `#17`+`#4`（**无匹配队列**）；Field `_apply_mode()` 重绑 10 人各自一方（颜色 `colourtable` 1/3/7/2/4/5/6/8/9/0、
  10 出生点）、240s、**随时可进满 10 才拒**、`_limit_ai_ramp()` 按 `scene_list.xml` aiconfig 时间线 AI 渐增（上限 9）、
  `eval_teams_out` 不判灭队、结算按个人名次。自测 32 例。**待实测**（AI nID 未下发/客户端是否重复建 AI/结算 UI）。
  ▸ **2026-10-10 首测反馈（用户）**：
    - ✅ 能进限时模式；颜色/排行条目（`AI11`/`AI25`）也出现。
    - [x] 颜色重排（`LIMIT_COLORS` 不再先用 1/3/7，改 `2,5,8,4,6,9,0,1,3,7`）。
  ▸ **2026-10-10 二测反馈 + 修复（本轮）**：
    - ✅ 首次进局：双方领地及轨迹线正常；倒计时结束双方结算正常；空地正面对撞双方同死。
    - [~] "初始领地" → 先误改 1 格，用户澄清 **solo=每人 5×5** → `TEAM_HALF=2`
      （`build_initial_manors`/`territory_reset`；自测 case32 断言 10×25 格）。待复测。
    - [x] **"重生时没有创建新的初始领地"** → 完整口径已实现：死亡=**领地消除**（恢复两段式 destroy，
      撤销旧 HACKHACK `2610101000`；服务端同步 `clear_manor_cells()`）；重生=`create_initial_territory()`
      在出生点附近**新建 5×5** 并广播一条 `#17`（`size=80`）；AI 重生同口径；迟到者顶替"已死 AI"的坑位也会补旗。
      **`#17` 参数 IDA 复核**（`CManor::Init` @0x33de30 / `CManor::AddManorUnit` @0x33e424）：
      **+13=unit valuation**（原样进 `CManorUnit::SetValuation`，**不是颜色**，填 0）→ 老"幽灵长条/假领地"根因确认；
      颜色只在**新建 manor** 时取 **+17**；`size=16`=1 格、`size=80`=5×5（以 (x,y) 为中心）。
      自测 case33~35。待复测。
    - [x] **出局条件**：重生点附近（±24 方环内）找不到整块 5×5 空地 → `create_initial_territory` 返回 None →
      `#16` 出局横幅 + 立即结算（自测 case34）。AI 无空地 → 15s 后重试。
    - [x] **AI 名称**改 `AI_<第几位>_<nID>`（本局生成顺序，如 `AI_1_11`/`AI_4_25`；自测 case36）；
      将来素材就绪后换 `name.txt` 随机名。`MATCH.ai_seq/ai_next_seq` 记账（真人顶替时一起清）。
    - [~] "最早进入的真人看不到新加入者的**领地/轨迹线**"：二测已正常；另加"迟到者补旗"（顶替已死 AI 时）。
      **轨迹线同步仍未做**（协议没有轨迹同步；团队战轨迹短、未暴露）。
    - [~] **真人死亡/结算时客户端崩溃**（2026-10-10 用户实测 + tombstone 符号化）：本轮**先修**"经过静止对手"
      的误杀（静止豁免 `COLLIDE_MOVE_WINDOW_MS`）→ 待复测。崩溃签名 = `CManor::RemoveLinesByPlayer` 遍历
      **已被清空的 manor 行树**（fault 0xC；每份 tombstone 的 `edi` 恒为该函数 |1）；触发：FFA 一人一旗在死亡
      处理后 manor 被清空，后续（重生 `#2` 重建 / 结算拆场 / 二次死亡处理）再触碰。若仍复现，候选：
      ① 重生换**新 manorID**（`#17`/`#2 team_id` 换新 id，客户端会新建干净 manor）；② 客户端补丁让
      `RemoveLinesByPlayer` 容忍空头。**复现时抓 `/data/tombstones`**（t16~t19 共 4 份已留档：
      `_agent-sandbox-network/_crash` + 本机 Temp `re0_crash`）。
  - **`--team-split` 与房间类型**：`--team-split`/`RE0_TEAM_SPLIT` 目前**只影响 nRoomType=2**——
    World 侧只在**团战**路径用 `_mm_policy_order()`（限时路径不写 roster）；Field 侧 `_apply_mode(MODE_LIMIT)`
    会把占坑顺序覆盖成 `1..10`。**预留**：`nRoomType=8`（私人团战）/`10`（团战赛事）需"开局前在 World 定队与成员"
    → 建议 World 生成 roster 时带 `team_id`（两队/多队），Field 按名单分边（当前 roster 已带"坑位→账号"，可扩展）。
- [ ] 击杀全场HUD广播：类似于王者荣耀：第一滴血，击杀，双杀三杀四杀五杀，大杀特杀主宰比赛杀人如麻无人能挡超神
- [ ] 结算页个人战绩：被击杀的列表还是空的，击杀列表受害者头像没有获取其在场内使用的皮肤
- [ ] 团战初始队伍领地位置随机化
- [ ] 团战缺省队伍分配行为之后改为完全随机：完全随机，是否同队完全看运气，保留 -team-split 选项，当前缺省行为改为 --team-fixed 
- [ ] World 社交功能初步实现：搜索玩家，点赞，关注，粉丝，新粉丝，共同关注，黑名单；全服聊天室，私聊；
- [ ] 组建队伍：队伍码；邀请关注好友，组队页好友列表（包括刷新）；通过队伍码进队，将队伍码推到公屏（全服聊天室）
  带着队伍队伍同进一场 Field，限时队伍仅限于进 Field，进局后“老死不相往来”，团战队伍匹配时该匹配队伍加入同一 Field 内 队伍，共同战斗



## 2026-10-08（第 7 轮·续：击杀归属落地）

- [x] **击杀归属**：服务端 `2184bdf`（`@SELFOUT/@ENEMYOUT <killer>`；记分/掉落/`#3 killerID`）；
  客户端重打包 shanda/bili（见客户端 `TODO.md`/`CHANGELOG.md`）。
  ⚠️ 待实机联合测试：铁头（技能7）击杀、真人互杀横幅/计分。
- [x] **结算成员按贡献排序**（`playerRank` 跟随）— `2184bdf`。
- [x] **铁头（Magic7）击杀链路验收** —— **改服务端权威碰撞判死** `0086781`：实机日志证实客户端两侧都不判死
  （无任何真人受害者上报）→ `check_concrete_kills()` 5Hz 判定（开盾期格距 ≤1 敌队真人 → `_pvp_kill`）。
  〔待复测：撞上应当立刻死亡+击杀者得分〕
  ▸ 历史注记：`ad83af6` 曾做"击杀方上报→服务端强杀 + SELFOUT 去重"（保留——将来客户端若能自行判死，走那条更精确）；
    更早版本表述："依赖受害方客户端本地碰撞判死 → `OnDie(Killer)` → `@SELFOUT <killer>`"。
  ▸ 客户端线索见 `Re0_dedicated_client/TODO.md`（`CMPConcrete` 铁头魔法类 / 谁调 `KilledByPlayer`）。
  ▸ 2026-10-08 续：**已扩展到 AI** `258d477`（开盾期格距 ≤1 撞死占位 AI，走 `on_enemy_killed`）。
  ▸ 2026-10-08 复测（20:38–20:39 日志）：**服务端确实在杀 AI**——`ENEMYOUT oid=5/2/3/6 by=1`（kills 1..7、killScore 累加）
    + 安全格重生 `AI respawn oid=5 team=1 at (20,55)`、两队 `TEAM OUT`。用户仍觉"杀不掉"的真因：
    **AI 死亡没有广播给客户端**（无 `#3`）→ 客户端画面里 AI 一直站着，直到 3 秒后 `#2` 重生"瞬移"。
  ▸ 候选修法：AI 死亡时向**除"本地已判死的客户端"外**的会话广播 `#3(oid, killer)`；注意老坑"AI 二次死亡 → 崩溃"
    （NEXT-SESSION-3）。⏸ 按用户要求**先搁置**，优先其它事项。
  ▸ **2026-10-08 已实施** `1b093e3`：向**除 `skip`（上报者）外**的会话广播 `#3(oid, 0)`（destroy 分支：销毁幽灵+清轨迹，
    避开 Die 分支的二次死亡风险）。**"B1/B2 怎么都杀不掉"的真因=幽灵 AI**（服务端已判死/出局，客户端仍在画）。
  ▸ **更正（同日，盾时长分析）**：上面"服务端确实在杀 AI"的结论**不成立**——盾（Magic7）仅 **3s(lv1)/4.5s(lv5)**，
    而 20:38–20:39 那批击杀**全在盾窗口之外** → 那些是**玩家手动击杀**（客户端本地判死上报）。
    "服务端铁头杀 AI"从未真正触发过；AI 死亡无广播的观感问题仍待验证（需在盾窗口内复现）。
- [x] **重生改"安全格"** — `258d477`：`_safe_spawn_cell`（本队领地 → 空格 → 原始点）用于 AI 与真人，
  修"敌方重生在（被打下的）敌方领地上"；AI 重生加位置日志。
- [ ] **普通贴身碰撞击杀在 AI 重生后失效（疑点）**：用户反馈"敌方在错误领地重生后**只有铁头能杀**"。
  疑为客户端 `#2` 重建 AI 后"可击杀"状态位未重建（基类 `OnSetPosition` @0x343904 判定用 `*(player+372)`）。
  下一步：客户端侧定位 `+372`(0x174) 写入点；或服务端对 AI 重生改"`#3` 销毁 + `#2` 重建"组合验证。现由服务端铁头绕过。
  ▸ 2026-10-08 关键实测：盾 **3s(lv1)/4.5s(lv5)**，那批击杀全在窗口外 = **手动击杀（普通击杀其实是通的）**；
    已把 `CONCRETE_KILL_RANGE` 放宽到 2 格 + 加诊断日志（`CONCRETE active px=… nearest-enemy=… range=2`），下次可判读。
  ▸ zhuWin: 该 todo 由蓝色大肥鱼提出，这个问题本身是否有问题？模型提出“用户反馈"敌方在错误领地重生后**只有铁头能杀**"”，但是实际是敌方已经在错误领地（该例子中为我方领地）重生，在我方领地中，其没办法产生轨迹线，两种传统击杀方式（撞轨迹线/被对方包围占领领地杀）本身就已无解，通过铁头击杀本就是该情况下唯一解，且在错误领地上重生本就是问题，不应出现
- [ ] **jinengjiacheng HUD（技能积分加成提示）调查**：元素在 .so 原生侧（`jinengjiacheng.wenzi/.shuzifuhao`
  节点 + `fx/cfg/jineng_jiacheng_{zi,da,xiao}.eft`；另有 `texiaojiachengda.*`）。
  下一步：找这些字符串 xref → 反编译控制函数，确认它读什么（技能配置？某 prop？），再决定服务端是否需下发信号。
  ▸ 2026-10-08 续（xref 定位）：元素属 **`CRhythmWnd`（节奏窗）**——`OnCreated` @`0x3c34e4`：
    `GetDlgChild("jinengjiacheng.wenzi")`（实例 `This+10`）与 `AssignDlgChildToWnd(This+13, "jinengjiacheng.shuzifuhao")`；
    `texiaojiachengda.wenzi/.shuzifuhao` 则属 `CGameMain::OnCreated`。
    **先肉眼验证**：技能已改"本机执行"（`#19` 回发本机）后该 HUD 可能**已经会亮**；若仍不亮，再找写 `This+10/13` 的函数
    （候选 `CRhythmWnd::NotifyRhythm`/`UpdateNoticeBar`/`ClickRhythm`/`ShowValuationTips`）。
- [ ] **Magic9 轨迹固化（调查结论）**：服务端**无实现**；现象来自客户端——使用者本机不执行固化
  （服务器模式本地技能路径被跳过），而**其他客户端**经 `#19 UseSkill` 中继后**为使用者执行**了固化
  → 新格由"其他方客户端"上报 → 分数归其他方。修法（择一）：
  (a) 客户端补丁：让本机也执行固化（推荐，顺手修"施法者看不到"）；
  (b) 服务端收 `C2F #10 skill=2` 时用服务端 trail 算固化 → `#17` 回发（归属需另定）。
  ▸ 2026-10-08 续：**已按 (b) 落地** `80e18a9`（`_cast_solidify`：服务端轨迹闭环 → TERRITORY + owner 归施法者；
    `#17` 回发因"假领地/幽灵长条"已**撤销**）。
  ▸ **2026-10-08 根因修复（更优）** `80ceddd`：**`#19 UseSkill` 回发本机**——客户端按键只发 `C2F #10`**不本地执行**，
    服务端原来又只转发给其他人 → 施法者本机永远不执行技能。回发本机后施法者客户端按"离线那套"执行：
    固化领地视觉 + **本地判死**（被线压死的敌人由本机判死上报 → 双方都能看到死亡）；（a）客户端补丁已无必要。
  ▸ 逆向量化（`CMagicPropertyPool` 注册表 @0x33d706）：**magic 9=`CMPConcrete`** → `CPlayer::ConcreteLine`(vt+172)
    → `CManorLine::Concrete`（线→领地，**无 IsServer 门**）；**magic 7=`CMPPropertyModifyer(property 9)`**，
    property 9 = 基类撞人判死用的**击杀半径** → 铁头=放大击杀半径（纯客户端）。
- [x] **铁头判定距放宽 + 测试姿势** `898bf1d`：日志证明盾窗口(4.5s)内 `nearest-enemy=14~62` —— **从未进入 2 格**
  （判定逻辑无误，是"没够到"）；距 2→3。**正确姿势：先贴住敌人、再开盾**。
  ▸ **2026-10-08 续2（实测仍未杀）**：诊断显示盾窗口内 `nearest-enemy=13~62`，且 `last_px` 在 0↔87 间**每帧跳变**
    → 服务端坐标不可信。已改为**双源交叉校验**（`last_px` 与 `C2F #12` 最近上报格取较小距，`0d6103c`）；
    并加 `C2F #2` 原始载荷采样（5 条）用于解码 `last_px` 乱跳的来源 + 诊断加 oid/report。
    〔若仍不杀 → 用采样日志定位 `#2` 坐标语义；另注意客户端判死还要求"不同领地(+292) 且 IsAlive(+372)=1"。〕
- [x] **水晶归属优先级** `898bf1d`：**本队领地覆盖（圈地拾取）> 仅路过**（修"路过的敌人抢走我方覆盖水晶"）。
- [x] **出局队排行归 0** `898bf1d`（切"每人一条"时漏掉的行为）。
- [ ] **`C2F #3` 语义待重新确认**：按 `[u16 x][u16 y][u32 t]` 解码出的 x 常为 0/乱值（坐标系或偏移不符），
  已停止用它更新 `last_px`（改只信 `C2F #2` 移动目标格，`3fd36c5`），并留 3 条原始载荷采样。
  待定：它究竟同步什么（可能是"本机预测位置/朝向"或另一套坐标），确认后可考虑正确利用。
- [x] **盾贴身判定失效真因** — `3fd36c5`：`last_px` 被 `C2F #3` 的错误解码覆盖 → 已改只信 `C2F #2`。
- [x] **倒计时不同步** — `3fd36c5`：`#1 +10` 改发 Match 级**剩余时间**（原来恒发满 300s）。

## 2026-10-08（第 7 轮：迁入 + 更新）

- [ ] **★领地归属"慢一步"（用户实测；服务端已修，待复测）**
  - 现象：新领地分有时归错人——"形成领地时那个人快速离开 → 分数记到队友头上"。
  - 根因：队友**共用一面队伍旗**（manorID 相同）→ 双方客户端**都模拟所有人的绘画**
    （方案B NOP 后每个玩家都走本地基类圈地）→ **同一批格被两个客户端各上报一遍**
    （日志实锤：19:21:40 两个会话的 `C2F #12` sample 完全相同）→ "后到者覆盖 owner"=最后上报者得分。
  - 服务端已修（本日提交）：同队重复上报 **保持首次上报者**（≈本地产生者）；空格/敌队格正常更新。
  - ▸ **根因根治（客户端）**：`.so` 钩子只上报"**本机玩家产生**"的格（需区分 `CManor::OnAddUnit` 调用者）
    ——既精确归属、又省一半 `C2F #12` 流量。见客户端 `TODO.md`。
- [ ] **★击杀归属**（客户端改动）：`OnDie(Killer,…)` 把 Killer 的 objectID 带进上报
  （`@SELFOUT <killerOid>` / `@ENEMYOUT <oid> <killerOid>`）；服务端广播 `#3(victim, killer)`、
  击杀分/掉落归位、**铁头（Magic7）击杀**。需 overlay 改 + 重新打包（见客户端 `TODO.md`）。
- [ ] **`C2F #5 ExitRoom`**：未处理（客户端正常退出不清会话，靠 30s 空闲回收）。建议做掉。
- [ ] **死代码清理**：`ENEMY_TEAMS` / `LOCAL_MARK` / `check_ai_kills` / `on_client_manor_cell` / `MANOR_GRID` /
  服务端填充路径（`send_manor_fill`+`_fill_enclosed`，方案C 后仅分数用途，可标 deprecated）。
  〔`self.dead_until`/`_respawn_ai`/`self.teams_out` 已于 `78c43c9` 清理。〕
- [ ] **KCP 小项**：`srx_rto` 固定（不随 RTT 估算）；重传段未更新 `una/wnd`；`update()`/`_flush` 重传路径重复。
- [ ] **多模式准备（为"不同模式"铺路）**：
  - 抽 `MatchMode`：`scene_list.xml` 的 `nRoomType / nLimitTime / nManorWidth / 颜色 / 玩家数上限 / 出生点 / 结算条件`；
  - **World 预备窗 + roster**：当前 `#4 CFieldInfo` 2 秒就发（早于客户端 10s 匹配窗）→ 两个客户端先后进场；
    应窗口结束/齐人后统一下发，并把名单（UID/队/objectID）一次交给 Field（不再"后加入+顶替"）。
    团战=开局后不可进新人；限时=未满可续进（10 人）。
- [ ] **Magic 9 固化**：施法者自己不显示（线索：对方视角**正确且随节奏跳动**）。可服务端把该技能产生的格子
  用 `#17` 回发施法者，或客户端补丁；方案选型待定。
  ▸ zhuWin: 该线索用途用于调查“领地的节奏伸缩”，效果类似轨迹线节奏伸缩
- [ ] Magic 7 铁头（随击杀归属一并做）、10 死亡禁锢；11 影分身（官方未实装，暂缓）。
- [ ] 绑定被动 1001-1012（数据齐全，官方未实装，是否启用待定）。
- [ ] （测试相关）AI 目前**无逻辑、原地不动**（等基础功能稳定后再谈）。

## ≤2026-10-05（建 changelog 前遗留；迁自旧 `## TODO` 段 + 老 TODO 块）

- [x] 服务端道具段下发外围场景 —— `1c75a57`。
- [x] `C2F #2` field 语义（pos/target 均为 logic 像素）—— `dbac0d4`。
- [x] 外围障碍（`map.txt` nModID）与掉落/水晶关系 —— `1c75a57`。
- [x] 领地同步通道 = `#17 CF2C_NotifyManorCreate` —— `ee15ccb`。
  〔注：2026-10-06 起被**方案C**（客户端 `C2F #12` 上报，`CLIENT_AUTHORITATIVE=True`）取代，`#17` 路径停用。〕
- [x] 掉落拾取（服务端跟踪对象ID+坐标，判定邻近/覆盖 → `#9`）—— `99d001b` / `54209da`（2026-10-08）。
- [x] 死亡掉落 + 重生 —— `00ba84b` / `ed3a78a`（2026-10-08）。
- [~] 轨迹线节奏伸缩：`#8→#7` 中继已接；服务端是否用节奏值改轨迹/速度**待定**
  （`CPlayerClient::RhythmSpeed`/`SpeedUp`）。〔2026-10-08 注：节奏判定已用于连击/连击分；"轨迹伸缩"仍未做。〕
- [~] paper.io 式圈地消除（轨迹自交 → 闭环填充）：方案C 后由客户端本地完成，服务端不再填充。
  〔原条"待实机确认"已 **作废**（通道/实现双变），保留作历史。〕
- [ ] 与队友轨迹相交成领地：**未做**（需按 team 合并 trail/manor）。
  〔2026-10-08 注：方案C 下领地由客户端本地算 + `#12` 上报；"与队友相交"是否纯客户端处理待确认。〕
- [~] 本机"逐格/节奏"与 director 权威：本机移动/轨迹本地权威；`UpdateNodeValuation` 上报 `C2F #4`
  （服务端当前不采用其内容）。
- [ ] `C2F #1`/`#3`/`#8` 语义：`#1` 进房后一次 `0100000000`；`#3` 每 4s（含递增 u32）；`#8` 每 500ms。
  〔2026-10-08 注：`#8` 已确认=节奏判定 valuation 0..3（连击用）；`#1`/`#3` 仍未深究。〕
