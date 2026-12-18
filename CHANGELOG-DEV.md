# Dev Changelog - Re0Server

粉刷匠大作战 1.3.3 本地私服（World / version / Field）开发记录。
（逆向依据见 `../docs/*.md`；提交哈希为当前 `main` 上的短哈希）

> 自 261008，原 `CHANGELOG-DEV.md` 中的 todo 内容迁移到独立的 `TODO.md`
>
> 该日期之前的旧文档可能仍会提示你在 `CHANGELOG.md` 里记录 todo，现在请在新文件中记录，谢谢。



> 自 261012，原 `CHANGELOG.md` 改为 `CHANGELOG-DEV.md`
>
> 在该日期之前的旧文档所指 `CHANGELOG.md` 通常为**改名后的** `CHANGELOG-DEV.md` （本文档）
>
> 新 `CHANGELOG.md` 将用于目标里程碑呈现更新记录，布局与 CHANGELOG 类似，但不包含实现目标时使用的相关深入细节。通常在真的完成大事时考虑更新。
>
> 自此，在改名后的 `CHANGELOG-DEV.md` 您的代码提交详细变动与原因如今可以在这里敞开写啦。



> 约定：最新更改在最上面并标注日期；本次建 changelog 之前的改动统一放在最后
>
> `## 先前做出的更改` 下，除给老 TODO 标状态外不再改动；老 TODO 完成时在其后补提交哈希。
>
> 请在每次更改注明更改哈希，“我突然意识到我不可能预知提交哈希”，过去合并交的方式是错误的。



## 2026-12-18 —— **Field 配置改为 `<re0 根>/data/config`**（`e863b81`）

- `field_server.py` 的 `_load_skill_table` / `_load_music_kinds` 原来写死
  `Path(__file__).resolve().parents[4] / "_agent-sandbox" / "gx_dump" / "config" / ...`：
  在部署布局（如 `/root/re0/server/field_server.py`）直接 `IndexError: 4`，
  且依赖开发机资源目录。
- 现在统一用 `RE0_ROOT = Path(__file__).resolve().parent.parent`、
  `CONFIG_DIR = RE0_ROOT / "data" / "config"`：
  - `data/config/skill/skilllevel.txt`（198 行）→ `SKILL_TABLE`
  - `data/config/music.txt`（54 条）→ `MUSIC_KINDS`
- `data/config/` 随仓库提交（0.7 MB，156 文件）；`res/sample/re0server.toml` 的
  `gamedataDir = 'data'`、`sceneListPath = 'data/config/scene_list.xml'` 改成相对路径。
- 验证：`py_compile`、`smoke_field7` ALL OK；在只有 `server/` + `data/` 的临时部署目录
  import `server.field_server` 成功（SKILL_TABLE=198, MUSIC_KINDS=54）。

## 2026-10-11（14:00）— ★轨迹线同步首版（re0hook `#24 LineSync`）+ 真机验证 + 根因复盘（`363837b` / `cf19915`；客户端 `78d31bc`）

- **IDA 推翻旧结论**（详见 `docs/__field-line-sync.md`）：`#1` manor 条目真实布局 =
  `[u32 manorID][u8 color][u8 nPlayers][u8 nLines]` + 玩家记录段 + **线记录段**
  （`[u16 oid][u8 startDir][u8 endDir][u8 setCur][u16 nCells] + nCells×(u16 packed,u8 val)`）。
  线记录里 `GetCharacterByID(oid)` 要求玩家**已存在**，而服务端是 `#1` 先、`#2` 后 ⇒ **`#1` 带不了线**；
  硬要带就得把 217B/人的玩家记录段一起塞（6 人≈1.4KB **超 1023B 帧上限**，且与随后 `#2` 撞"同 oid 重复建人"崩）。
  旧条目"`[u16 oid][u8 a][u8 b][u8 hasLine][u16 nCells]`"系误读 ⇒ `775345c` 追加字节必崩（已 revert）。
- **另两条铁证**：① `CManorNode::GetLast()` **空链返回 NULL** ⇒ `AddUnit(unit, peer=NULL)` 在空线上
  `*(WORD*)(NULL+14)` **读 0x0E 崩**（⇒ **线的首格必须带 peer**，这也解释了旧版崩法）；
  ② `#4 NotifyPlayerMoveTo` 的 handler **只有 `CCharacter::MoveTo`、无任何线逻辑** ⇒ A1/A1'（`#4` 回放）
  原理上不可能重建远程线。③ 每格有**两张预分配 unit 表**（`scene[173]/[174]`）⇒ 线格**不必**先进 `#1` 网格。
- **实现**：服务端 `build_line_sync`/`collect_line_sync`（`363837b`）在**入局/重连**时把在场真人的
  `trail`（≥2 格、单线 ≤240 格、整包 ≤900B）**只发给本人**；客户端 re0hook 往派发表 `0x600D2C` 的
  **空槽 24 原地填** handler（**不 realloc**，避开与派发线程竞态），handler：`GetCharacterByID` → `+292` 取旗
  →`CreateLineFromCrossPos(首格, peer=第二格)` →`AddUnit`/`SetValuation(3)`→`SetCurLine`（`78d31bc`）。
- **真机验证 ✓**：`adb logcat -s re0hook` → `line-sync installed: slot=24 count=31`（bop/bili 双包都验过）。
- **★根因复盘（教训）**：首轮复测"线仍未同步" —— 查日志发现 **Field 从未打出 `-> F2C #24 LineSync`**，
  真因是**改完代码没重启 Field 进程**（跑的还是 11:50 启动的旧进程，不含新代码）。已重启（PID `38340`）；
  `cf19915` 给 `collect_line_sync` 加**无条件明细日志**（`oid/trail格数/joined/finished`）便于一步定位。

## 2026-10-11（20:00）— 补记：**孪生旗治本 (a)(b)** + **FFA 取色修正** + ANR 修复与订正（`8f49125` / `446a5a7` / `607b38f` / `5d0ba60`）

- ★`8f49125`：**(a)** join **不再剔除自己的格、也不再为自己补发 `#17`** —— `#1` 的 entries 本就带
  `manor_id_of(idx)`，网格 nibble ↔ entry id 已自洽；旧"剔格 + `broadcast_manor_cells(only=self)` 补发"
  被实测怀疑是"**同一 id 两面旗对象**"的来源之一。**(b)** 所有 `#17` 取色统一为 `_manor_color(manor_index)`
  （与 `#1` entries 同源；`create_initial_territory` ×2 + `broadcast_manor_cells`）。
  ⇒ 实测 `grid{same=7158 **sameid=0**}`：**孪生旗消失 ✓**。
- ★`446a5a7`：`_manor_color` 改为**按模式取色** —— **限时赛(FFA) 一人一色**（`TEAM_COLORS[idx]`），
  只有**团战**才同队同色（`SLOT_TEAM` 映射）。旧实现无条件走队映射 ⇒ FFA 里 index≥3 的坑位颜色**重复**、
  第 2 人拿到的是"队色"（用户实测"**第二位进局玩家初始领地颜色错 / 颜色相近的领地**"）。
- `607b38f` / `5d0ba60`：`#13 ClearManor` 改**按格坐标**下发（不比较旗 id）＋ **`outbox` 摊发**（每轮 24 条）
  ＋ 分块 64 格/包 ＋ 单次上限 2048 格 ⇒ 修**我引入的 ANR**（4050 格同一毫秒灌进客户端，网络线程被占满）。
  ⚠️ `607b38f` 里我一次"去掉行尾换行"的编辑把 `clear_manor_cells` 的 `def` 与 docstring 并成一行 →
  `IndentationError`（服务起不来），且该提交里的"自测 46 例全过"是**错报**（grep 过滤掉了真错误行）；`5d0ba60` 已修。
- `424962f`/`8da4a43`（客户端 docs）：孪生旗与幽灵领地的沿革记录见 `Re0_dedicated_client/TODO.md`。
- **仍未解**：**完成圈地时"原敌方领地变空地"** —— 疑似 `#13` 清格把格子置"无主"的语义问题（待做 **B**）。

## 2026-10-11（16:10）— ★治**幽灵领地**：`#13 ClearManor` 下发（`10612af`；客户端 `e31d4f0`）

- 用户复测（本轮线同步修好后）：**重生后出现"同色但不属于自己"的地块**（引不出自己的线）。
- IDA 查证（详见 `Re0_dedicated_client/TODO.md`）：`#3(killerID==0)` → `CGameScene::RemoveObject`(`0x337EE2`)
  → `CManor::RemovePlayer`(`0x33E90E`) → `~CManor`(`0x33E9C8`) —— **只清两棵 Rb 树 + 自身解链，
  从不遍历自身 unit 清格** ⇒ 旗销毁后格子永久残留 = 幽灵。服务端**时序是对的**（已排除）。
- 修（`10612af`）：`clear_manor_cells()` 清 TERRITORY 的同时，用**当前活旗 id** 广播
  **`#13 ClearManor` = `[13][u32 manorID]`**（必须早于 `#3(v,0)` 与 `manor_live.pop`）；
  客户端 re0hook 遍历网格把该旗的格子逐个 `CManor::RemoveUnit`。自测 **46 例全过**；Field 已重启（PID 14216）。

- **三次修（`6eac537` / `15250ce`）**：`#13` 改为**发格坐标**`[13][u16 n][n×(x,y)]`（分块 255 格/包），
  客户端按格取 `GetManorUnit` → 对 `unit+8` 那面旗 `RemoveUnit` + `InvalideManorEntity` 重绘，
  **完全不比较旗 id**。原因：实测同一 `id` **一端 `cleared=2219`、另一端 `cleared=0`** ⇒ 两端旗 id 口径不一致，
  按 id 清必漏。另在 `#24` 的 diag 里加了 **`line(id,col)` vs `grid(id,col)`** 对比日志，
  用来锁死"线色≠地色"（线挂的旗 vs 网格该格所属旗是否为同一面）。

## 2026-10-11（15:30）— 修"**他人领地上的轨迹线重连不同步**"（`b906bc3`）

- 用户实测（`#24` 上线后）：**空地上的线同步 ✓，压在"非自己领地"上的线仍同步不出来** ✗。
- 根因：`FieldSession.advance()` 的 "2) 敌方领地：撞墙" 分支 `self.trail.clear(); return ("hit", 0)` ——
  只要线有一段压在别人领地上，服务端 trail **整条丢失**（所以不是"缺一段"而是"整条没有"）。
- 依据（IDA 2026-10-11）：客户端 `CPlayer::OnSetPosition` 在**任何**格子上都会
  `curLine->AddUnit(该格 line unit, NULL)` 延长当前线，**只有"回到自己领地"才走闭环**（`vt+112`）
  ⇒ 服务端在他人领地**不该清 trail**，应与"空地"同处理。
- 修（`b906bc3`）：删除该分支（返回值只被调用点按 `"fill"` 检查，**无控制流副作用**）→ 继续走 3) 的加尾/自交逻辑。
  自测 **46 例全过**；Field 已重启（PID 34392）。
- **另：用户确认"出局 AI 假重生"发生在断线重连之后** ⇒ 归入下面的"重连全量 resync"（不是独立 bug）。

## 2026-10-11（14:05）— 用户新报：**重连后状态错乱**（待查，优先于线同步）

现场（限时/团战均有）：一方未正确同步轨迹线时，**一方完成大范围圈地后另一方看不到**；此时另一方**手动断线重连**后发现：

1. **大部分角色（含 AI）位置不同步**；
2. **领地颜色不同步**；
3. **部分"已出局" AI 仍在重连方出现**，且表现为"**无领地状态直接重生在占大范围领地一方的领地上**"（假重生）——
   而它们其实应已实际判出局；
4. 占大范围领地的一方**把最后一块领地圈完（全歼空地上的独立初始领地角色）后，双方能正常结算**。

初判（待日志证实）：
- 重连时服务端只发 `#1` 快照 + 本机 `#2/#11`，**他人/AI 只重发一次 `#2`（出生点）**，不补**当前位置**；
  而 `#1` 的网格 `build_join_grid` 会剔除 own/migrated 旗 → 颜色/归属错乱来源之一。
- **已出局 AI 没有"出局"这一状态**在重连路径上被尊重（`MATCH.ai_dead_until`/`finished` 未参与 `#2` 重发）。
- `#2` 重发对"同 objectID 已存在"会 `DestroyPlayer+RemovePlayer` 再重建（先前实测会崩）→ 现在的 `_skip_others`
  逻辑干脆不发 → 对方一侧的**旧角色位置永远停在断线那一刻**（这就是"位置不同步"的直接原因）。
- 需要做的可能是"**重连全量 resync**"：`#1` 后对每个在场实体（真人 + 存活 AI）补 `#3`(销毁)+`#2`(重建@当前位置)
  或 `#4`(移动到当前位置) + 领地在 `#2` 之后用 `#17` 全量补（含颜色）；并明确**不重建已出局 AI**。
- 另：**结算**在"最后一块领地圈完 → 全歼空地角色"能正常触发 ✓（说明 `#3`/结算链路本身没问题）。

## 2026-10-11 — 修"**开局 AI 误死且击杀误归另一队真人**"（简版 1s 静默 + AI 出生点避让）（`2c74e55`）



- 日志实证（Field，开局 +0.3s）：`ENEMYOUT oid=5 by=1 kills=1 killScore=880`，而服务端撞线/对撞**无**记录
  ⇒ **客户端本地误判后上报 `@ENEMYOUT`，服务端照单计分**（击杀者当时没动）。
- 修（`2c74e55`，按用户口径取"简版"）：① **入局后 1s 的 `@ENEMYOUT` 静默窗**（窗口内只记日志、不计分/不掉落）；
  ② **开局 AI 出生点改用 `_safe_spawn_cell(team)`**，避开敌方（含真人）领地/位置（贴脸出生是误判诱因）。
- 自测：**45 例全过**（静默窗走 `#7` 处理路径，直调 `on_enemy_killed` 的既有用例不受影响）。
- **完整版思路已记录在 TODO**（距离/轨迹领地依据/时间差三项归属校验 + 兜底的"服务端权威判死"）。
- ⏳ 待实测：开局不再出现"没动就击杀"。

## 2026-10-11 — 修团队战"**领地分被真人独吞**"（队员平分）（`ddcc7e5`）

- 现象（用户 2026-10-11，团战）：**含真人的队伍（1 真人 + 1 AI）初始领地分被真人独吞**（AI 队反而正常）。
  （过去的"平分"测试用了"真人同队"参数，故未覆盖到 1 真人 + 1 AI 的情形。）
- 根因：`member_area(oid) = TERRITORY_OWNER.count(oid)`，而归属被写成**创建者/上报者**：
  `create_initial_territory` 每格 `= oid`（真人）；`C2F #12` 上报 `= self.object_id`（AI **从不上报**）→ 真人 100%。
- 修（`ddcc7e5`）：新增 **`team_cell_owner(manor_index, x, y, oid)`** ——
  **团队战**按棋盘格 `((x+y)&1)` 在 `TEAM_MEMBER_OIDS[team]` 两人间平分（与 `split_team_manor_owners` 同口径）；
  **限时赛**（1 人 1 队）恒为 `oid`。用于 `create_initial_territory` 与 `C2F #12` 两处。
- 自测：**case10** 跟随新语义（团队战归属**确定性**按棋盘格，不再是"首次上报者"；敌队占领时同样分给**敌队**队员；
  夺回后回到本队棋盘归属）→ **45 例全过**。
- ⏳ 待实测：团战"1 真人 + 1 AI"开局领地分应按 85/84 级别平分。

## 2026-10-11 — ★更正 + 修回归：`#1` 条目第 5 字节是 **`color`**（不是 `hasLine`）（`f258bf3` / 测试 `4c89e09`）

- **更正**：上一条"入局/重连清线（hasLine）"的**机制判断有误** —— IDA 伪码（`0x388C4C`）明确：
  条目 = `Read(4) → manorID(u32)`、**`Read(1) → color`**，其后才是"玩家记录段"（每旗 `u8 nPlayers` + `1B/4B/4B/217B ctx…`，
  **服务端从不发**，客户端越界读靠流尾零填充侥幸）。**没有 hasLine 这个字段**；我上版把它填 0 →
  **入局时所有旗颜色变成 palette[0]（用户看到的"错误的红色"）** ✗（自杀后走 `#17` 真色 → 修正 ✓ 与用户现象完全吻合）。
- 修（`f258bf3`）：第 5 字节**照实填颜色**，并新增 `_manor_color(idx)` 统一口径
  （`TEAM_COLORS[SLOT_TEAM[oid]]`，修**团队战**里 `team != manor_index` 的错色）。
  **保留** `manorID = manor_id_of(idx)`（活旗 id）——仍是"幽灵旗"的正解。
  条目仍 **7 字节**（payload 长度不变）。
- 自测：**case44**（`[u32 活旗id][u8 ★颜色][2B 填充]`）+ **case45**（manorID=活旗 id）→ **45 例全过**。
- ⏳ 待实测：入局即错色应消失；幽灵旗（有格子但划不出线/死亡不消）是否随之消失。
  仍未解：**"重连者看不到别人的线"**（`#1` 玩家记录段的**线数据**服务端从不发 → 需 `#0x40` 路线）。

## 2026-10-11 — 修"**幽灵旗**"（`#1` 条目 manorID 用**活旗 id**）（`9b9e896` / 测试 `21c2253`）

- 现象（用户 2026-10-11 详细复现）：**颜色可能对但"错误生成"的领地，死亡时不消失、也无法从它划出轨迹线**；
  跨端表现为颜色/归属不一致（"一位领地/另一位领地在对方视角变红"）。
- **IDA 铁证**（`0x388C4C` join handler 条目循环）：客户端 **用条目里的 `u32 manorID` 建旗**，但**格子是按"条目序号"
  从 RLE 网格里挑**（网格高 nibble = manor 索引）；条目另有 `u8 color` 与每旗的玩家记录段（217B ctx）。
  ⇒ 服务端写死 `idx+1`（**基 id**），而 per-life 换旗后活旗 id 已是 11+（`MATCH.manor_live`）→ **分叉** →
  客户端建出"有格子但玩家没绑"的**幽灵旗**（死亡不消失/划不出线 ✓ 与用户观察一致）。
- 修（`9b9e896`）：条目 manorID 改为 **`manor_id_of(idx)`**（活旗 id，缺省基 id）→ 与网格 nibble / `#17` 补发同口径；条目仍 7B。
- 自测：**case44**（hasLine=0）+ **case45**（manorID=活旗 id）→ **45 例全过**。
- ⏳ 待实测：双人局"入局/重连后双方视角颜色与画线能力"。残留时下一步 = 入局后全量 `#17` resync。

## 2026-10-11 — 修"**入局/重连清线**"（`#1` manor 条目第 4 字节 = 客户端读作 `hasLine`）（`527fbc8` / 测试 `eb0cfd5`）

- 现象（用户 2026-10-11）：断线重连后**画不出新轨迹线**；另一方真人**偶发**也在自己领地画不出新线。
- 根因：客户端 `#1` 条目真实布局 = `[u16 oid][u8 方向][u8 b][u8 hasLine][u16 nCells]`；
  `hasLine != 0` 且 `nCells == 0` 时客户端收尾执行 `CPlayerClient::SetCurLine(player, NULL)`（`0x394EDC`）
  —— **把该玩家的"当前线"置空**；而旧实现把 `TEAM_COLORS[idx]`（非 0）填在这一字节 → **每次入局/重连都清线**。
- 修（`527fbc8`）：该字节改填 **0**；条目仍 **7 字节**（`#1` payload 长度不变 → 无流错位风险）。
  ⚠️ 对照记录：**追加线格**会让客户端越界循环/卡死（`9afadb9` 已 revert，见上一条），本次只改 1 字节。
- 自测：**case44**（hasLine=0 / 每条 7B / 无格子时方向字节 0 安全）→ **44 例全过**。
- ⏳ 待实测：重连后能正常画线；"另一方偶发无法创建新线"是否消失。
- 备注：**"重连方看不到（别人的）轨迹线"**是另一件事（线同步，走 `#0x40` 路线）；
  "开局领地颜色不同步"用户 2026-10-11 反馈**已难复现** → 暂搁置（见 TODO）。

## 2026-10-10 — ★轨迹线同步：**`#1` 路线放弃**（客户端期望的 `#1` 结构与服务端发的完全不同）（`4e7edbc` revert）

- 二次实现（`9afadb9`）实测**仍然卡死/崩**，且 bop 的 `CGameAppClient_Err_*.log` 给出决定性证据：
  ```
  Read Data Error,570,570,217
  Read Data Error,570,570,1
  Read Data Error,570,570,4
  Read Data Error,570,570,4
  Read Data Error,570,570,2
  Read Data Error,570,570,1        ← 这段 6 读的"记录"无限重复
  ```
  `cursor == size == 570`（已到流尾，每次读都失败）+ 固定模式 `217,1,4,4,2,1`（= **217B SPlayerContex + 12B**）。
- **结论（重要）**：客户端 `#1` 期望的结构是 `[4,4,1,1,4,4,2,1][217 ctx][1 manorCount][manor 条目…][…玩家记录 217+12B/人…][道具段]`
  —— 而服务端实际发送的是 `[sceneID 8][roomType 1][field10 4][manorCount 1][itemCount 2][compLen 4][comp…]`，
  **两者根本对不上**：客户端一直在"越界读"，旧服务端之所以**没事**，是因为**流尾之外是零填充**，某个计数读到 0 就停了。
  ⚠️ 任何**追加字节**（如我们的线格）都会让 `manorCount`/记录计数读到**非零 → 循环失控** → 卡死/崩。
- ⇒ **`#1` 路线正式放弃**（要安全改它必须先完整复刻客户端期望的整段结构，收益/风险不成比例）。
- **改走 re0hook `#0x40` 独立消息路线**（隔离在自有消息 id，不碰核心协议；客户端侧用 C 调 `CreateManorLine`/`AddUnit`/`SetCurLine`，
  地址已备 —— 见 `docs/__next-session/NEXT-SESSION-13.md` §1/§2）。
- 自测回到 **42 例**（case43 随 revert 移除）。

## 2026-10-10 — ★轨迹线同步 · 二次实现（修首版两处致命问题）（`9afadb9`｜**已 revert**）

- 首版（`775345c`）实测**崩/ANR + 客户端流错位**（`Read Data Error,...`、`CCharacter::SetPixelPos NOT IN Scene`），
  已 `git revert`（`307c953` / `180618a`）→ 定位到**两个独立根因**：
  1. **`#1` payload 超帧上限**：首版日志里 `#1` 达 **1028 B**，而 shell 帧 `[u8 sizeHi][u8 sizeLo]` 规定 `sizeHi≤3`
     → **上限 1023 B** ✗ → 客户端按错位解析（`Read Data Error,476,639,217`，217 = SPlayerContex 长度，读到流尾）。
  2. **方向掩码填 0 → ANR**：manor 条目第 2 字节是**首线段方向掩码**（1=(-1,0) 2=(+1,0) 4=(0,+1) 8=(0,-1)）；
     客户端在 `nCells==1` 时于 `0x3891AA` 的位移循环里**找该字节的置位**，填 0 会**死循环**。
- 二次实现（`9afadb9`）：① 方向按 `cells[0]→cells[1]` 实算（单格默认 2）；② **线格总预算 `_LINE_CELLS_BUDGET=140`**
  （3B/格，取**线尾**、多坑公平分配）保证整条 `#1` ≤1023B；③ 保留 `hasLine`（无线=0；首版暴露"旧实现把 color 填在
  hasLine 位 → 每次入局 `SetCurLine(NULL)` 清线"）；④ 超限告警日志。
- 自测：**case43** 覆盖三点（布局 / 无线 hasLine=0 / 单格方向非 0 / 预算≤1023B）→ **43 例全过**。
- ⏳ 仍待实测：双端一方画线、另一方入局/重连是否可见（**线格会被截到 ~140 格**，只发线尾）；`val=1` 仍为猜值；
  AI 的线未纳入。若仍异常，下一步 = hook `0x265DB0`(客户端读取器) / `0x336672`(取单元) 抓真实读取序列再定稿。

## 2026-10-10 — ★轨迹线同步（**纯服务端即可，无需客户端补丁**）（`775345c`｜**已 revert**）

- 症状（用户）：迟到者/重连者看不到"别人正在画的线"。
- 逆向（详见 `docs/__next-session/NEXT-SESSION-13.md` §0.5/§1）：`CPlayerClient::SetCurLine@0x394EDC` 全程序
  **只有 1 个调用点**（`0x389318`），就在 **`#1 AnswerJoinRoomSucceed` handler（`0x388C50`）** 的 manor 条目循环
  （`0x389142`）末尾 —— **客户端本来就会从 `#1` 重建线**。条目布局：
  `[u16 objectID][u8 a][u8 b][u8 hasLine][u16 nCells] + nCells×(u8 x,u8 y,u8 val)`；
  处理链：`GetPlayerByObjectID(0x3365C4)` → 首格 `CreateManorLine(0x33DEC4)` → 其余格 `line->vtable[+0x14]` →
  收尾 `hasLine` 时 `SetCurLine(player, line)`。
- **根因**：`build_manor_entries()` 把 `TEAM_COLORS[idx]`（非 0）填在 **`hasLine`** 位、且 nCells=0 → 客户端会对
  **每个坑位** `SetCurLine(player, NULL)` —— **把线清掉**。
- 修（`775345c`）：`build_manor_entries(line_cells)` → `hasLine=1` + 该玩家 `sess.trail`（当前在手线格，3B/格）；
  入局处按 `MATCH.reals` 收集 trail 传入；`a/b` 一律 0（语义未定、客户端不读）。
- 自测：**case43** 回归（布局 + 无线时 `hasLine=0`；旧实现必挂）→ `smoke_field7` **43 例全过**；field 已重启。
- ⏳ 待实测：双端（bop + bili）一方画线、另一方入局/重连是否可见；⚠️ **AI 的线未纳入**（服务端只跟踪真人 `sess.trail`）；
  `val=1` 为猜值（`0x33DC04(unit,val)` 语义未确认，显示异常再逆）。

## 2026-10-10 — 修：完胜规则B（全灭 zhuWin）**仅"全场唯一真人"时生效**（`ab51431`）

- 用户口径（2026-10-10 四测反馈）：规则B（除一人外全部死亡/同在重生 CD → 幸存者完胜）**仅在"场内只有一位真人玩家"时有效**；
  场上有 ≥2 真人时该判断**作废**。原因：该规则原型是官方速通"1 真人 + 3 人机"（两 AI 互撞死、玩家补掉最后一个 AI）；
  而 ≥2 真人时"其他真人只是死亡、几秒后即复活"会被误判为完胜 —— 实测表现为**屠场者收到结算、其余被杀真人收不到、
  还留在局里继续打**。
- 修（`ab51431`）：`eval_teams_out()` LIMIT 分支规则B 增加 `_real_n == 1` 门槛（`_real_n` = 已入场且未结算的真人会话数）。
  规则A（除一队外全部**出局** → 幸存真人完胜）不受影响（出局 = 无空地重生，是真事件；此前"多真人完胜不结算"的修复仍有效）。
- 自测：新增 **case42** 回归（1 真人 → 规则B生效胜 / 2 真人 → 作废不结算），`smoke_field7` **42 例全过**。

## 2026-10-10 — 出局（真人/AI）时**清其领地**（结算"除领地分外的分数"）

- 用户口径：出局角色在结算页应**保留除领地积分以外的分数**（击杀/连击等），**领地分归 0**；此前其在服务端
  `TERRITORY` 仍占格 → 结算里多出一份"领地分"。
- 修：真人 `respawn()` 无空地出局、AI 无空地出局两处，除 `teams_out.add` 外**另清领地**
  （`clear_manor_cells()` + `manor_live.pop()`）。自测 41 例。

## 2026-10-10 — 修"多真人时屠场完胜不结算" + 加 zhuWin 补充规则（全灭即胜）

- **根因**：真人"无空地→出局"分支（`respawn()`）**漏调 `eval_teams_out()`**（只有 AI 无空地那条调了）→ 最后一个
  真人出局后**没重跑"仅剩一队→幸存真人完胜"** → 幸存者不结算（只在"场上有 >1 真人"时出现，符合用户实测）。
- **加规则B（zhuWin）**：限时赛中**除一人外全部死亡**（同在重生 CD）→ 判唯一存活玩家胜利（官方速通例：开局
  2 AI 互撞死 + 1 AI 被杀 → 4 秒完胜）。条件：`_surv` 只剩 1、`_alive>=3`、死亡数≥2。自测 41 例。

## 2026-10-10 — 关局判定修正：**出局会话不算"活跃"**（治"新局复用未清场 Field"）

- **代码审查发现**：`_maybe_close_match()` 把"出局后客户端断开、`_finish_commit` 未跑成"的会话（`joined and not finished`）
  当成活跃 → 本局**永远不会关闭** → 下一局进来时被判成"旧局续"（`new_match` 为假）→ **不触发 `territory_reset`**
  → **复用未清场的 Field**（旧领地/计分/AI 全残留；用户四测现象）。
- 修：活跃判定**排除"坑位已在 `MATCH.teams_out`"的会话**。自测 41 例。

## 2026-10-10 — 限时赛"出局拒绝重进"（F2C #10 NotifyFieldKick）

- 用户四测：被出局玩家仍能进**同一场**（以"无领地形态"出现，且在场玩家看不到其角色）。
- 修：入局准入新增——本局**未关闭**前，坑位曾在 `MATCH.teams_out` 的账号 → 回 `#10 NotifyFieldKick` 并断开。
- 配套：`_maybe_close_match()` 关局时一并 `MATCH.teams_out.clear()`（否则新一局首个入场会被误挡）。自测 41 例。

## 2026-10-10 — 结算页 AI 名称改为**本局结束时的快照**（修"AI_4_11 仅一方可见 / AI6/AI7-10 回退名"）

- 根因：`ai_display_name()` 取 `MATCH.ai_spawned/ai_seq`；两个会话的 `_finish_commit` 之间若发生了新局
  `territory_reset`（清掉注册表），**后结算方**就回退成限时 `TEAM_NAMES`（`AI<oid>`，用户实测 6/7~10）。
- 修：`_finish_match()`（本局结束那一刻，同一 tick 内所有会话都取到）冻结 Match 级快照
  `self._settle_ai/_settle_aiseq`；`_finish_commit` 经 `_ainame()` **优先用快照**。自测 41 例。

## 2026-10-10 — 限时赛出局 → 排行榜**除名**（不再 0 分占位）

- `broadcast_score()`：`MODE_LIMIT`（含 nRoomType 7 私人限时 / 9 限时赛事）下，`teams_out` 的坑位**直接跳过、
  不产生 `#14` 条目**（用户口径"角色出局直接在排行榜上除名"）；**团队战保留**"出局队排行归 0"。自测 41 例。

## 2026-10-10 — 入局 join 路径的 `#17`+`#2` 也**原子同批**（治 t30 残留的 fault 0x124）

- 之前只把 重生/AI渐增/AI重生 原子化；**入局（迟到者/新局）**仍是"先 `#17` 再 `#2`、分两批" → 仍留窗口。
- 改：入局建旗改为 `_send_manor_player(#17, #2, skip=self)`（**原子同批**）；重连/重进分支保持不发重建 `#2`。
- 自测 41 例（case38 断言改为"入局 `#17`+`#2` 原子同批"）。

## 2026-10-10 — 限时赛"完胜"结算 + AI 无空地重生=出局（不再重试）

- **AI 无空地重生 → 直接出局**（不再 `+15s` 重试；修"`/suicide` 后 AI 又回来"）：入 `MATCH.teams_out` + 广播 `#16` 横幅。
- **仅剩一队 → 幸存真人"完胜"结算**：`eval_teams_out()` 的 LIMIT 分支新增——统计"有参与者且在 `teams_out` 之外"的队，
  只剩 1 且**已有 ≥2 队出局**（防开局过早触发）→ `_finish_match(2, self_out=False)`（type2=OthersDie → 强制 rank 1）。
- 自测 41 例。

## 2026-10-10 — 死亡不再清零经验（掉部分 + 降级）+ 重生重设对局内经验/等级

- 现象：死亡后 HUD 经验/等级"回解放前"（清零）。
- 根因：重生 `#2` 带的是**存档 ctx**，而服务端**没有在重生时重发 `#23 prop6/7`**（对局内经验/等级）→ HUD 回落到存档基线。
- 修：① 死亡时按 `DEATH_EXP_KEEP=70`（保留 70%）扣减经验并用 `exp_to_level` 降级（`_pvp_kill` / `@SELFOUT` 两处）；
  ② `respawn()` 在 `#2`/`#11`/`#20` 之后重发 `#23 prop6/7` 回填服务端权威值（比例/口径可调）。自测 41 例。

## 2026-10-10 — `#17`（旗）+ `#2`（玩家）改为**原子同批**（治 fault 0x124 的"无 owner 旗"窗口）

- 根因窗口：`#17` 建旗与 `#2` 绑玩家若落在**不同 KCP 批**，客户端在两批之间会跑一帧"本地圈地" →
  踩到一面**尚无 owner 的旗** → `CManor::AddManorUnit` peer-kill 读 `[NULL+0x124]` → **fault 0x124**
  （t28/t29 圈全场/重生实测）。
- 修：新增 `_send_manor_player(manor_msg, player_msg, skip)` —— 把两者放进**同一个 `send_field_many` 批**；
  用于**真人重生 / AI 渐增（`_limit_ai_ramp`）/ AI 重生**（限时赛每次建旗都走它）。真人重生本机用
  `self.send_field_many([#17, #2])` + 他人 `_send_manor_player(skip=self)`。
- 另：`load_field_mode` 已去掉 60s 过期（见下条），`#17`→`#2` 顺序修正见上条。自测 41 例。

## 2026-10-10 — 修"对局无法结束 / 倒计时 0 秒 → 立即结算 → 反复循环"

- 根因：**断线"托管"**把掉线真人留在 `MATCH.reals`（其 `finished` 仍 False）→ 新人进来时 `new_match` 被判成
  "旧局续" → `MATCH.join_ms` 陈旧 → **倒计时 0 → 立即结算 → 反复循环**。
- 修：新增 `_maybe_close_match()`——**无"已加入且未结算"在场会话时即关闭本局**（清 `reals`/托管/`started`），
  在 `_finish_commit` 末尾与空闲回收处调用；并给 `new_match` 加"**限时局时间已走完 → 当新局**"。
- 自测 41 例。

## 2026-10-10 — Field 模式**不再 60s 过期**（修"重启后重连进错模式"）+ 回退 A1'

- `load_field_mode` 去掉 60s 过期：World **每次开局都写**（团战 0 / 限时 1），文件总反映"最近一次请求"。
  原"过期回退团队"会让 **Field 重启后客户端重连进错模式**（限时局被当成团战）。
- 回退 A1'（`#4` 回放"他人轨迹"）：实测**别人的线也没回来** → **`#4` 回放不能重建远程线**；
  且可能加剧客户端 `Position Not Line` 报错刷屏（ANR）。线同步只能走 **A2（客户端注入）**。

## 2026-10-10 — Trail：A1'（只回放"他人"轨迹线）+ 修"回放首跳不在线上"

- A1（含本机自线）失败且自身 `#4` 疑致 ANR。改为 **A1'**：入局/重连时对**其他真人**，若其当前有轨迹，
  其 `#2` **从轨迹起点 `trail[0]` 建**、随后用 `#4` 回放到当前格（`CPlayer::OnSetPosition` 的 `Position Not Line`
  校验要求首跳 `from` = 玩家当前位，故必须先落到起点）；**本机自线不回放**。
- 目的：修"重连/迟到后看不到**别人**在画的线"。**待复测**。

## 2026-10-10 — 给他人广播改为**先 `#17` 后 `#2`**（修"迟到者/他人看不到其轨迹线 + 旗色不对"）

- **根因（IDA）**：`CPlayer::OnSetPosition`（`0x343488`）开头 `if (*(a1+292)==0) return CCharacter::OnSetPosition(...)`
  ——玩家**没绑 manor（`+292`）就直接跳过"线"逻辑**。而 `#2` 建玩家时用 ctx `SPC_TEAM_ID` 去 `GetManor(id)` 绑定；
  原先给**他人**的顺序是 **`#2` 在前、`#17` 在后** → 建玩家那刻旗还不存在 → `+292=null` → **该玩家永远不画线**，
  旗颜色也只是"之后才建旗"的观感。**本机**路径是 `#1`/`#17` 在 `#2` 之前（所以本机正常）——完全对应
  "迟到者自己看得到自己的线、先进者看不到"。
- **修**：给**他人**的顺序改为 **先 `#17`（新旗）→ 再 `#2`（玩家）**。per-life 下新 id ≠ 旧旗 id → 随后 `#2` 的
  `RemovePlayer` 只清旧旗，不影响新旗。（`CPlayerClient::SetCurLine`@`0x394edc` 只被 `#1` 调用，佐证"线"挂在玩家 `+360`。）
- **待复测**：迟到者在先进者视角的**轨迹线**是否出现；**初始旗色**是否直接正确（不再需重生更正）。

## 2026-10-10 — Trail：重连用 `#4` 回放轨迹（A1 试作）+ 重连继承旧轨迹

- 用户选 A（线同步）。先做**零客户端补丁**的 A1 试作：重连/重进时把每个真人的**当前轨迹**压成轴对齐 `#4`，
  **只发给重连者本人**，让它的本地模拟重新把线画出来（其它客户端不受影响、保留原有的线）。
- 顺带修：**重连继承旧轨迹**（`self.trail/trail_set = _prev.*`）——换会话会让服务端轨迹数据丢失
  （既影响轨迹线判死，也影响 A1 回放）。
- 若 A1 不足 → A2（客户端注入新消息；见 TODO：派发表 `RegisterMsgCmd@0x389844`、线对象
  `CManorClient::CreateManorLine@0x392b04 → new CManorLineClient(0x2C)`）。
- **实测结果（2026-10-10）：A1 失败，已回退回放。** 重连后**双方线都没回来** → 客户端**不是靠 `#4` 画远程线**
  （`#4` 只移动角色，起线还需别的状态）；且**自身 `#4` 回放疑致重连客户端卡死**（无 tombstone = ANR 被系统杀）。
  故移除 `replay_trails_to`；**保留"重连继承旧轨迹"**（纯数据/服务端判死正解，不涉渲染）。
  → 彻底解决**只能走 A2（客户端注入）**。

## 2026-10-10 — 掉线托管改为**全局**（不仅限时赛；团战同样适用）

- 用户口径：掉线/托管是服务端**模式无关的全局逻辑**，团战也应适用。去掉上一笔的 `MODE_LIMIT` 门：
  会话 30s 回收时**任何模式**都保留坑位与角色（不销毁、不 AI 顶替）；团战占位补位同样跳过该坑。

## 2026-10-10 — Limit：掉线真人改"托管"（去掉 AI 顶替）+ 重连沿用断线前位置

- 用户口径（TODO 首条）：掉线真人**不应**被销毁后由新 AI 顶替。改为：会话 30s 回收时，**限时赛保留坑位与角色**
  （`MATCH.reals` 留旧会话、`MATCH.trusteeship` 标记、`disconnected=True`）——对方客户端那份角色对象原样保留
  （停留不动=当前 AI 逻辑），AI 渐增的 `_free` 跳过该坑；**团战维持原行为**（移出 `reals`）。名牌"连接中/托管中"
  疑由客户端自驱（`constant.txt: FieldReconnectTime=3000`，客户端自己重连；`dictionary/0.txt` `0x336/0x337`
  在 .so 里无立即数引用）。
- 重连位置：`_reuse`/`_prior` 时**沿用断线前位置**（旧会话 `last_px`），修三测"断线重进后本机位置被重置、
  对方仍在断线前位置"。
- 自测 41 例。

## 2026-10-10 — AI 顶替掉线真人必须**新建旗**（修 t27 `fault 0xc`：铁头击杀 AI → 击杀者客户端崩）+ `fault 0x124` 根因定位

- **t27 根因（`fault 0xc`）**：掉线真人（oid1）会话被 30s 回收后，`_limit_ai_ramp()` **沿用其旧 manor id**
  给 AI（无 `#17`）；但**对方客户端**处理 `#2`(AI，同 objectID 已存在) 时会先 `CManor::RemovePlayer(旧真人)`
  → 该旗（限时赛 1 人）被删空 → 尾调 `vtable[6]` **删除该旗对象** → 随后 AI 绑到**已释放**的旗 → 之后击杀该 AI 时
  `CManor::RemoveLinesByPlayer` 读 `[manor+0x2C]==0` → `sub_43BF2C(0)` 读 `[0+0xC]` → **fault 0xc**。
  （IDA 复核：`CManor::CManor`/`~CManor` 都会把 `+0x2C` 置回 `this+0x24`；只有**未构造/已释放**的对象才为 0。）
- **修**：`_limit_ai_ramp()` AI **一律 `alloc_manor_id()` 新建旗**——先 `create_initial_territory(broadcast=True)`
  发新旗 `#17`（新 id 不会被随后 `#2` 的 RemovePlayer 波及），再发 `#2`；无空地 → **跳过该 AI**（不再发悬空 `#2`）。
- **`fault 0x124` 根因定位（本轮 IDA 恢复后）**：t23（11:22）/ t25（12:14）（均 bili）是**同一个崩溃**——两栈逐字对齐，
  栈上 guest 地址换算后**同为文件偏移 `0x33E560`**（`CManor::AddManorUnit` 内 `LDR.W R2,[R0,#0x124]`，同址旁
  `0x33E55C LDR.W R3,[R1,#0x124]`）。对应伪代码 **peer-kill 分支**：取"对方单元所属旗的 owner 玩家"（vtable[1] 调用）
  后**无 null 检查**就读 `[v+0x124]` → owner 为 NULL 时即 `[null+0x124]` → **fault 0x124**（现场 `eax=ecx=0, edx=0x124`）。
  触发于收到一批 `#17`（重连领地补发）；`2812f10`（重连不向他人补发）应能规避，**待复测**。

## 2026-10-10 — 重连不再给其他客户端发重建 `#2`（规避对方客户端销毁/重建崩溃）

- 现场（日志 + tombstone t25/t26）：`/ForceCloseField` 重连 → 服务端补发正常，但**对方客户端在那一瞬崩**
  （其 ACK 立即停住 → 30s 被回收 → AI 顶替其坑位，即用户看到的"真人被 AI 替代且无领地"）。新崩溃签名 =
  fault **0x124**（= 读**空玩家指针**的 manor 字段 `player+0x124`）/ t24 = `CManorLine::~CManorLine`；
  **旧的 fault-0xC（RemoveLinesByPlayer）已消失**（A 生效）。
- **规避**：重连/重进（`_reuse`，或 `_prior` 且坑位没被 AI 顶掉）时**不向其他客户端广播重建 `#2`**——
  他们的旧角色对象本来就活着（人没死、旗还在），后续 `#4` 会按同一 objectID 把他移动过去；同时**跳过**
  `broadcast_manor_cells` 补发（没必要，且避免对已存在的旗重复 `#17` 导致双 push）。被 AI 顶掉坑位的场景仍照常广播。
- 自测 41 例。

## 2026-10-10 — 入局建旗统一走 `#17`（修"第一次初始领地颜色对不上"）

- 用户实测对照：**同一面旗**，入局时靠 `#1` entries/grid 建 → **颜色不对**；重生时靠 `#17` 建 → **颜色正确**；
  且入局后"本地能拉线成领地 ✓，只是颜色不对 + 对方看不到线"（后者是已知的线同步缺口）。
- **修**：`build_join_grid(own_index)` —— 把**本机自己的旗**也一并从 `#1` 网格里剔除，改由 `#17`
  （`broadcast_manor_cells(..., only=self)`，与重生同路径、颜色走 +17）给本机补发。这样入局与重生
  的建旗/上色路径完全一致。
- 自测 41 例（`build_join_grid` 默认行为不变，case41 仍过）。

## 2026-10-10 — ctx `SPC_TEAM_ID` 跟随当前 manorID（补 per-life 漏项）+ 限时房"角色色≠领地色"是客户端设计

- **补漏**（manorID-per-life 的必要配套）：客户端 `CGameScene:GetPlayerInfo().m_nManorID` 就是存档
  `SPlayerContex.SPC_TEAM_ID`（`#2` 对真人整份下发 ctx）→ per-life 换 id 后**必须同步改写它**，否则角色仍
  绑在旧（已被删除的）旗上 → 领不到领地/画不出线。`ctx_with_team(ctx, team, manor_id=...)` 增参；
  join / respawn 传 `self.manor_id`。
- **查证（用户"领地色≠角色色"）**：客户端 `CPlayerClientLua:OnInsertToScene` —— **只有 `eRT_Team`/`eRT_TeamSecret`
  房**才把角色颜色取成 `self:GetManor():GetColorID()`，**限时房 `eRT_LimitTime` 里 `nColorID=0`**（角色用默认色）
  → 该"颜色不同"是客户端在限时房的**既定行为**，与我们下发的领地颜色无关；能否**认领领地**取决于
  `m_nManorID`（=SPC_TEAM_ID）指向的旗是否存在（上一条已修）。
- 自测 41 例（`ctx_with_team` 默认口径不变）。

## 2026-10-10 — **manorID-per-life**（根修崩溃：不复用被删除的旗 id）+ 逐格补轨迹上限 64→512

- 用户决策选 A（见同日"崩溃根因定位"）。实现：
  - `MATCH.manor_live`（索引→当前客户端 manorID）/`MATCH.manor_ids_used`（本局已用 id）；`alloc_manor_id(index)`：
    **首次=基 id（索引+1，与 `#1` entries 对齐）**，其后一律从 **11** 起分配**本局未用过**的 id；
  - **死亡**（限时赛）时 `manor_live.pop(index)`（该旗对象已被客户端 `vtable[6]` 删除）→ 下一次"建旗"必用新 id；
  - 重生 / AI 重生 / AI 上场（旗已被删时）→ `alloc_manor_id()` + `create_initial_territory(manor_id=...)`；
    **`#2` 的 `team_id` 全线改用当前 manorID**（`manor_id_of()`；`ctx_with_team` 的 SPC_TEAM_ID 仍为索引+1）；
  - **`#1` 网格**：`build_join_grid()` 把"已迁移（manorID≠索引+1）"的旗格**剔除**，改由 `#17` 给**本机**补发
    （`broadcast_manor_cells(..., only=self)`）——网格的 4bit index 只能映射 entries 基 id，迁移旗走网格会成 base-id 幽灵旗；
  - AI 补位：坑位旗**未死**（如中途掉线者留下的、对象仍有效）→ 沿用其 id；否则新 id + 新建 5×5；
  - 入局 `#2` 回放**跳过处于死亡 CD 的 AI**（不给新客户端下发"无主旗"的玩家）。
- 顺带：`C2F #2` 逐格补轨迹上限 `64 → 512` —— 长滑动的远端线段也能进服务端轨迹（对应用户"切轨迹线必须靠近才有效"）。
- 自测 **41 例**（新增 case41：per-life id 分配 + 迁移旗剔除/补发）。**待实测：重生/迟到/重进/结算崩溃是否全消**。

## 2026-10-10 — 崩溃根因定位（"空旗被重建后再触碰"）+ 两个候选修复（待决策）

- 结合 7 份 tombstone（t16~t22；其中 **6 份同签名**：`edi`=`CManor::RemoveLinesByPlayer`、fault **0xC**）与 IDA 复核，
  链路完整：
  1. `CManor::RemovePlayer`（@`0x33e90e`）在**玩家集清空**（`[manor+0x4C]==0`）时尾调 `vtable[6]`
     （`0x33E9B2 LDR R3,[R5,#0x4C]` / `0x33E9B4 CBNZ R3,locret` / `0x33E9BE LDR R3,[R3,#0x18]` / `BX R3`）——
     即"该旗被删除"（领地视觉随之消失正是这条）；
  2. 我们**用同一个 manorID** 重建（`#17`）→ `CGameScene::AddManor` 按 id 查树 → 命中**已释放/悬挂**的 manor 对象
     → `Init` 往已释放内存写 unit；新玩家 `#2` 也按 id 绑到该对象；
  3. 之后任何"移除该玩家"（再次死亡 / `/ForceCloseField` 重进的 `#2` / 结算拆场）→ `CManor::RemoveLinesByPlayer`
     （@`0x33e8b0`）读行表头 `[manor+0x2C]`；**合法空旗此值应为 `manor+0x24`**（构造函数/`RemoveLine` 空表分支都这么写），
     实测为 0 ⇒ 对象已被复用为别的内存 ⇒ `sub_43BF2C(0)` 读 `[0+0xC]` ⇒ **fault 0xC**。
  - 这也解释"团战从不崩"：团战每旗 2 人，死后旗不空 → `vtable[6]` 不触发。
- **两个候选修复（未开工，待用户拍板）**：
  1. **`manorID`-per-life（服务端）**：重生/顶替不复用旧 id（`#17` 与 `#2 team_id` 用新 id）→ 不再触碰被删旗对象；
     代价：`#1` 网格是"4bit index → entries"映射，**迟到者**需要把"已迁移"的旗从网格里剔除、改用 `#17` 补发
     （否则显示成 base-id 幽灵旗）。
  2. **客户端补丁**：`CManor::RemovePlayer` 尾 `0x33E9B4` 的 `2b b9`（`CBNZ R3, locret`）→ 改无条件返回
     （`B locret`，`05 e0`）＝不再删除空旗（对象保留）；**但 vtable[6] 同时是"死亡清地"路径** → 需另行补偿清地。
     或者给 `RemoveLinesByPlayer` 加"表头==0 直接返回"守卫（该函数仅 `0x40` 字节、函数间无空隙 → 需 trampoline/cave）。
- 另：`/ForceCloseField` 重进后的**即时崩溃**同样是这条链（旧旗被删 → 重进 `#2` 触发移除）。
  本轮已加的"重连补发全量领地"（`664361a`）解决**显示丢失**，但**无法阻止** `#2` 移除那一步的崩溃。

## 2026-10-10 — 重连/重进补发领地（修"`/ForceCloseField` 后对方一侧领地丢失"）

- 用户实测：`/ForceCloseField` 断线重进后，**对方一侧**看到该玩家的**领地和轨迹线"丢失"**（重进者本人正常）；
  倒计时结算时**看到丢失的那一方客户端崩溃**（重进者正常）——与 t20/t19 同族：对方客户端处理这个 `#2`
  （同 objectID 已存在）时会先 `CManor::RemovePlayer` 把"一人一旗"清空/清线。
- **修**：Join 时若判定为**重连/重进**（`_reuse`/`_prior`：同一坑位回来）→ 在 `#2` 广播**之后**调用
  `broadcast_manor_cells(manor, skip=self)`：用 `_squares_for` 把该 manor 的**全量**领地格分解成正方形，
  逐块 `#17` 补回给其他客户端（`send_field_many` 合批）。
- **轨迹线**：重连不恢复线——**新场景双方本地都没有那条线**；若只给"其他客户端"补发线，又会因协议没有
  "清线"消息而永久残留。要做线同步需用 `#17` valuation=3（`InitLineRhythmID=3`）另建一套线同步 + 清除路径（TODO）。
- **团队战不受影响**（回应"团战不应有新入局"）：团战开局后 Field 仍**拒绝**新玩家（roster / 本局记录之外
  → `#10`）；本轮"入局才建领地"只是把建旗时机从 `territory_reset` 挪到**该队首个上场者**（真人或占位 AI）
  入场，净效果与原行为一致（自测 case7 仍断言 85/84 平摊）。
- 自测 **40 例**（新增 case40：重连补发全量领地）。

## 2026-10-10 — 入局才建领地（去预建）+ 轨迹线单元过滤（修"旧线切不掉"）

- **不再预建初始领地**（用户口径）：`territory_reset()` 只清图，**新玩家（真人/AI）入局/生成时才立刻创建**：
  - 真人 join：`create_initial_territory()`（出生点 (2*half+1)²，团队 13×13 / 限时 5×5）；`#1` 的 grid 快照
    改用 `MATCH.territory`（新增 `build_manor_entries()` 单独出条目段）；新建的 `#17` 广播排在 `#2` **之后**
    （本机由 `#1` 快照携带，`skip=self`）；
  - 团队战：每队**首个上场者**（真人或占位 AI）建旗；第二人入局/占位 AI 建旗时
    `split_team_manor_owners()` 恢复 85/84 平摊；真人入局时补齐**纯 AI 队**（B/C）的旗，保证 `#1` 快照完整；
  - AI 渐增 / AI 重生：生成前坑位无领地 → 先补建（沿用）。
- **轨迹线单元过滤（修"旧轨迹线切不掉"）**：日志实证客户端 patch 会把**轨迹线**也当 manor unit 经 `C2F #12`
  op=1 上报（一条横排 21 格 = 玩家身后那条线，玩家在 15 格外）→ 线格被当"自己领地"→ `advance` 走到线格时
  提前清 trail（线还在画、服务端已丢）→"旧线切不掉、新线正常"。修：
  1. `C2F #12` op=1：该格若在当前 `trail_set` 里 → **不写 TERRITORY**（只当轨迹数据）；
  2. `C2F #12` op=2：同步 `trail_set.discard`（线被消费/清除时服务端 trail 与客户端保持一致）；
  3. `advance` 路径 1/2（回自家领地/撞敌方领地）对"还在自己 trail 里的格"**豁免**，不再误清 trail。
- 自测 **39 例**（case7/9 改为"入局建旗"口径；case32 断言"不预建"；新增 case39 线单元过滤/advance 守卫）。

## 2026-10-10 — 限时赛迟到者（顶替占位 AI）修复：无 AI 坑位优先 / 出生点重建领地 / `#17` 排在 `#2` 后

- 用户实测（第二位真人**晚进局**）：① 最早进场方**看不到迟进者的初始领地**；② 迟进者自己**开局位置错误**
  （领地还在 AI 的漂移位置）；③ 该"无领地"角色与最早进场方对撞（正常双亡）后，**最早进场方客户端崩溃**
  （t20：`RemoveLinesByPlayer` 同签名——迟进者的 manor 在对方客户端已被"顶替移除"清空，随后死亡处理再触碰）；
  ④ 结算仍崩（t21：`CManorLine::~CManorLine`，同属 manor/line 状态被清空家族）。AI 开局不在排行榜：`#14` 每
  1s 广播一次，属**下一个周期**上榜（≤1s，可接受）。
- **修复**：
  1. 迟到者**优先"从未放过 AI"的坑位**（`ai_spawned` / `AI_POS` / `ai_dead_until` 全空）——从源头避免顶替
     占位 AI 引发的客户端状态残留；
  2. 需要顶替（或坑位已无领地）时：`create_initial_territory(broadcast=False)` 在 **`#1` 快照之前**清旧格 +
     在**标准出生点**重建 5×5，并把玩家位置对齐到重建中心（修"开局位置错误"）；
  3. 重建格子的 `#17` 广播**放到本机 `#2` 之后**（`broadcast_initial_manor(..., skip=self)`，本机由 `#1` 快照
     携带）——对方客户端处理"顶替 `#2`"时会先 `RemovePlayer` 清掉旧 AI 的 manor，`#17` 必须排在它后面，
     否则刚加回的领地又被清掉（修"看不到迟进者领地"）；
  4. `_limit_ai_ramp`：AI 生成到"领地已被上一任清空"的坑位时补建 5×5（同口径）。
- 自测 **38 例**（新增 case38：无-AI-坑位优先 + `#17` 排在 `#2` 后的源码顺序断言）。

## 2026-10-10 — 对撞静止豁免（修"经过静止对手→双方均死/受害者崩溃"）+ tombstone 崩溃符号化

- **对撞规则修正**（用户实测：进入对方领地、从**站着一动不动**的对方身上经过 → 双方均死，且受害者客户端
  `com.shandagames.bop.bilibili` 崩溃；以同样方式经过 AI 则无此现象）：
  - `_check_player_collide` / `check_collide_kills` 增加**静止豁免**：对方超过
    `COLLIDE_MOVE_WINDOW_MS = 1200ms` 没有**位移上报**（新属性 `last_move_ms`，只在 `C2F #2` 的 `pos`
    真正变化时刷新）→ 不算对撞（经过/穿过都不杀、也不被杀，与"经过 AI"表现一致）；
  - 仍**只有双方都在移动**的相遇/对穿才双方同死（保住"空地正面对撞双方同死"）。
  - 自测 **37 例**（新增 case37 静止豁免/双动双亡；case26/27 的 FakeSess 补默认 `last_move_ms`）。
- **崩溃符号化（tombstone 16/17/18/19 = 10-10 四次崩溃，同一签名）**：
  - 现象：`SIGSEGV` fault addr **0xC**；PC 在 Houdini 翻译缓存（`[anon:Mem_0x20000000]`），但**寄存器 `edi`
    恒为 libShellClient 的 `CManor::RemoveLinesByPlayer`（`0x33e8b0|1`）**；用 guest 栈返回地址逐层
    `addr - 映射基址 → 文件偏移` 后在 IDB 符号化，还原出两条完整调用链（入口不同、终点相同）：
    - 死亡：`Lua脚本 → CByScriptLua::CallByLua → TFunctionWrap0 → CPlayerClient::OnDie → CManor::RemovePlayer → RemoveLinesByPlayer`；
    - 结算拆场：`… → CPlayerClient::OnRemoveFrScene → CPlayer::OnRemoveFrScene → CManor::RemovePlayer → RemoveLinesByPlayer`。
  - 机制：`RemoveLinesByPlayer` 遍历 manor 的行树（头 = `manor+0x2C`）；`sub_43BF2C(null)` 首条指令读
    `[0+0xC]` → 正好 fault 0xC ⇒ **该 manor 已被清空/悬挂**。FFA 一人一旗特有：死亡处理（Die/本地判死）后
    1 人 manor 被清空，后续（重生 `#2` 重建、结算拆场、二次死亡处理）再触碰即崩。`#3 destroy` / `#2 create`
    处理器均有 `manor != null`（`player+0x124`）守卫，故根因在"**已清空的 manor 仍被引用**"这一状态。
  - 下一轮候选：① 先观察静止豁免后是否还复现；② 若复现 → 重生换**新 manorID**（`#17`/`#2 team_id` 用新 id，
    让客户端新建干净 manor）；③ 或客户端补丁让 `RemoveLinesByPlayer` 容忍空头。复现时抓 `/data/tombstones`。
  - 方法论留档：`adb root` 后 pull tombstones；`edi=addr-映射基址`；guest 栈候选 = 寄存器附近内存区的
    4 字节小端值（Thumb 位=1）；再用 IDB `functions.get_at(offset)` 符号化。

## 2026-10-10 — 限时赛二测修复：5×5 初始领地 + 重生建领地（`#17`）+ AI 命名 + `#17` 参数 IDA 复核

- **初始领地改回 5×5**（solo 口径，用户澄清；上一版误改 1 格）：`TEAM_HALF=2`（`_apply_mode` /
  `build_initial_manors` / `territory_reset`）。
- **重生建领地**（修"重生时没有创建新的初始领地"）：
  - 死亡 = **领地消除**：恢复两段式 `#3(id,0)`（撤销 HACKHACK `2610101000`）+ 服务端 `clear_manor_cells()`
    同步清 TERRITORY/OWNER；
  - 重生 = `create_initial_territory()`：清旧格 → 出生点附近找整块 5×5 空地 → 写入 + **一条 `#17`** 广播
    （`size=80`）→ 无空地返回 None → **出局**（`#16` 横幅 + 立即结算）；AI 重生同口径（无空地 15s 后重试）；
    迟到者顶替"已死 AI"且坑位无领地时也补旗（`extra_recipient` 带还未 `joined` 的本人）。
- **`#17` 参数 IDA 复核**（`CManor::Init` @`0x33de30` → `CManor::AddManorUnit` @`0x33e424`）：
  **+13 = unit valuation**（原样进 `CManorUnit::SetValuation`，**不是颜色**；填 0）→ 确认老"幽灵长条/假领地"
  根因；颜色仅**新建 manor** 时取 **+17**；`size=16`→1 格、`size=80`→以 (x,y) 为中心的 5×5。
  `responses.build_notify_manor_create` 增 `valuation=0` 参数并改注释。
- **AI 名称**：限时赛 = `AI_<第几位>_<aiconfig nID>`（本局生成顺序，如 `AI_1_11`）；团队战不变。
  `MATCH.ai_seq/ai_next_seq`；真人顶替 AI 坑位时一并清。结算/击杀明细的名片同名。
- 自测 **36 例**（新增 case33 重生清旧格+新建 5×5 / case34 无空地→None / case35 `#17` 载荷 / case36 AI 名）。
- **待实测**：重生后领地 5×5 正常出现并可继续圈地；出局条件（无空地）；AI 名显示。

## 2026-10-10 — 限时赛/FFA 首测修复（初始领地 1 格 / 颜色重排 / 死亡不清领地）

- 首测发现（用户）：初始领地仍是团战 13×13；死亡重生后**领地无法重建**；两真人颜色恰好是团战的 1/3。
- **修**：
  1. FFA `TEAM_HALF=0` → 每人**1 格**初始领地（`_apply_mode` / `territory_reset` / `build_initial_manors(half)`）；
  2. `LIMIT_COLORS` 重排为 `2,5,8,4,6,9,0,1,3,7`（不先用团战 1/3/7）；
  3. `_kill_broadcast`：**限时赛里对"真人"不发延迟 destroy**（`HACKHACK 2610101000`）——因为 `#3(id,0)` 的
     `CManor::RemovePlayer` 会把"一人一旗"的整面领地连轨迹清掉；代价是观战方残留轨迹线（下一轮找"只清轨迹"消息
     或客户端补丁）。AI 仍走 destroy（占位无害）。
- 自测 32 例（case32 断言改为"10 格"）。
- **遗留（已记 TODO）**：新进场者/在场者互相看不到对方的**新旗领地与轨迹线**（需 `#17` 补旗 + 轨迹同步）；
  **重生后攻击第二个真人 → 双方客户端崩溃**（疑旧 Houdini 崩溃复现，待 logcat）。

## 2026-10-10 — 限时赛 / FFA（nRoomType=1）首版

- **入口链路（逆向）**：`CGameStartLua:OnEnterLimitTime` → `CCheckEnterRoom{roomType=1}` → `#58`(result=0) →
  `EnterRoom()` → `CSetMusic` + **`CCreateTeam{nType=eMRT_Limit(0)}`**；随后限时窗的匹配子窗
  （`CTeamMatchWnd:242`）仍会发 **`CStartMatchTeam`** —— 这就是"开限时赛却进团战"的原因。
- **World**：按连接记住 `CCreateTeam.nType`；`CStartMatchTeam` 时——
  - `eMRT_Limit(0)` → **无匹配队列**：写 `saves/field_mode.json {mode:1}` + **立刻** `#17`+`#4`（直接进 Field）；
  - `eMRT_Team(1)` → 原预备窗 + roster（并写 `{mode:0}`）。
- **Field**：
  - `_apply_mode()` 按 `saves/field_mode.json` 重绑全局表 —— 团队=3 队×2（色 1/3/7、3 出生点）；
    **限时=10 人各自一方**（色取 `colourtable.txt` 的 `1,3,7,2,4,5,6,8,9,0`、10 个出生点、
    `SLOT_TEAM[i]=i-1`、`TEAM_MEMBER_OIDS=((1,),(2,),…)`）、时长 **240s**（`nLimitTime`）。
  - **准入**：限时赛**随时可进**，满 10 人（`nMaxCount`）才拒（`#10`）；真人顶替占位 AI（含 `ai_spawned` 回收）。
  - **AI 渐增** `_limit_ai_ramp()`（1Hz）：按 `scene_list.xml` 的 aiconfig 时间线（0s `11×3` → 15s `25×1` →
    30s `25×2,35×1` → 45s `11×4,25×3,35×1` → 60s `11×4,25×3,35×2`，上限 `nLimitAi=9`）补进空位并广播 `#2`。
  - **不判灭队**（`eval_teams_out` 直接返回）：FFA 死亡→重生、按面积分名次；结算 `teams` 改由 `TEAM_MEMBER_OIDS`
    生成（限时=10 支单人"队"），`settlementType=0`（时间到）+ 个人名次。
- 自测 **32 例**（新增 case31/32：模式表/时长/AI 时间线/不判灭队/10 块初始领地/恢复团队模式）。
- ⚠️ 待验证/未做：aiconfig 的 AI `nID`（11/25/35）暂未下发客户端（我们的 AI 是占位、客户端本地模拟）；
  客户端是否会自行 `CreateConfigAI()` 导致重复；限时赛排行榜/结算 UI 实机观感；颜色/出生点可调。

## 2026-10-09 — 空地对撞"随机死一个"修复（对撞判定优先于撞线）

- **现象**（用户实测）：第三方领地正面对撞**双方同死** ✓；**空地**里"随机一方被杀"。
- **根因**：`C2F #2` 逐格判定里 `_check_trail_kill` 排在 `_check_player_collide` **之前**；而撞人时踩到的
  "对方**当前格**"必然也在其 `trail_set` 里（`advance` 把当前格也入轨迹）→ 撞线先命中 → **只杀线主**、
  撞人者活下来。服务端日志实证：那一批只出现 `TRAIL KILL`，无 `COLLIDE`。
- **修**：逐格**先判对撞**（同格/对穿 → 双方同死），再判撞线（纯切线 → 线主死）。
- 自测 **30 例**（新增 case30：移动逐格对撞优先于撞线的源码顺序断言）。

## 2026-10-09 — 对战表情（商城设置 / Field 按槽位下发 / 同类内独占）

- **Field：表情按槽位下发**（`playerdb.build_field_contex`）：原来只收集 `id!=0` 的条目并**压缩排列**，而客户端
  `CGameScene:CreatePlayerContex` 是 `tblFaceID[i] = used ? id : 0`（**槽位=存档条目序号**）→ 表情错位。
  改为 150 槽**按位**输出（`used==1` 才写该槽）。
- **World `C2W #45 BuyBattleFace`**：写档（获得、`used=0`）→ 回 `#50 CAnswerBuyBattleFace(index,result,cause)`
  （`result=0` 成功 / `100` 货币不足提示；无经济系统 → 直接获得不扣费）+ `#1` 回推块 10。
- **World `C2W #46 UseBattleFace`**（`u8 index, u8 kind, u8 used`）：**同类内独占**——`battleface.txt` 的 `nKind`
  （1=出场 / 2=击杀 / 3=死亡）每类只能装一个；**旧实现是全局独占**（装一个把其它类也关掉）→ 用户"商城设置不对"。
  写档后用 `#1 NotifyPropertyChanged(block 10)` 回推整块 → 客户端 `CPlayerDB:UpdateFromServer` 刷新 DB/界面。
- 删除链尾旧 `UseBattleFace` 分支（已被新分支覆盖，全局独占语义废弃）。
- 自测 **29 例**（新增 case28/29：槽位保序、同类独占/跨类共存、块回推）。
- 客户端（同轮，见客户端仓库）：`ui_battleface/CWndBattleFaceItem.lua` overlay（点击后本地同步 → 界面即时刷新；
  即使不打该补丁，`#1` 回推也能刷新）；按 CONTRIBUTING 用**最新包**等长回封 `.r`（5550B）→ MT 打包签名 →
  安装 `re0_1.3.3_face{,_bili}.apk`（cert `a40da80a…`，仅该 `.r` 变化，已删对应缓存）。

## 2026-10-09 — 匹配预备窗满员提前关窗

- `_mm_flush_after_window(delay)` 支持显式延迟；`C2W_START_MATCH_TEAM` 中队列达到本场容量
  `len(_mm_policy_order())=6` 时 **cancel 计时器并立即 flush**（原来无论如何都等满 `MATCH_PREP_WINDOW=10s`）。
- 仅影响新匹配；**需重启 World 生效**。

## 2026-10-09 — 技能击杀（轨迹固化等）也走两段式死亡广播（修"直接清除"）

- **现象**（用户实测）：轨迹固化（Magic9）等技能击杀敌方时，观感仍是**直接清除**（无死亡动画）——历史问题。
- **根因**：AI / 客户端上报路径（`on_enemy_killed`）当时用的是**单条 `#3(killerID=0)` destroy**（无动画，
  当年为避开"二次死亡崩溃"），没走新的 `_kill_broadcast` 两段式。
- **修**：该路径统一 `self._kill_broadcast(oid, killer_oid, skip=skip)`（Die 动画 + 700ms 后 destroy 清幽灵/轨迹）；
  同时 `MATCH.pending_broadcasts` 条目改为 `(due, payload, skip)`，延迟 destroy **跳过 skip**（该客户端已本地处理，
  防二次处理/崩溃）。
- 自测 27 例全过。
- **崩溃符号化进展**（见 TODO）：`tombstone_15` 全映射解析后确认崩溃 PC **不在任何映射段**；maps 含整套
  `/system/lib/arm/nb/…`（native bridge）→ 本模拟器用 **Intel Houdini ARM→x86 翻译**，崩溃点在**翻译缓存**，
  无法直接用 IDB 符号化；路线已记录（真 ARM 设备复现 / Houdini 映射 / 客户端补丁）。

## 2026-10-09 — 真人同格/对撞判定改逐格（修"擦身不死/随机"）

- **现象**（用户实测）：两真人**第三方领地径直穿过不死**、空地**随机**有时死——5Hz 采样判 `last_px` 同格
  太疏，两真人常"擦身"而当前格从不相交。
- **修**：新增 `_check_player_collide(cell)`，在 `C2F #2` **逐格移动**时判：`cell` = 敌队真人的
  **当前格** 或 **其刚离开的格**（`_prev_cell`，覆盖"对穿"）→ `_collide()`（互杀双亡）。
  5Hz 的 `check_collide_kills()` 保留为兜底（同格）。
- 自测 27 例全过（新增 case27：同格/对穿双亡，非同格不触发）。
- ⚠️ 遗留（用户指出，历史问题）：**轨迹固化（Magic9）击杀敌方时仍是"直接清除"**（无死亡动画）——另一条击杀
  路径，待查（可能走 `on_enemy_killed` 的 `skip` destroy 分支）。

## 2026-10-09 — 击杀动画+清线两段式 + 真人同格对撞双亡

- **★击杀方看不到死亡动画**（用户实测："像被直接移除"）：上一版为清轨迹线把**除死者外所有人**发成
  `#3(killerID=0)`（destroy 分支，无动画）。但 `killerID==0` 是**唯一**清轨迹/领地的分支、且它**没有动画**。
  改为**两段式**（`FieldSession._kill_broadcast`）：① 先给**所有人（含击杀方）**发 `#3(id, killerID≠0)`
  （`KilledByPlayer+Die`：死亡动画 + 击杀横幅）；② `DEATH_CLEAR_MS(700ms)` 后补发 `#3(id, 0)` 清尸体/轨迹/领地
  （`MATCH.pending_broadcasts` 在主循环里到点广播）。`@SELFOUT` 路径同用（`skip=自己`，本机已本地处理）。
- **★真人同格对撞 → 双方同时死亡（互杀）**（用户确认规则：第三方领地/空地上互撞应双双阵亡）：
  新增 `check_collide_kills()`（主循环 ~5Hz，与铁头并列）：两名**不同队**真人 `last_px` 同格 →
  `a._pvp_kill(b)` + `b._pvp_kill(a)`（各自击杀对方）。同队/已死/已结算不算。
- 自测 **26 例**全过（新增 case26：同格双亡/互杀；更新 case13：Die 发给所有人 + 预约延迟 destroy）。

## 2026-10-09 — 撞线击杀"远端误杀"修复（轨迹不再朝 target 预走）

- **现象**（用户实测）：只要一方**朝某方向转向**（远处有另一方的轨迹线），另一方**立刻被杀**（"远程杀"）。
- **根因**：`C2F #2` 是"整段滑动"——`pos`=**当前格**、`target`=**将要滑到的目标**。原 move 处理器
  从 `pos` **朝 target 逐格预走**（`advance` 到 target）→ 服务端凭空生成了客户端**还没走到**的轨迹格
  → 这些"幽灵轨迹格"散布在滑动方向上；对方转向扫过任意一格即触发 `_check_trail_kill` → 人还在老远就被切。
- **修**：轨迹只沿"**上一位置 → 当前位置**"补格（`self._prev_cell`），**不再朝 target 预走**；`target` 只用于
  移动广播（`#4`）。死亡/重生时把 `_prev_cell` 置空，避免从旧位置跨图补出幽灵轨迹。
- 自测 25 例全过。⚠️ 待实测：转向不再误杀、贴线切割仍生效。

## 2026-10-09 — 重生归属/清轨迹（修"范围杀"）+ 灭队即时结算 + 完胜名次〔`15a8d9b`〕

- **★重生后归属跑回 A 队**：`respawn()` 原来直接下发**存档 ctx**（`SPC_TEAM_ID` 恒为 1）→ 重生后角色又变 A 队
  （颜色/排行榜都算 A，且"显示为 A 的 B1"可被 A 队铁头击杀）。改为与 join 同口径 `ctx_with_team(ctx, manor_index)`。
- **★"范围杀"（在另一真人身旁来回走就能杀）**：实测日志 `TRAIL KILL owner=2 cell=(0,54)` 在其**重生后反复触发**——
  `(0,54)` 是他死亡前留下的**残留轨迹格**（死亡/重生**从未清 `trail_set`）→ 走位扫过就误杀。
  修：`_pvp_kill` / `@SELFOUT` 死亡时、`respawn()` 重生时都 `trail.clear()+trail_set.clear()`。
- **★被灭队真人没有结算**：`eval_teams_out` 原来只在"场上无其他真人"时才给被灭队真人结算 →
  A 队被别队真人灭了却什么都没弹。改为**某队一出局就立即给它队内真人 `_finish_match(2, self_out=True)`**（幂等）。
- **★"完胜"被结算成"出局"**：`eSettlementType_OthersDie(2)` 下唯一存活队 = 完胜；但被灭队残留的
  击杀/连击分可能反超 → 客户端 `bFirst=(teamRank==1)` 为假 → 显示"出局"。
  改为 `settlement_type==2 且 self_out=False` 时强制 `my_rank=0`（并把本队排到 teams 首位）。
- 自测：case25（重生写回队伍归属 + 死亡/重生清轨迹）；更新 case3（被灭队真人立即结算）。**25 例全过**。
- ⚠️ 待实测：重生后颜色/排行榜回到 B 队；不再有"范围杀"；灭队即时出局页；完胜页。
- **未解决（待 logcat）**：两真人**都不在自己领地**、走到同一格即将重合 → 双方客户端同时崩溃（见 TODO）。

## 2026-10-09 — 真人击杀清轨迹线 + 撞敌方轨迹线击杀（切割）〔`77bf8e8`〕

- **★真人击杀后轨迹线残留**：`#3`（`docs/field-protocol.md` / changelog `00ba84b`）只有 **`killerID==0`**
  分支会 `CManor::RemovePlayer`（清轨迹+领地）；`killerID!=0` 只走 `KilledByPlayer+Die`（动画）。
  第 7 轮为带击杀归属把真人死亡一律发成 `killerID!=0` → **观战/击杀方视角里死者轨迹线不消**。
  改为：**死者本人**收 Die（动画 + 本机自清），**其余所有人（含击杀方）**收 `#3(id,0)` 显式清线。
  （击杀方本地若已判死，重复 destroy 幂等；重生不复用 `#2` 同 oid 即可避免旧"重生崩溃"。）
- **★撞敌方轨迹线击杀（传统 paper.io "切割"规则；用户 2026-10-09 确认方向=被撞线的主人死）**：
  方案B 下客户端对**真人之间**的轨迹碰撞不判死（实测各自穿过）→ 服务端权威实现：
  本机走到某敌队真人的轨迹格上 → 该真人 `_pvp_kill`（击杀归本机）。同队不杀。
  入口：`FieldSession._check_trail_kill()`，在 `C2F #2` 逐格 `advance` 后调用（判死即中止本段移动）。
- 冒烟：case24（轨迹切割方向/同队不杀/#3 Die vs destroy 分支）+ 更新 case13（击杀方现收 destroy）。
- ⚠️ 待实测：铁头击杀后双方轨迹线都消失、不二次崩溃；撞线击杀生效。
- **未解决（待 logcat）**：两真人**都不在自己领地**、走到同一格即将重合时，**双方客户端同时崩溃**——
  疑为客户端 native 在"两真人重叠"时的碰撞处理（非服务端可预测）。需一次 `adb logcat -b crash` 堆栈定位。

## 2026-10-09 — 真人队伍归属(颜色/排行榜) + 状态文件时钟口径 + 自测归位〔`aaa1ca4`〕

- **★真人队伍归属（开通 team-split 后暴露）**：`--team-split` 下第二个真人在 B 队领地开局，但颜色是 A 队色、
  排行榜把 A 队显示成"3 人分数"。
  根因：存档 `SPlayerContex` 由 World 在**登录时**生成（此刻未知分到哪队）→ `SPC_TEAM_ID` 恒为 1；而 `#2`
  对真人**整份下发该 ctx**（`build_notify_player_create` 在 `player_data!=b""` 时忽略传入的 `team_id`）
  → 客户端 `CGameScene:GetPlayerInfo(o).m_nManorID` 对所有真人都读成 1。
  修复：`field_server.ctx_with_team(ctx, team)`（按实际坑位改写 `SPC_TEAM_ID=team+1`，与占位 AI 的
  `team_id=_t+1` 同口径）；join 处对 `self._ctx`（及广播/他人 ctx）生效。（旧默认同队时两真人都在 A，故未暴露。）
- **★Field↔World 状态文件时钟口径**：`field_state.json` 的 `ts` 用了 `now_ms()`（`& 0xFFFFFFFF` 的 **32 位**
  内部计时）→ World 用 64 位 `time.time()*1000` 比较永远判"过期" → **busy 不生效**，仍由 Field `#10` 气泡拒。
  新增 `epoch_ms()`（不截断）用于**跨进程落盘时间戳**；`load_match_roster` 的新鲜度判断也改用它。
- **自测归位**：冒烟测试移至 `server/selftest/`（`python -m server.selftest.smoke_field7`，**23 例**全过；
  新增 case22 ctx 队伍改写 / case23 Field↔World 状态文件口径）。

## 2026-10-09 — 踢人提示呈现修正（MessageBox / 正确 notifyType）〔`b6bde3b`〕

- **根因**：`CKickMsgConfig` = 客户端 `config/login_err_msg.xml`（**notifyType 1..61 → desc=dictionary 文本ID**）。
  上次传 `0xA00E`（那是 `string.txt: fuwuqibucunzai` 的 dictionary id，**不是合法 notifyType**）
  → `GetErrMsg(0xA00E)` 取不到 → `HideMsg` **空文本**（用户实测：无文本 + 非 MessageBox）。
- **正确取值**：`43 = eVRT_ServerOverload`（`desc=2000002a` = "服务器当前在线人数已达上限，请稍后重新尝试登陆"）。
- **呈现方式差异（关键）**：
  - **World `CNotifyKick`（Lua `#2`）→ `g_App:MessageBox`** ← 这才是图示的 MessageBox 呈现，**首选**；
  - **Field `#10 CNotifyFieldKick` → `g_App:HideMsg` 气泡 + `ShellCmdClose`**（官方用于反作弊踢人：
    MessageBox 是断线通用提示 `1c000021`、HideMsg 显示具体原因如 `20000035` 位置移动错误）→ 仅**兜底**。
- **改法**：新增 `saves/field_state.json`（Field 在进场/结算/会话回收时刷新 `{ts,busy,accounts}`）；
  **World 预备窗结束时读它** → 对局进行中 / 名额溢出 → 直接给该批客户端发 `CNotifyKick(43)`（**MessageBox**），
  不再下发 `#4`（避免客户端连到 Field 才被 `#10` 气泡拒，且此时 Field roster 已是上一批的）。
  已在局账号重连由 Field 的 `MATCH.account_slot` 放行。
- 构造器改名：`KICK_TYPE_SERVER_OVERLOAD=43`；冒烟 case21。
- 实机（旧版日志）确认准入逻辑本身正确：`拒绝进场 account=2789419931（roster={1:2606584570}, reals=[1]）→ #10`。

## 2026-10-09 — 团战开局后不再收人 + 无空位踢人提示〔`59764ea`〕

- 背景：预备窗 + roster 已能让同批真人**同时进场** → 不再需要"第二位进场顶替同队 AI"的旧行为。
- **Field 准入（`C2F #0` 进场时）**：**名单内（World roster）/ 本局进过（`MATCH.account_slot`）/ 同账号重连** → 放行；
  否则（**开局后新人** / **爆满溢出**）→ 发 `F2C #10 CNotifyFieldKick(0xA00E)` 拒绝
  （客户端弹"玩家太多了，服务器已经爆满啦>_<||| 请稍后尝试重新进入游戏~"并断开）。**弃用顶替 AI**。
- **World 爆满拒绝**：预备窗结束时 roster 只填 `len(order)=6` 个坑；**超出队列**的客户端不写进名单，
  改收 `CNotifyKick(0xA00E)`（World Lua `#2`）→ 同样弹提示 + 断开。
- 新增构造器：`responses.build_notify_kick()` / `build_notify_field_kick()` + `KICK_TYPE_SERVER_FULL=0xA00E`
  （=`config/string.txt: fuwuqibucunzai` → `dictionary/0.txt`）。冒烟 case21。
- 实机（用户）确认：`#17 …当前 N 人` → `roster slots={…}` → 两人**同时**收到 `#4` ✓。
- 遗留：World 不知道 Field 是否在局中（在局中时由 Field 的 `#10` 兜底拒绝）。

---

## 2026-10-09 — World 预备窗 + roster（同批真人同时进场、名单一次交给 Field）〔`2ee2da6`〕

- **World**：`C2W_START_MATCH_TEAM` 不再"2 秒后单独推 `#4`"，改为进 **预备窗**（`MATCH_PREP_WINDOW=10s`）：
  窗口结束时**同时**给队列内所有连接下发 `#4 CFieldInfo`，并把名单（Field 坑位 → 账号；顺序按
  `_mm_policy_order()`：默认同队优先 `(1,4,2,5,3,6)`，`RE0_TEAM_SPLIT` → 一人一队）写入
  `saves/match_roster.json`；`C2W_STOP_MATCH_TEAM` 会把该连接移出队列。
- **Field**：新一局开局时 `load_match_roster()` 读该文件（60s 内有效）→ **按名单分配坑位**（`oid` 优先用名单）；
  名单缺失/过期自动回退旧逻辑。日志：`新局：使用 World roster …` / `按 World roster 分配坑位 N`。
- 冒烟 case20（名单读取 / 过期回退）。
- 遗留：① 满员提前关窗（现固定 10s）；② 名单用 `account_id`（数字账号=SDK 账号；非数字账号待与 Field 口径对齐）；
  ③ 按模式区分分边（`MatchMode` 时再做）；④ 预备窗内"齐人"数（现固定 6 上限用于裁剪？）。

---

## 2026-10-09 — `--team-split` 开关（真人分边，便于测真人互杀）〔`870c2ab`〕

- 默认保持**同队优先**（两人 = A1/A2 队友）；开 `--team-split`（或环境变量 `RE0_TEAM_SPLIT=1`）→ 占坑顺序改为
  `(1,2,3,4,5,6)`（**一人一队**）：两人 = **A1 vs B1**，可直接测真人互杀 / 铁头 / 清地。
- 实现：`REAL_SLOT_ORDER_SPLIT` + `_real_slot_order()`（join 处使用）；启动日志打印 `team-split=…（占坑顺序 …）`。
- 冒烟 case19。用户决策：**默认同队、开关分边**。

---

## 2026-10-09 — 服务端自建日志（不再依赖 shell 重定向）〔`b6a449a`〕

- 新增 `server/logging_setup.py`：`setup_logging(kind, level, log_file, log_dir)` → **stdout + 文件**；
  默认 `logs/<kind>/<kind>_yyyyMMdd_HHmmss.log`（相对工作目录，自动建目录；每条即时 flush，崩溃不丢）。
- 三服 `main()` 接线：新增 `--log-file` / `--log-dir`（`--log` 保留），启动打印 `日志文件: <路径>`。
- `docs/server-startup.md` §1/§3 同步（去掉 `*> logs\...$(Get-Date ...)` 重定向）；§5 交接指针更新到 7。
- 对应 TODO（2026-10-09）「服务端自行获取时间创建日志」✓。

---

## 2026-10-08 — 第7轮补：成员级积分体系 + 结算双真人落位 + 连击分实时推送〔`68d037c`〕

- **★成员领地归属（新）**：`MATCH.territory_owner`（格 → 成员 oid）：
  - 初始领地：队内两名成员**棋盘交替平摊**（13×13=169 → 85/84）；
  - `C2F #12` op=1 → 该格归**上报者**（"新形成的领地，其积分由该成员拥有"）；op=2 增加
    "不回收已被敌队覆盖的格"（防两个客户端上报竞态把征服格清掉）；
  - `member_area(oid)` = `bytearray.count`（C 速度），替换原来只看队伍的 `territory_score` 计分口径。
- **#14 排行榜改"每人一条"**（客户端 `CWndMainRank2:UpdateRank` 逆向确认）：客户端按 `manorID` 把条目分组
  → **队伍分 = 成员分之和**；"我的积分" = 条目中 `objectID == directorID` 的个人分 → `director_id` 改传
  **本人 objectID**（原来传队伍ID → "我的积分"显示队分；且原来 3 条=队分再求和，口径也不对）。
- **★结算成员级**（`_finish_commit` 重写）：
  - `teams` 两个坑位都按 `MATCH.reals` 填**真实**账号/名字/头像/皮肤/个人分（原来第二坑永远是占位名，
    两个真人都挤在第一格——"只能显示一个真人且都在一个位置"）；
  - `playerRank` = 本机坑位序号（0/1，原来写死 0）；队伍名次按**成员分之和**排序；
  - 击杀明细死者名按坑位解析（真人用真名）。
- **连击分实时推送**：`C2F #8` 每次连击分实际增加时下发 `#23 prop18 = eSPT32_ComboScore`
  （原来对局中从不推送 → HUD 连击分不涨；属性号 13=MaxAreaScore/17=AreaScore/18=ComboScore）。
- 验证：冒烟用例扩到 9 组全过（初始平分 85/84 / 按人广播 `#14` / 双真人结算落位 + 出局挪位）。

---

## 2026-10-08 — 第7轮：★Match 级灭队/出局/结算（统一权威）+ 根修"A1 假人夺舍" + 水晶最近者仲裁〔`78c43c9`〕

- **★出局/胜负不再 per-session**（原 `Session.teams_out` 只在"上报击杀的那个会话"里记 → 两真人各灭一队却永远凑不齐"全灭"，
  实测"全歼只结算一方 / 另一方两队成员重生且无领地 / 只能等 300s 时间到"）。现在：
  - `MATCH.teams_out` + `eval_teams_out()`（**唯一权威**）：某队**全员同时处于死亡/重生 CD** → 出局（只判一次）；
  - 出局 → 向**所有**会话广播 `#16`（Lua `wndOutInfo` 横幅，见 `PrtShellField2Client.lua`）；
  - **只剩一队存活 → 给所有会话结算**（完胜/失败各自 `self_out`）；
  - 己方出局且场上已无其他真人存活 → **立即失败结算**（不再空等 AI 互殴到时间到）；
  - 判定同时挂到 AI 击杀（`@ENEMYOUT`）与真人死亡（`@SELFOUT`）；主循环**出局队不再重生**（真人/AI）。
- **★根修"真人死后被 A1 假人夺舍"**：另一个客户端收到 `#3` 后其 `OnDie` 也会对**真人**发 `@ENEMYOUT <oid>`
  （客户端对任何非本机死亡都发）→ 服务端原样当 AI 击杀 → 3 秒后主循环在真人坑位重生占位 AI，且误记击杀/掉落。修复三层：
  - `on_enemy_killed`：`oid in MATCH.reals`（真人坑位）与非法 oid **直接忽略**；
  - 主循环 AI 重生前再查 `oid in MATCH.reals` → 不重生假人；
  - 真人顶替占位 AI 时清 `MATCH.ai_dead_until`（防旧死亡记录触发假重生）。
- **己方成员死亡**（含占位 AI）：只登记死亡（供出局判定），**不记击杀、不掉落**。
- **★水晶拾取改 Match 级仲裁**（`check_exp_pickups()` + `exp_unit_claim()`）：同队两人领地共享，
  原按会话迭代顺序"先到先得" → 一人全抢；现按**距离最近**归属（近身优先；圈地覆盖次之；同距取 oid 小）。
- 小修：结算 `self_out` 挪位原来写死 `order.remove(0)`（非 A 队会挪错队）→ 改 `self.manor_index`；
  `broadcast_score` 出局队显 0 用 `MATCH.teams_out`；Magic18 条件改 `MATCH.teams_out`；
  清理死代码 `Session.teams_out` / `Session.dead_until` / `_respawn_ai`。
- 验证：`C:\Users\Mizukoud\AppData\Local\Temp\opencode\smoke_field7.py` 6 组用例全过
  （全歼双结算 / 出局即失败结算 / 混合出局判定 / 真人坑位 ENEMYOUT 忽略 / 水晶仲裁 / 己方 AI 不记击杀）。

---

## 2026-10-08 — 出局清地（服务端侧同步）+ 反汇编确认客户端清地路径〔`1a4cf6a`〕

- 用户确认：**出局清地已生效（客户端）**——`#3(id, 0)` 处理分支反汇编（`0x388330`）：
  `scene->vfunc+232(DestroyPlayer)` + `CManor::RemovePlayer(player)` → **连领地一起清** ✓（`RemovePlayer` 内先
  `RemoveLinesByPlayer` 再清该玩家的 manor 单元）。
- 本轮补：**服务端侧出局时清 `TERRITORY`/`OWNER`**（`eval_teams_out` 按队清格），否则领地分、归属、
  拾取判定仍会把出局队的地算进去。冒烟 case1 增加"出局清地"断言（`territory_score(1/2)==0`）。
- 同轮确认（用户）：① 铁头击杀**已有死亡动画**；② 出局后**另一客户端也看不到**该队敌人；③ **经验宝石拾取更精准**
  （`last_px` 根因修复的收益）。

---

## 2026-10-08 — 铁头击杀加死亡动画 + 出局队尸体销毁〔`1d4fc35`〕

- 用户实测：**铁头能杀掉了**（`last_px` 根因修复 `6aadceb` 生效）✓
- **① 铁头击杀加死亡动画**：服务端**主动判死**（`skip=None`，如铁头）→ AI 死亡广播改用 `#3(oid, killer)` 的
  **Die 分支**（有死亡动画 + 击杀横幅）；客户端上报（`skip`=上报者，已本地判死）仍用 `killer=0` 的 destroy 分支
  （避开老坑"二次死亡崩溃"）。
- **② 出局队"尸体"销毁**：团队出局后不再重生，但客户端会一直画着它们（用户实测"另一客户端看那片区域，
  敌人好像还活着"）→ `eval_teams_out` 出局时追加对**该队 AI 成员**广播 `#3(oid, 0)`（销毁）；真人坑位不动。
- 备注：出局队的**领地仍留在场上**（设计如此，领地不随出局清除）；如希望清除请提。
- 冒烟 18/18（case1 断言改为统计 `#16` 条数）。

---

## 2026-10-08 — ★`last_px` 真正根因：整段滑动被 64 步截断（盾/拾取全错）〔`6aadceb`〕

- **三方对照诊断破案**：`move=(23,55,119,55)`（你其实在 B1/B2 身边！）而 `px=(87,55)`。
  **客户端"一步"是整段滑动**（单条 `C2F #2` 从 (23,55) 直指 (119,55)；27–31 那几秒每秒只前进 1 格），
  服务端步进循环 `steps<64` 被截断，且 `last_px` 取的是**步进结果**（=23+64=87）→ 服务端以为你在 64 格外
  → 铁头的贴身判定、拾取距离**全部算错**（"贴脸却不触发"的真因）。
- **修**：`last_px` 改取**消息里的当前位置**（`posX/posY`，客户端权威；实测该值随滑动**逐帧前进** = 真·当前格）。
- **附带修复**：水晶/掉落**拾取距离**（此前同样被算错 → 你报的"圈地拾取归属"怪象的一部分）。
- 冒烟 18/18。⚠️ 待实机：铁头贴脸 → 应击杀。

---

## 2026-10-08 — `C2F #2` 解码确认正确 + 铁头疑点：**客户端 AI 位置与服务端 AI_POS 分叉**〔`<hash>`〕

- 原始载荷 `02 | c8 03 | 48 06 | 78 07 | 48 06 | 50 00 | …` → 位置 (60,100) → 目标 (119,100)、speed=80/16=5
  ⇒ **`C2F #2` 的解码是对的**（`px//16 & 0xFF`，与移动广播一致）。
- **更正上一版推断**：盾窗口诊断的 `px=(0,55)/(87,55)` 与"沿 y=55 那条行走动/画地"完全吻合
  （y=55 就是 B/C 出生行），且 `nearest-enemy=13~22` 指向的正是 C 点出生位 → **`last_px` 很可能是对的**；
  真问题更可能是：**客户端在本地移动了 AI（客户端有自己的 AI 逻辑），而服务端 `AI_POS` 是静态的** →
  你在画面上"贴住 AI"，服务端算出来却是 13~22 格 → 盾永不触发。
- 已加三方对照诊断（`px` / `repo`=最近 `#12` 上报格 / `move`=最近 `#2` 解码四元组）+ 盾激活期间每秒 1 条 `#2` 采样。
- 冒烟 18/18。**下一步**：请"站着不动、压在 AI 上再开盾"，用诊断确认分叉；若确认 →
  走**客户端方案**（让本机自己的判死生效：检查为何 `OnSetPosition` 的候选列表没命中该 AI），
  或给客户端加"盾接触上报"补丁。

---

## 2026-10-08 — 铁头诊断结论（"窗口内没够到"）+ 水晶归属优先级 + 出局队排行归 0〔`898bf1d`〕

---

## 2026-10-08 — 铁头诊断结论（"窗口内没够到"）+ 水晶归属优先级 + 出局队排行归 0〔`898bf1d`〕

- **铁头复核（日志逐段对照）**：盾（magic7 `p1=2` 格，持续 4.5s）期间诊断全是 `nearest-enemy=14~62`
  —— 盾主在 (119,55)，C 队在 (102~105,55)，**4.5 秒内从未进入 2 格** → 服务端判定逻辑无误，是**没够到**。
  判定距放宽 2→**3**（容错取整/客户端 AI 位置误差）。**正确姿势**：**先贴住**敌人、**再**开盾（窗口内接触才杀）。
- **水晶归属优先级修正**（`exp_unit_claim`）：**本队领地覆盖（圈地拾取）优先于"仅路过"**
  （原来纯按距离 → 路过的敌人能抢走我方领地上的水晶）。同级内仍取最近；敌人无法靠"站得更近"抢覆盖水晶。
- **出局队排行归 0**：`broadcast_score` 对 `MATCH.teams_out` 内成员回 0（复刻原版"已出局"观感；
  切换"每人一条"时漏掉了这条）。
- 冒烟 18/18（新增 case18：圈地覆盖优先于敌人路过）。

---

## 2026-10-08 — AI 死亡广播：清"幽灵 AI"（铁头杀不掉的根子）〔`1b093e3`〕

- **实证**：`CONCRETE active … nearest-enemy=14~55`（服务端视角从不贴身）但画面上"贴着 AI"；且日志有
  `TEAM OUT team=1` + `AI respawn skipped: oid=2/5 out` —— **B1/B2 服务端早已死亡/出局，客户端仍把它们画着**
  （AI 死亡从未广播）→ 玩家在打"**幽灵 AI**"，怎么都杀不掉；此时 `nearest-enemy` 命中的其实是别处的**活** AI。
- **修**：AI 死亡时向**除 `skip`（=已本地判死该 AI 的客户端）外**的所有会话广播 `#3(oid, 0)`
  （`killer=0` → `DestroyPlayer + CManor::RemovePlayer`：销毁幽灵 + 清轨迹线；**不用 Die 分支**以避开
  老坑"AI 二次死亡崩溃"）。`@ENEMYOUT` 上报路径传 `skip=self`；服务端主动判死（铁头）时 `skip=None`。
- 冒烟 17/17。⚠️ 待实机：幽灵是否消失、铁头贴身是否生效；留意是否出现客户端崩溃（若崩改用其它同步方式）。
- 备注：`C2F #3` 原始载荷采样 `03 c8 03 48 06 82 e7 10 00` → `x=0x3C8=968 → 60 格`、`y=0x648=1608 → 100 格`
  = 队 A 出生点 ✓ **说明 #3 的位置解码本身是对的**（此前 `last_px` 乱跳另有来源），`#3` 语义待进一步确认。

---

## 2026-10-08 — 修 `last_px`（盾贴身判定失效的真因）+ 倒计时不同步〔`3fd36c5`〕

- **盾杀不掉的最终真因**：诊断日志 `CONCRETE active px=(0,58)/(87,54)/(0,56)…` 说明**盾主的 `last_px` 在乱跳**
  —— `C2F #3`（"位置/时间同步"）按 `[u16 x][u16 y]` 解码出的 x 常为 0/乱值（坐标系/偏移与假设不符），
  且它每次都**覆盖** `last_px` → 服务端永远算不出"贴身"（`nearest-enemy` 一直 22+）。
  **修**：`last_px` **只信 `C2F #2` 的移动目标格**（移动同步本就依赖它、一直正确）；`#3` 不再更新 `last_px`，
  并留 3 条原始载荷采样便于日后正确解码。
- **倒计时不同步**：`#1 AnswerJoinRoomSucceed` 的 `+10`（`GetTimeRemain`）原来一直发**满 300s** →
  后加入者从满值起算 → 两客户端倒计时不同。**修**：按 **Match 级 `join_ms`** 发**剩余时间**
  （与"Match 级统一结算"同源，两边到点一致）。
- 冒烟 17/17。

---

## 2026-10-08 — ★Magic9 固化根因修复：`#19 UseSkill` **回发本机**〔`80ceddd`〕

- **逆向定位**（`CMagicPropertyPool` 注册表 `C2` @0x33d706，修正旧认知）：
  - **magic 9 = `CMPConcrete`** → `OnAdd` 调玩家虚表 +172 = **`CPlayer::ConcreteLine`** → **`CManorLine::Concrete`**
    （线节点→领地单元 + `RemoveLine`；**无 IsServer 门**）；
  - **magic 7 = `CMPPropertyModifyer(property 9)`**；property 9 正是基类 `OnSetPosition` 撞人判死用的**击杀半径**
    → **铁头 = 放大碰撞击杀半径**（纯客户端表现，服务端铁头只是兜底）。
- **根因**：中继 `CF2C_UseSkill::OnMsgCommand` @0x38a518 → `CPlayer::UseSkill(player, id, level, true)`（完整执行）；
  **客户端按键只发 `C2F #10`、不本地执行**，而服务端原本只把 `#19` 转发给**其他人**（`exclude_self=True`）
  → **施法者本机永远不执行技能** → 固化看不到、被固化判死的敌人也看不到死亡（只能看到掉落）。
- **修**：`#19` **也回发本机**（`send_field`）→ 施法者客户端按"离线那套"执行：固化领地视觉 + **本地判死**
  （被线压死的敌人由本机客户端判死上报 → 双方都能看到死亡）；隐身/加速/冲刺等技能同理受益。
- **撤销** `_cast_solidify` 的 `#17` 回发（其 +13 是 valuation=InitRhythmID 而非颜色 → 用户实测"假领地/幽灵长条"）；
  分数归属仍由服务端固化保证（owner 归施法者）。
- 冒烟 17/17。⚠️ 待实机：固化视觉/判死/计分；并留意其它技能是否因"回发本机"出现双执行（冷却/表现）。

---

## 2026-10-08 — Magic9 轨迹固化改**服务端实现** + 铁头诊断增强〔`80e18a9`〕

- **Magic9 固化（`_cast_solidify`）**：收到含 Magic9 的 `C2F #10` 时，用**服务端轨迹**闭环填充：
  ① `TERRITORY` 写旗色 + **owner 归施法者**；② 填充格用 **`#17` 只回发施法者**
  （补"本机看不到固化"的视觉；其他端本地已模拟出同形领地）；③ 触发按"技能表是否含 `mid==9`"（不写死技能 ID）。
- **顺手修漏判**：领地归属的"同队已持有则保留"判据由**看旗色**改为**看 owner**
  （`_cast_solidify` 与 `C2F #12` op=1 都改）——`_fill_enclosed` 会先写 TERRITORY，导致原判据漏掉 owner=0xFF 的格。
- **实证（回答用户提问）**：盾（Magic7）持续时间仅 **skill5 lv1=3000ms / lv5=4500ms**；20:38–20:39 那批 AI 击杀
  **全部落在盾窗口之外**（最近差 3.3s）→ 那些是玩家**手动击杀**（客户端本地判死上报），服务端铁头检查未曾触发。
- **铁头改进 + 诊断**：`CONCRETE_KILL_RANGE` 1→**2**（贴身上限放宽）；持盾期间每 ~1s 打一条
  `CONCRETE active px=(x,y) nearest-enemy=N range=2`，下次可直接判读"盾没生效"是距离/窗口/其它。
- 冒烟 case17（固化闭环/归属/`#17`）通过（17/17）。

---

## 2026-10-08 — 铁头扩展到 AI + 重生改安全格〔`258d477`〕

- **铁头对 AI 也生效**：`check_concrete_kills()` 增加占位 AI 循环——盾主（`magic_active[7]` 未过期）
  格距 ≤1 时对未死的敌队 AI 走 `on_enemy_killed`（去重/记分/掉落）。
  （20:19 场日志：开盾 + 贴脸 AI 全程零击杀 → 之前检查只覆盖真人；客户端侧对 AI 也没触发。）
- **重生改"安全格"**：新增 `_safe_spawn_cell(team)`（队出生点 ±10 内：**本队领地 → 空格 → 原始点**，
  复刻 `Teambattlerebornsaferange`），AI 重生 + 真人 `_safe_spawn` 都改用它——修"敌方重生在（被打下的）敌方领地上"。
  AI 重生增加位置日志 `AI respawn oid=… at (…)` 便于核对。
- 冒烟 case16（铁头对 AI）通过（16/16）。
- 备注（疑点留档）：用户反馈"敌方在错误领地重生后**只有铁头能杀**"——疑似客户端在 AI 重生（`#2` 重建）后
  某些"可被击杀"状态位（基类 `OnSetPosition` 里的 `*(v50+372)`）未重建 → 普通贴身碰撞击杀失效；
  现由服务端铁头覆盖该场景，客户端侧深挖见客户端 `TODO.md`。

---

## 2026-10-08 — 铁头改为**服务端权威碰撞判死**（实测：客户端两侧都不判死）〔`0086781`〕

- 实机读日志（20:15–20:17）：技能 5 开盾（`MAGIC active [7]`，CD 17s）期间**没有任何**真人受害者上报
  （无 `real-victim`/`PVP KILL`）→ 判定：**客户端侧跨端碰撞判死整体不生效**（受害方没有盾状态；
  击杀方也无碰撞判死上报——`CMPConcrete` 链路只在本地/AI 路径跑）。
- **改由服务端权威实现**：`check_concrete_kills()`（~5Hz）——盾主（`magic_active[7]` 未过期）
  × 非同队真人，格距 ≤1（`CONCRETE_KILL_RANGE`）→ `_pvp_kill()`（死亡 + `#3`(除击杀方)
  + 击杀者记分/掉落 + 出局判定）。多目标下 tick 内全部处理；队友不杀；盾过期立即失效。
- `_pvp_kill()` 抽出复用（原 `on_enemy_killed` 真人强杀分支也改用它）。
- 冒烟 case15（敌队死/队友不杀/过期无效）通过。
- 备注：客户端 `.so` 的铁头（`CMPConcrete`）留作将来"让视觉/手感上台"的深挖对象（见客户端 `TODO.md`）。

---

## 2026-10-08 — 铁头（PvP 碰撞判死）链路：服务端权威强杀 + SELFOUT 去重〔`ad83af6`〕

- **背景**：铁头（铜墙铁壁 Magic7）的判死在**击杀方客户端**（受害方客户端没有盾状态——`#19` 中继只播动画）；
  其上报 `@ENEMYOUT <真人oid> <killer>` 原被"真人坑位忽略"护栏挡掉 → 打不死人。
- **服务端**：`on_enemy_killed` 对真人坑位新增**权威强杀**路径（killer 有效且受害者未死时）：
  标记 `dead` + 重生 CD、把 `#3(victim,killer)` 发给**除击杀方外**所有会话（击杀方本地已处理，防二次死亡）、
  击杀者记分/掉落、`eval_teams_out()`；`@SELFOUT` 增加**去重**（受害方收到 `#3` 后补报的忽略）。
- 记分逻辑抽 `_credit_kill()`（AI 击杀/真人 SELFOUT/强杀 三处统一口径）。
- 冒烟 case13/14（强杀 + 去重）通过。
- ⚠️ 待实机：若日志**完全没有** `ENEMYOUT real-victim …`/`PVP KILL …` → 击杀方客户端也未检测到碰撞死亡
  （下一步查客户端 `CMPConcrete`/碰撞判定；已记客户端 `TODO.md`）。
- 调查线索：`CMPConcrete` = 铁头魔法类（`OnAdd` @0x33cf60 → 调玩家虚表 +172）；`CPlayer::KilledByPlayer` @0x342054
  为**虚调用**（无直接 code xref），真实调用点需从 vtable 反查。

---

## 2026-10-08 — 击杀归属（服务端 + 客户端落地） + 结算成员按贡献排序〔`2184bdf`〕

- **击杀归属（服务端）**：`C2F #7` 脚本上报支持携带击杀者——
  - `@SELFOUT <killerOid>`（真人死亡；无参数=旧客户端/自杀 → 不记分）；
  - `@ENEMYOUT <oid> <killerOid>`（AI 死亡；无参数兼容旧客户端 → 记给上报者）。
  - 归属规则：killerOid 为**另一名在线真人** → 击杀分/击杀明细/掉落（按击杀者 Magic14）归他，
    并给他推 `#23 prop1/prop16`；否则记给上报者。`#3` 广播携带 killerID（对方客户端横幅/动画）。
- **结算成员排序**：`teams` 内成员按**个人分降序**，`playerRank`=本机在排序后数组内的位置
  （修"成员排名有时不按团队贡献排列"）。
- **客户端配套（重打包）**：`CPlayerClientLua:OnDie` 解析 `Killer`（兼容 number/userdata/nil）并上报；
  产出 **bop** `re0_1.3.3_nat_killer.apk` + **bili** `re0_1.3.3_nat_killer_bili.apk`
  （等长原位替换 character.r；2026-10-08 20:03 已装，仅 1 zip 条目变化、包体大小不变、签名一致）。
- **实验结论（记录）**：`files/cache/http%…` 的 `.r` **不是**运行时读取源（改缓存后重启仍执行原逻辑；
  版本服当前不做资源分发，缓存只是旁路）⇒ 改 Lua **必须重打包 APK**。
- 验证：冒烟 case11/12（SELFOUT 记分/不记分、ENEMYOUT 归属正确 + 旧格式兼容）。
- ⚠️ 待实机联合测试：**铁头（技能 7）击杀**（依赖受害方客户端本地判死 → `OnDie(Killer)`）、真人互杀横幅/计分。

---

## 2026-10-08 — 领地归属"慢一步"修复（同队重复上报→保持首次上报者）+ 建档 `TODO.md`〔`fe92f2c`〕

- **现象（用户实测）**：新领地分有时归错人（"形成领地时那个人快速离开 → 分数记到队友头上"）。
- **根因（日志实锤）**：队友**共用一面队伍旗**（manorID 相同）→ **双方客户端都模拟所有人的绘画**
  （方案B NOP 后每个玩家都走本地基类圈地）→ **同一批格被两个客户端各上报一遍**
  （19:21:40 日志：两会话 `C2F #12` 的 sample 完全相同）→ 原"后到者覆盖 owner"= **最后上报者得分**
  （本地产生者的报告直达，队友的报告经服务端转发迟到）。
- **修（服务端）**：`C2F #12` op=1 —— 该格**已被本队成员拥有** → **保持首次上报者**（≈本地产生者）；
  空格/敌队格才更新 owner（敌队占领/夺回不受影响）。冒烟 case10 覆盖。
- **建档**：服务端/客户端各新增独立 `TODO.md`（规则同 changelog：只加不减、错误条目留注记、完成补哈希）；
  changelog 内旧 TODO 段已按时间迁入 server `TODO.md`。
- ⚠️ 待测：两人分开画，各自领地分严格跟人；队友经过你刚画的区域不再"抢分"。
- ▸ 根因根治（客户端侧）已记 todo：`.so` 钩子只上报"本机玩家产生"的格（省一半流量 + 精确归属）。

---

## 2026-10-08 — 收尾：多端修复补遗 + 代码审查/TODO 汇总〔`27691dc` `2f54bd2`〕

- 修复：① **死亡期间不再拾取**（否则尸体会吃掉自己掉的宝石）；② **对局倒计时改 Match 级统一**
  （所有会话同时结算，修"两客户端倒计时不同/先到的单独结算"）；③ 排行榜 `director_id` 改传**队伍ID**
  （原传对象ID，第二人 oid=4 对不上条目键 → 客户端"我的积分"显示哨兵 `99999999`）。
- **代码审查发现**（详见 `docs/__next-session/NEXT-SESSION-6.md` §2）：
  - **死代码**：`ENEMY_TEAMS` / `LOCAL_MARK` / `self.dead_until` / `_respawn_ai` / `check_ai_kills` /
    `on_client_manor_cell` / `MANOR_GRID` / 服务端填充路径；**`C2F #5 ExitRoom` 完全未处理**（靠 30s 空闲回收）。
  - **待修正确性**：灭队/胜负仍 per-session（应抬 Match 级）；击杀归属缺失（`@SELFOUT` 不带 killer →
    铁头击杀/真人互杀计分）；同队共享领地 → 水晶被同一人全抢；同队多真人时队伍分只取一个会话；
    结算名单仍是占位名；KCP `srx_rto` 固定/重传字段不更新。
  - **多模式准备**：抽 `MatchMode`（`scene_list.xml` 的 `nRoomType/nLimitTime/宽度/颜色/人数/出生点/结算`）；
    World 预备窗 + roster 下发（当前 `#4` 在 2 秒就发、早于客户端 10s 匹配窗）。
- 文档：新增 `docs/skill-tables.md`（真 ID ↔ 名称 ↔ Magic 全表）；`field-protocol.md` 补多端/死亡同步（§8）；
  交接定稿 `docs/__next-session/NEXT-SESSION-6.md`。

---

## 2026-10-08 — 三修：死亡动画 / 真人死亡掉落 / 击杀记录 Match 级去重〔`ed3a78a`〕

- **① 对方看不到死亡动画**：`#3` 的 `killer=0` 分支是"直接销毁"；改用**哨兵 `killer=0xFF`**
  （`GetCharacterByID(0xFF)` 查不到 → killer 为空，但仍走 `KilledByPlayer + Die`）→ 对方能看到**死亡动画**。
- **② 真人死亡不掉宝石**：`@SELFOUT` 现在也调用 `_spawn_death_drops`；该函数支持按**真人位置/等级**
  （`MATCH.reals[oid].last_px` / `session.level`），AI 仍按 `AI_POS`/1 级。
- **③ 击杀记录串号（两边都记成"自己击杀"）**：根因 = **每个客户端都本地杀 AI 并各自 `@ENEMYOUT`**，
  `dead_until` 又是 per-session → 新增 **`MATCH.ai_dead_until`** 做 **Match 级去重，只认第一次上报**；
  AI 重生也改 Match 级（向**所有**会话广播 `#2`）。
- 备注：重生 CD 仍从 `@SELFOUT`（死亡）时刻起算 `Rebirth=3000ms`。
- [ ] 待测：对方**有死亡动画**且轨迹线消失；真人死亡处**掉宝石**；两边击杀明细不再串。
- 记录线索（用户）：**轨迹固化生成的领地在另一方视角会正确随节奏跳动**（非"纯平/失误态"）——
  可能对"固化(Magic9) 施法者自己不显示"的修法有参考。

---

## 2026-10-08 — ★真人死亡同步（`#3` 清轨迹 + 修重生崩溃）〔`00ba84b`〕

- **现象**：一侧 `/suicide` 死亡时，**另一侧轨迹线不消**（本机侧正常）；且重生后角色回到原轨迹位置时**对方客户端崩溃**。
- **根因**：① 真人死亡**没有广播** → 对方不知道（轨迹线/角色都留着）；② 重生时对**已存在的同 oid** 角色重发 `#2`（重复创建）→ 对方崩溃。
- **客户端行为**（反编译 `0x388330`）：`#3 CF2C_NotifyPlayerDestroy` = `[3][u8 id][u8 killerID]`：
  `killerID!=0` → 对该角色 `KilledByPlayer + Die`；`killerID==0` → `DestroyPlayer + CManor::RemovePlayer`（**清掉轨迹线**）。
  （`#15 NotifyPlayerKill` 是击杀横幅，前轮踩过坑，暂不用。）
- **修**：`@SELFOUT` 时服务端向**其他人**广播 `#3(本机 oid, killer=0)`（本机自己已在本地清理）；重生再 `#2` 重建时对象已不存在 → 崩溃消失。
- [ ] 待测：`/suicide` 后对方轨迹线消失、重生不再崩。
- [ ] 下一步：**击杀归属** —— 客户端 Lua `OnDie(Killer, bIsCollide)` 已带 Killer，可把其 objectID 放进 `@SELFOUT`
  → 服务端广播 `#3(victim, killer)` 让击杀方走 `KilledByPlayer`（计分/横幅）；需改 Lua overlay 并重新打包。
  **Match 级 teams_out**：真人死亡参与"3 秒内全队死亡出局"。

---

## 2026-10-08 — ★修：移动同步（逐格 `#4` → 轴向整段 + 速度）〔`e1b0618`〕

- **现象**：同场后，**朝哪个方向走，对方视角就朝那一侧瞬移到边缘**。
- **根因**：`#4` 此前**每格发一条且 `speed=0`** → 客户端把每次当"瞬移"，格子累积成整段位移（冲向边缘）。
- **修**：改为**每个 `C2F #2` 按轴向整段发一次 `#4`**（编码本就支持一次 N 格：`b2=格数`、方向位 flags），
  并把客户端上报的**速度 `this+56`（`body[8:10]`）**填入 `#4` 的 speed（`b4*16 + (b3>>4)`）。
  服务端 `advance()` 逐格逻辑不变（只用于服务端轨迹/计分）。
- [ ] 待测：对方移动是否平滑（四方向）、速度是否接近实际。
- [ ] 另：**轨迹固化（Magic 9）**——服务端/另一方视角能形成领地，**施法者自己客户端不显示**
  （客户端侧固化路径在服务器模式未重绘）；可考虑服务端把该技能产生的格子用 `#17` 回发给施法者（或客户端补丁）。

---

## 2026-10-08 — ★修：多客户端移动同步 `#4 NotifyPlayerMoveTo` 编码〔`41f390d`〕

- **现象**：两客户端能同场，但**第二玩家出生位置不对**、**对方移动不同步**（横向不动 / 乱跳）。
- **根因**：`#4` 坐标编码此前只实现了"向下"分支（`b2=Δy`），其它方向全错：
  向上（Δy<0）被当成无符号大正数 → 对方乱飞；横向（Δy=0）→ 目标=起点 → 对方看着不动。
- **正解**（反编译 `CGameConnToField::OnMsgCommand<CF2C_NotifyPlayerMoveTo>` @ `0x3895d8`）：
  byte1 高 2 位 = 方向 `0x00=下(+y) / 0x40=右(+x) / 0x80=上(-y) / 0xC0=左(-x)`；
  负方向用 `4095*b2`（`16*4095 ≡ -16 (mod 2^16)`，即每单位 -1 格）；`from` 按轴向取 `+8` 中心、另一轴带 `b3&0xF` 亚格偏移；
  `speed = b4*16 + (b3>>4)`。已重写 `responses.build_notify_player_move_to`（自检：down/up/right/left = `0402/0482/0442/04c2 ...`）。
- [ ] 待测：同场后对方移动是否平滑、出生点是否在自队出生点。
- [ ] 另：占位 AI → 真人的**顶替**（同 oid 重发 `#2`）客户端未必接受（导致出生位置偏差）；
  彻底做法是 World **预备窗 + roster**（一次按名单建场，不存在"后加入/顶替"）。

---

## 2026-10-08 — ★修：多客户端同 conv 撞会话（双开互抢回包地址 → 双双重连）〔`9fceac9`〕

- **现象**：单机正常；**第二客户端开始连 Field 后立刻重连循环，第一客户端也一起进入重连循环**。
- **根因**（日志实锤）：两个客户端用的 **KCP conv 相同**（`d14d4926`，疑似房间级/固定值）；NAT 下源 IP 都是 `127.0.0.1`、
  仅**源端口**不同。而 `SESSIONS` **只按 conv 索引** → 第二台的数据落进第一台的会话、`self.addr` 被改成第二台端口 →
  服务端把回包发给错误端口 → 双方都收不到 → 双双重连（现场：`una` 卡死、`sndbuf` 一路涨 = 服务端发的没人 ACK）。
- **修**：`SESSIONS` 改按 **`(conv, addr)`** 索引（conv=房间、endpoint=客户端）；**重连（新端口=新会话）按账号复用原坑位**；
  新增**空闲 30s 会话回收**（清 `MATCH.reals`；无真人则 `MATCH.started=False`）。
- [ ] 待测：两客户端同场 —— 同场/互见/走位/领地/击杀/拾取。

---

## 2026-10-08 — 修：多真人第 1 步的"队伍名单空洞"〔`0f0b939`〕

- **现象**（实机·客户端日志）：单机进局走几步 → 客户端 `Field Reconnecting` 死循环（16:08:28 起每 ~4s 一次）、
  排行榜只剩一队、初始领地分数看不到。
- **根因**：上一版为给真人预留坑位，只生成占位 AI `4/5/6` → **队伍名单出现空洞**（B1=2 / C1=3 缺失）→ 客户端侧异常。
- **修**：占位 AI 改为**补齐所有未被真人占用的坑位**（1 真人时 = 2..6，恢复旧行为）；真人入场时**顶替**占位坑位
  （清 `AI_POS`/`AI_DEAD` 后发 `#2` 覆盖）。`SLOT_TEAM/SLOT_IDX` 保留。
- 第 1 步其他改动保留：`Match` 容器、`self.manor_index` 索引修正、迟到者用当前领地。
- [ ] 待测：① 单机恢复正常（5 占位、排行榜 3 队）；② 2 客户端同场（第 2 人顶替占位 B1 客户端是否接受）。
- [ ] 另（World 侧）：**团战预备时间**——现在 `#4 CFieldInfo` 在 2s 后即下发，早于客户端 10s 匹配窗；
  多客户端应等预备窗结束/齐人后**统一**下发（把 roster 交给 Field，避免"后加入"）。

---

## 2026-10-08 — 多真人同场（第 1 步：Match 容器 + 坑位/入场）〔`bc652da`〕

- **对局状态收拢进 `class Match`（全局 `MATCH`）**：`territory` / `ai_dead` / `ai_pos` / `drops` / `drop_id_next` /
  `exp_units` / `reals`(真人表) / `started` / `join_ms`。旧引用保留同对象别名（`TERRITORY = MATCH.territory` 等，
  reset 时重新绑定），降低改动风险。
- **坑位表**：`SLOT_TEAM`/`SLOT_IDX`（1/4=A、2/5=B、3/6=C）；`REAL_SLOT_ORDER=(1,2,3)` 预留给真人，
  `AI_SLOTS=(4,5,6)` 放占位 AI（故单机现在看到 3 个占位：A2/B2/C2）。
- **入场逻辑**：本场没有"在打"的真人 → 新一场并重置（含水晶/领地/掉落/真人表）；否则**后加入者不重置**，
  占下一个空闲坑位，**双向补发 `#2`**（新人拿到在场真人+AIs，在场者收到新人的 `#2`）；**迟到者的 `#1` 用当前领地**
  （否则只看到自家初始领地）。
- **团队索引纠正**：`FieldSession` 全面改用 `self.manor_index`（`C2F #12` 领地 mark、排行榜、结算名次/队伍、重生点），
  取代写死的 `0/1`。
- 已知限制（下一步）：真人死亡/复活未跨端同步（击杀真人由击杀方的本地逻辑处理，victim 侧无感知）；
  `#26` 水晶拾取 / `#9` 掉落拾取未广播给其他人；`teams_out` 仍是 per-session。
- [ ] 待测：单机 3 占位仍可玩；**2 客户端同场**（互见 / 走位 / 领地互见 / 击杀 / 拾取）。

---

## 2026-10-08 — 账号/UID 方案（解锁多客户端）〔`8cf0ca4`〕

- **根因**：World 登录时 `account_id = DEFAULT_ACCOUNT_ID`（常量 `1000000001`）→ 所有 SDK 账号共用同一 UID：
  ctx 都写 `1000000001.ctx`，`ACCOUNT_WRITERS` / `field_result_*.json` / ladder 全撞车 → **第二个客户端进不了 Field**。
- **修**：新增 `account_uid(account)` —— **数字账号直接取其数值**（与存档文件名一致，即原版方案）、非数字顺序分配并
  持久化 `saves/account_uids.json`；`amain` 里 `_load_account_uids()`；登录分支改 `account_id = account_uid(account)`。
  删除过期 `1000000001.ctx`。
- [ ] 待测：主客户端 + `com.shandagames.bop.bilibili` 同时登录 → World 日志出现不同 `-> uid=...`，Field 两路会话各自 ctx。
  **若仍进不了同一场**：下一步做 Field **多真人**（按 World 匹配/ObjectID 分配玩家，而非固定 5 个占位 AI）。

---

## 2026-10-08 — 音乐链路（真实来源：SetMusic #10 → ctx → kind 判定）〔`3679c93`〕

- **回答"登录 World 时服务端能否知道你用的音乐"：能。** 客户端在登录/换曲时发 `C2W_SetMusic(#10, i16 nMusicID)`
  ——正是旧日志里被当未知包忽略的 `C2W #10 hex=2501` = `0x0125` = **293**。另外 `C2W_StartMatchTeam(#19)` 是空载荷，
  不含音乐；选曲在客户端持久化为 `files/cache/user.ini` 的 `MusicID`（本次 293 是隐藏曲，手工改 ini）。
- **实现**：World `#10` → `ACCOUNT_MUSIC[account]` + 重写 ctx（含 music）→ ctx `musicID(+16)`；
  Field 进房读 ctx musicID → 用 `music.txt` 的 **`kind` 列集合**判定 Magic 15
  （等价客户端 `CMusicConfig::IsTheKind(musicID, kind)`；`CMPMusicID::OnAdd/OnRemove` 命中后加属性
  `{0→19 击杀, 1→20 领地, 2→21 节奏, 3→8 速度}`，与 `skilllevel.txt` 的 Magic15 参数 (类型,类型,万分比) 对上）。
  `RE0_MUSIC_TYPE` 保留为测试覆盖。
- 附带修复：ctx 现在带 musicID → **观战界面/其他玩家的"音乐"不再为空**（此前一直为 0 的原因）。
- 数据：293（`netmusic/sugelan1jisu`）kind=`0;3` → 含古典(3) → **103 古典家园会真实触发**；
  11（`music/gudian050`）kind=`{0}` —— 注意 **`gudian` 是"鼓点"（练习曲）不是古典**，判定一律以表的 kind 为准。
- [ ] 待实机：重登（客户端上报 #10）后，对局日志打 `MUSIC id=293 kinds=[0,3]`，103 生效。

---

## 2026-10-08 — 修被动技能（World #71 toggle + ctx 补全 5 槽）〔`a3feed5`〕

- **症状**（用户实测）：技能养成界面选了被动后**无法取消**；场上最多只生效 1 个被动。
- **根因**：
  1. World `C2W_ALTER_PASSIVE_SKILL(#71)` 只有"加入"分支（`if sid not in slots and len<5: append`）→ 再点已选中的被动毫无变化；
  2. `playerdb.build_field_contex` 只搬 `CPassiveSkill` 第 1 槽、等级写死 1 → ctx（`+175 i16[5]`/`+185 u8[5]`）只填 1 个。
- **修**：① `#71` 改 toggle（已选→移除），回写 count+5 槽并回 `PropertyChanged(13)` + `write_field_contex` 即时刷新；
  ② ctx 生成遍历 5 槽，等级按 id 从 `CDBSkillData(14)` 查（实测存档 `2606584570.bin`：`[103,106,101,104,102]@lv6`）。
- 备注：用户提供的 `被动.xlsx` 确认了 Magic 语义（4=万分比击杀加成、8=px 拾取范围、14=掉落数、
  15=(音乐类型,分数类型,万分比)），与 `skilllevel.txt` 实现一致；绑定被动 1001-1012 正式游戏未实装（仅数据）；
  技能 8-11 / 107 / 110-120 标记"不显示"。
- [ ] `MUSIC_TYPE` 真实来源：ctx `musicID(+16)=0`（World 未填），客户端选曲未上报 → 暂时只能 `RE0_MUSIC_TYPE` 覆盖。
- [ ] 待实机：重登后技能界面可取消选择；场上 101（拾取+6格）/104（击杀分+60%）应立即生效，103/106/102 需音乐类型。

---

## 2026-10-08 — ★Magic 引擎（技能效果，服务端侧）〔`9d2f863`〕

- **数据**：完整解析 `config/skill/skilllevel.txt` → `SKILL_TABLE[(skillID, level)] = {cd, magics[(id,time,p1..p4)]×6}`
  （198 行；`SKILL_CD` 保留为派生兼容）。
- **Magic 语义**（`docs/technical-overview` §技能(V3)）：1速度 / 3视野 / 4击杀分加成 / 5圈地分加成 / 6节奏分加成 /
  7铁头 / **8拾取范围** / 9固化 / 10死亡禁锢 / 11影分身 / 12隐身 / **14掉落数** / 15音乐类型条件 / 16击杀次数条件 /
  17连击条件 / 18团灭条件 / **20冷却缩减**。
- **服务端实现**：
  - 主动技能（`C2F #10 UseSkill`）→ `_apply_skill_magics` 登记**限时** Magic（time>0），并叠加该技能自带 Magic20；
  - 被动技能（`ctx +175 i16[5] ID / +185 u8[5] 等级`）→ **常驻** Magic；
  - 效果：4/5/6/15/16/17/18 → 击杀/领地/节奏分的万分比加成（`magic_score_bonus`，排行榜 `#14` 与结算同口径）；
    8 → 掉落拾取范围 `+= p1/16` 格；14 → 被杀方掉落数 `+p1`；20 → 技能 CD 按万分比缩减（`MAGIC_CDR_IS_PERMILLE`，待校准）；
  - 1/3（速度/视野）客户端本地处理，服务端不做。
- **测试覆盖**：环境变量 `RE0_TEST_PASSIVES="101:6,104:6,114:6,105:6"`（绕过存档装备，仅服务端生效）。
- **待办**：`MUSIC_TYPE`（Magic 15 判定）未知（需确定局内音乐 ID→类型，见 `config/musiclist.lua`）；
  Magic 20 的 p1 语义（万分比 vs 毫秒）待实机校准；玩家装备被动/主动技能需接存档 `CPassiveSkill`（World 侧）。
- [ ] 待实机验证：击杀分 ×1.6（104:6）、拾取范围 +6 格（101:6）、掉落 +6（105:6）、CD -30%（114:6）。

---

## 2026-10-08 — 修：掉落物位置（#8 的 positions 是**格坐标**）〔`54209da`〕

- **症状**：实机能生成掉落物（10:07 / 13:51 两轮实测：DROP→PICK 秒级闭环、计数正确 coins 1..17），
  但掉落物**出现在地图边缘**而不是尸体周围。
- **根因**：客户端 `CGameScene::DropOut` 对 positions 数组逐项调 `GetLogicCenterOnPixel(x,y)` =
  `(x*16+8, y*16+8)`（格 → 逻辑像素）。服务端此前直接传了像素（≈格×16+8）→ 客户端再 ×16 → 溢出地图 → 边缘。
- **修**：`_spawn_death_drops` 的 `#8` positions 改传**格坐标**；`build_notify_create_golds` 增加
  `base_px` 参数（飞散起点单独传逻辑像素，不再从 objects[0] 猜）。
- 备注：同轮确认 `#9` 拾取链全通（拾取计数 `PickUpCoin` + `#23 prop0` 兜底）；网络改 MuMu NAT
  （`10.0.2.2` ↔ 宿主 `127.0.0.1`），见 `docs/network-setup.md`（用户编写）；
  `world_server.py` 的 `FIELD_HOST` 默认改 `10.0.2.2`（NAT 定档，用户改）。

---

## 2026-10-08 — ★死亡掉落 + 服务端拾取（提交 `99d001b`）

### 实现（`server/field_server.py`）
- **击杀掉落**：`@ENEMYOUT` → `on_enemy_killed` → `_spawn_death_drops(oid)`：
  在尸体处（`AI_POS`，AI 重生后同步更新）±2 格随机撒 `dropitemmin..max` 个道具
  （当前按 1 级 = 2..4 个；`DROP_RANGE` 表 = `explevel.txt`；原版 `rand(min,max)+extra` 封顶 30），走 **F2C #8**；
  掉落物 objectID 从 **2000** 起（避开：玩家 1..6、外围道具 100..104、经验水晶 1000..1059），场上上限 120。
- **拾取判定**（`check_drop_pickup`，与经验水晶同 5Hz）：距本机 ≤ `PickRange=4` 格 **或 掉落格已被自己领地覆盖**
  （"圈地拾取"）→ 发 **F2C #9**（`[9][u16 playerObjID][u16 itemObjID]`）+ 兜底 **F2C #23 prop0=拾取总数**
  （防"本地吸附先销毁、#9 晚到找不到物件不计数"）；结算 JSON 增加 `pickupCoin`。
- 移除 join 时的测试掉落（旧 ids `[0,0,15,15,15]` 系误用——ids 不是模型ID，见下）。

### 反编译纠正（libShellClient；同步更新 `docs/field-protocol.md` §6.8/§6.10）
- **★#8 的 ids 数组 = 对象ID（服务端指定）**，不是模型ID：`CreateItem(u16)` 的 u16 即注册到场景的
  objectID（`GetCharacterByID` 按它二分查找；`#9/#26` 均以此寻址）。经验水晶（`#25`）的 objectID
  同理由服务端指定——两套 ID 区段别撞。
- **★#8 的外观模型不由消息决定**：`CGameScene::DropOut` 内部按 `GetRoomType()` 选 `SItemContext[0]`
  = 15（团队房）/ 0（通房）→ **团队房掉落物呈"经验盒（jingyanhezi）"外观**（原版怪癖，不是金币）。
- **死亡链**：`CPlayer::KilledByPlayer` = 击杀分（`GetPrize(4)=400`；另有 ×2 条件、×`(1+prop19/10000)`）
  + **经验按 `rebirthExpRatio` 折算**（10000=100%、6000=60%、5000=50%）+ `DropOut(pos, level, extra)` 掉道具。
- **拾取链**：`#9` handler（`0x38a4a4`，**直接尾调用基类** → 服务器模式有效）→ `AddFlyEffect` +
  `OnCollideDropOut` →（虚表+100）`PickUpCoin` →（虚表+204）`AddSimple32Property(eSPT32_PickUpCoin=0, +1)`
  + HUD 刷新 + `SetState(item,3)` 销毁。**本地 `OnCircle` 只销毁物件、不计数**（计数必须 #9/#23 驱动）。
- ⚠️ 团队房下客户端本地掉落（`CGameSceneClient::DropOut` vtable+236）被 `if (IsServer()) return;` 跳过 → 掉落只能服务端发。

### 待实机验证
- [ ] 击杀后掉落出现（外观=经验盒）、走过去吸附/计数、**圈地盖住掉落格 → 飞向自己并消失**。
- [ ] 多客户端时掉落/拾取的互见（`broadcast` 已预留）。

---

## 2026-10-06

### ★KCP 根因修复（真凶）：`_parse_una` 过滤条件写反 → 丢包即永久卡死
- **症状**：每隔一阵几秒~十几秒（乃至更久）**收不到任何服务端数据**（"ping 暴涨、技能/经验/结算全无反应"），
  有时触发客户端重连 → "掉线/无限重连"。`KCPSTATE` 现场：`una=248 nxt=376 sndq 越积越多`。
- **三个 bug（均在 `server/kcp.py`，手写 KCP 的经典缺陷；利用户实测时窗口找到了现场）**：
  1. **★根因：`_parse_una` 过滤条件写反**——本意"移除已确认段（`sn < una`）"，却写成了保留 `sn < una` →
     **把未确认（含丢包）的段全部静默丢弃** → 一旦丢包，丢失段永不重传 → **KCP 流在丢失点永久卡死**；
     客户端重连（新 KCP sn=0）后重置 → 表现为"自愈/循环掉线"。
  2. **收到 ACK 又回 ACK**（`acklist` 对 PUSH/ACK 都记录）→ 双方 ACK 乒乓风暴，干扰重传/窗口维护。
  3. `snd_una` 只在发送缓冲清空时才更新 → `_move_snd` 发送窗口卡在旧基准（发满 ~128 段即停发新数据）。
- **修复**：① `_parse_una` 改为 `if _diff(una, s.sn) <= 0`（保留未确认）；② `acklist` 仅对 **PUSH** 记录；
  ③ `snd_una` 随对端累计 ACK 推进（max + clamp ≤ nxt）。
- **验证**：新增回归测试 **`server/kcp_stress.py`**（双实例 + 模拟丢包）：
  修复前 **2% 丢包即 90KB 只剩 3-6KB 送达**；修复后 **0%/2%/5%/15%/30% 丢包全部完整送达、无可序号/窗口违例（FAILS: 0）**。
  **这应是历次"掉线/接不到服务端逻辑"的共同总根源**（此前对心跳/上报风暴/模拟器网络的推断均非主因）。
  （客户端 v5.2 的 20 秒重连阈值保留，作为真断线时的安全网。）

### ★方案C 落地：客户端上报领地格（`C2F #12`）+ 服务端 `TERRITORY` 改为"照抄"
- **客户端 `.so` 新补丁**（在方案B + 拾取补丁之上；产物 `native_Gamma/libShellClient.patchedC2.so`，
  md5 `07cc33c892cfcb06bfa9d84c5608f113`；APK `re0_1.3.3_territory.apk`）：
  - 钩 `CManor::OnAddUnit` `0x33dfd0`、`CManor::OnRemoveUnit` `0x33e138`（格子进/出本机领地 → 写入待发缓冲），
    `CGameConnToField::OnTick` `0x388b14`（**限速排空**：每 tick ≤4 批），
    `CGameConnToField::SendShellMsg(pair const&,u32)` `0x3887bc`（Lua 协议发送前**全量排空**，≤24 批）。
  - 过滤：仅当 `this == CGameAppClient::Inst()->+828(director)->+292(GetManor)`（只报**本机**领地，不报 AI/他人）。
  - 报文：`C2F #12` = `[12][u8 count][count × (u8 x, u8 y, u8 op)]`（op 1=进领地/2=出领地），
    经 `CGameConnToField::SendShellMsg(conn, buf, len)` 直发（模板抄自 `CPlayerClient::UpdateNodeValuation` 的 `#4`）。
  - 代码洞：两 LOAD 之间 `0x48c` 全零填充（VA `0x530fcc`，扩 LOAD1 `filesz/memsz` → `0x531458`）；
    待发缓冲：扩 LOAD2 `memsz` +`0x10000` 的零初始化 bss（VA `0x6C8000`，容量 15000 格；每批 ≤255 格）。
- **服务端**：新增 `C2F #12` 处理（`TERRITORY` **唯一来源**）；`CLIENT_AUTHORITATIVE=True` 停止服务端自算领地写入；
  诊断日志 `C2F #12 manor report #N cells=… (total=… srvArea=…)`。
- **动机**：斜角走位幽灵长条、远程/弹道吃水晶、服务端幻影灭队/排行榜归 0，根源都是"服务端重算领地"与客户端不一致；
  改为照抄客户端事件后从根上消除。待实测验证。
- **踩坑（两处，均已修）**：① 待发缓冲曾写成**链接期绝对地址** `0x6C8000` → 真机 ASLR（进程内基址 `0x5158000`）下
  进 field 秒崩（SIGSEGV @ `0x6c80c0`），已改 `ADR` 运行时相对寻址 + `movw/movt` 链接期差值。② 缓冲布局错位：
  格子数据存于 `PB+0`，而 flush 从 `PB+0xC4`（头部之后）发出 → 服务端收到**全 0 格**（表现为"围圈吃水晶不生效、
  领地其实从未更新"）；已改为**头部在 `PB+0`、格子从 `PB+2` 起**，flush 直接发 `PB`。两处均已用
  **Unicorn 全链路模拟**（含模拟 ASLR 基址 ≠0）验证。
- **v4/v5：排空提速 + 结算完整 + 掉线根因链**（当前 md5 `6b0fe1143fbbb9672ca7c62031e70e65`）：
  ① **限速排空**：格子写入 64KB 大缓冲，`OnTick` 每 tick ≤4 批（每批 ≤255 格）；
  ⚠️ 实测 **`CGameConnToField::OnTick` 只有 1Hz**（4 批/秒 ≈ 1020 格/秒 → 大圈要 12 秒传完，即"领地逐渐上传"），
  故 v5 新增 **`CGameSceneClient::OnTick`(0x38fb2c) 每帧 ≤3 批快速排空**；Lua 发送前全量排空、进房清空缓冲保留。
  ② **结算/排行榜体积分优先取服务端精确领地** `territory_score(0)`；结算宽限 700 → **1600ms**。
  ③ **掉线根因链（重要）**：`GetPingDelay` = **未应答心跳的等待时长**（或上一次测得时延），客户端阈值
  `FieldReconnectTime=3000` → **3 秒内没收到包/心跳回复即重连**（与上报量无关；旧版"风暴导致掉线"的判断不成立）。
  服务端已加**心跳全量日志**（`0xFE` 逐条记录 + `0xFF` 回复）：此前单字节心跳因 `len(d) > 1` 条件**不落日志**，
  是历史误判"没有独立心跳"的原因。待下轮数据定位"首个未应答心跳"。
  以上经 **Unicorn 模拟 12 项**验证（分批/限速/排空/上限/进房清空/ASLR 基址/每帧排空）。
- **v5.1/v5.2：掉线根因实测 + 重连阈值放宽**（当前 md5 `07cc33c892cfcb06bfa9d84c5608f113`）：
  - 实测心跳**每 2 秒一条**、服务端**每条都即时回 `0xFF`**；失败模式 = 某次心跳回复晚到/丢失（KCP 重传/模拟器网络抖动）
    → 客户端写死的"**未应答心跳 ≥3 秒（`FieldReconnectTime`）即重连**"触发；重连流程本身自愈慢（约 1 分钟）→ "无限重连"。
    **与上报量/上传无关**。
  - v5.1 曾直接 NOP 重连分支（**过激**：实机证实"断线时服务端回应真的全停"，禁用后卡死无法恢复）；
    v5.2 改为**阈值 3000 → 20000**（`CGameConnToField::OnTick` `0x388b32`：`ldr` → `movw r3,#20000`）：
    偶发晚到（数秒）不再判死，真断线（>20 秒）仍会触发重连。
- **v4 服务端补充**：`_finish_match` 改为"**预约 + 700ms 宽限**"（`FINISH_GRACE_MS`）——收到结束信号后等客户端
  最后一批 `#12` 送达再 `_finish_commit()` 落盘，彻底保证"最后一圈"计入结算；三服改用 `python -u` 启动
  （此前日志块缓冲，诊断时看不到实时行，还踩过"重复启动把日志文件截断"的坑）。
- 另：`check_exp_pickup` 的"领地覆盖吃水晶"判定由 3×3 实心恢复为**单格覆盖**（领地已精确上报，无需再防幽灵长条）；
  `#12` 首批日志增加 `sample=… px=…` 便于核对坐标。注：游戏实际从 `files/modules/libShellClient.so` 加载
  （启动时自 APK 复制），换包后删该文件可强制刷新。

### ★里程碑：领地同步根治定案 —— 决定「客户端上报领地变化」（待实现）
- **实测结论**：服务端从稀疏 C2F（`#2`/`#3`/`#4`）自行重算的领地与客户端本地圈地（方案B）始终对不齐，
  **斜角法**（快速旋转方向斜向走位）时尤甚，表现为：概率性断连、远程/弹道吃经验水晶、
  服务端侧"灭队"（排行榜归 0，而客户端侧两队仍显示正常存活）。分数已改用客户端上报、不受影响，
  但**一切依赖服务端领地的判定（拾取/击杀/重生/团灭）都不可靠** → 多客户端联机前必须根治。
  （`b589aeb` 停用填充判死、`8775ce5` 3×3 实心拾取 + 全队死才归 0 均为治标。）
- **决策**：改为**客户端上报领地变化**，服务端 `TERRITORY` 由"重算猜测"变为"照抄上报"。
- **实现路径**（`libShellClient.so` 代码补丁；Lua 侧没有枚举格子的 API、只有 `GetManor():GetNodeCount()`，
  所以必须做 native trampoline/code cave，非 NOP 级）：
  - 钩子点（native，已核对符号）：
    `CManor::OnNewAddUnit` @ `0x33d990`、`CManor::OnRemoveUnit` @ `0x33e138`、`CManor::AddManorUnit` @ `0x33e424`；
    客户端子类：`CManorClient::OnNewAddUnit` @ `0x392c50`、`CManorClient::AddManorUnit` @ `0x392f00`。
  - 通道：复用 `C2F #7 CSendScriptedCmd`，形如 `@CELL <x> <y> <+1/-1>`（可批量合并发送）。
- **完成后收尾**：删除服务端自算领地路径（含已停用的 `check_ai_kills` 等），拾取/击杀/出局/重生全部改用上报领地。
- 完整方案见 `NEXT-SESSION-4.md` §1。

### Field：实测反馈修复 + 重生/出局重写 + 每队 2 人 — `31516cd`…`8775ce5`
- **技能升级不再清 CD**：升级路径补发 `#20` 会让 CD 立刻结束、短间隔升级时技能效果叠加 → 已移除（升级只更新等级显示）。
- **水晶拾取收紧**：领地判定收紧为 **3×3 全属于自己的实心领地**（原"本格+十字邻格"），
  滤除"单格宽幽灵长条/斜角细线"导致的远程吃水晶。
- **队伍分数不再误归 0**：敌方队伍分数只有**全员都死**才归 0（杀一个队员不再清零）。
- **停用 `check_ai_kills()`**：原"填充覆盖 AI 出生点即判死"被幽灵领地污染（排行榜归 0/已出局）→ 停用；击杀只信客户端 `@ENEMYOUT`。
- **重生点安全化 `_safe_spawn(team)`**：在队伍出生点 ±`Teambattlerebornsaferange`(10) 格内找仍属本队的格子；**已出局队伍不再重生**。
- **每队 2 人**：`A1/A2`、`B1/B2`、`C1/C2`（objectID 1/4、2/5、3/6），结算 teams 2 人/队。
- **重生 B**：死亡 → 3s 重生 CD（`constant.txt Rebirth=3000`）→ 服务端重发 `#2`(+`#11`+`#20`)，AI 同样 3s 重生；
  出局判定重写为**仅"该队全员同时死亡"才出局**（`#16`）。

### Field：经验地块系统（#25/#26 + #23 Exp/Level；C2F #3 位置流接入）— `3592c53`…`2a37945`
- 开局铺 60 颗水晶（`ExpManorCount`，id 1000+，网格间距 `ExpManorSpace`）；
  **F2C #25 `CF2C_NotifyExpManorCreate`** = `[25][u32 n][n×u16 id][n×u32 pos]`（pos 为 logic 像素）。
- 拾取：玩家格距 ≤ `PickExpRange`(3) **或** 水晶格被己方实心领地覆盖 → **F2C #26** + `+100`（`ExpManorGainExp`）
  → 按 `explevel.txt` 的 `wholeExp` 升级 → `#23 prop6=Exp / prop7=Level`。实测可拾取/升级。
- **`C2F #3`**（`[3][u16 x][u16 y][u32]`，logic 像素）接入维护玩家格坐标（此前未处理 → 拾取判定不触发）。
- ⚠️ `_reset_match_state()` 必须在 `C2F #0` 处理**最前面**——放到 join 之后会把刚建的经验地块/经验/等级清掉（踩过）。

### Field：技能使用闭环（`#11 +8` 技能等级 / `#20` 复位 / `#19` 广播）— `7d2f7a1`…`f377cbf`
- **C2F #10** = `[10][u16 skillID][u8 level][u16 x][u16 y][u16 tx][u16 ty][u32]`（skillID 在前、level 在后）；
  → 广播 **F2C #19**；按 **`skilllevel.txt nCD`** 到点回 **F2C #20**（`ClearSkillCooldown`+`PostEndCooling`）。
- **`#11 +8` = 主动技能等级**（不填 → 客户端 `GetSkill(id,0)` 找不到 → 技能放不出）；开局补发 `#20` 点亮默认 disabled 的技能键。
- **发送顺序**：`#11` → `#23 Exp/Level` → `#20` 压最后（升级路径会重置技能 CD）。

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

> 已迁移至独立 `TODO.md`（2026-10-08）。规则同 changelog：只加不减、完成补提交哈希、错误条目留注记。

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

> 建 changelog 时的旧 TODO 已迁移至独立 `TODO.md`（2026-10-08，含状态注记与提交哈希）。
