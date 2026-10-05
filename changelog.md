# Changelog / TODO

粉刷匠大作战 1.3.3 本地私服（World / version / Field）开发记录。
（逆向依据见 `../docs/*.md`）

## 已完成

### World（TCP 15062）
- 登录握手、`CValidateClient`→`CW2C_ValidateResult`、心跳、周期 `#76 SyncServerTime`。
- 存档落盘 `saves/<account>.bin`（重启不丢）；全解锁初始角色。
- 队伍/匹配 `#5/#6/#17`、排行榜 `#2000/#2001/#2002`、社交 `#3001`、图片 `#15/#30/#34`。
- `#6 CSyncTeamInfo` 成员带 `nSkillID/nSkillMaxLevel`（组队界面技能显示）。
- **修复时间加速**：`ValidateResult` 的 `serverNatureTime` 必须在 `+14`(u64)（原来错放在 `+10`），
  否则客户端把游戏时间倍率顶到 20× → 整个游戏快进（"连 World 才加速、离线不加速"的根因）。
- 登录/改技能时落盘 `saves/<accountID>.ctx`（217B `SPlayerContex`）给 Field 用。

### Field（UDP+KCP 15063）
- UDP 传输头 + KCP + 2 字节长度壳帧；`#9 CheckConnect`/`#0 QueryJoinRoom` 握手。
- `#1 AnswerJoinRoomSucceed`：sceneID/roomType（roomType 在 `+9`）、120×120 网格、3 个初始领地（色 1/3/7）。
- `#2 NotifyPlayerCreate`（222B，含 `SPlayerContex`）。
- **`#11 NotifyPlayerData`**（101B）：`SetDirector(本机)+StartUp` → 进入"可玩"状态、镜头跟随；**不要**发 `#22 NotifyObservedPlayer`（那是观战，会隐藏方向键/技能）。
- `#14 NotifySysScore`：右上角排行榜（分数=领地格数）。
- `#8 NotifyCreateGolds`：服务端创建掉落物（`[8][i16 x][i16 y][u8 count][count×u16 id][count×(i16 x,i16 y)]`）。
- 服务端领地网格 + trail + 边界 flood-fill 消除；周期广播排行榜（兼作保活）。
- 重连：同 conv 新 KCP（sn=0 且空闲 >1.5s）→ `kcp.reset()`；否则会把新握手当重复包丢掉造成死循环。
- 修复 Windows UDP `recvfrom` 抛 `ConnectionResetError(10054)` 导致进程退出。

### 客户端改包
- 音乐打进 `assets/netmusic/`。
- 外围场景：`connect/CGameConnToFieldLua.lua:AnswerJoinRoomSucceed` 末尾补调
  `pScene:CreateMapItem(pScene:GetSceneInfo():RandMapID(0xFFFF))`（见 `peripheral-scene-fix.md`）。

### 环境/运维
- 防火墙坑：设备能 ping 通但 TCP 超时（msys64 python 只有 Public 放行规则，WLAN 是 Private）
  → 用带 Private 放行规则的 python 起服务（`docs/server-startup.md`）。
- 改客户端 `.r`（Lua）后需清缓存 `/storage/emulated/0/Android/data/com.shandagames.bop/files/cache/`
  （不必 `pm clear`，避免重新登录）。

## TODO

- [ ] **服务端道具段下发外围场景**（尝试替代客户端 Lua 补丁）：用 `AnswerJoinRoomSucceed` 的
      `itemCount` 段（`CreateItem(itemID,x,y,SItemContext)`）下发 `mapitem.txt` 的物体/水晶。
- [ ] **C2F #2 field 语义**：`CPlayer` 的 `+32/+36`=posX/posY（float），`+40/+44`/`+48/+52` 是 move 内部字段
      （不是目标格）。需对齐 `CCharacter::MoveTo` / `OnSetPosition` 后再做服务端权威移动。
- [ ] **服务端权威移动 + 领地同步**：客户端对 director 是本地权威；`OnSetPosition`（服务器分支）会
      逐格走线 + 查 manor 归属。需要确定"服务端如何把领地格子变化同步给客户端"。
- [ ] **死亡掉落 + 重生**：`/suicide` 后没有掉落、也不能正确重生（需 `/ForceCloseField` 重进）。
      查 `C2F`（死亡上报?）+ `#15 NotifyPlayerKill`/`#3 NotifyPlayerDestroy` + 重生流程。
- [ ] C2F `#1`（进房后一次 `0100000000`）、`#3`（每 4s，含递增 u32）、`#8`（每 500ms，第 2 字节像序号）语义。
- [ ] 外围障碍（`map.txt` 的 nModID → `map01.ams`/`obj_03.ams`）与掉落/水晶的关系。

## 备注
- GM `/add_item` 在 Field 无效果是**预期的**：`CGameSceneClient::DropOut` 服务器模式下 `IsServer()` 直接返回，
  掉落完全交给服务端。
- Field 里生成的是**经验水晶**（mapitem 15）而非金币——原版设计/怪癖。

## 2026-10-05 追加

### 已完成
- **改名框每次弹**：根因是 `FirstEvent` 的 `eFE_Rename`(bit0) 没置位（"第一次进服务端本的免费改名机会"）。
  `playerdb.make_rich_character` 的 `FirstEvent(893+28)` 加上 `bit0`；并补丁了现有存档；World 重启。
  实测不再弹。
- **服务端道具段下发外围场景**（已验证，**未打补丁客户端**也出现）：
  `AnswerJoinRoomSucceed` 的 `itemCount` 段，每条 `u16 id, 24B SItemContext(ctx[0:2]=mapitem.nModID),
  i32 x, i32 y`；`CModelConfig::Load` 读的就是 `map/mapitem.txt`，所以 ctx[0:2]=nModID 决定模型。
  `responses.build_item_entry` + `field_server.build_outer_items`（map.txt mapID1 的 5 个区域中心）。
- Git 仓库（`Re0_dedicated_server`）已提交 Field/World 相关改动。

### 新发现 / TODO
- **`ValidateResult +4`**：`==1` 表示"新角色"（触发改名/新手流程）。老存档必须发 0，只有新存档发 1
  （`build_validate_result(is_new=...)`）。
- **外围场景已用纯服务端道具段完整复现**（未打补丁客户端实测：场地边缘有围栏+建筑+绿树）：
  - `CreateMapItem(mapID)` 生成 barrier 走的也是 `CGameScene::CreateItem`（和道具段同一函数），
    `SBarrierInfo`(32B) 来自 `CMapConfig::OnLoadedEnd` 解析的 `map/map.txt`：
    `+0 u8 nAreaTpye, +4 i32 nAreaParam, +8/12/16/20 i32 nX1/nY1/nX2/nY2, +24 u16 nModID, +26/28 i16 nX3/nY3, +30 u8 flag`。
  - 道具段每条：`u16 id, 24B SItemContext, float x, float y`。
    `ctx[0:2]=nModID`（=`CModelConfig`/`mapitem.txt` 行），`ctx[4:20]={nX1,nY1,nX2,nY2}`，`ctx[21]=flag`。
  - ⚠️ **位置是 float 位模式**（handler 直接把 8 字节当 `CreateItem` 的 a3/a4，
    `CreateMapItem` 传的是 `(float)GetLogicCenterOnPixel(nX3,nY3)` 的位）。
    之前发整数 → 位模式≈0 → 全堆到原点（左下角）。改成 `struct.pack("<f", ...)` 后位置正确。
  - 见 `responses.build_item_entry` / `field_server.build_outer_items`。
- **掉落拾取**：`CItemClient::OnCircle` 服务器模式下直接 return；需服务端跟踪掉落物对象ID+坐标，
  在收到 `C2F #2` 时判邻近 → 发 `#3 CF2C_NotifyPlayerDestroy(id, killer=0)` 移除 + 给奖励。
- **死亡掉落+重生**：`/suicide` 无掉落、不能重生（需 `/ForceCloseField`）。`#3` 的 `killer!=0` 分支
  会 `KilledByPlayer + CPlayer::Die`；重生流程待查。
