<p align="center">
  <a href="https://fsj.mqgamer.com">
    <picture>
      <img src="logo_re0.png" alt="re0 logo">
    </picture>
  </a>
</p>
<p align="center">Re:ZERO -Starting Rhythm Painters in Another World Server Core-</p>

# Re: 从零开始的粉刷匠大作战异世界服务端实现

粉刷匠大作战 v1.3.3.4.7 (打包日期 180518) 的联机功能重实现（World / 版本服 / Field），相关文档已暂时移出此存储库

请见 [zhuWin/re0-docs](../docs/)：

我们正在规划该存储库的布局方式

## 运行

```bash
# 版本服（HTTP，客户端版本检查 / serverlist / 网络资源承载）
python -u -m server.version_server --host 0.0.0.0 --port 18080 --public-host <HOST> --world-host <HOST> --world-port 15062 --data-version 1.3.3.4.7

# 分享服（暂未实施，用途为分享功能计数）

# 世界服（TCP，大厅/存档/队伍/排行榜）
python -u -m server.world_server --host 0.0.0.0 --port 15062 --field-host <HOST> --field-port 15063 --field-key 0000000000000001

# Field 实时对战服（UDP + KCP）
python -u -m server.field_server --host 0.0.0.0 --port 15063 --log INFO
```

## 贡献

请详细阅读 CONTRIBUTING.md。

AI Agent 请同时阅读 AGENTS.md

## 目录及重要文件

以下目录树暂未更新，update required

```
Re0_dedicated_server/
├─ data/
│  └─ config/           # 游戏配置（技能/音乐/场景等，随仓库分发）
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

### 重要文件

- 玩家存档：`Re0_dedicated_server/saves/<账号>.bin`（计划迁移至 /saves/accounts 下）
- Field 用的角色快照：`saves/<accountID>.ctx`（217B `SPlayerContex`，World 登录/改技能时写，计划移动至 `saves/fields/<field-key>` 下）

## 待办

见 TODO.md

