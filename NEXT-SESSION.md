# 交接 / 下一步（NEXT-SESSION）

> Context 快满了，把当前状态、关键逆向结论、下一步写在这里，新会话从这里继续。
> 相关：`changelog.md`（改动+哈希）、`../docs/*.md`（协议细节）。

## 0. 环境（可能变）
- 主机 IP：`192.168.31.225`（WLAN），设备 `192.168.31.247:5555`（MuMu）；MT MCP `http://192.168.31.247:8787/mcp`。
- 起服务（**必须用带 Private 防火墙放行规则的 python**，见 `../docs/server-startup.md`）：
  ```powershell
  $py='D:\ai\svc-fusion\project\.conda\python.exe'   # 该 python 在防火墙有 Private+Public Allow
  cd "D:\粉刷匠大作战\2608新的逆向计划！\V3-1.3.3\Re0_dedicated\Re0_dedicated_server"
  & $py -m server.version_server --host 0.0.0.0 --port 18080 --public-host <HOST> --world-host <HOST> --world-port 15062 --data-version 1.3.3.4.7
  & $py -m server.world_server   --host 0.0.0.0 --port 15062 --field-host <HOST> --field-port 15063 --field-key 0000000000000001
  & $py -m server.field_server   --host 0.0.0.0 --port 15063 --log INFO
  ```
- 客户端：`re0_1.3.3.apk`（**未打补丁**，DataPath 已指向 `<HOST>:18080`）；改 Lua 才需打补丁并清缓存
  `/storage/emulated/0/Android/data/com.shandagames.bop/files/cache/`。
- IDA：`native_Gamma\libShellClient.so`（用 `tools.ida.open_database` + `execute_python`）。

## 1. 当前已能跑通（表面）
登录 → 大厅 → 组队/匹配 → Field 进图：**角色生成、可移动、镜头跟随、初始领地/外围场景、右上角排行榜/积分、掉落物（经验水晶）生成**；时间不再加速。

## 2. 关键逆向结论（最近几轮，务必保留）
### 传输/时间
- Field = UDP + `[u8 (kcpLen>>8)+4][u8 kcpLen]` + KCP；KCP 载荷 = `[BE16 len][payload...]`；心跳单字节 `0xFE`→`0xFF`。
- World `ValidateResult`：`+10 i32 zoneTime`、**`+14 u64 serverNatureTime`**、`+22 u64 curUpdateTime`。
  `+4==1`=新角色。写错 `+14` 会让客户端把**游戏时间倍率**顶到 20×（"连 World 才快进"的根因）。
- 重连：同 conv 新 KCP(sn=0 且空闲>1.5s) → `kcp.reset()`。

### Field 进图/玩家
- `#1 AnswerJoinRoomSucceed`：`+1 u64 sceneID`、`+9 u8 roomType`（团队=2）、`+14 u8 manorCount`、`+15 u16 itemCount`、`+17 u32 manorCompLen`、`+21 manorData(RLE)`（每格 `(manorIndex<<4)|color`，`0xFF`空）→ 之后每 manor 一组 + **道具段**。
- **道具段**（外围场景）：每条 `u16 id, 24B SItemContext, float x, float y`。`ctx[0:2]=mapitem.nModID`（`CModelConfig` 读 `map/mapitem.txt`）；`CreateMapItem` 生成 barrier 也走 `CreateGameScene::CreateItem`，`ctx[4:20]={nX1,nY1,nX2,nY2}`、`ctx[21]=flag`；**位置是 float 位模式**（`GetLogicCenterOnPixel(nX3,nY3)`）。
- `#2 NotifyPlayerCreate`（222B，5 头 + 217B `SPlayerContex`；`+0 u64 accountID`、`+8 manorID`、`+12 headID`、`+14 equipID`、`+18 skillID`、`+195 name`）。
- **`#11 NotifyPlayerData`（101B）**：`SetDirector(本机)+StartUp` → 可玩/镜头；**不要**发 `#22`（观战）。
- `#14 NotifySysScore`（排行榜）、`#8 NotifyCreateGolds`（掉落物，`[8][i16 x][i16 y][u8 count][count×u16 id][count×(i16 x,i16 y)]`）。
- `#3 NotifyPlayerDestroy`：`[3][u8 id][u8 killer]`；`killer=0`→销毁该对象（**可用于移除掉落物**），`!=0`→击杀死亡。
- `#17 NotifyManorCreate` → `CGameScene::AddManor(id, a3, a4, a5, color)`：创建 `CManor(id,color)`；**`a4 != 0` 时 `CManor::Init(pos,width,color)` 按 `width/16` 方块逐格填领地**（候选：下发"闭环填充后的领地"）。**← 下一步要精确核对 6 个参数**。

### C2F 上报
- `#2`（15B）：`[2][u16 posX][u16 posY][u16 targetX][u16 targetY][u16 this+56][u32 this+64]`，**logic 像素**（`968,1608`=格(60,100)）。
- `#3`（每~4s）：`[3][u16 posX][u16 posY][u32 ...]`（周期位置）。
- `#4`（稀疏，`CPlayerClient::UpdateNodeValuation`）：`[4][u8 x][u8 y][u8 valuation]` = **客户端上报新地块**（领地格子变化的 C2F 通道）。
- `#8`：`[8][u8 valuation 0..3]` = **节奏判定上报**（不是心跳！）；反方向 `#7 CF2C_NotifySetRhythmValue`(`[7][id|flags][u8 x][u8 y]`) 中继给别人（已接）。
- `#1`：进房后一次 `0100000000`（未解）。

### 玩法规则（用户澄清）
- 轨迹线**随节奏判定(0..3)伸缩**（类《节奏地牢》）。
- **paper.io 式圈地**：轨迹自交→闭环部分消失；与队友轨迹相交→若能连同己方领地闭环则成领地。
- 该逻辑在客户端**只在非服务器模式**跑（`CPlayer::OnSetPosition` 基类 → `CManorLine::BreakOn`/`CManor::EnterHome`/`CreateLineFromCrossPos`）；
  **服务器模式下客户端只走 `CPlayerClient::OnSetPosition` 服务器分支**（逐格走线+记 node+发 `#4`）→ **填充/闭环应由服务端算并下发**。
- `CItemClient::OnCircle`（踩到掉落物拾取）服务器模式直接 return → **拾取归服务端**。
- GM `/add_item` 在 Field 无效是预期的（`CGameSceneClient::DropOut` 服务器模式直接 return）。

## 3. 下一步（优先级）
1. **`#17` 参数核对**：逆 `CGameScene::AddManor`（0x338fed）+ `CManor::Init`（0x33de30）确定
   `id/pos/a4/width/a5/color` 的确切含义 → 用它把"服务端算出的填充区域"下发回客户端。
2. **C2F `#4` 联通**：确认 `UpdateNodeValuation` 的触发条件（怎么让它出现），收到后纳入服务端领地。
3. **服务端权威领地**：`C2F #4`（客户端地块）+ `C2F #2`（位置）→ 服务端 trail+flood-fill（**已实现，实测 FILL 生效**）
   → 用 `#17` 下发填充/闭环结果；再中继给其他人。
4. **掉落拾取**：跟踪掉落物对象ID+位置（`#8` 创建时客户端 `AllocObjectID`，服务端拿不到 id —— 需要想办法，
   例如服务端自己维护位置、按 `C2F #2` 邻近触发 `#3(id,0)`；id 问题待解）。
5. **死亡掉落+重生**：`/suicide` 无掉落、不能重生（需 `/ForceCloseField`）；查死亡上报 C2F + 重生流程。
6. 本机 director 不吃 `F2C #4`（本地权威）已确认；`C2F #1` 语义。

## 4. 关键文件
- `server/field_server.py`：Field 主逻辑（`build_outer_items`、C2F 分发、`advance`/`_fill_enclosed`、KCP 重连）。
- `server/responses.py`：各 F2C 构造器（`build_item_entry`/`build_notify_*`）。
- `server/world_server.py`：`build_validate_result(is_new=...)`（时间字段）、登陆/队伍/存档。
- `server/playerdb.py`：存档构造（`FirstEvent` bit0..3）、`build_field_contex`、`saves/<accountID>.ctx`。
- `server/kcp.py`：KCP（含 `reset()`）。
- `../docs/`：`server-startup.md`、`field-protocol.md`、`world-protocol.md`、`peripheral-scene-fix.md`、`playerdb-schema.md`。
- `changelog.md`：改动+提交哈希+TODO。

## 5. 变更小抄
- 服务端改动随时 `git add -A && git commit`（仓库 `Re0_dedicated_server`，`main`）。
- 改服务后**重启对应进程**；改 Field 只需重启 field（客户端会重连）。
