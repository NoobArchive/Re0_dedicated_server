# Changelog / TODO

粉刷匠大作战 1.3.3 本地私服（World / version / Field）开发记录。
（逆向依据见 `../docs/*.md`；提交哈希为当前 `main` 上的短哈希）

> 约定：最新更改在最上面并标注日期；本次建 changelog 之前的改动统一放在最后
> `## 先前做出的更改` 下，除给老 TODO 标状态外不再改动；老 TODO 完成时在其后补提交哈希。

---

## 2026-10-05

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
- [ ] **paper.io 式圈地消除**：轨迹自交 → 闭环部分消失；与队友轨迹相交 → 若能连同己方领地闭环则成领地。
  客户端 `CPlayerClient::OnSetPosition`（服务器分支）会逐格走线 + 查 manor 归属；需确认由客户端还是服务端实现。
- [ ] **本机"逐格/节奏"与 director 权威**：director 不吃 `F2C #4`；本机移动/轨迹是本地权威。
- [ ] **领地同步通道**：服务端已维护领地网格，但"客户端如何收到领地格子变化"尚未解出
  （候选：`AnswerJoinRoom` 同款数据 / `#17`）。这是让"自交消除/圈地"在**画面**上出现的关键。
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
