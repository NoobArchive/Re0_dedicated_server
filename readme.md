<p align="center">
  <a href="https://fsj.mqgamer.com">
    <picture>
      <img src="logo_re0.png" alt="OpenCode logo">
    </picture>
  </a>
</p>
<p align="center">Re:ZERO -Starting Rhythm Painters in Another World Server Core-</p>

# Re: 从零开始的粉刷匠大作战异世界服务端实现

粉刷匠大作战 v1.3.3 的联机功能重实现（World / 版本服 / Field），相关文档已暂时移出此存储库

请见 `../docs/`：
* `world-protocol.md` — Gamma shell 帧、登录握手、原生消息
* `playerdb-schema.md` — CPlayerDB 存档块格式（zlib）
* `version-check-and-update.md` — 版本检查与 APK 下发

我们正在规划该存储库的布局方式

## 目录

```
Re0_dedicated_server/
├─ server/
│  ├─ protocol.py       # Gamma shell 帧 + 消息 ID + 读写帮助
│  ├─ playerdb.py       # CPlayerDB 9668B 区块构造 + zlib 初始同步 + 全解锁
│  ├─ asset_ids.py      # 从包内配置提取的资产 ID（音乐/皮肤/碎片…）
│  ├─ responses.py      # 登录后各 W2C 应答构造（含组队）
│  ├─ world_server.py   # World 主服务器
│  ├─ version_server.py # 版本服 / 静态资源服（version.inf + serverlist + APK）
│  └─ selftest.py       # 端到端握手自测
└─ readme.md
```

## 运行

```bash
# 自测（不需要网络）
python -m server.selftest

# World 主服务器（默认 0.0.0.0:15062）
python -m server.world_server --host 0.0.0.0 --port 15062

# 版本服（默认 18080；public-host 为模拟器访问本机的地址）
python -m server.version_server --port 18080 --public-host 10.0.2.2 \
    --world-host 10.0.2.2 --world-port 15062
```

## 已实现

* 连接建立后主动下发 Lua `#68 COnWorldConnect`（空公告）。
* 收到 Lua `#0 CValidateClient` → 回 Native `#0 CW2C_ValidateResult`
  （serverID / accountID / 服务器毫秒时间 / zlib 压缩的 18 个 CPlayerDB 区块）。
* 周期性下发 Native `#76 CW2C_SyncServerTime`（默认 5s）。
* Gamma 心跳 `0xFE` → `0xFF`。
* 登录后应答（`server/responses.py`）：
  * `#41` → `#48 CAnswerGetAllRecordNew`（9 条记录 + 5 个时长，全 0）
  * `#37` → `#40 CAnswerQueryPlayerBaseData`
  * `#49` → `#52 CAnswerRainbowGold`
  * `#57` → `#58 CAnswerCheckEnterRoom`
  * `#69` → `#69 CAnswerDeclaration`（空声明）
  * `#70` → `#70 CAnswerSignInActivityState` + `#71 CAnswerRollActivityState`
* 组队 / 匹配：
  * `#8 CreateTeam` / `#9 JoinTeam` → `#5 CTeamResult` + `#6 CSyncTeamInfo`
  * `#21 LeaveTeam` → `#5 CTeamResult`
  * `#19 StartMatchTeam` → `#17 CAnswerStartMatchTeam`
  * `#20 StopMatchTeam` → `#18 CAnswerStopMatchTeam`
  * `#25 JoinGame` → `#26 CAnswerJoinGame`
* **临时全解锁存档**（`make_rich_character`，用于测试资产应用）：
  货币 99999、全部音乐/皮肤/表情/提示器/碎片/技能；并写 `CFirstEvent` 位掩码
  `bit1 PlayGame | bit2 GetLimitModeOpenPrize（宝箱）| bit3 GetTeamModeOpenPrize（技能/赛事, CouldUseSkill）`。
  ID 来自 `server/asset_ids.py`（由 `_agent-sandbox/gx_dump` 的配置提取）。
* 应用/保存类 C2W（服务端改内存存档并回 `#1 CNotifyPropertyChanged`）：
  * `#6 UsingSkin` → 改 CurEquipID（普通皮肤应用 ✅）
  * `#81 AlterSignature` → 改 Signature（签名保存 ✅）
  * `#2 Rename` → `#16` + 改昵称
  * `#22 ChangeHeadIcon` → `#19` + 改头像
  * `#80 AlterPlayerInfo` → 改性别/年龄/星座/地区
  * `#44 UseRhythmNoticeBar` / `#46 UseBattleFace` → 改当前提示器 / 表情使用位
  * `#75 AlterFirstEvent` → 置 FirstEvent 位
  * `#5 BuySkin` → `#42` + 加入 HaveEquip；`#56 Fusion` → `#56`

实测：
* 改 directory.xml 的 DataPath → **无需 hosts** 即可走通版本检查/登录。
* 登录后大厅货币 99999、音乐/皮肤全部解锁并可装备。
* **技能页 / 宝箱页已解锁打开**（FirstEvent bit3/bit2 生效）；「自嗨」直接进入对战场景。
* 点「团队」→ 组队界面（队伍码=1）→「开始游戏」→ 匹配中。
* `C2W #60` = 新手引导步骤日志（非存档上报）；`C2W #75` = AlterFirstEvent。
* **排行榜**：登录时主动下发 Social `#3001 CNotifyFriendInitData`（空好友）→ 客户端
  dispatch `SocialLoginSucc` → 创建排行榜窗口并查询 `#2000`；服务端应答
  `#2000/#2001/#2002`。实测排行榜可正常打开列出。
* 技能真正解锁（`#73` 置 State=2）；`#56 Fusion` 把合成皮肤写入 HaveEquip；
  自定义头像 `#17` 上传暂存 + `#15` 成功、`#31→#34`（显示依赖 ImgCDN，待做）。

实测：改包客户端 + 版本服 + 本服务端 → **成功进入游戏大厅主界面**。

## 待办

* **Field（实时对战）服务器**：匹配成功后 World 会下发 `#4 CFieldInfo`（地址/端口/checkkey），
  客户端转连 Field，走 KCP + 1 字节小包头 —— 下一大块逆向。
* 匹配成功后的 `#5 CTeamResult`(type 相关) / `#6` / `#26` 细化。
* 社交（3000+）、排行榜（2000+，如 `#2002`）、`#10 SetMusic`。
* `#60`（未知 C2W，52B）。
* 客户端上报存档的 C2W 包体（`RegistCommitData`/`CommitCharData`）。

## 让客户端连上本地服务端

1. 运行 `world_server` 与 `version_server`。
2. 让客户端拿到 serverlist：
   * **推荐（无需版本服）**：改包内 `assets/etc/client_config.xml`，加
     `<ServerList File="http://<主机>:18080/fsj_serverlist.txt"/>`
     （native `GetServerListPath` 的本地回退项，见 `world-protocol.md` §4/版本文档 §6）；
   * 或把客户端默认版本服域名解析到本机，由 `version_server` 的 `[ServerList]` 下发。
3. 因改了包体，需重签名 / 改包名共存（可用 MT 管理器 MCP 完成编辑与构建）。
