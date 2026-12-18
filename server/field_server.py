"""
Rhythm Painters: Startfield
节奏粉匠：初始地 概念测试

粉刷匠大作战 Field（实时对战）服务器 —— UDP + KCP。

传输：UDP 数据报 = 2 字节传输头 `[ (kcp_len>>8)+4 , kcp_len&0xFF ]` + KCP 段（见 sub_32A1E0）。
KCP 段由 server/kcp.py 处理。

协议见 docs/field-protocol.md：
  C2F #9 CheckConnect -> F2C #18 CheckConnectReply
  C2F #0 QueryJoinRoom(account, key, enableAI, headIcon) -> native F2C #1 AnswerJoinRoomSucceed

用法：
    python -m server.field_server --host 0.0.0.0 --port 15063
"""
from __future__ import annotations
import argparse
import logging
import os
import random
import struct
import time
from pathlib import Path

from .kcp import Kcp
from .logging_setup import setup_logging
from .responses import (build_answer_join_room_succeed, build_notify_player_create,
                        build_line_sync, LINE_SYNC_ID,
                        build_clear_manor,
                        build_notify_observed_player, build_notify_player_data,
                        build_notify_sys_score, build_notify_create_golds,
                        build_notify_set_rhythm_value, build_notify_manor_create,
                        build_notify_player_kill,
                        build_item_entry,
                        build_notify_player_move_to, build_notify_player_stop, SPC_SIZE,
                        SPC_TEAM_ID,
                        build_notify_field_kick,
                        build_notify_player_destroy,
                        build_notify_team_out, build_notify_property_change,
                        build_notify_collide_drop_out, build_notify_collide_exp_unit,
                        build_notify_cooldown_done, build_notify_use_skill,
                        build_notify_exp_manor_create)

# 是否发 #22 CF2C_NotifyObservedPlayer。发了镜头才跟随本机（角色可见），但会打开“观战”UI。
SEND_OBSERVED = False

# 方案 B：客户端已打补丁（CPlayerClient::OnSetPosition 走本地基类），圈地/填充由客户端本地完成。
# 因此服务端**不再下发 #17 填充**（否则双重填充）；服务端仍跟踪轨迹用于分数/击杀。
SEND_MANOR_FILL = False

# ★方案C（领地根治）：领地格增减由**客户端上报**（libShellClient 补丁：`CManor::OnAddUnit/OnRemoveUnit`
#   → `C2F #12` 批量上报），服务端 `TERRITORY` 完全以此为准。
#   置 True 后服务端自算领地（`advance`/`_fill_enclosed`）**不再写入 TERRITORY**，
#   从根上消除"单格宽幽灵长条/斜角走位"导致的远程吃水晶、幻影灭队等偏差。
CLIENT_AUTHORITATIVE = True

log = logging.getLogger("field")

# 游戏配置目录：<re0 根>/data/config（随仓库分发；不再依赖开发机的
# _agent-sandbox/gx_dump 或 ResDump 目录）
RE0_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = RE0_ROOT / "data" / "config"

# 团队房：场景 1920×1920 像素，网格 = 1920/16 = 120×120（见 g_GetSceneNodeTotal）
MANOR_W = 120
MANOR_H = 120
MANOR_FILL_MAX = 4096     # 单次闭环最多处理的格数
FILL_CAP = 600            # 单次闭环超过此格数视为"边界圈场"异常，放弃（服务端仅用于分数）
MATCH_LIMIT_MS = 300000   # 对局时长（scene roomType 2 的 nLimitTime=300000ms）；到点 → 结算(类型0)
FINISH_GRACE_MS = 1600    # 结算宽限：收到结束信号后等这么久，让客户端最后一批 C2F #12 领地格送达（防"最后一圈"漏结算）
DEATH_CLEAR_MS = 700      # 死亡后多久补发 #3(killerID=0)：Die 动画放完再清尸体/轨迹/领地（2026-10-09）
COLLIDE_MOVE_WINDOW_MS = 1200  # ★对撞窗口（2026-10-10）：对方超过这段时间没有**位移上报** → 视为静止，
                               #   "走过/穿过站着不动的对方"不判对撞（用户实测口径：与经过 AI 表现一致）；
                               #   只有双方都在移动中的相遇/对穿才双方同死。
# 三色队伍：颜色 1/3/7（scene_list.xml <colors>）；出生点取 mapID=1 的像素坐标/16
TEAM_COLORS = [1, 3, 7]
TEAM_SPAWNS = [(60, 100), (20, 55), (100, 55)]   # (960,1600),(320,880),(1600,880) /16
LOCAL_MARK = ((0 & 0x0F) << 4) | (TEAM_COLORS[0] & 0x0F)   # 本机（队伍0/manorIndex 0）TERRITORY mark

# ---- 经验地块（config/constant.txt: ExpManorCount/ExpManorGainExp/ExpManorSpace/PickExpRange）----
EXP_MANOR_COUNT = 60        # 经验地块（水晶）数量
EXP_MANOR_GAIN = 100        # 每个增加的经验
EXP_MANOR_SPACE = 3         # 水晶间距（格）
PICK_EXP_RANGE = 3          # 拾取范围（格）
EXP_UNIT_ID_BASE = 1000     # 服务端自己指定的 unit objectID 基
# config/explevel.txt 的 wholeExp（累计经验 → 等级）：
EXP_LEVELS = (0, 200, 600, 1200, 2000, 3000, 4200, 5600, 7200, 9000)
# constant.txt Rebirth = 3000：死亡后重生倒计时（ms）
REBIRTH_MS = 3000
DEATH_EXP_KEEP = 70          # ★死亡保留的经验百分比（掉 100-x %）：2026-10-10 用户口径"掉部分经验+降级"；可调
# 队伍与成员命名（A=我们，B/C=对手；每队 2 人）：TEAM_NAMES[team][member]
TEAM_NAMES = (("A1", "A2"), ("B1", "B2"), ("C1", "C2"))
# team -> 成员 objectID（我们的 1 是真人，A2=4；B1=2,B2=5；C1=3,C2=6）
TEAM_MEMBER_OIDS = ((1, 4), (2, 5), (3, 6))
ENEMY_TEAMS = (1, 2)

# ---- 死亡掉落（逆向对照 libShellClient，2026-10-08）----
# CPlayer::KilledByPlayer → CGameScene::DropOut(pos, level, extra)：
# count = clamp(rand(dropitemmin[level], dropitemmax[level]) + extra, ≤30)。
# #8 载荷里的 ids 数组 = **对象ID**（服务端指定；客户端 GetCharacterByID 按它查找 → #9 用它拾取）。
# 模型由客户端按房型自选（团队房 GetRoomType()!=0 → SItemContext[0]=15 经验盒；通房 → 0）——原版怪癖。
DROP_RANGE = ((2, 4), (3, 5), (4, 6), (5, 7), (6, 8), (7, 9), (8, 10), (9, 11), (10, 12), (11, 13))  # explevel.txt dropitemmin/max
DROP_MAX = 30                     # 原版封顶（v11>=30 → 30）
DROP_ID_BASE = 2000               # 掉落物 objectID 基（避开玩家 1..6、外围道具 100..、经验水晶 1000..1059）
DROP_PICK_RANGE = 4               # constant.txt PickRange=4（道具拾取范围，格）
DROP_CAP = 120                    # 场上掉落物数量上限（保护）


def exp_to_level(exp: int) -> int:
    """累计经验 → 对局内等级（explevel.txt 的 wholeExp 阈值，1..10）。"""
    lvl = 1
    for i, th in enumerate(EXP_LEVELS, start=1):
        if exp >= th:
            lvl = i
    return lvl


def build_exp_units():
    """按 EXP_MANOR_SPACE 铺经验水晶（返回 [(id, cx, cy), ...]）。"""
    step = max(8, (MANOR_W - 20) // max(1, int(EXP_MANOR_COUNT ** 0.5)))
    units = []
    uid = EXP_UNIT_ID_BASE
    cy = 12
    while cy < MANOR_H - 12 and len(units) < EXP_MANOR_COUNT:
        cx = 12
        while cx < MANOR_W - 12 and len(units) < EXP_MANOR_COUNT:
            units.append((uid, cx, cy))
            uid += 1
            cx += step
        cy += step
    return units


# ---- 计分（复刻原版 CPlayer 逻辑；表来自 APK assets/config 归档里的 prize.txt）----
# CPlayer::NotifyRhythm：val==Fault(3) → 连击清零，否则连击+1；每次判定 ComboScore += GetRatioByCount(combo)
# prize.txt 行 6..9： combo (10,40]->3, (40,70]->5, (70,100]->7, (>100]->9；<=10 -> 0
COMBO_SCORE_TABLE = ((10, 0), (40, 3), (70, 5), (100, 7))
COMBO_SCORE_MAX = 9
# CPlayer::KilledByPlayer：KillScore += CPrizeConfig::GetPrize(4) = prize.txt 行4 "BitAim_Count" = 400
KILL_PRIZE = 400
FAULT_VALUATION = 3             # prize.txt 行3 "Fault_Area"：失误（重置连击）


def ratio_by_count(combo: int) -> int:
    """CPrizeConfig::GetRatioByCount(combo)：该连击数下每次节奏判定加的连击分。"""
    for hi, val in COMBO_SCORE_TABLE:
        if combo <= hi:
            return val
    return COMBO_SCORE_MAX



def _manor_color(manor_index: int) -> int:
    """该坑位的**颜色索引**（客户端 `#1` 条目与所有 `#17` 都必须取这里 → 同源）。

    ★2026-10-11（用户实测"第二位进局玩家初始领地颜色错 / 颜色相近的领地"）：
    **限时赛(FFA) 要一人一色**，只有**团战**才"同队同色"。旧实现无条件走 `SLOT_TEAM` 映射 →
    FFA 里 index≥3 的坑位颜色**重复**（第 2 人拿到的是队色而非自己的颜色）。
    """
    try:
        if MATCH.mode == MODE_TEAM:
            return TEAM_COLORS[SLOT_TEAM.get(manor_index + 1, manor_index)] & 0xFF
        return TEAM_COLORS[manor_index % len(TEAM_COLORS)] & 0xFF
    except Exception:
        try:
            return TEAM_COLORS[manor_index % len(TEAM_COLORS)] & 0xFF
        except Exception:
            return 1


def build_manor_entries():
    """`#1` 的 manor 条目段（客户端 `0x389142` 解析，共 manor_count 条；**每条固定 7 字节**）。

    ⚠️ 真实布局（IDA `0x388C4C`，2026-10-11）：条目 = **`[u32 manorID][u8 color]`** +（其后客户端还会读
      `u8 nPlayers` 与"玩家记录段（1B+4B+4B+217B ctx…，含线数据）"，**服务端从不发** → 客户端越界读、
      靠流尾零填充侥幸不炸）。**格子不由本段给出**：客户端按**条目序号**从 RLE 网格（高 nibble = manor 索引）挑格子建 unit。
      ⇒ ① `manorID` 必须是**活旗 id**（否则与网格 nibble 分叉 → "幽灵旗"：有格子但玩家没绑 → 死亡不消失/划不出线）；
        ② 第 5 字节 = **颜色**（客户端唯一取色处，绝不能填 0 —— 曾误当 hasLine 填 0 → 入局全变 palette[0] 的"错误红色"）。
    ⚠️ 整条 `#1` payload 必须 **≤1023B**（shell 帧 `sizeHi≤3`）→ 本函数**保持每条 7 字节**（不追加线格）。
    """
    entries = bytearray()
    for idx, _ in enumerate(TEAM_SPAWNS):
        # ★manorID 必须是**活旗 id**（`manor_id_of` = `MATCH.manor_live` 里的 per-life id，缺省 = 索引+1）。
        #   原因（IDA 铁证，2026-10-11）：客户端用**条目里的 manorID 建旗**，而格子是按**条目序号**（网格高 nibble）归属的；
        #   若这里写死 `idx+1`（基 id），换旗后与活旗 id（11+）分叉 → 客户端建出"有格子但玩家未绑定"的**幽灵旗**
        #   （颜色可能对，但**死亡不消失、也划不出线** —— 用户 2026-10-11 实测现象）。
        entries += (manor_id_of(idx) & 0xFFFFFFFF).to_bytes(4, "little")   # u32 manorID（★活旗 id）
        entries += bytes([_manor_color(idx)])         # ★u8 color（客户端**唯一**取色处；不可为 0/错值）
        entries += bytes([0, 0])                      # 其余 2 字节（客户端不读；保持每条 7B 不变）
    return bytes(entries)


def build_initial_manors(half: "int | None" = None):
    """返回 (grid, manor_entries)。grid 每格 = (manorIndex<<4)|color，0xFF=空。

    `half` 缺省用当前模式的 `TEAM_HALF`（团队=6→13×13 队领地；限时/FFA=2→每人 5×5）。
    （**仅供自测/兼容**；正式流程不再预建 —— 见 `territory_reset` 注释。）
    """
    if half is None:
        half = TEAM_HALF
    grid = bytearray([0xFF]) * (MANOR_W * MANOR_H)
    for idx, (cx, cy) in enumerate(TEAM_SPAWNS):
        color = TEAM_COLORS[idx]
        for y in range(max(0, cy - half), min(MANOR_H, cy + half + 1)):
            base = y * MANOR_W
            for x in range(max(0, cx - half), min(MANOR_W, cx + half + 1)):
                grid[base + x] = ((idx & 0x0F) << 4) | (color & 0x0F)
    return bytes(grid), build_manor_entries()


MANOR_GRID = bytes([0xFF]) * (MANOR_W * MANOR_H)


def build_outer_items():
    """map.txt 的外围 barrier：经 AnswerJoinRoom 道具段下发（与 CreateMapItem 同走 CreateItem）。
    SItemContext 需要带区域矩形(nX1,nY1,nX2,nY2)+flag，CreateMapItem 里：
      ctx[0:2]=nModID, ctx[4:20]=SBarrierInfo+8..(+4 个 int), ctx[21]=flag(nTongxing|nQuandi<<1)
      位置 = GetLogicCenterOnPixel(nX3,nY3) = (nX3*16+8, nY3*16+8)
    """
    # mapID1 的 5 行：(nAreaTpye,nAreaParam,x1,y1,x2,y2,mod,x3,y3,tong,quan)
    rows = [
        (0, 0, 1, 0, 2, 1, 6, 1, 0, 0, 0),
        (0, 0, 0, 0, 1, 1, 4, 0, 0, 0, 0),
        (0, 0, 0, 119, 1, 120, 7, 0, 119, 0, 0),
        (0, 0, 119, 119, 120, 120, 8, 119, 119, 0, 0),
        (0, 0, 119, 0, 120, 1, 9, 119, 0, 0, 0),
    ]
    entries = bytearray()
    oid = 100
    for (_tp, _pp, x1, y1, x2, y2, mod, x3, y3, tong, quan) in rows:
        ctx = bytearray(24)
        ctx[0:2] = (mod & 0xFFFF).to_bytes(2, "little")
        ctx[4:8] = int(x1).to_bytes(4, "little", signed=True)
        ctx[8:12] = int(y1).to_bytes(4, "little", signed=True)
        ctx[12:16] = int(x2).to_bytes(4, "little", signed=True)
        ctx[16:20] = int(y2).to_bytes(4, "little", signed=True)
        ctx[20] = 2
        ctx[21] = (1 if tong else 0) | (2 if quan else 0)
        entries += build_item_entry(oid, x3 * 16 + 8, y3 * 16 + 8, bytes(ctx))
        oid += 1
    return bytes(entries), len(rows)

# ---------------- 对局（Match）状态（2026-10-08 收拢，为多端/多模式铺路） ----------------
# 现阶段服务端同时只维护一场 MATCH；状态（领地/AI/掉落/水晶/真人名单）都收在这里。
# 0xFF=空，否则 (manorIndex<<4)|color
TEAM_HALF = 6
# 坑位表：objectID -> team / 队内序号（1/4=A1/A2、2/5=B1/B2、3/6=C1/C2）
SLOT_TEAM = {1: 0, 2: 1, 3: 2, 4: 0, 5: 1, 6: 2}
SLOT_IDX = {1: 0, 2: 0, 3: 0, 4: 1, 5: 1, 6: 1}
REAL_SLOT_ORDER = (1, 4, 2, 5, 3, 6)   # 真人优先占坑：先同队 A1/A2，再 B、C（两人=队友 A1/A2）
REAL_SLOT_ORDER_SPLIT = (1, 2, 3, 4, 5, 6)   # `--team-split`：一人一队优先（两人=A1 vs B1，**便于测真人互杀**）
TEAM_SPLIT = False                     # 由 `--team-split` 或环境变量 `RE0_TEAM_SPLIT` 打开（2026-10-09）


def _real_slot_order():
    """当前真人占坑顺序：默认同队优先；开 team-split 后一人一队优先。"""
    return REAL_SLOT_ORDER_SPLIT if TEAM_SPLIT else REAL_SLOT_ORDER


AI_SLOTS = (4, 5, 6)             # 未被 REAL_SLOT_ORDER 占用、放占位 AI 的坑位


# ============================================================================
# 模式（2026-10-10）：0=团队战（3 队 × 2，nRoomType=2）；1=限时赛 / FFA（nRoomType=1）
#   `saves/field_mode.json`（World 在开局时写）→ `_apply_mode()` 重绑下面这些全局表 + 时长 + 队伍集合。
#   限时赛参数取自 `config/scene_list.xml` 的 nRoomType='1'（bServer=1）。
# ============================================================================
MODE_TEAM = 0
MODE_LIMIT = 1
LIMIT_MAX = 10            # nMaxCount：本场最多人数（真人+AI）
LIMIT_AI_MAX = 9          # nLimitAi：AI 弥补空位上限
LIMIT_MS = 240000         # nLimitTime：限时赛倒计时
LIMIT_ADD_AI_MS = 15000   # nAddAiInterval：AI 添加间隔
# aiconfig 时间线：(t_ms, {AI id: 数量})——取"最后一个 t<=elapsed"的条目为目标构成
LIMIT_AI_TIMELINE = (
    (0, {11: 3}),
    (15000, {25: 1}),
    (30000, {25: 2, 35: 1}),
    (45000, {11: 4, 25: 3, 35: 1}),
    (60000, {11: 4, 25: 3, 35: 2}),
)
# 颜色：`config/colourtable.txt` 的 nID（0..9，共 10 种）；限时赛每人一色（**不先用团战 1/3/7**，避免和团战混淆）
LIMIT_COLORS = (2, 5, 8, 4, 6, 9, 0, 1, 3, 7)
# 出生点（格，120×120 内；彼此间隔 ≥13 保证 13×13 初始领地不重叠）
LIMIT_SPAWNS = ((15, 15), (60, 15), (105, 15), (15, 60), (60, 60),
                (105, 60), (15, 105), (60, 105), (105, 105), (60, 45))
# 限时赛真人占坑顺序 = 1..10（先来先占）


_PROC_START_S = __import__("time").time()   # ★本进程启动时刻（load_field_mode 用它判断"文件是否来自上一次运行"）


def load_field_mode() -> int:
    """读 World 写的本局模式（`saves/field_mode.json`）→ 0/1（缺失 → 团队）。

    ★2026-10-10：**不再按 60s 过期**。World 每次开局都会写（团战 0 / 限时 1），所以文件总反映"最近一次
    请求的模式"；早期"过期回退团队"会导致**Field 重启后客户端重连进错模式**（限时局被当成团战）。
    ★2026-10-11：**"重启默认限时"改在真正启动时把文件写成限时**（见文件末尾 `__main__` 处）——
      不在本函数里判断，避免影响自测（测试进程不应被"启动默认"改写行为）。
    """
    import json
    try:
        d = json.loads((SAVE_DIR / "field_mode.json").read_text("utf-8"))
    except (OSError, ValueError):
        return MODE_TEAM
    return MODE_LIMIT if int(d.get("mode", 0)) == MODE_LIMIT else MODE_TEAM


def _apply_mode(mode: int):
    """按模式重绑全局表（团队=3 队×2；限时=10 人各自一方）+ 时长。"""
    global TEAM_COLORS, TEAM_SPAWNS, TEAM_MEMBER_OIDS, TEAM_NAMES
    global SLOT_TEAM, SLOT_IDX, REAL_SLOT_ORDER, REAL_SLOT_ORDER_SPLIT, AI_SLOTS, MATCH_LIMIT_MS, ENEMY_TEAMS
    global TEAM_HALF
    MATCH.mode = mode
    if mode == MODE_LIMIT:
        TEAM_HALF = 2                       # ★FFA：每人 **5×5** 初始领地（solo 口径，用户确认；团战是 13×13 队领地）
        TEAM_COLORS = list(LIMIT_COLORS[:LIMIT_MAX])
        TEAM_SPAWNS = [tuple(_s) for _s in LIMIT_SPAWNS[:LIMIT_MAX]]
        TEAM_MEMBER_OIDS = tuple((i,) for i in range(1, LIMIT_MAX + 1))     # 每人=一支"队"
        TEAM_NAMES = tuple((f"AI{i}",) for i in range(1, LIMIT_MAX + 1))
        SLOT_TEAM = {i: i - 1 for i in range(1, LIMIT_MAX + 1)}
        SLOT_IDX = {i: 0 for i in range(1, LIMIT_MAX + 1)}
        REAL_SLOT_ORDER = tuple(range(1, LIMIT_MAX + 1))
        REAL_SLOT_ORDER_SPLIT = tuple(range(1, LIMIT_MAX + 1))
        AI_SLOTS = tuple(range(1, LIMIT_MAX + 1))
        MATCH_LIMIT_MS = LIMIT_MS
        ENEMY_TEAMS = tuple(range(LIMIT_MAX))
    else:
        TEAM_HALF = 6
        TEAM_COLORS = [1, 3, 7]
        TEAM_SPAWNS = [(60, 100), (20, 55), (100, 55)]
        TEAM_MEMBER_OIDS = ((1, 4), (2, 5), (3, 6))
        TEAM_NAMES = (("A1", "A2"), ("B1", "B2"), ("C1", "C2"))
        SLOT_TEAM = {1: 0, 2: 1, 3: 2, 4: 0, 5: 1, 6: 2}
        SLOT_IDX = {1: 0, 2: 0, 3: 0, 4: 1, 5: 1, 6: 1}
        REAL_SLOT_ORDER = (1, 4, 2, 5, 3, 6)
        REAL_SLOT_ORDER_SPLIT = (1, 2, 3, 4, 5, 6)
        AI_SLOTS = (4, 5, 6)
        MATCH_LIMIT_MS = 300000
        ENEMY_TEAMS = (1, 2)


def load_match_roster():
    """读 World 预写的名单（`saves/match_roster.json`，60s 内有效）→ `{Field坑位oid: 账号}`。

    World 在**预备窗**结束时写名单并同时下发 `#4`；Field 在新一局开局时读一次 → 按名单分配坑位
    （不再"后加入顶替/空洞"，两客户端同时进场的进度也一致）。旧文件名不存在/过期 → 返回 {}（回退旧逻辑）。
    ⚠️ 名单里存的是 World 的 `account_id`（数字账号=SDK 账号本身），与 `C2F #0` 里的 account 一致。
    """
    import json
    p = SAVE_DIR / "match_roster.json"
    try:
        d = json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if epoch_ms() - int(d.get("ts", 0)) > 60000:
        return {}
    out = {}
    for k, v in (d.get("slots") or {}).items():
        try:
            out[int(k)] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def write_field_state():
    """把 Field 当前对局状态落盘（`saves/field_state.json`），供 **World** 判断"还有没有空位"。

    2026-10-09：World 在预备窗结束时读它；`busy=True` → 本批客户端直接用 **World `CNotifyKick(43)`**
    拒绝（MessageBox 呈现），而不再下发 `#4`（否则客户端会连到 Field 才被 `#10` **气泡**拒——
    呈现方式不对，且此时 Field 的 roster 早已是上一批的）。已在局账号重连 → 由 `MATCH.account_slot` 放行。
    """
    import json
    active = [s.account for s in MATCH.reals.values() if s.joined and not s.finished]
    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        SAVE_DIR.joinpath("field_state.json").write_text(
            json.dumps({"ts": epoch_ms(), "busy": bool(active), "accounts": active}), "utf-8")
    except OSError:
        pass


def _maybe_close_match():
    """★一场打完/无人在场 → **关闭本局**（清 `reals`/托管/`teams_out`/`started`），让下一位进入者开**新局**。

    ⚠️ 起因（2026-10-10）：**断线"托管"**会把掉线真人留在 `MATCH.reals`（其 `finished` 仍为 False），
    于是有新人进来时 `new_match` 会被判成"旧局续" → `MATCH.join_ms` 陈旧 → **倒计时 0 → 立即结算 → 反复循环**。
    这里：**当没有任何"已加入且未结算"的在场会话**时复位本局。
    ★2026-10-10 四测补：**"坑位已出局"的会话也不算活跃**——否则"出局后客户端断开（`_finish_commit` 没跑成）"
    会让本局**永远关不掉** → 下一局被判成"旧局续" → 复用未清场的 Field（旧领地/计分/AI 残留）。
    """
    _live = [s for s in SESSIONS.values()
             if s.joined and not s.finished
             and SLOT_TEAM.get(s.object_id) not in MATCH.teams_out]
    if _live:
        return
    if not MATCH.started and not MATCH.reals:
        return
    log.info("MATCH CLOSED: 无未结算在场会话 → 复位（reals=%s trusteeship=%s teams_out=%s）",
             sorted(MATCH.reals), sorted(MATCH.trusteeship), sorted(MATCH.teams_out))
    MATCH.reals.clear()
    MATCH.trusteeship.clear()
    MATCH.teams_out.clear()          # ★本局结束 → 出局名单也清（否则"出局拒绝重进"会误挡新一局的正常入场）
    MATCH.started = False


class Match:
    """一场对局。现阶段只维护一场（MATCH），但状态已全部收拢，便于将来多场/多模式/多真人。"""

    def __init__(self):
        self.territory = bytearray([0xFF]) * (MANOR_W * MANOR_H)
        self.territory_owner = bytearray([0xFF]) * (MANOR_W * MANOR_H)   # ★格→成员oid（成员领地分；2026-10-08 第7轮）
        self.ai_dead: set[int] = set()
        self.ai_dead_until: dict[int, int] = {}     # AI 死亡→重生时刻（Match 级；多客户端去重用）
        self.ai_pos: dict[int, tuple[int, int]] = {}
        self.drops: dict[int, tuple[int, int]] = {}
        self.drop_id_next = [DROP_ID_BASE]
        self.exp_units: dict[int, tuple[int, int]] = {}
        self.reals: dict[int, "FieldSession"] = {}   # objectID -> 真人会话
        self.roster: dict[int, int] = {}             # ★World 预备窗名单 {Field坑位oid: 账号}（2026-10-09）
        self.account_slot: dict[int, int] = {}       # ★本局 账号→坑位（重连复用；2026-10-09）
        self.teams_out: set[int] = set()             # ★Match 级出局队伍（唯一权威；2026-10-08 第7轮）
        self.trusteeship: set[int] = set()           # ★断线托管坑位（掉线真人保留角色、不 AI 顶替；2026-10-10）
        self.pending_broadcasts: list = []           # ★延迟广播 [(due_ms, payload)]（死亡后清尸体/轨迹；2026-10-09）
        self.mode = MODE_TEAM                        # ★本局模式（0=团队 1=限时/FFA；2026-10-10）
        self.ai_spawned: dict[int, int] = {}         # ★限时赛：已生成的 AI {坑位oid: aiconfig id}
        self.ai_seq: dict[int, int] = {}             # ★限时赛：AI 名字序号 {坑位oid: 本局第几个生成}
        self.ai_next_seq = 0
        self.manor_live: dict[int, int] = {}         # ★manor 索引 → 当前**客户端 manorID**（manorID-per-life；2026-10-10）
        self.manor_ids_used: set[int] = set()        # ★本局已用过的 manorID（不复用被删旗的 id）
        self.started = False
        self.join_ms = 0


MATCH = Match()
# 兼容旧引用（dict/set 是同一对象；territory 在 reset 时重新绑定到模块全局）
TERRITORY = MATCH.territory
TERRITORY_OWNER = MATCH.territory_owner
AI_DEAD = MATCH.ai_dead
AI_POS = MATCH.ai_pos
DROPS = MATCH.drops
DROP_ID_NEXT = MATCH.drop_id_next


def territory_reset():
    global TERRITORY, TERRITORY_OWNER
    _apply_mode(load_field_mode())          # ★本局模式（World 写的 field_mode.json；60s 内有效；2026-10-10）
    MATCH.ai_spawned.clear()
    MATCH.ai_seq.clear()
    MATCH.ai_next_seq = 0
    MATCH.manor_live.clear()
    MATCH.manor_ids_used.clear()
    MATCH.territory = bytearray([0xFF]) * (MANOR_W * MANOR_H)
    TERRITORY = MATCH.territory
    MATCH.territory_owner = bytearray([0xFF]) * (MANOR_W * MANOR_H)
    TERRITORY_OWNER = MATCH.territory_owner
    AI_DEAD.clear()
    MATCH.ai_dead_until.clear()
    AI_POS.clear()
    DROPS.clear()
    DROP_ID_NEXT[0] = DROP_ID_BASE
    MATCH.exp_units.clear()
    MATCH.reals.clear()
    MATCH.roster.clear()
    MATCH.account_slot.clear()
    MATCH.teams_out.clear()
    MATCH.trusteeship.clear()
    MATCH.pending_broadcasts.clear()
    MATCH.started = True
    MATCH.join_ms = now_ms()
    # ★不再预建各坑位初始领地（2026-10-10 用户口径）：**新玩家（真人/AI）入局/生成时**才创建初始领地
    #   —— 真人：join → `create_initial_territory()`；AI 渐增：`_limit_ai_ramp()`；AI 重生：主循环。
    #   团队战：每队第一人（真人或占位 AI）上场时建 13×13 + `split_team_manor_owners()` 平摊归属。


def ctx_name(ctx: bytes) -> str:
    """从 SPlayerContex 取名字（+195 char[22]）。"""
    try:
        return ctx[195:217].split(b"\x00", 1)[0].decode("utf-8", "replace") or "Painter"
    except Exception:  # noqa: BLE001
        return "Painter"


def broadcast_score():
    """排行榜 F2C #14（Match 级唯一权威）：**每条=一名成员**（objectID=玩家坑位 1..6）。

    客户端 `CWndMainRank2:UpdateRank`：按 `manorID` 把条目分组 → **队伍分 = 成员分之和**；
    "我的积分" = 条目中 `objectID == directorID` 的那条 → 必须传**自己的 objectID**（成员个人分）。
    """
    entries = []
    for oid in sorted(SLOT_TEAM):
        if SLOT_TEAM[oid] in MATCH.teams_out:
            if MATCH.mode == MODE_LIMIT:
                continue              # ★限时赛(含 nRoomType 7 私人限时 / 9 限时赛事)：出局 = 排行榜**除名**（用户口径 2026-10-10）
            entries.append((oid, 0))  # 团队战：出局队排行归 0（保留原行为）
            continue
        sess = MATCH.reals.get(oid)
        if sess is not None and sess.joined:
            area = member_area(oid)
            area += area * sess.magic_score_bonus(1) // 10000
            combo = sess.combo_score + sess.combo_score * sess.magic_score_bonus(2) // 10000
            sc = area + sess.kill_score + combo
        else:
            sc = member_area(oid)          # 占位 AI：只有（初始）领地分
        entries.append((oid, sc))
    for s in list(SESSIONS.values()):
        if s.joined:
            s.send_field(build_notify_sys_score(entries, director_id=s.object_id))


def _member_dead(oid: int) -> bool:
    """Match 级：某坑位成员当前是否处于死亡状态（真人优先——坑位被真人占用时只看该会话）。"""
    s = MATCH.reals.get(oid)
    if s is not None:
        return bool(s.dead)
    return oid in MATCH.ai_dead_until


def eval_teams_out():
    """Match 级出局判定（唯一权威，2026-10-08 第7轮；替换原 per-session teams_out）。

    规则（用户确认）：某队**全员同时处于死亡/重生 CD** → 该队出局（只判一次）。
    - 出局 → 向所有会话广播 F2C #16（Lua: wndOutInfo「出局」横幅）；
    - 只剩一队存活 → 给**所有**会话结算（完胜/失败按各自 self_out）；
    - 己方出局且场上已无其他真人存活 → 立即给该真人结算（否则要空等 AI 互殴到时间到）。
    返回本次新出局的队伍列表。
    """
    if MATCH.mode == MODE_LIMIT:
        # ★限时赛(FFA)：**不判灭队**（死亡→重生，按面积分名次）；但若"**除一队外全部出局**"→ 幸存真人**完胜**结算
        #   （用户口径 2026-10-10：屠全场/其他人都无空地重生时，幸存真人应立即收到"完胜"rank1 结束本局）。
        #   出局 = 重生无空地（真人 `respawn()` / AI 重生循环里入 `MATCH.teams_out`）。
        _alive = []    # 未出局且"有参与者"的队
        _surv = []     # 其中**未处于死亡/重生 CD**（存活）的队
        for _t, _members in enumerate(TEAM_MEMBER_OIDS):
            if _t in MATCH.teams_out or not _members:
                continue
            _oid = _members[0]
            if _oid in MATCH.reals or _oid in MATCH.ai_spawned or _oid in MATCH.ai_dead_until:
                _alive.append(_t)
                if not _member_dead(_oid):
                    _surv.append(_t)
        _win = None
        # ★2026-10-11（用户口径）：规则B 仅"**全场唯一真人**"时有效 —— 该规则原型就是官方速通例
        #   "1 真人 + 3 人机"（两 AI 互撞死、玩家补掉最后一个 AI → 全场除玩家外都在重生 CD → 判玩家胜）。
        #   一旦场上有 ≥2 真人，"其他人只是死亡、几秒后即复活"会被误判为完胜：屠场者收到结算、
        #   其余被杀的真人收不到、还留在局里继续打（用户实测 2026-10-10，9f42e5c 引入）。
        _real_n = sum(1 for _s in MATCH.reals.values() if _s.joined and not _s.finished)
        if len(_alive) == 1 and len(MATCH.teams_out) >= 2:
            _win = _alive[0]                                  # ★规则A：除一队外全部**出局**（无空地重生）
        elif (_real_n == 1 and len(_surv) == 1 and len(_alive) >= 3
              and (len(_alive) - len(_surv)) >= 2):
            _win = _surv[0]                                   # ★规则B（zhuWin）：全场唯一真人 + 除他外全部死亡（同在重生 CD）
        if _win is not None:
            _sess = MATCH.reals.get(TEAM_MEMBER_OIDS[_win][0])
            if _sess is not None and _sess.joined and not _sess.finished:
                log.info("conv=%08x LIMIT 完胜：仅剩 team=%d（真人 oid=%d；出局=%d 死亡数=%d）", _sess.conv,
                         _win, TEAM_MEMBER_OIDS[_win][0], len(MATCH.teams_out), len(_alive) - len(_surv))
                _sess._finish_match(2, self_out=False)   # type2=eSettlementType_OthersDie → 强制 rank 1
        return []
    newly = []
    for team, members in enumerate(TEAM_MEMBER_OIDS):
        if team in MATCH.teams_out:
            continue
        if all(_member_dead(m) for m in members):
            MATCH.teams_out.add(team)
            newly.append(team)
    for team in newly:
        color = TEAM_COLORS[team] if team < len(TEAM_COLORS) else 0
        log.info("TEAM OUT team=%d color=%d (Match-level, teams_out=%s)",
                 team, color, sorted(MATCH.teams_out))
        msg = build_notify_team_out(color)
        for s in list(SESSIONS.values()):
            if s.joined and not s.finished:
                s.send_field(msg)
        # ★出局清地（游戏规则，2026-10-08）：该队领地格全部清空。
        #   客户端侧由上面的 `#3(id,0)` 销毁触发 `DestroyPlayer + CManor::RemovePlayer`（连领地一起清）；
        #   服务端侧在这里同步清 TERRITORY/OWNER（否则领地分、归属、拾取判定还会把出局队的地算进去）。
        for _i in range(len(TERRITORY)):
            _v = TERRITORY[_i]
            if _v != 0xFF and (_v >> 4) == team:
                TERRITORY[_i] = 0xFF
                TERRITORY_OWNER[_i] = 0xFF
        # ★出局队不再重生 → 把其 **AI 成员的"尸体"也销毁**（否则客户端会一直画着"活着的"敌人，
        #   用户实测：铁头灭队后另一客户端看那片区域，AI 好像还活着）。
        for _m in (TEAM_MEMBER_OIDS[team] if team < len(TEAM_MEMBER_OIDS) else ()):
            if _m in MATCH.reals:
                continue                                   # 真人坑位不销毁（有自己的死亡流程）
            _dm = build_notify_player_destroy(_m, 0)
            for s in list(SESSIONS.values()):
                if s.joined and not s.finished:
                    s.send_field(_dm)
        # ★被灭队的真人**立即结算**（出局页）——不必等全场打完（2026-10-09 用户实测：A 队被灭时
        #   A 队真人没收到任何结算）。`_finish_match` 幂等，后面全场结算会提前返回。
        for _m in (TEAM_MEMBER_OIDS[team] if team < len(TEAM_MEMBER_OIDS) else ()):
            _rs = MATCH.reals.get(_m)
            if _rs is not None and _rs.joined and not _rs.finished:
                _rs._finish_match(2, self_out=True)
    if newly:
        alive = [t for t in range(len(TEAM_MEMBER_OIDS)) if t not in MATCH.teams_out]
        for s in list(SESSIONS.values()):
            if not s.joined or s.finished:
                continue
            if len(alive) <= 1:
                s._finish_match(2, self_out=(s.manor_index in MATCH.teams_out))
            elif s.manor_index in MATCH.teams_out:
                others = any(rs.joined and not rs.finished and rs.manor_index not in MATCH.teams_out
                             for rs in MATCH.reals.values() if rs is not s)
                if not others:
                    s._finish_match(2, self_out=True)
    return newly


def check_exp_pickups():
    """经验水晶拾取仲裁（Match 级，2026-10-08 第7轮）：每格只归**距离最近**的可拾取会话。

    动机：同队两人**领地共享** → "圈地覆盖"判定会同真；原来按会话迭代顺序谁先谁得
    → 实测"某个真人把圈地水晶全抢走"。改为统一仲裁：近者优先，同距取 objectID 小者。
    """
    if not MATCH.exp_units:
        return
    for uid, (cx, cy) in list(MATCH.exp_units.items()):
        best, best_p = None, None
        for s in SESSIONS.values():
            if not (s.joined and not s.finished):
                continue
            p = s.exp_unit_claim(cx, cy)
            if p is None:
                continue
            if best_p is None or p < best_p or (p == best_p and s.object_id < best.object_id):
                best, best_p = s, p
        if best is not None:
            del MATCH.exp_units[uid]
            best.take_exp_unit(uid, cx, cy)


def _safe_spawn_cell(team: int):
    """安全重生格（复刻 `Teambattlerebornsaferange`）：队出生点 ±10 内优先**仍属本队**的格，
    其次**空格**，最后退回原始出生点。用于 AI 重生 + 真人 `_safe_spawn`。
    """
    sx, sy = TEAM_SPAWNS[team]
    fallback = None
    for r in range(0, 11):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                x, y = sx + dx, sy + dy
                if not (0 <= x < MANOR_W and 0 <= y < MANOR_H):
                    continue
                v = TERRITORY[y * MANOR_W + x]
                if v != 0xFF and (v >> 4) == team:
                    return (x, y)
                if v == 0xFF and fallback is None:
                    fallback = (x, y)
    return fallback or (sx, sy)


def _manor_of_oid(oid: int):
    """objectID → manor 索引（真人查会话，AI/占位查坑位表；查不到返回 None）。"""
    _s = MATCH.reals.get(oid)
    if _s is not None:
        return _s.manor_index
    return SLOT_TEAM.get(oid)


CLEAR_MANOR_CHUNK = 64      # `#13 ClearManor` 每包格数（≈130B；小包 → 客户端每包活儿小）
CLEAR_MANOR_MAX = 2048      # 单次清除上限（防御：极端大的旗别把客户端打死；超出部分保持幽灵）


def clear_manor_cells(manor_index: int, broadcast: bool = True) -> int:
    """清掉某 manor 在服务端 TERRITORY/OWNER 里的全部格子（死亡=领地消除 / 重生清旧格）。

    ★同时广播 `#13 ClearManor`（re0hook 客户端 handler）：服务端清了 TERRITORY 不代表**客户端**
    也会把格子抹掉 —— IDA 铁证（2026-10-11）：`~CManor` 只清两棵 Rb 树、**从不遍历自身 unit 清格** ⇒
    旗销毁后格子永久残留 = **幽灵领地**。所以这里必须显式让客户端清。
    ⚠️ 必须用**当前的活旗 id**（`manor_id_of`）且在 `manor_live.pop()` **之前**调用 —— 客户端按旗 id 匹配。
    """
    n = 0
    cells = []
    hi = (manor_index & 0x0F) << 4
    for i in range(len(TERRITORY)):
        v = TERRITORY[i]
        if v != 0xFF and (v & 0xF0) == hi:
            TERRITORY[i] = 0xFF
            TERRITORY_OWNER[i] = 0xFF
            cells.append((i % MANOR_W, i // MANOR_W))
            n += 1
    if cells and broadcast:
        # ★按**格坐标** + **目标旗 id** 下发（2026-10-11 定稿）：客户端只清"①id 命中 或 ②已销毁/残留"的格，
        #   其它活旗的格不动（避免把"刚圈好的地"清成空地皮）。分块 ≤255 格/包。
        _mid = manor_id_of(manor_index)          # ★必须在 manor_live.pop() 之前取
        cells = cells[:CLEAR_MANOR_MAX]          # ★上限兜底（防极端大旗把客户端打死）
        _msgs = [build_clear_manor(cells[_k:_k + CLEAR_MANOR_CHUNK], _mid)
                 for _k in range(0, len(cells), CLEAR_MANOR_CHUNK)]
        for _s in list(SESSIONS.values()):
            if _s.joined and not _s.finished:
                _s.outbox.extend(_msgs)
        log.info("-> F2C #13 ClearManor manor=%d cells=%d (msgs=%d, 摊发)", manor_index, n, len(_msgs))
    return n


def _find_free_square(center, half: int, max_r: int = 24):
    """在 center 附近按方环半径递增，找一块整块空（全 0xFF）的 (2*half+1)² 空地；找不到返回 None。"""
    cx, cy = center
    for r in range(0, max_r + 1):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue                          # 只扫第 r 层方环
                x, y = cx + dx, cy + dy
                if x - half < 0 or x + half >= MANOR_W or y - half < 0 or y + half >= MANOR_H:
                    continue
                ok = True
                for yy in range(y - half, y + half + 1):
                    base = yy * MANOR_W
                    for xx in range(x - half, x + half + 1):
                        if TERRITORY[base + xx] != 0xFF:
                            ok = False
                            break
                    if not ok:
                        break
                if ok:
                    return (x, y)
    return None


def broadcast_initial_manor(manor_index: int, spot, half: "int | None" = None, skip=None,
                            manor_id: "int | None" = None):
    """把"某 manor 在 spot 的 (2*half+1)² 初始领地"用**一条 `#17`** 广播给在场会话（`skip` 除外）。"""
    if half is None:
        half = TEAM_HALF
    side = 2 * half + 1
    _mid = int(manor_id) if manor_id is not None else (manor_index + 1)
    _msg = build_notify_manor_create(_mid, spot, _manor_color(manor_index), side, 0)
    for _s in list(SESSIONS.values()):
        if _s is not skip and _s.joined and not _s.finished:
            _s.send_field(_msg)


def _send_manor_player(manor_msg, player_msg, skip=None):
    """★把 `#17`（新旗）与其 `#2`（玩家绑定）放进**同一个 KCP 批**发给各会话（原子）。

    否则两者可能落在**不同批次** → 中间插进一帧"本地圈地" → 客户端 `CManor::AddManorUnit` 的 peer-kill
    分支读到一面**尚无 owner 的旗**（`GetPlayer()` 返回 NULL）→ `[NULL+0x124]` → **fault 0x124**
    （圈全场/重连时实测：t23/t25/t28/t29）。原子同批可让客户端在同一处理轮里"先建旗后绑人"，中间不插帧。
    """
    msgs = [m for m in (manor_msg, player_msg) if m is not None]
    if not msgs:
        return
    for s in list(SESSIONS.values()):
        if s is skip or not s.joined or s.finished:
            continue
        s.send_field_many(msgs)


def team_cell_owner(manor_index: int, x: int, y: int, oid: int) -> int:
    """某格的 **归属成员 oid**（★团队战必须在队员间平分！2026-10-11 用户实测）。

    限时赛（1 人 1 队）→ 恒为 `oid`；
    **团队战**（2 人 1 队）→ 按棋盘格 `((x+y)&1)` 在 `TEAM_MEMBER_OIDS[team]` 两人间平分（与
    `split_team_manor_owners` 同口径）——否则"真人建立/上报、AI 从不上报"会让**真人独吞整队领地分**。
    """
    if MATCH.mode != MODE_TEAM:
        return oid
    try:
        _mem = TEAM_MEMBER_OIDS[manor_index]
    except Exception:
        return oid
    if not _mem:
        return oid
    return _mem[0] if (((x + y) & 1) == 0) else (_mem[1] if len(_mem) > 1 else _mem[0])


def create_initial_territory(manor_index: int, oid: int, center, half: "int | None" = None,
                             extra_recipient=None, broadcast: bool = True,
                             manor_id: "int | None" = None):
    """★重生/补旗（2026-10-10 用户规格）：清该 manor 旧格 → 在 center 附近找空地 → 新建初始领地。

    - 写入 TERRITORY/OWNER；`broadcast=True` 时向所有在场会话广播一条 `#17`（`size_blocks=2*half+1`）；
      `broadcast=False` → 调用方自己挑时机（迟到者要放在本机 `#2` **之后**再广播，见 join 流程）；
    - `manor_id`：客户端 manorID（**manorID-per-life**，见 `alloc_manor_id()`；缺省 = `索引+1` 基 id）；
    - `extra_recipient`：还没置 `joined` 的迟到者本人（join 流程里 `#1` 已发、`joined` 未置）；
    - **没有可用空地 → 返回 None**（调用方按"出局"处理：限时赛出局条件仅有"开局/重生时生成初始领地失败"）。
    """
    if half is None:
        half = TEAM_HALF
    _mid = int(manor_id) if manor_id is not None else (manor_index + 1)
    clear_manor_cells(manor_index)
    spot = _find_free_square(center, half)
    if spot is None:
        return None
    side = 2 * half + 1
    x0, y0 = spot[0] - half, spot[1] - half
    mark = ((manor_index & 0x0F) << 4) | (TEAM_COLORS[manor_index] & 0x0F)
    for yy in range(y0, y0 + side):
        base = yy * MANOR_W
        for xx in range(x0, x0 + side):
            i = base + xx
            TERRITORY[i] = mark
            TERRITORY_OWNER[i] = team_cell_owner(manor_index, xx, yy, oid)
    # 一条 `#17`：`CManor::Init` 以 (x,y) 为中心填 size/16 格见方（side=5 → 5×5）；
    # valuation 填 0（+13，见 responses.build_notify_manor_create 的 IDA 复核注释）。
    if broadcast:
        _msg = build_notify_manor_create(_mid, spot, _manor_color(manor_index), side, 0)
        for _s in list(SESSIONS.values()):
            if not _s.finished and (_s.joined or _s is extra_recipient):
                _s.send_field(_msg)
    log.info("create_initial_territory manor=%d(id=%d) oid=%d at (%d,%d) side=%d broadcast=%s color=%d team_color=%d",
             manor_index, _mid, oid, spot[0], spot[1], side, broadcast,
             _manor_color(manor_index), TEAM_COLORS[manor_index % len(TEAM_COLORS)])
    return spot


def split_team_manor_owners(team: int):
    """团队战：把某队的领地格按"棋盘交替"平摊给两名成员（成员领地分/计分口径，2026-10-08 第7轮）。

    入局建旗（`create_initial_territory`）默认把 owner 全记给首个上场者；第二人入局或占位 AI 建旗后
    调本函数恢复 85/84 平摊。
    """
    _members = TEAM_MEMBER_OIDS[team] if team < len(TEAM_MEMBER_OIDS) else ()
    if len(_members) < 2:
        return
    m_a, m_b = _members[0], _members[1]
    for i2 in range(len(TERRITORY)):
        if TERRITORY[i2] != 0xFF and (TERRITORY[i2] >> 4) == team:
            x2, y2 = i2 % MANOR_W, i2 // MANOR_W
            TERRITORY_OWNER[i2] = m_a if ((x2 + y2) & 1) == 0 else m_b


def broadcast_manor_cells(manor_index: int, skip=None, manor_id: "int | None" = None,
                          only=None) -> int:
    """把某 manor **当前全部领地格**用 `#17` 补发给在场会话（返回格数）。

    用于**重连/重进**：客户端处理 `#2`（同 objectID 存在）时会先把旧玩家从 manor 移除
    （`CManor::RemovePlayer`）→ 对方客户端上该玩家的**领地（和线）消失**；本函数把领地在 `#2` 之后补回去。
    `only`：只发给该会话（含未置 `joined` 的本人，用于"迁移旗给本机补发"）。
    用 `_squares_for` 贪心分解成正方形（多格 `Init`），按会话 `send_field_many` 合批。
    """
    cells = [(i % MANOR_W, i // MANOR_W) for i in range(len(TERRITORY))
             if TERRITORY[i] != 0xFF and (TERRITORY[i] >> 4) == manor_index]
    if not cells:
        return 0
    _mid = int(manor_id) if manor_id is not None else (manor_index + 1)
    msgs = [build_notify_manor_create(_mid, (cx, cy), _manor_color(manor_index), side, 0)
            for (cx, cy, side) in FieldSession._squares_for(cells)]
    for _s in list(SESSIONS.values()):
        if only is not None:
            if _s is only:
                _s.send_field_many(msgs)
            continue
        if _s is skip or not _s.joined or _s.finished:
            continue
        _s.send_field_many(msgs)
    log.info("broadcast_manor_cells manor=%d(id=%d) cells=%d msgs=%d only=%s",
             manor_index, _mid, len(cells), len(msgs), None if only is None else only.object_id)
    return len(cells)


def manor_id_of(manor_index: int) -> int:
    """manor 索引 → 当前**客户端 manorID**（未建旗时 = `索引+1` 基 id）。"""
    return MATCH.manor_live.get(manor_index, manor_index + 1)


# ---------------- 轨迹线同步（re0hook `#24 LineSync`；2026-10-11） ----------------
LINE_SYNC_MAX_CELLS = 240      # 单条线最多下发格数（超出取**最近**的 N 格）
LINE_SYNC_MAX_BYTES = 900      # 整包预算（shell 帧上限 1023B，留余量）


def collect_line_sync(max_bytes: int = LINE_SYNC_MAX_BYTES):
    """收集**在场真人当前在手**的轨迹（`sess.trail`）→ `[(oid, cells), ...]`，供 `#24` 下发。

    背景（IDA 2026-10-11）：客户端的"线"是 `CManorLine`（挂 `player+360`），**只在 `#1` 的线记录段
    与自身移动时维护**；`#1` 的线记录要求玩家对象已存在（`#2` 之后才成立），故改由 re0hook 侧
    接收独立 `#24` 并在 `#2`/`#11` 之后重建。服务端这里只负责"把线格按行走顺序摊平"。
    `cells` 顺序 = 从离旗端到当前端（即 `sess.trail` 追加顺序）✓。
    """
    out = []
    used = 2                                       # [msgID][nLines]
    _dbg = []
    for _o, _s in sorted(MATCH.reals.items()):
        _nc = len(getattr(_s, "trail", None) or ())
        _dbg.append((_o, _nc, bool(getattr(_s, "joined", False)), bool(getattr(_s, "finished", False))))
        if _s is None or not getattr(_s, "joined", False) or getattr(_s, "finished", False):
            continue
        if _nc < 2:                                # 1 格无法安全建线（首格必须带 peer）
            continue
        _cells = list(_s.trail)[-LINE_SYNC_MAX_CELLS:]
        _n = min(len(_cells), 255)
        _need = 2 + 2 * _n
        if used + _need > max_bytes:
            log.info("line_sync: 预算不足，跳过 oid=%d cells=%d（本包已用 %dB）", _o, _n, used)
            continue
        used += _need
        out.append((_o, manor_id_of(_s.manor_index), _cells[:_n]))
    log.info("line_sync 明细 oid/trail/joined/finished: %s", _dbg)
    return out


def alloc_manor_id(manor_index: int) -> int:
    """★manorID-per-life（2026-10-10 用户决策）：每次"新建旗"分配一个**本局未用过**的 manorID。

    首次用基 id（索引+1，与 `#1` entries 的映射一致）；此后（重生/顶替/再建）从 **11** 起递增，
    让客户端永远新建干净的 manor 对象——旧对象已被 `CManor::RemovePlayer` 尾调 `vtable[6]` 删除，
    复用其 id 会命中已释放内存 → `RemoveLinesByPlayer` 崩溃（见 changelog"崩溃根因定位"）。
    """
    base = manor_index + 1
    if base not in MATCH.manor_ids_used:
        mid = base
    else:
        mid = 11
        while mid in MATCH.manor_ids_used and mid < 256:
            mid += 1
        if mid >= 256:                      # 极端兜底（一局 4 分钟远到不了）
            mid = base
    MATCH.manor_ids_used.add(mid)
    MATCH.manor_live[manor_index] = mid
    return mid


def build_join_grid(own_index: "int | None" = None):
    """构造 `#1` 的领地快照：把**已迁移**（客户端 manorID ≠ 索引+1）的旗格剔除 → (grid, migrated)。

    `own_index`：**本机自己的旗也剔除**（2026-10-10 用户实测：入局时靠 `#1` entries/grid 建的旗**颜色不对**，
    而重生时用 `#17` 建的旗颜色正确 → 让入局也统一走 `#17`）。
    `migrated = {manor 索引: 当前 manorID}`：调用方在 `#1` 之后用 `#17` 给**本机**补发这些旗
    （网格的 4bit index 只能映射到 entries 的基 id；迁移过的旗若走网格会显示成 base-id 幽灵旗）。
    """
    grid = bytearray(TERRITORY)
    migrated: dict[int, int] = {}
    for i in range(len(grid)):
        v = grid[i]
        if v == 0xFF:
            continue
        m = v >> 4
        live = MATCH.manor_live.get(m, m + 1)
        if live != m + 1 or m == own_index:
            grid[i] = 0xFF
            migrated[m] = live
    return bytes(grid), migrated


CONCRETE_KILL_RANGE = 3    # ★铁头（Magic7）：判定"撞上"的格距（Chebyshev；原版 magic7 p1=2，
                           #   服务端放宽到 3 以容忍客户端 AI 位置/取整误差 —— 见 TODO 实测）


def check_concrete_kills():
    """★铁头（Magic7 / 技能 5 铜墙铁壁）：开盾期间与敌队真人的**碰撞直接击杀**（服务端权威，~5Hz）。

    背景（2026-10-08 实测）：客户端侧跨端碰撞判死不生效——受害方客户端没有盾状态（`#19` 只播动画），
    击杀方客户端也不上报真人判死 → 双方都死不了。故由服务端实现：盾主 × 非同队真人，格距 ≤1 → `_pvp_kill`。
    （AI 不在此列：客户端的本地逻辑本来就能撞死 AI，且按 `@ENEMYOUT` 上报/去重。）
    """
    now = now_ms()
    for _k_oid, k in list(MATCH.reals.items()):
        if not (k.joined and not k.finished) or k.dead:
            continue
        _act = k.magic_active.get(7)              # (到期时刻, p1..p4)
        if not _act or now >= _act[0]:
            continue
        kx, ky = k.last_px
        _alt = getattr(k, "last_report_cell", None) or (kx, ky)

        def _dist(px, py):
            """与盾主的格距：取 `last_px`（C2F #2 目标格）与 `last_report_cell`（C2F #12 最近上报格）**较小值**。"""
            return min(max(abs(px - kx), abs(py - ky)),
                       max(abs(px - _alt[0]), abs(py - _alt[1])))

        # 诊断（~1s/持盾者）：持盾时最近的敌队目标距离（判断"盾没生效"是距离问题还是别的问题）
        if now - getattr(k, "_concrete_log_ms", 0) > 1000:
            k._concrete_log_ms = now
            _best = None
            for _o2, _v2 in list(MATCH.reals.items()):
                if _v2 is k or not _v2.joined or _v2.dead or _v2.manor_index == k.manor_index:
                    continue
                _dd = _dist(_v2.last_px[0], _v2.last_px[1])
                _best = _dd if _best is None else min(_best, _dd)
            for _ao, (_ax, _ay) in AI_POS.items():
                if _ao in MATCH.reals or _ao not in SLOT_TEAM or _ao in MATCH.ai_dead_until:
                    continue
                _t2 = SLOT_TEAM[_ao]
                if _t2 == k.manor_index or _t2 in MATCH.teams_out:
                    continue
                _dd = _dist(_ax, _ay)
                _best = _dd if _best is None else min(_best, _dd)
            log.info("conv=%08x CONCRETE active oid=%d px=%s repo=%s move=%s nearest-enemy=%s range=%d",
                     k.conv, k.object_id, k.last_px, getattr(k, "last_report_cell", None),
                     getattr(k, "last_move_cells", None), _best, CONCRETE_KILL_RANGE)
        for _v_oid, v in list(MATCH.reals.items()):
            if v is k or not v.joined or v.finished or v.dead:
                continue
            if v.manor_index == k.manor_index:    # 队友不杀
                continue
            vx, vy = v.last_px
            if _dist(vx, vy) <= CONCRETE_KILL_RANGE:
                k._pvp_kill(v)                    # 本 tick 多目标都杀（下 tick 再判其它）
        # 对 AI（占位）：位置取 AI_POS；未死（不在 ai_dead_until）且非同队/未出局
        for _a_oid, (_ax, _ay) in list(AI_POS.items()):
            if _a_oid in MATCH.reals or _a_oid not in SLOT_TEAM:
                continue
            if _a_oid in MATCH.ai_dead_until:
                continue
            _at = SLOT_TEAM[_a_oid]
            if _at == k.manor_index or _at in MATCH.teams_out:
                continue
            if _dist(_ax, _ay) <= CONCRETE_KILL_RANGE:
                k.on_enemy_killed(_a_oid, k.object_id)   # 复用 AI 击杀流程（去重/记分/掉落）


def check_collide_kills():
    """★真人**径直对撞**（同一格）→ **双方同时死亡**，各自"击杀"对方（用户 2026-10-09 确认规则）。

    原版：两真人撞在一起（第三方领地 / 空地上）应**双双阵亡**（互杀）。客户端对真人之间的碰撞不判死，
    故由服务端权威判：用 `last_px`（`C2F #2` 的 pos=当前格）判同格；同队不算；死亡/结算中不算。
    """
    reals = [s for s in MATCH.reals.values() if s.joined and not s.finished and not s.dead]
    for i in range(len(reals)):
        a = reals[i]
        for j in range(i + 1, len(reals)):
            b = reals[j]
            if a.manor_index == b.manor_index:
                continue
            if a.last_px == b.last_px:
                # ★静止豁免（2026-10-10）：双方都必须在**移动中**才算对撞（与 `_check_player_collide` 同口径；
                #   否则"站在原地不动被对方走进来"会被 5Hz 兜底采样误杀）。
                _now = now_ms()
                if (_now - getattr(a, "last_move_ms", 0) > COLLIDE_MOVE_WINDOW_MS
                        or _now - getattr(b, "last_move_ms", 0) > COLLIDE_MOVE_WINDOW_MS):
                    continue
                a._collide(b)


def _limit_ai_target(elapsed_ms: int) -> dict:
    """限时赛在 elapsed 时点的目标 AI 构成（`scene_list.xml` nRoomType=1 的 aiconfig 时间线）。"""
    comp = {}
    for t, c in LIMIT_AI_TIMELINE:
        if elapsed_ms >= t:
            comp = c
    return comp


def ai_display_name(oid: int) -> str:
    """占位 AI 显示名：限时赛 = `AI_<第几位>_<aiconfig nID>`（用户 2026-10-10 要求；
    将来素材就绪后换 `name.txt` 随机名）；团队战 = 队内语义名（A1/B1/…）。"""
    aid = MATCH.ai_spawned.get(oid)
    if MATCH.mode == MODE_LIMIT and aid:
        return f"AI_{MATCH.ai_seq.get(oid, 0)}_{aid}"
    t, ix = SLOT_TEAM.get(oid, 0), SLOT_IDX.get(oid, 0)
    _names = TEAM_NAMES[t] if t < len(TEAM_NAMES) else ()
    return _names[ix] if ix < len(_names) else f"AI{oid}"


def _limit_ai_ramp():
    """★限时赛 AI 渐增（~1Hz，2026-10-10）：按时间线把 AI 补到目标构成（≤ nLimitAi 与空位）。

    真人占用的坑位不生成 AI；新 AI 用 `#2 NotifyPlayerCreate`（`account_id=0`）广播给所有在场会话。
    """
    if MATCH.mode != MODE_LIMIT or not MATCH.join_ms:
        return
    target = _limit_ai_target(now_ms() - MATCH.join_ms)
    want_total = min(sum(target.values()), LIMIT_AI_MAX)
    have_ids = list(MATCH.ai_spawned.values())
    if len(have_ids) >= want_total:
        return
    need = []
    for _aid, _cnt in target.items():
        need += [_aid] * max(0, _cnt - have_ids.count(_aid))
    need = need[:want_total - len(have_ids)]
    for _aid in need:
        _free = [o for o in sorted(SLOT_TEAM)
                 if o not in MATCH.reals and o not in MATCH.ai_spawned and o not in MATCH.ai_dead_until]
        if not _free:
            break
        _o = _free[0]
        _t = SLOT_TEAM[_o]
        _sx, _sy = TEAM_SPAWNS[_t]
        # ★2026-10-11：开局 AI 出生点**避开敌方（含真人）领地/位置**（贴脸出生会让真人客户端开局瞬间
        #   本地判死误报；用户实测：B 队 AI 贴 A 队出生点 → 误归到 A 队真人击杀）。
        _safe_sp = _safe_spawn_cell(_t)
        if _safe_sp:
            _sx, _sy = _safe_sp
        # ★manorID-per-life（2026-10-10 修正）：AI **一律新建旗**，绝不沿用掉线者留下的旧 id。
        #   对方客户端处理 `#2`(AI，同 objectID 已存在) 时会先 `RemovePlayer(旧真人)` → 旧旗被删空
        #   （`CManor::RemovePlayer` 尾调 `vtable[6]` 删除该旗）；若沿用同一 id，客户端就创建/绑定到
        #   **已释放**的旗对象 → 之后击杀该 AI 时 `RemoveLinesByPlayer` 读 `[manor+0x2C]==0` → fault 0xc
        #   （t27 实测：掉线真人被 AI 顶替后，铁头击杀该 AI → 击杀者客户端崩）。
        #   `create_initial_territory(broadcast=True)` 先发新旗的 `#17`，随后 `#2` 的 RemovePlayer 只删旧旗。
        _mid = alloc_manor_id(_t)
        _spot = create_initial_territory(_t, _o, (_sx, _sy), manor_id=_mid, broadcast=False)
        if _spot is None:
            log.info("LIMIT AI spawn oid=%d ai_id=%d 跳过（出生点附近无空地建旗）", _o, _aid)
            continue
        _sx, _sy = _spot
        _px = (min(MANOR_W - 1, _sx), _sy)
        _manor_msg = build_notify_manor_create(_mid, _spot, TEAM_COLORS[_t], 2 * TEAM_HALF + 1, 0)
        MATCH.ai_spawned[_o] = _aid
        MATCH.ai_next_seq += 1
        MATCH.ai_seq[_o] = MATCH.ai_next_seq          # ★名字里的"第几位"（本局生成顺序）
        AI_POS[_o] = _px
        _msg = build_notify_player_create(object_id=_o, pos=_px, name=ai_display_name(_o),
                                          account_id=0, team_id=_mid, equip_id=2 + _t)
        _send_manor_player(_manor_msg, _msg)          # ★`#17`+`#2` 原子同批
        log.info("LIMIT AI spawn oid=%d ai_id=%d at %s（共 %d）",
                 _o, _aid, _px, len(MATCH.ai_spawned))


def territory_score(manor_index: int) -> int:
    n = 0
    for v in TERRITORY:
        if v != 0xFF and (v >> 4) == manor_index:
            n += 1
    return n


def member_area(oid: int) -> int:
    """★成员领地分（2026-10-08 第7轮）：该成员名下格数（bytearray.count，C 速度）。"""
    return TERRITORY_OWNER.count(oid)


def _fill_enclosed(trail_cells, manor_index: int, color: int) -> int:
    """把 trail 当墙，从边界 flood fill；未到达的格子（空 or **敌方**）全部转为己方 —— 即占领。

    墙 = 轨迹 + **自己的**领地（敌人的领地可穿越、可被占领）。
    返回 (新增格数, 新增格子列表)。
    """
    from collections import deque
    W, H = MANOR_W, MANOR_H
    trail = set(trail_cells)

    def is_wall(i: int) -> bool:
        if i in trail:
            return True
        v = TERRITORY[i]
        return v != 0xFF and (v >> 4) == manor_index

    seen = bytearray(W * H)
    dq = deque()
    for x in range(W):
        for y in (0, H - 1):
            i = y * W + x
            if not seen[i] and not is_wall(i):
                seen[i] = 1
                dq.append(i)
    for y in range(H):
        for x in (0, W - 1):
            i = y * W + x
            if not seen[i] and not is_wall(i):
                seen[i] = 1
                dq.append(i)
    while dq:
        i = dq.popleft()
        x, y = i % W, i // W
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < W and 0 <= ny < H:
                j = ny * W + nx
                if not seen[j] and not is_wall(j):
                    seen[j] = 1
                    dq.append(j)
    mark = ((manor_index & 0x0F) << 4) | (color & 0x0F)
    candidates: list[int] = []
    for i in range(W * H):
        if not is_wall(i) and not seen[i]:      # 被闭环围住（空 or 敌）→ 占领
            if TERRITORY[i] != mark:
                candidates.append(i)
    for i in trail:
        if TERRITORY[i] != mark and i not in candidates:
            candidates.append(i)
    # 保护：沿地图边界走会堵住边界 flood 的种子 → 会被算成"圈掉全场"。
    # 单次闭环超过阈值就放弃，避免爆分/误杀（画面由客户端负责，服务端只用于分数）。
    cells_all = [(i % W, i // W) for i in candidates]   # 未截断（用于击杀/出局判定）
    if len(candidates) > FILL_CAP:
        # 只跳过对 TERRITORY(分数) 的写入；击杀判定仍用 cells_all（见 advance）
        log.info("conv FILL score-skip: %d cells > cap %d (likely boundary-hug)", len(candidates), FILL_CAP)
        return 0, [], cells_all
    for i in candidates:
        TERRITORY[i] = mark
    return len(candidates), cells_all, cells_all

# World 落盘的玩家 SPlayerContex（saves/<accountID>.ctx）
SAVE_DIR = Path(__file__).resolve().parent.parent / "saves"


def load_field_contex(account: int) -> bytes:
    try:
        p = SAVE_DIR / f"{account}.ctx"
        if p.is_file():
            data = p.read_bytes()
            if len(data) >= SPC_SIZE:
                return data[:SPC_SIZE]
    except OSError:
        pass
    return b""


def ctx_with_team(ctx: bytes, team: int, manor_id: "int | None" = None) -> bytes:
    """把存档 SPlayerContex 的 `SPC_TEAM_ID` 改写为**当前 manorID**（缺省 = `team+1` 基 id）。

    ★2026-10-09 修：存档 ctx 由 World 在**登录时**生成（此刻未知分到哪队）→ `SPC_TEAM_ID` 恒为 1；
    而 `#2` 对真人**整份下发该 ctx**（`build_notify_player_create` 在 `player_data!=b""` 时忽略传入的
    `team_id`）→ 客户端 `CGameScene:GetPlayerInfo(o).m_nManorID` 对所有真人都读成 1 → 颜色算成 A 队色、
    排行榜把真人并进 A 队（A 队显示 3 人分）。按实际坑位重写此字段即可根治。
    ★2026-10-10：**manorID-per-life** 后，这里必须写**当前** manorID（`self.manor_id`），否则客户端
    `m_nManorID` 仍指向旧（已被删除的）旗 → 角色领不到自己的领地（无法认领/无法画线）。
    """
    if len(ctx) < SPC_TEAM_ID + 4:
        return ctx
    cb = bytearray(ctx)
    _mid = int(manor_id) if manor_id is not None else (team + 1)
    cb[SPC_TEAM_ID:SPC_TEAM_ID + 4] = (_mid & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(cb)

# 所有活动会话（用于广播移动）
SESSIONS: dict[tuple[int, tuple], "FieldSession"] = {}   # key = (conv, addr)：conv 是房间级、endpoint 区分客户端

# C2F（1 字节 ID）
C2F_QUERY_JOIN_ROOM = 0
C2F_NATIVE_MOVE_TO = 2      # CPlayerClient::SendMoveToMsg（15 字节）
C2F_POS_SYNC = 3            # 位置/时间同步：[3][u16 x][u16 y][u32]（logic 像素，约 0.4s 一次）
C2F_MANOR_UNIT = 4          # CPlayerClient::UpdateNodeValuation（[4][u8 x][u8 y][u8 valuation]）
C2F_MANOR_CELLS = 12        # ★方案C：客户端领地格增量上报 [12][u8 n][n×(u8 x,u8 y,u8 op)] op:1加/2删
C2F_EXIT_ROOM = 5
C2F_SEND_SCRIPTED_CMD = 7
C2F_RHYTHM = 8              # CPlayerClient::NotifyRhythm（[8][valuation 0..3]）
C2F_CHECK_CONNECT = 9
C2F_USE_SKILL = 10          # CPlayerClient::UseSkill：技能使用


# ---- Magic 表（config/skill/skilllevel.txt；Magic ID 语义见 docs/technical-overview §技能(V3)）----
# 1速度 3视野 4击杀分加成 5圈地分加成 6节奏分加成 7铁头 8拾取范围 9固化 10死亡禁锢 11影分身 12隐身
# 14掉落数 15音乐类型条件加分 16击杀次数条件加分 17连击条件加分 18团灭条件加分 20冷却缩减
# 每行 magic = (id, time_ms, p1..p4)；p 语义随 id（4 = 万分比；8 = px；14 = 个数；20 = 万分比/毫秒）
def _load_skill_table():
    """从 data/config/skill/skilllevel.txt 读 (skillID, level) -> {"cd":ms, "magics":[...]}。"""
    p = CONFIG_DIR / "skill" / "skilllevel.txt"
    tbl = {}
    try:
        raw = p.read_bytes()
        t = None
        for enc in ("utf-16", "utf-8-sig", "latin-1"):
            try:
                t = raw.decode(enc)
                break
            except Exception:
                continue
        for line in (t or "").replace("\r", "").split("\n")[1:]:
            c = line.split("\t")
            if len(c) >= 41:
                try:
                    sid, lvl, cd = int(c[0]), int(c[2]), int(c[4])
                except ValueError:
                    continue
                magics = []
                for k in range(6):
                    b = 5 + k * 6
                    try:
                        mid = int(c[b])
                        if mid:
                            magics.append((mid, int(c[b + 1]), int(c[b + 2]),
                                           int(c[b + 3]), int(c[b + 4]), int(c[b + 5])))
                    except (ValueError, IndexError):
                        pass
                tbl[(sid, lvl)] = {"cd": cd, "magics": magics}
        log.info("skilllevel.txt loaded: %d (skill,level) rows (%s)", len(tbl), p)
    except Exception as e:  # noqa: BLE001
        log.info("skilllevel.txt not loaded (%s); default CD 10s in use", e)
    return tbl


SKILL_TABLE = _load_skill_table()
SKILL_CD = {k: v["cd"] for k, v in SKILL_TABLE.items()}   # 兼容旧引用

# 本局音乐类型（Magic 15 判定 1 电音 / 2 摇滚 / 3 古典）：由 ctx musicID → music.txt 的 kind 集合判定
# （客户端 CMusicConfig::IsTheKind(musicID, kind) 同规则）。RE0_MUSIC_TYPE 可强制覆盖（测试用）。
_MUSIC_TYPE_OVERRIDE = int(os.environ.get("RE0_MUSIC_TYPE") or 0)


def _load_music_kinds():
    """music.txt 的 `kind` 列（如 "0;3"）→ {musicID: {kind,...}}。"""
    p = CONFIG_DIR / "music.txt"
    tbl = {}
    try:
        raw = p.read_bytes()
        t = None
        for enc in ("utf-16", "utf-8-sig", "latin-1"):
            try:
                t = raw.decode(enc)
                break
            except Exception:
                continue
        for line in (t or "").replace("\r", "").split("\n")[1:]:
            c = line.split("\t")
            if len(c) >= 40:
                try:
                    mid = int(c[0])
                except ValueError:
                    continue
                kinds = set()
                for part in c[39].split(";"):
                    part = part.strip()
                    if part.isdigit():
                        kinds.add(int(part))
                tbl[mid] = kinds
        log.info("music.txt loaded: %d music kind entries (%s)", len(tbl), p)
    except Exception as e:  # noqa: BLE001
        log.info("music.txt not loaded (%s)", e)
    return tbl


MUSIC_KINDS = _load_music_kinds()
# constant.txt PassvieSkillNum=3：实际生效的被动数（客户端数据槽位 5，前 3 个有效）
MAX_PASSIVE_SKILL = 3
# Magic 20 参数语义：True=万分比（p1/10000 缩减），False=毫秒（直接减）。待实机校准。
MAGIC_CDR_IS_PERMILLE = True
# F2C
F2C_CHECK_CONNECT_REPLY = 18
F2C_NATIVE_ANSWER_JOIN_ROOM_SUCCEED = 1


def now_ms() -> int:
    return int(time.time() * 1000) & 0xFFFFFFFF


def epoch_ms() -> int:
    """完整 epoch 毫秒（**不截断**）——与 World 互通的落盘时间戳必须用它。

    `now_ms()` 为内部计时做了 32 位截断（约 49.7 天回绕），直接写进 `field_state.json` /
    与他人比较会与 World 的 `time.time()*1000`（64 位）差出量级 → 被误判"过期"。
    """
    return int(time.time() * 1000)


class FieldSession:
    def __init__(self, conv: int, addr, sock):
        self.conv = conv
        self.addr = addr
        self.sock = sock
        self.kcp = Kcp(conv, self._output)
        self.kcp.set_nodelay(1, 10, 2, 1)
        self.kcp.setmtu(1023)
        self.kcp.wndsize(128, 128)
        self.joined = False
        self.object_id = 1
        self.account = 0
        self.last_px = (80, 80)
        self.last_report_cell = None    # ★最近一次 `C2F #12` 领地上报的格（≈玩家当前格，作 last_px 的交叉校验）
        self.last_move_cells = None     # ★最近一次 `C2F #2` 解码出的 (cx,cy,tcx,tcy)（诊断 last_px 被谁覆盖）
        self.last_move_ms = 0           # ★最近一次**真正位移**的时刻（对撞窗口用；静止 → 旧值）
        self.manor_index = 0
        self.manor_id = 1          # grid 索引 0 ↔ AnswerJoinRoom 第 0 个 entry 的 manorID=1
        self.color = TEAM_COLORS[0]
        self.trail: list[tuple[int, int]] = []
        self.trail_set: set[int] = set()
        self.manor_report_batches = 0   # ★方案C：C2F #12 客户端领地上报批次数（诊断）
        self.manor_report_cells = 0     # ★方案C：C2F #12 累计上报格数（诊断）
        self.hb_rx = 0                  # 心跳 0xFE 收到次数（诊断；0xFF 回复时对应加一）
        self.outbox: list[bytes] = []   # 待发 F2C 载荷（#17 填充按节奏摊开发送，避免大突发）
        self.rhythm = 0                 # 最近一次节奏判定（C2F #8）
        self.client_score = 0           # 客户端上报的己方真实分数（C2F #7 @SCORE）
        self.client_stru = {}           # 客户端上报的对局分项 {all,area,combo,kill,kill_count}
        self.client_rhythm = None       # 客户端上报的节奏数据
        self.rhythm_counts = [0, 0, 0, 0]   # C2F #8 节奏判定(valuation 0..3)计数（服务端兜底）
        self.combo = 0                  # 当前连击（C2F #8）
        self.max_combo = 0              # 最高连击
        self.combo_score = 0            # 连击分
        self.kill_count = 0             # 击杀数
        self.kill_score = 0             # 击杀分
        self.pickup_coin = 0            # 拾取道具数（#9 PickUpCoin 累计）
        self.battle_kills = {}          # 本局击杀明细 {被击杀AI的objectID: 次数}
        self.skill_cd = {}              # 技能冷却：{skillID: 到期 now_ms}
        self.skill_id = 0               # 本机主动技能 ID（join 时从 ctx 取）
        self.magic_active = {}          # 主动技能触发的限时 Magic：mid -> (到期 now_ms, p1..p4)
        self.magic_perm = []            # 被动技能常驻 Magic：[(mid, p1, p2, p3, p4)]
        self.music_kinds = set()        # 本局音乐 kind 集合（Magic 15 判定；来自 ctx musicID）
        self.exp = 0                    # 对局内累计经验
        self.level = 1                  # 对局内等级
        self._ctx = b""                 # 本局 SPlayerContex（跨会话广播 #2 时给其他人用）
        self.dead = False               # 本机是否处于死亡/等待重生
        self.disconnected = False        # ★断线托管：会话已回收但坑位保留（限时赛；2026-10-10）
        self.respawn_at = 0             # 重生时刻 now_ms()
        self.finished = False           # 对局是否已结束（避免重复结算）
        self.finish_deadline = None     # 结算预约时刻（None=未预约；到点由主循环 _finish_commit）
        self.join_ms = now_ms()
        self.last_seen_ms = now_ms()
        SESSIONS[(conv, addr)] = self

    def broadcast(self, payload: bytes, exclude_self: bool = True):
        """把 F2C 载荷发给除自己外的所有已进房会话。"""
        framed = struct.pack(">H", len(payload)) + payload
        for sess in list(SESSIONS.values()):
            if exclude_self and sess is self:
                continue
            if sess.joined and not sess.finished:
                sess.kcp.send_now(framed, now_ms())

    def advance(self, cell):
        """服务端领地维护：走一格（**路径式轨迹**）。

        语义对照客户端基类 `CPlayer::OnSetPosition`（本地模式）：
          - 走到空格：轨迹加尾（extend）
          - 回走一格（= 轨迹倒数第二格）：收尾（unwind）
          - 踩到自己的轨迹（非回退）：交叉 → 闭环填充
          - 踩到自己领地（从外部回来）：回领地 → 闭环填充
          - 踩到敌方领地：撞墙 → 清轨迹
        """
        x, y = cell
        if not (0 <= x < MANOR_W and 0 <= y < MANOR_H):
            return None
        i = y * MANOR_W + x
        v = TERRITORY[i]

        # 1) 自己领地：从外部回来 → 闭环
        #   ★"自家轨迹线单元"豁免（2026-10-10 用户实测）：客户端 patch 会把**轨迹线**也当 manor unit 上报
        #     （`C2F #12` op=1）→ 这些线格在服务端 TERRITORY 里也被标成了"自己的领地"。画线过程中再踩到
        #     这种格，绝不能当"回到领地"把 trail 清掉（否则线还在画、服务端 trail 已丢 →"旧线切不掉"）。
        #     落空后走 3) 的自交/回退逻辑。
        if v != 0xFF and (v >> 4) == self.manor_index and i not in self.trail_set:
            if self.trail and not CLIENT_AUTHORITATIVE:
                n, cells, cand = _fill_enclosed(self.trail_set, self.manor_index, self.color)
                self.check_ai_kills(cells)         # 只用**实际生效**的填充格（避免"边界圈场"误杀 AI）
                self.trail.clear()
                self.trail_set.clear()
                if n:
                    log.info("conv=%08x FILL +%d cells, score=%d", self.conv, n,
                             territory_score(self.manor_index))
                    return ("fill", cells)
            self.trail.clear()
            self.trail_set.clear()
            return None

        # 2) 非自己领地（他人领地）：**不清 trail**，与"空地"同处理 → 继续走 3) 的加尾/自交逻辑。
        #    依据（IDA 2026-10-11）：客户端 `CPlayer::OnSetPosition` 在**任何**格子上都会
        #    `curLine->AddUnit(该格 line unit, NULL)`（只有"回到自己领地"才走闭环 `vt+112`），
        #    即**在他人领地上照样延长线**。旧实现这里 `trail.clear()` → 只要线有一段压在别人领地上，
        #    服务端 trail 就整条丢失 → **重连时那条线同步不出来**（用户 2026-10-11 实测现象）。
        #    ⚠️ 返回值 `("hit", 0)` 已无用（调用点只认 `"fill"`），故本分支直接删除。

        # 3) 空格 / 他人领地
        # 3a) 回退一格 → 收线
        if len(self.trail) >= 2 and cell == self.trail[-2]:
            tail = self.trail.pop()
            self.trail_set.discard(tail[1] * MANOR_W + tail[0])
            return ("unwind", tail)
        # 3b) 踩到自己轨迹：
        #     - 靠近尾端（客户端 pos 滞后 → 服务端重复走位）→ 忽略，否则误判"交叉" → 长条领地/提前闭合
        #     - 离尾端较远 → 真交叉 → 闭环
        if i in self.trail_set:
            idx = self.trail.index(cell)
            if idx < len(self.trail) - 4:
                if not CLIENT_AUTHORITATIVE:
                    loop = {c[1] * MANOR_W + c[0] for c in self.trail[idx:]}
                    n, cells, cand = _fill_enclosed(loop, self.manor_index, self.color)
                    self.check_ai_kills(cells)
                    for c in self.trail[idx + 1:]:
                        self.trail_set.discard(c[1] * MANOR_W + c[0])
                    del self.trail[idx + 1:]
                    if n:
                        log.info("conv=%08x FILL(cross) +%d cells, score=%d", self.conv, n,
                                 territory_score(self.manor_index))
                        return ("fill", cells)
                else:
                    for c in self.trail[idx + 1:]:
                        self.trail_set.discard(c[1] * MANOR_W + c[0])
                    del self.trail[idx + 1:]
            return None
        # 3c) 正常前进 → 加尾
        self.trail.append(cell)
        self.trail_set.add(i)
        return None

    def send_field_many(self, payloads, chunk: int = 48):
        """把多条 F2C 载荷合批进一个 KCP 消息（每帧 `[BE16 len][payload]`）。

        客户端 `CGameConnToField::OnShellMsg` 返回消费长度、外层按帧循环，
        所以一个 KCP 消息里放多帧合法。用来把 `#17` 逐格突发合并，避免顶爆客户端 ping 延迟
        （`CGameConnToField::OnTick` 在 `GetPingDelay >= FieldReconnectTime` 时会 `FieldReconnecting`）。
        chunk≈48 → 48*18+48*2≈960B，控制在 MTU 1023 内。
        """
        frames = bytearray()
        n = 0
        for p in payloads:
            frames += struct.pack(">H", len(p)) + p
            n += 1
            if n >= chunk:
                self.kcp.send_now(bytes(frames), now_ms())
                frames = bytearray()
                n = 0
        if n:
            self.kcp.send_now(bytes(frames), now_ms())

    def on_client_manor_cell(self, mx, my):
        """客户端本地上报涂了一格（C2F #4）：若正好是某占位 AI 的出生格 → 该 AI 出局。

        用于补足"客户端本地灭队"（客户端自己清掉 AI，服务端原本不知道）的感知。
        """
        for idx in (1, 2):
            if TEAM_SPAWNS[idx] == (mx, my):
                self.check_ai_kills([(mx, my)])
                return

    def check_ai_kills(self, cells):
        """【已停用】原为"服务端填充覆盖 AI 出生点 → 判死"。方案B下击杀由客户端 `@ENEMYOUT` 上报，
        而服务端领地有"单格宽幽灵长条"缺陷，会把它误判成灭队（排行榜分数清零 / 该队已出局）→ 不再使用。"""
        return

    def _safe_spawn(self, team: int):
        """重生点：复刻 `Teambattlerebornsaferange`（本队领地 → 空格 → 原始出生点）。"""
        return _safe_spawn_cell(team)

    def _check_trail_kill(self, cell):
        """★撞敌方轨迹线 → **线主判死**（传统 paper.io "切割"击杀；用户 2026-10-09 确认方向）。

        方案B 下客户端对**真人之间**的轨迹碰撞不判死（实测：双方各自穿过对方的线），故由服务端权威实现：
        本机走到某**敌队真人**的轨迹格上 → 该真人 `_pvp_kill`（击杀归属本机）。同队（共用一面领地旗）不算。
        （AI 不在此列：客户端本地逻辑本就会撞死 AI 并按 `@ENEMYOUT` 上报。）
        """
        x, y = cell
        if not (0 <= x < MANOR_W and 0 <= y < MANOR_H):
            return False
        i = y * MANOR_W + x
        for _o, v in list(MATCH.reals.items()):
            if v is self or not v.joined or v.dead or v.finished:
                continue
            if v.manor_index == self.manor_index:      # 队友不杀
                continue
            if i in v.trail_set:
                self._pvp_kill(v)
                log.info("conv=%08x TRAIL KILL owner=%d by=%d cell=%s (轨迹线切割)",
                         self.conv, v.object_id, self.object_id, cell)
                return True
        return False

    def _collide(self, other):
        """★真人径直对撞（互杀双亡，用户 2026-10-09 确认）：自己与 `other` 各记一次击杀对方的死亡。"""
        self._pvp_kill(other)
        if not self.dead:
            other._pvp_kill(self)
        log.info("conv=%08x COLLIDE %d<->%d cell=%s", self.conv,
                 self.object_id, other.object_id, self.last_px)

    def _check_player_collide(self, cell):
        """★真人同格/对穿 → 双方同死。在 `C2F #2` **逐格移动**时判（比 5Hz 采样可靠：两真人常"擦身"
        而当前格不同，但走过的格会交叠）。判 `cell` 是否 = 某敌队真人的**当前格**或**刚离开的格**（对穿）。

        ★静止豁免（用户 2026-10-10 实测口径）：对方**长时间没有位移上报**（超 `COLLIDE_MOVE_WINDOW_MS`）
        时不算对撞——"走进对方领地、从站着不动的对方身上经过"既不杀人也不被杀（与经过 AI 的表现一致）；
        只有**双方都在移动中**的相遇/对穿才双方同死（修"经过静止对手 → 双方均死 + 受害者客户端崩溃"）。
        """
        _now = now_ms()
        for _o, v in list(MATCH.reals.items()):
            if v is self or not v.joined or v.dead or v.finished:
                continue
            if v.manor_index == self.manor_index:      # 队友不判
                continue
            if _now - getattr(v, "last_move_ms", 0) > COLLIDE_MOVE_WINDOW_MS:
                continue                               # ★对方静止 → 不算对撞（穿过/经过都不杀）
            if cell == v.last_px or cell == getattr(v, "_prev_cell", None):
                self._collide(v)
                return True
        return False

    def on_enemy_killed(self, oid: int, killer_oid: int = 0, skip=None):
        """敌方成员（AI）被击杀：记明细/计分 + Match 级去重；出局判定交给 `eval_teams_out()`。

        ★多客户端：每个客户端都会**本地**杀 AI 并各自上报 `@ENEMYOUT` → 只认**第一次**上报。
        ★★真人坑位：真人死亡由**本人**的 `@SELFOUT` 负责；其他客户端看到 `#3` 后也会回调 `OnDie`
        发 `@ENEMYOUT <真人oid>`（历史坑：曾导致 3 秒后服务端在真人坑位重生假人"A1 夺舍"+误记击杀）。
        ★击杀归属（第 7 轮）：`killer_oid` = 客户端 `OnDie(Killer)` 带来的真实击杀者——
        若为另一名真人会话 → 记分/掉落归**击杀者**；否则记给上报者（兼容旧客户端）。
        ★AI 死亡广播（第 7 轮·续）：AI 死亡原本**不广播** → 其他客户端仍画着"幽灵 AI"（打不死的根源之一，
        用户实测 B1/B2 出局后画面仍在）。现在向**除 `skip` 外**的所有会话补发 `#3(oid, 0)`
        （`killer=0` → DestroyPlayer+RemovePlayer：销毁幽灵并清轨迹线；**不用 Die 分支**以避开老坑"二次死亡崩溃"）。
        `skip` 由 `@ENEMYOUT` 上报路径传入（=已本地判死该 AI 的客户端，避免重复销毁）；服务端主动判死（铁头）时 skip=None。
        """
        if oid not in SLOT_TEAM:
            return                                  # 非法/未知对象ID（保底）
        if oid in MATCH.reals:
            # ★真人坑位（2026-10-08 第 7 轮·续）：
            #  ① 受害方本人 `@SELFOUT` 是首选权威（正常死亡路径）；
            #  ② 但**碰撞类判死**（铁头/铜墙铁壁）只发生在**击杀方客户端**（受害方客户端没有盾状态）
            #     → 击杀方上报 `@ENEMYOUT <victim> <killer>` → 服务端在这里**权威强杀**：
            #     #3 只发给**除击杀方外**的会话（击杀方本地已处理过，防止"二次死亡"崩溃）。
            victim = MATCH.reals[oid]
            if killer_oid and killer_oid != oid and not victim.dead and not victim.finished:
                _k = MATCH.reals.get(killer_oid)
                if _k is not None and _k.joined and not _k.finished:
                    _k._pvp_kill(victim)
                    return
            log.info("conv=%08x ENEMYOUT real-victim oid=%d killer=%d ignored (dead=%s)",
                     self.conv, oid, killer_oid, victim.dead)
            return
        if oid in MATCH.ai_dead_until:
            return                                  # 同一 AI 的死亡已被（别人）上报过
        # ★归属：优先客户端上报的真人 killer，否则上报者本人
        _creditor = self
        if killer_oid and killer_oid != self.object_id:
            _ks = MATCH.reals.get(killer_oid)
            if _ks is not None and _ks.joined and not _ks.finished:
                _creditor = _ks
        MATCH.ai_dead_until[oid] = now_ms() + REBIRTH_MS
        AI_DEAD.add(oid)
        # ★AI 死亡广播：统一走两段式（Die 动画 + 700ms 后 destroy 清幽灵/轨迹）——`skip`（上报者已本地判死）
        #   不收 Die 也不收延迟 destroy（避免"二次死亡"）。2026-10-09：原来 skip≠None 时直接发 killerID=0 的
        #   destroy（无动画）→ 轨迹固化等技能击杀 AI 时观感是"直接清除"（用户实测）。
        self._kill_broadcast(oid, killer_oid, skip=skip)
        if SLOT_TEAM.get(oid) == _creditor.manor_index:
            # 己方成员死亡（客户端对**任何**非本机死亡都发 @ENEMYOUT）→ 只登记死亡（供出局判定），不记击杀/掉落
            log.info("conv=%08x ENEMYOUT oid=%d 己方成员死亡 → 只登记不记击杀", self.conv, oid)
            eval_teams_out()
            return
        _creditor._credit_kill(oid)                 # 死亡掉落（#8；按死者等级；Magic14 用击杀者的）
        log.info("conv=%08x ENEMYOUT oid=%d by=%d kills=%d killScore=%d dead=%s",
                 self.conv, oid, _creditor.object_id, _creditor.kill_count, _creditor.kill_score, sorted(AI_DEAD))
        eval_teams_out()                            # Match 级出局/胜负判定

    def _credit_kill(self, victim_oid: int, base=None, level: int = 1):
        """击杀者侧记分（复刻 `CPlayer::KilledByPlayer`）：明细/击杀数/击杀分（Magic 4/16）+ 掉落（Magic 14）。

        base/level 仅真人死者需要（掉落位置/等级）；AI 传 `base=None` → 按 `MATCH.reals`/`AI_POS` 兜底。
        """
        self.battle_kills[victim_oid] = self.battle_kills.get(victim_oid, 0) + 1
        self.kill_count = sum(self.battle_kills.values())
        _kb = self.magic_score_bonus(0)
        self.kill_score += KILL_PRIZE + KILL_PRIZE * _kb // 10000
        self.send_field(build_notify_property_change(1, self.kill_count))
        self.send_field(build_notify_property_change(16, self.kill_score))
        self._spawn_death_drops(victim_oid, base=base, level=level)

    def _kill_broadcast(self, victim_oid: int, killer_oid: int = 0, skip=None):
        """死者死亡广播：**先给所有会话发 Die 分支（`killerID≠0`：死亡动画 + 击杀横幅）**，
        再在 `DEATH_CLEAR_MS` 后补一条 `#3(id,0)`（destroy 分支：`CManor::RemovePlayer` 清尸体/轨迹/领地）。

        背景（2026-10-09 用户实测）：`killerID==0` 是**唯一**会清轨迹线的分支，但**没有死亡动画**；
        只发它 → 击杀方看着像"直接消失"；只发 `killerID≠0`（Die）→ 轨迹线残留。两段配合才两者兼得。
        `skip`（受害方本人 `@SELFOUT` 已本地处理）→ 不发 Die，但仍会收到延迟的 destroy 清尸体。
        """
        _die = build_notify_player_destroy(victim_oid, killer_oid if killer_oid else 0xFF)
        for _s in list(SESSIONS.values()):
            if _s.joined and not _s.finished and _s is not skip:
                _s.send_field(_die)
        # ★限时赛/FFA：死亡 = **领地消除**（用户规格）。两段式的延迟 destroy 会在客户端触发
        #   `CManor::RemovePlayer`（连领地一起清）；服务端在这里同步清 TERRITORY/OWNER，
        #   重生时再由 `create_initial_territory()` 在出生点附近新建 5×5 初始领地（2026-10-10）。
        #   （此前"对真人不发 destroy"的 HACKHACK 已撤销——那是缺"重生建领地"时的误判。）
        if MATCH.mode == MODE_LIMIT:
            _mi = _manor_of_oid(victim_oid)
            if _mi is not None:
                clear_manor_cells(_mi)
                # ★manorID-per-life：该旗对象已被客户端 `CManor::RemovePlayer`→`vtable[6]` 删除 →
                #   标记"当前旗已不存在"（`manor_live` 无该项）；下次建旗会用**新 id**，绝不复用被删 id。
                MATCH.manor_live.pop(_mi, None)
        MATCH.pending_broadcasts.append(
            (now_ms() + DEATH_CLEAR_MS, build_notify_player_destroy(victim_oid, 0), skip))

    def _pvp_kill(self, victim: "FieldSession"):
        """PvP 强杀（服务端权威，2026-10-08 第 7 轮·续）：victim 判死 + `#3`(除击杀方) + 击杀者记分 + 出局判定。

        用于：① 击杀方客户端判死上报（`@ENEMYOUT <真人> <killer>`）；② 服务端铁头碰撞（Magic7，`check_concrete_kills`）。
        `#3` **发给除击杀方外所有会话**（含受害者本人——受害方客户端没有盾状态，必须由服务端告知死亡；
        击杀方本地已处理过，重发会二次死亡崩溃）。
        """
        if victim.dead or victim.finished:
            return
        victim.dead = True
        victim.respawn_at = now_ms() + REBIRTH_MS
        # ★死亡惩罚（2026-10-10 用户口径）：**掉部分经验 + 相应降级**（原来 HUD 直接归零=回解放前）。
        #   比例 `DEATH_EXP_KEEP` 可调（现=保留 70%）；等级按 `exp_to_level` 回落。
        victim.exp = victim.exp * DEATH_EXP_KEEP // 100
        victim.level = exp_to_level(victim.exp)
        victim.trail.clear()                          # ★死后清轨迹（防"双"残留格被踩 → 误杀；2026-10-09）
        victim.trail_set.clear()
        victim._prev_cell = None
        # 死亡广播：Die（动画，发给**所有人**含击杀方）+ 延迟 destroy（清尸体/轨迹/领地）——见 `_kill_broadcast`
        self._kill_broadcast(victim.object_id, self.object_id)
        self._credit_kill(victim.object_id, base=victim.last_px, level=victim.level)
        log.info("conv=%08x PVP KILL victim=%d by=%d", self.conv, victim.object_id, self.object_id)
        eval_teams_out()

    def _cast_solidify(self):
        """★Magic9 轨迹固化（服务端实现，2026-10-08 第 7 轮·续）——修"施法者看不到 + 分数归别人"。

        背景：客户端侧的固化只在**其他客户端**的本地模拟里执行（本机不执行）→ 施法者看不到领地形成，
        且新格由"其他方客户端"上报 → 分数归其他方。服务端在收到含 Magic9 的 `C2F #10` 时：
          ① 用**服务端轨迹**算闭环填充（`_fill_enclosed`，写 TERRITORY）；
          ② 新格 owner 归**施法者**（同队"首次上报者"规则下不会被队友的迟到上报翻走）；
          ③ 填充格用 `#17` **只回发施法者**（补上他看不到的视觉；其他客户端本地已模拟出同形领地）。
        """
        if not self.trail_set:
            return
        n, cells, _cand = _fill_enclosed(self.trail_set, self.manor_index, self.color)
        self.trail.clear()
        self.trail_set.clear()
        if n <= 0 or not cells:
            return
        _mark = ((self.manor_index & 0x0F) << 4) | (self.color & 0x0F)
        _mates = TEAM_MEMBER_OIDS[self.manor_index] if self.manor_index < len(TEAM_MEMBER_OIDS) else ()
        for (cx, cy) in cells:
            i = cy * MANOR_W + cx
            if TERRITORY_OWNER[i] not in _mates:     # 队员已持有 → 保留（首次上报者）；否则归施法者
                TERRITORY_OWNER[i] = self.object_id
            TERRITORY[i] = _mark
        # ⚠️ 不再用 `#17` 给施法者补视觉：`#17` 的 +13 是 valuation（InitRhythmID=0）而非颜色，
        #    我们此前按"颜色"填 → 施法者本机出现"幽灵长条/假领地"（2026-10-08 用户实测）。
        #    视觉由**客户端补丁**（让本机也执行固化）根治，见 TODO。
        log.info("conv=%08x SOLIDIFY(Magic9) +%d cells (owner=施法者; 视觉待客户端补丁)",
                 self.conv, n)

    def _spawn_death_drops(self, oid: int, base=None, level: int = 1):
        """击杀敌人 → 在尸体处掉落 dropitemmin..max 个道具（F2C #8 CreateGolds，2026-10-08）。

        逆向对照（libShellClient）：CPlayer::KilledByPlayer → CGameScene::DropOut(pos, level, extra)，
        count = clamp(rand(dropitemmin[level], dropitemmax[level]) + extra, ≤30)。
        #8 的 ids 数组 = **对象ID**（服务端指定）；模型由客户端按房型自选（团队房=15 经验盒）。
        """
        if len(DROPS) >= DROP_CAP:
            log.info("conv=%08x DROP skipped: cap %d reached", self.conv, DROP_CAP)
            return
        if base is None:
            _s = MATCH.reals.get(oid)
            base = _s.last_px if _s is not None else AI_POS.get(oid, TEAM_SPAWNS[0])
        lo, hi = DROP_RANGE[min(max(level, 1), len(DROP_RANGE)) - 1]
        n = min(random.randint(lo, hi) + self.magic_drop_bonus(), DROP_MAX)   # Magic 14：掉落数加成
        cells = []
        for _ in range(n):
            for _try in range(24):
                cx = base[0] + random.randint(-2, 2)
                cy = base[1] + random.randint(-2, 2)
                if (0 <= cx < MANOR_W and 0 <= cy < MANOR_H
                        and (cx, cy) != base and (cx, cy) not in cells):
                    cells.append((cx, cy))
                    break
        if not cells:
            return
        items = []
        for (cx, cy) in cells:
            iid = DROP_ID_NEXT[0]
            DROP_ID_NEXT[0] += 1
            DROPS[iid] = (cx, cy)
            items.append((iid, cx, cy))       # ★positions = 格坐标（客户端 GetLogicCenterOnPixel → x*16+8）
        bx, by = base[0] * 16 + 8, base[1] * 16 + 8
        msg = build_notify_create_golds(items, base_px=(bx, by))   # base = 逻辑像素（飞散起点）
        self.send_field(msg)
        self.broadcast(msg)         # 多客户端：其他人也要看到掉落
        log.info("conv=%08x DROP x%d @%s oid=%d ids=%s", self.conv, len(items), base, oid,
                 [i for i, _, _ in items])

    def respawn(self):
        """重生：重发 #2（把本机角色重新创建到出生点）+ #11（SetDirector/StartUp）+ #20（技能键复位）。

        限时赛/FFA（2026-10-10）：重生 = 在出生点附近**新建 5×5 初始领地**（一条 `#17` 广播给所有会话）；
        附近找不到整块空地 → **出局**（用户规格：出局条件仅有"重生时初始领地生成失败"）→ `#16` 横幅 + 立即结算。
        """
        self.dead = False
        _manor_msg = None                # ★限时赛重生会建新旗；该 `#17` 与下面的 `#2` 必须**原子同批**（见 `_send_manor_player`）
        if MATCH.mode == MODE_LIMIT:
            _t = self.manor_index
            # ★manorID-per-life：重生的新旗用**本局未用过**的 id（旧旗对象已被客户端删除）
            self.manor_id = alloc_manor_id(_t)
            _spot = create_initial_territory(_t, self.object_id, TEAM_SPAWNS[_t],
                                             manor_id=self.manor_id, broadcast=False)
            if _spot is None:
                self.dead = True
                self.respawn_at = now_ms() + 3_600_000
                MATCH.teams_out.add(_t)
                clear_manor_cells(_t)        # ★出局 → 清其领地格（结算"除领地分外的分数"才正确；用户口径 2026-10-10）
                MATCH.manor_live.pop(_t, None)
                _msg = build_notify_team_out(TEAM_COLORS[_t])
                for _s in list(SESSIONS.values()):
                    if _s.joined and not _s.finished:
                        _s.send_field(_msg)
                log.info("conv=%08x RESPAWN 无空地 → 出局 team=%d", self.conv, _t)
                eval_teams_out()          # ★真人出局后**必须**重跑"仅剩一队→幸存真人完胜"（此前只 AI 那条调了 → 多真人时拍不结算）
                self._finish_match(2, self_out=True)
                return
            self.last_px = _spot
            _manor_msg = build_notify_manor_create(self.manor_id, _spot, TEAM_COLORS[_t],
                                                   2 * TEAM_HALF + 1, 0)
        else:
            self.manor_id = manor_id_of(self.manor_index)   # 团队战：旗由队伍持久持有，不换 id
            self.last_px = self._safe_spawn(self.manor_index)
        # ★重生重写队伍归属（2026-10-09）：原来直接下发存档 ctx（team 恒为 1）→ 重生后又变回 A 队
        #   （颜色/排行榜/可被 A 击杀）。与 join 同口径用 `ctx_with_team`。
        ctx = self._ctx if len(self._ctx) >= SPC_SIZE else load_field_contex(self.account)
        ctx = ctx_with_team(ctx, self.manor_index, manor_id=self.manor_id)
        self.trail.clear()                          # ★重生清旧轨迹（否则残留不可见"轨迹格"→ 被撞即误杀）
        self.trail_set.clear()
        self._prev_cell = None                       # ★重生别从旧位置补格（否则跨图"幽灵轨迹"）
        equip = int.from_bytes(ctx[14:16], "little") if len(ctx) >= 16 else 1
        lvl = ctx[174] if len(ctx) > 174 else 1
        _me = build_notify_player_create(object_id=self.object_id, pos=self.last_px,
                                         name=ctx_name(ctx), account_id=self.account,
                                         team_id=self.manor_id, equip_id=equip,
                                         player_data=ctx)
        self.send_field_many([m for m in (_manor_msg, _me) if m is not None])   # ★本机：`#17`+`#2` 同批
        _send_manor_player(_manor_msg, _me, skip=self)                           # ★他人：同批
        self.send_field(build_notify_player_data(object_id=self.object_id, equip_id=equip,
                                                 flag=lvl, skill_value=self.skill_id))
        self.send_field(build_notify_cooldown_done(self.skill_id))
        # ★重生重设**对局内**经验/等级（2026-10-10）：`#2` 带的是存档 ctx，若不重发这两个属性，
        #   HUD 会回落到存档基线（用户现象"死亡直接清零/回解放前"）。这里回填服务端权威值（已在死亡时扣减）。
        self.send_field(build_notify_property_change(6, self.exp))    # eSPT32_Exp=6
        self.send_field(build_notify_property_change(7, self.level))  # eSPT32_Level=7
        log.info("conv=%08x RESPAWN oid=%d at %s", self.conv, self.object_id, self.last_px)

    def exp_unit_claim(self, cx: int, cy: int):
        """本会话对某水晶格的**抢夺优先级**（Match 级仲裁用）：越小越优先，None=不可拿。

        ★优先级（2026-10-08 第 7 轮·续2，修"归属方"问题）：
          1) **本队领地覆盖**（圈地拾取）→ 返回距离 d（本队内近者优先；**不让仅路过的敌人抢走**）；
          2) 仅邻近（≤ `PICK_EXP_RANGE` 格）→ 返回 `1000 + d`（次优先）；
        - 死亡/等重生中不可拿。
        """
        if self.dead:
            return None
        px, py = self.last_px
        d = max(abs(cx - px), abs(cy - py))
        if 0 <= cx < MANOR_W and 0 <= cy < MANOR_H:
            v = TERRITORY[cy * MANOR_W + cx]
            if v != 0xFF and (v >> 4) == self.manor_index:
                return d                      # ① 圈地覆盖：最高优先
        if d <= PICK_EXP_RANGE:
            return 1000 + d                   # ② 仅路过拾取
        return None

    def take_exp_unit(self, uid: int, cx: int, cy: int):
        """实际拾取（由 `check_exp_pickups()` 仲裁后调用）：F2C #26 + 加经验。"""
        self.send_field(build_notify_collide_exp_unit(uid, self.object_id))
        self.gain_exp(EXP_MANOR_GAIN)
        log.info("conv=%08x PICK exp unit id=%d @(%d,%d) -> exp %d (+%d)", self.conv, uid, cx, cy,
                 self.exp, EXP_MANOR_GAIN)

    def check_drop_pickup(self):
        """掉落物拾取（服务端判定，5Hz；2026-10-08）：

        - 距本机 ≤ PickRange=4 格 → 拾取（客户端补丁已本地吸附，服务端补计数/除物）
        - 掉落格已被**自己领地覆盖** → "圈地拾取"（击杀方领地覆盖拾取）
        判定后发 F2C #9：客户端 → AddFlyEffect + OnCollideDropOut → PickUpCoin(+1) + 除物。
        （拾取计数只有 #9 链路会给：本地 OnCircle 只 SetItemState(3)，不涨 PickUpCoin。）
        """
        if self.dead:                   # ★死亡/等待重生期间不拾取
            return
        if not DROPS:
            return
        px, py = self.last_px
        rng = DROP_PICK_RANGE + self.magic_pickup_bonus_cells()   # Magic 8：拾取范围加成
        take = []
        for iid, (cx, cy) in DROPS.items():
            near = abs(cx - px) <= rng and abs(cy - py) <= rng
            if not near and 0 <= cx < MANOR_W and 0 <= cy < MANOR_H:
                v = TERRITORY[cy * MANOR_W + cx]
                near = v != 0xFF and (v >> 4) == self.manor_index
            if near:
                take.append(iid)
        for iid in take:
            cx, cy = DROPS.pop(iid)
            self.pickup_coin += 1
            msg = build_notify_collide_drop_out(self.object_id, iid)
            self.send_field(msg)
            self.broadcast(msg)
            # 权威兜底：直接下发 prop0=PickUpCoin 总数。
            # （本地吸附会先把物件 SetState(3) 销毁，晚到的 #9 找不到物件 → 客户端不计数；
            #   #23 由 handler 对 director 直接 SetSimple32Property，保证 HUD/计数一致）
            self.send_field(build_notify_property_change(0, self.pickup_coin))
            log.info("conv=%08x PICK drop id=%d @(%d,%d) coins=%d", self.conv, iid, cx, cy, self.pickup_coin)

    # ---- Magic 效果（服务端侧；2026-10-08）----
    def _magic_all(self):
        """当前生效的全部 magic：常驻(被动) + 限时(主动技能，未过期)。元素 = (mid, p1, p2, p3, p4)。"""
        out = list(self.magic_perm)
        now = now_ms()
        for mid, (until, p1, p2, p3, p4) in list(self.magic_active.items()):
            if now < until:
                out.append((mid, p1, p2, p3, p4))
            else:
                del self.magic_active[mid]
        return out

    def magic_pickup_bonus_cells(self) -> int:
        """Magic 8：拾取范围加成（参数 px → 格）。"""
        return sum(p1 for (mid, p1, *_) in self._magic_all() if mid == 8) // 16

    def magic_drop_bonus(self) -> int:
        """Magic 14：被击败方掉落道具数加成。"""
        return sum(p1 for (mid, p1, *_) in self._magic_all() if mid == 14)

    def magic_cdr(self) -> int:
        """Magic 20：冷却缩减合计（万分比）。"""
        return sum(p1 for (mid, p1, *_) in self._magic_all() if mid == 20)

    def magic_score_bonus(self, kind: int) -> int:
        """某类分数的万分比加成合计。kind: 0击杀 1领地 2节奏。

        4/5/6 直接对应；15/16/17/18 为条件型（p1=判定值, p2=分数类型, p3=加成万分比）。
        """
        total = 0
        for (mid, p1, p2, p3, _p4) in self._magic_all():
            if mid == 4 and kind == 0:
                total += p1
            elif mid == 5 and kind == 1:
                total += p1
            elif mid == 6 and kind == 2:
                total += p1
            elif mid == 15 and p2 == kind and p1 in self.music_kinds:
                total += p3
            elif mid == 16 and p2 == kind and self.kill_count >= p1:
                total += p3
            elif mid == 17 and p2 == kind and self.max_combo >= p1:
                total += p3
            elif mid == 18 and p2 == kind and MATCH.teams_out:
                total += p3
        return total

    def _apply_skill_magics(self, skill_id: int, level: int) -> int:
        """主动技能施放：登记其限时 Magic，返回该技能自带的 Magic20 冷缩（万分比）。"""
        row = SKILL_TABLE.get((skill_id, level)) or SKILL_TABLE.get((skill_id, 1))
        if not row:
            return 0
        now = now_ms()
        cdr = 0
        applied = []
        for (mid, tm, p1, p2, p3, p4) in row["magics"]:
            if mid in (1, 3):          # 速度/视野：客户端本地生效，服务端不管
                continue
            if mid == 20:
                cdr += p1
                continue
            if tm > 0:
                self.magic_active[mid] = (now + tm, p1, p2, p3, p4)
                applied.append(mid)
        if applied:
            log.info("conv=%08x MAGIC active %s for skill %d lv%d", self.conv, applied, skill_id, level)
        return cdr

    def gain_exp(self, amount: int):
        self.exp += amount
        self.send_field(build_notify_property_change(6, self.exp))   # eSPT32_Exp=6
        lvl = exp_to_level(self.exp)
        if lvl != self.level:
            self.level = lvl
            log.info("conv=%08x LEVEL UP -> %d (exp=%d)", self.conv, lvl, self.exp)
            self.send_field(build_notify_property_change(7, lvl))    # eSPT32_Level=7
            # ⚠️ 不要在这里补 #20：那会让技能 CD 立刻结束、效果叠加。升级只更新等级/技能等级显示。

    def _reset_match_state(self):
        """新一局：清空本局计分/节奏/击杀明细（同一 conv 的 FieldSession 会被多局复用）。"""
        self.combo = 0
        self.max_combo = 0
        self.combo_score = 0
        self.kill_count = 0
        self.kill_score = 0
        self.pickup_coin = 0
        self.battle_kills = {}
        self.rhythm_counts = [0, 0, 0, 0]
        self.rhythm = 0
        self.client_stru = {}
        self.skill_cd = {}
        self.magic_active = {}
        self.magic_perm = []
        self.music_kinds = set()
        self.exp = 0
        self.level = 1
        self.dead = False
        self.disconnected = False
        self.respawn_at = 0
        self.manor_report_batches = 0
        self.manor_report_cells = 0
        self.finish_deadline = None
        self.hb_rx = 0

    def _finish_match(self, settlement_type: int = 2, self_out: bool = False):
        """对局结束：先"预约"——等 FINISH_GRACE_MS 让客户端把最后一批 `C2F #12` 领地格排空送达，
        再由主循环调用 `_finish_commit()` 真正落盘结算（防止"最后一次圈地"漏结算）。"""
        if self.finished or self.finish_deadline is not None:
            return
        self.finish_type = settlement_type
        self.finish_self_out = self_out
        self.finish_deadline = now_ms() + FINISH_GRACE_MS
        # ★结算名快照（2026-10-10 四测）：AI 显示名取自本局生成时的 `ai_spawned/ai_seq`；若两会话的 `_finish_commit`
        #   之间发生了新局 `territory_reset` 把它们清掉，后结算方会回退成 `AI<oid>`（用户实测 4/6/7-10）。
        #   这里在**本局结束那一刻**冻结一份（同一 tick 内所有会话取到同一份）供 `_finish_commit` 取名。
        self._settle_ai = dict(MATCH.ai_spawned)
        self._settle_aiseq = dict(MATCH.ai_seq)
        log.info("conv=%08x FINISH scheduled type=%d selfOut=%s in %dms (grace for late C2F #12)",
                 self.conv, settlement_type, self_out, FINISH_GRACE_MS)

    def _finish_commit(self):
        """结算落盘（由 `_finish_match` 预约、主循环在宽限期后调用）。

        ★成员级结算（2026-10-08 第7轮）：领地分按**成员归属**（新领地归绘制者、初始领地两人平摊）；
        `teams` 名单按 `MATCH.reals` 填**两个坑位**的真实数据（原来第二坑永远是占位名，两个真人挤在第一位）；
        `playerRank` = 本机在队内的坑位序号（0/1）——原来写死 0 会让两个真人都显示在同一位置。
        """
        import json
        if self.finished:
            return
        settlement_type = self.finish_type
        self_out = self.finish_self_out
        self.finished = True
        write_field_state()                           # ★本场结束 → 更新 busy（供 World 放行下一批；2026-10-09）
        SAVE_DIR.mkdir(parents=True, exist_ok=True)

        def _sess_score(sess):
            """成员个人分 → (all, area, combo)（领地=自己的格 + Magic 加成；与 #14 同口径）。"""
            area = member_area(sess.object_id)
            if area == 0:      # 兜底：客户端 @SCORE 上报的领地格数
                area = (getattr(sess, "client_stru", None) or {}).get("area") or 0
            area += area * sess.magic_score_bonus(1) // 10000
            combo = sess.combo_score + sess.combo_score * sess.magic_score_bonus(2) // 10000
            return area + sess.kill_score + combo, area, combo

        _snap_spawn = getattr(self, "_settle_ai", None) or MATCH.ai_spawned
        _snap_seq = getattr(self, "_settle_aiseq", None) or MATCH.ai_seq

        def _ainame(_oid):
            """AI 显示名：优先用**本局结束时的快照**（见 `_finish_match`），避免被新局 `territory_reset` 清掉。"""
            _aid = _snap_spawn.get(_oid)
            if _aid:
                return f"AI_{_snap_seq.get(_oid, 0)}_{_aid}"
            return ai_display_name(_oid)

        def _slot_data(oid):
            """坑位（1..6）显示数据：真人 → 真实账号/名字/头像/皮肤/个人分；占位 AI → 名额+领地分。"""
            team, ix = SLOT_TEAM.get(oid, 0), SLOT_IDX.get(oid, 0)
            sess = MATCH.reals.get(oid)
            if sess is not None and sess.joined:
                c = sess._ctx if len(sess._ctx) >= SPC_SIZE else load_field_contex(sess.account)
                all_score, _a, _c2 = _sess_score(sess)
                return {"account_id": sess.account, "name": ctx_name(c), "object_id": oid,
                        "equip_id": int.from_bytes(c[14:16], "little", signed=True) if len(c) >= 16 else 1,
                        "head_icon_id": int.from_bytes(c[12:14], "little", signed=True) if len(c) >= 14 else 0,
                        "ladder_star": 0, "all_score": all_score}
            return {"account_id": 0, "name": _ainame(oid), "object_id": oid,
                    "equip_id": 2 + team, "head_icon_id": 0, "ladder_star": 0,
                    "all_score": member_area(oid)}

        # 本机（结算主体）的个人分与显示数据
        my_all, my_area, _combo = _sess_score(self)
        ctx = load_field_contex(self.account)
        my_name = ctx_name(ctx)
        my_equip = int.from_bytes(ctx[14:16], "little", signed=True) if len(ctx) >= 16 else 1

        def _slot_name(oid: int) -> str:
            """击杀明细里的死者名（真人用真名，AI 用名额名）。"""
            s2 = MATCH.reals.get(oid)
            if s2 is not None and s2.joined:
                return ctx_name(s2._ctx)
            return _ainame(oid)

        # 击杀明细 battleInfo：结算「击杀次数」是遍历它里“击杀者=我”的条目求和（CWndSettScore）
        battle_info = []
        for _oid, _cnt in sorted(self.battle_kills.items()):
            battle_info.append({
                "killer_name": my_name, "deader_name": _slot_name(_oid),
                "killer_equip": my_equip, "deader_equip": 1, "count": _cnt,
                "killer_account": self.account, "deader_account": 0,
                "killer_object": self.object_id, "deader_object": _oid,
            })
        # 每"队"的坑位（团队战=1/4、2/5、3/6 各两人；限时赛=每人一支"队"）——2026-10-10 由 TEAM_MEMBER_OIDS 生成
        teams = [[_slot_data(_o) for _o in _members] for _members in TEAM_MEMBER_OIDS]
        for _tt in teams:
            _tt.sort(key=lambda _m: _m["all_score"], reverse=True)
        _my_member_ix = next((ix for ix, _m in enumerate(teams[self.manor_index])
                              if _m["object_id"] == self.object_id), SLOT_IDX.get(self.object_id, 0))
        # 名次：队伍分 = 成员分之和（与客户端排行榜同口径）降序重排；
        # 注意 teamRank/playerRank 是**索引**（客户端内部各自 +1 后取表 m_tblSettlementTeam[team][player]）。
        team_totals = [sum(m["all_score"] for m in t) for t in teams]
        order = sorted(range(len(team_totals)), key=lambda i: team_totals[i], reverse=True)
        if self_out:
            order.remove(self.manor_index)
            order.append(self.manor_index)   # 己方出局 → 挪到最后
        elif settlement_type == 2:
            # ★"其他人都死亡了"（eSettlementType_OthersDie）→ 本队是**唯一存活 = 完胜**，强制第 1。
            #   否则被灭队残留的击杀/连击分可能反超 → 客户端 `bFirst=(teamRank==1)` 为假 → 误显示"出局"
            #   （2026-10-09 用户实测：B 全歼后双方都显示"出局"）。
            order.remove(self.manor_index)
            order.insert(0, self.manor_index)
        my_rank = order.index(self.manor_index)
        teams = [teams[i] for i in order]
        data = {"settlementType": settlement_type, "teamRank": my_rank,
                "playerRank": _my_member_ix,   # ★本机在（按贡献排序后的）成员数组内的位置（0/1）
                "runTime": int((now_ms() - (MATCH.join_ms or self.join_ms)) // 1000) & 0xFFFFFFFF,
                "allScore": my_all,
                "areaScore": my_area,
                "comboScore": _combo,
                "killScore": self.kill_score,
                "killCount": self.kill_count,
                "pickupCoin": self.pickup_coin,
                "rhythm": {"maxCombo": self.max_combo, "totle": sum(self.rhythm_counts),
                           "evaluate": 0, "ary": list(self.rhythm_counts)},
                "battleInfo": battle_info,
                "teams": teams}
        (SAVE_DIR / f"field_result_{self.account}.json").write_text(
            json.dumps(data), "utf-8")
        log.info("conv=%08x MATCH FINISHED type=%d myAll=%d area=%d kill=%d(%d) combo=%d maxCombo=%d coins=%d -> field_result_%d.json",
                 self.conv, settlement_type, my_all, my_area, self.kill_score, self.kill_count,
                 _combo, self.max_combo, self.pickup_coin, self.account)
        _maybe_close_match()      # ★全员结算完 → 关局（否则托管残局会让下一局判成旧局）

    def send_manor_fill(self, cells):
        """把服务端算出的新增领地格子用 F2C #17 **入队**，由主循环按节奏摊开发送。

        客户端 `#17` → `CGameScene::AddManor(id,pos,size,_,color)` → `CManor::Init`，
        `size=16` 正好填 1 格。manorID 复用已有 manor，即扩展同一块领地。
        大闭环一次可上千格（≈28KB），必须摊开，否则突发丢包 → 客户端 ping 暴涨 → 重连循环。
        """
        if not cells or not SEND_MANOR_FILL:
            return
        cells = cells[:MANOR_FILL_MAX]
        # ★用与 `#1` 条目/初始领地**同源**的取色（2026-10-11）：`self.color` 是入局时按 `TEAM_COLORS[team]` 写的，
        #   而限时赛里 `manor_index = oid-1`(0..9)、`team = SLOT_TEAM[oid]`(0..2) **不是一回事** ⇒
        #   填充出来的格子会被上成"队色"而不是自己的色（用户实测"大领地颜色错/被对方看到异色"）。
        _fcol = _manor_color(self.manor_index)
        msgs = [build_notify_manor_create(self.manor_id, (cx, cy), _fcol, side)
                for (cx, cy, side) in FieldSession._squares_for(cells)]
        log.info("PROBE #17 FILL oid=%d manor_id=%d self.color=%d _manor_color(idx=%d)=%d cells=%d",
                 self.object_id, self.manor_id, self.color, self.manor_index,
                 _manor_color(self.manor_index), len(cells))
        self.outbox.extend(msgs)
        for sess in list(SESSIONS.values()):
            if sess is self or not sess.joined:
                continue
            sess.outbox.extend(msgs)

    def drain_outbox(self, limit: int = 24):
        """每轮最多发 limit 条排队载荷（合批成一个 KCP 消息），把 #17 突发摊到 ~百毫秒级。"""
        if not self.outbox:
            return
        n = min(limit, len(self.outbox))
        chunk = self.outbox[:n]
        del self.outbox[:n]
        self.send_field_many(chunk)

    def _squares_for(cells):
        """把格子集合贪心分解成若干正方形 `(cx, cy, side)`（`CManor::Init` 只能填正方形）。"""
        remaining = set(cells)
        out = []
        while remaining:
            y0 = min(y for (_, y) in remaining)
            x0 = min(x for (x, yy) in remaining if yy == y0)
            s = 1
            while True:
                nxt = s + 1
                ok = True
                for yy in range(y0, y0 + nxt):
                    for xx in range(x0, x0 + nxt):
                        if (xx, yy) not in remaining:
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    break
                s = nxt
            for yy in range(y0, y0 + s):
                for xx in range(x0, x0 + s):
                    remaining.discard((xx, yy))
            out.append((x0 + (s >> 1), y0 + (s >> 1), s))
        return out

    def broadcast_score(self):
        broadcast_score()   # Match 级权威（模块函数；避免各会话各发一份互相覆盖）

    def _output(self, seg: bytes):
        n = len(seg)
        hdr = bytes([((n >> 8) + 4) & 0xFF, n & 0xFF])
        try:
            self.sock.sendto(hdr + seg, self.addr)
        except OSError:
            pass

    def send_field(self, payload: bytes):
        """payload = [1字节 field msgID][body]，包一层 BE16 长度后交给 KCP。"""
        if self.finished:          # 结算后不再发送，避免客户端拆线时收到数据导致 use-after-free
            return
        framed = struct.pack(">H", len(payload)) + payload
        self.kcp.send_now(framed, now_ms())

    def send_raw(self, data: bytes):
        """原始字节直接进 KCP 流（如心跳回应 0xFF）。"""
        self.kcp.send_now(data, now_ms())

    def on_datagram(self, addr, data: bytes):
        self.addr = addr
        self.last_seen_ms = now_ms()
        if len(data) < 2:
            return
        chan = data[0]
        if chan >= 4:                        # KCP 通道
            n = data[1] | ((chan - 4) << 8)
            seg = data[2:2 + n]
            # 客户端重连：同 conv、新 KCP（sn 从 0 开始）。旧 rcv_nxt 会把新握手当重复包丢弃 → 重置。
            # 仅在明显空闲后（>1.5s）才判定为重连，避免把重传当重连造成死循环。
            now = now_ms()
            if len(seg) >= 24 and seg[4] == 81:   # IKCP_CMD_PUSH
                sn = struct.unpack_from("<I", seg, 12)[0]
                if sn == 0 and self.kcp.rcv_nxt != 0 and (now - self.last_seen_ms) > 1500:
                    log.info("conv=%08x client reconnected (sn=0) -> KCP reset", self.conv)
                    self.kcp.reset()
                    self.joined = False
            self.last_seen_ms = now
            self.kcp.input(seg)
        else:                                # 裸 shell 帧（理论不走这里）
            log.info("plain datagram chan=%d data=%s", chan, data[:24].hex())
            self._handle_plain(data[2:])
        self.kcp.update(now_ms())
        out = self.kcp.recv_data
        if out:
            self.kcp.recv_data = []
            for d in out:
                self._handle_kcp_message(d)

    def _handle_plain(self, data: bytes):
        # 期望 [BE16 len][payload]
        if len(data) >= 2:
            ln = struct.unpack_from(">H", data, 0)[0]
            self._handle_field_payload(data[2:2 + ln])

    def _handle_kcp_message(self, d: bytes):
        # KCP 消息里可能先跟一个心跳字节 0xFE，其后是若干 [BE16 len][payload]。
        # ⚠️ 单字节 0xFE 心跳以前因 `len(d) > 1` 条件**完全不进日志**（诊断盲区）——现在全部记录。
        if 0xFE in d or len(d) <= 4:
            log.info("KCP payload %s", d.hex())
        i = 0
        while i < len(d):
            if d[i] == 0xFE:
                self.hb_rx += 1
                log.info("conv=%08x HEARTBEAT rx #%d -> reply 0xFF", self.conv, self.hb_rx)
                self.send_raw(bytes([0xFF]))   # 心跳回应
                i += 1
                continue
            if i + 2 > len(d):
                break
            ln = struct.unpack_from(">H", d, i)[0]
            if i + 2 + ln > len(d):
                self._handle_field_payload(d[i:])
                break
            self._handle_field_payload(d[i + 2:i + 2 + ln])
            i += 2 + ln

    def _handle_field_payload(self, payload: bytes):
        if not payload:
            return
        msg_id = payload[0]
        body = payload[1:]
        # 调试：记录所有 C2F（找技能/碰撞等未识别消息）。看够了可删。
        if msg_id not in (2, 3, 4, 7, 8):   # 移动/位置/地块/脚本/节奏 太频繁，静音
            log.info("C2F #%d len=%d payload=%s", msg_id, len(payload), payload[:40].hex())
        if msg_id == C2F_CHECK_CONNECT:
            # 客户端(重)连接 = 新一局：解除"结算后停止发送"的封印，否则 #18 会被跳过 → 永远进不去
            self.finished = False
            self.joined = False
            log.info("C2F #9 CheckConnect")
            self.send_field(bytes([F2C_CHECK_CONNECT_REPLY]))
        elif msg_id == C2F_QUERY_JOIN_ROOM:
            account = int.from_bytes(body[0:8], "little") if len(body) >= 8 else 0
            key_low = int.from_bytes(body[8:12], "little") if len(body) >= 12 else 0
            key_high = int.from_bytes(body[12:16], "little") if len(body) >= 16 else 0
            log.info("C2F #0 QueryJoinRoom account=%d key=%08x%08x", account, key_high, key_low)
            self.account = account
            _ros = load_match_roster()                  # ★World 预备窗名单（60s 内有效；无/过期 → {}）
            # ★匹配（现阶段）：所有客户端进同一场 MATCH；真人按槽位表占坑，其余坑 = 占位 AI。
            #   本场没有"别人在打" → 视为新一场，重置对局状态（领地/水晶/掉落/真人表）。
            others = [s for _o, s in MATCH.reals.items() if s is not self and s.joined and not s.finished]
            # ★限时局：本局时间已走完 → 直接当新局（防"托管残局的陈旧 join_ms → 倒计时 0 → 立即结算 → 循环"）
            _expired = (MATCH.mode == MODE_LIMIT and MATCH.join_ms
                        and (now_ms() - MATCH.join_ms) >= MATCH_LIMIT_MS)
            new_match = (not MATCH.started) or (not others) or bool(_expired)
            if new_match:
                territory_reset()
                MATCH.roster = _ros                       # ★World 预备窗名单（无/过期 → 回退占坑顺序）
                if MATCH.roster:
                    log.info("新局：使用 World roster %s", MATCH.roster)
                MATCH.exp_units.update({uid: (cx, cy) for uid, cx, cy in build_exp_units()})
            # ★准入：
            #   团队战（2026-10-09）：**名单内 / 本局进过** → 放行；否则（开局后新人 / 爆满溢出）→
            #     `F2C #10 NotifyFieldKick` 拒绝（弃用"第二位进场顶替同队 AI"）。
            #   限时赛（FFA，2026-10-10）：**随时可进场直到满员**（`LIMIT_MAX`）；满员才拒。
            _ros_slot = (next((s for s, a in MATCH.roster.items() if a == account), None)
                         if MATCH.mode == MODE_TEAM else None)
            _reuse = next((o for o, s2 in MATCH.reals.items()
                           if s2 is not self and s2.account == account), None)
            # ★出局拒绝重进（2026-10-10 四测）：本局**未关闭**前，坑位已"出局"的账号不得重进
            #   （否则会以"无领地形态"混入，且在场的人看不到其角色）。 → F2C #10 NotifyFieldKick（HideMsg 气泡+断线）。
            _known = (_reuse if _reuse is not None
                      else (_ros_slot if _ros_slot is not None else MATCH.account_slot.get(account)))
            if _known is not None and SLOT_TEAM.get(_known) in MATCH.teams_out:
                self.send_field(build_notify_field_kick())
                log.info("conv=%08x 拒绝重进 account=%d：坑位 %d 已出局（teams_out=%s）→ #10",
                         self.conv, account, _known, sorted(MATCH.teams_out))
                return
            if MATCH.mode == MODE_TEAM:
                if not (_reuse or _ros_slot or account in MATCH.account_slot) and (MATCH.roster or MATCH.reals):
                    self.send_field(build_notify_field_kick())
                    log.info("conv=%08x 拒绝进场 account=%d（roster=%s, reals=%s）→ #10 爆满提示",
                             self.conv, account, MATCH.roster, sorted(MATCH.reals))
                    return
            elif _reuse is None and account not in MATCH.account_slot:
                _free = [o for o in _real_slot_order() if o not in MATCH.reals]
                if not _free:
                    self.send_field(build_notify_field_kick())
                    log.info("conv=%08x 限时赛满员 %d 人 → 拒绝 account=%d",
                             self.conv, len(MATCH.reals), account)
                    return
            self._reset_match_state()
            item_entries, item_n = build_outer_items()
            # ★坑位分配（2026-10-10 移到 `#1` 之前：迟到者要先对齐/重建坑位领地，再快照进 `#1`）
            #   顺序：`_real_slot_order()` 中第一个未被真人占用的**未出局**坑位；不足时复用首个。
            _reuse = next((o for o, s in MATCH.reals.items()
                           if s is not self and s.account == account), None)
            _order = _real_slot_order()
            _prior = MATCH.account_slot.get(account)
            if _prior is not None and _prior in MATCH.reals:
                _prior = None                        # 该坑位已被别人占 → 不复用
            if _reuse or _ros_slot or _prior:
                oid = _reuse or _ros_slot or _prior
            else:
                _cands = [o for o in _order
                          if o not in MATCH.reals and SLOT_TEAM[o] not in MATCH.teams_out]
                if MATCH.mode == MODE_LIMIT:
                    # ★限时赛迟到者：优先"从未放过 AI"的坑位（避免顶替占位 AI 造成的客户端状态残留：
                    #   对方看不到领地 / 开局位置错 / 后续死亡处理崩溃——2026-10-10 实测）
                    _fresh = [o for o in _cands if o not in MATCH.ai_spawned
                              and o not in AI_POS and o not in MATCH.ai_dead_until]
                    if _fresh:
                        _cands = _fresh
                oid = _cands[0] if _cands else next(
                    (o for o in _order if o not in MATCH.reals), _order[0])
            _takeover = (oid in AI_POS or oid in MATCH.ai_dead_until or oid in MATCH.ai_spawned)
            if _ros_slot:
                log.info("conv=%08x account=%d 按 World roster 分配坑位 %d", self.conv, account, _ros_slot)
            if _reuse:
                log.info("conv=%08x account=%d 重连 → 复用坑位 %d", self.conv, account, _reuse)
            elif _takeover:                                 # 占位 AI（可能正处死亡 CD）→ 真人顶替
                AI_POS.pop(oid, None)
                AI_DEAD.discard(oid)
                MATCH.ai_dead_until.pop(oid, None)              # ★防"真人坑位被假人重生夺舍"
                MATCH.ai_spawned.pop(oid, None)                 # ★限时赛：该坑位归真人（AI 渐增不再占它）
                MATCH.ai_seq.pop(oid, None)
                log.info("conv=%08x slot %d 由占位 AI 顶替为真人", self.conv, oid)
            team = SLOT_TEAM[oid]
            # ★探针（2026-10-11 用户请求）：对齐"错误初始/新圈领地颜色"用
            log.info("PROBE JOIN conv=%08x account=%d oid=%d mode=%d manor_index=%d takeover=%s reuse=%s",
                     self.conv, account, oid, MATCH.mode, team, bool(_takeover), _reuse is not None)
            self.object_id = oid
            self.manor_index = team
            self.color = TEAM_COLORS[team]
            self.last_px = TEAM_SPAWNS[team]
            _new_spot = None
            _restore_manor = None
            if _reuse is not None or _prior is not None:
                # ★重连/重进（同一坑位回来）：服务端领地仍在 → 沿用**当前** manorID（不新建 id）；
                #   对方客户端处理这个 `#2`（同 objectID 已存在）时会先把旧玩家从 manor 移除
                #   （`CManor::RemovePlayer`）→ 对方那侧"领地（和线）丢失" → `#2` 之后再补发全量领地格。
                #   ★位置：沿用断线前的位置（旧会话/托管坑位里存着）——否则本机重生到出生点、对方仍在原位置（实测不一致）。
                _prev = MATCH.reals.get(oid)
                if _prev is not None and _prev is not self:
                    self.last_px = _prev.last_px
                    self.trail = list(_prev.trail)           # ★重连继承旧轨迹（服务端权威判死 + A1 回放都要）
                    self.trail_set = set(_prev.trail_set)
                MATCH.trusteeship.discard(oid)               # ★解除断线托管
                self.manor_id = manor_id_of(team)
                _restore_manor = team
            if (territory_score(team) == 0) or _takeover or (team not in MATCH.manor_live):
                # ★入局才建领地（不再预建）+ **manorID-per-life**（2026-10-10 用户决策）：
                #   每次新建旗都分配**本局未用过**的 id（首次=基 id，其后 11+）——旧的空旗对象已被客户端
                #   `CManor::RemovePlayer` 删除，复用其 id 会命中已释放内存 → 崩溃（见 changelog"崩溃根因定位"）。
                #   `broadcast=False`：广播放到本机 `#2` **之后**（对方客户端处理"顶替 `#2`"时会先移除旧对象）。
                self.manor_id = alloc_manor_id(team)
                _s = create_initial_territory(team, oid, TEAM_SPAWNS[team], broadcast=False,
                                              manor_id=self.manor_id)
                if _s is not None:
                    self.last_px = _s                     # 玩家位置与领地中心对齐（修"开局位置错误"）
                    _new_spot = _s
            elif _reuse is None and _prior is None:
                # 坑位领地已存在（团队战第二人 / 继承离开者的旗）：沿用该旗当前 id，不新建
                self.manor_id = manor_id_of(team)
                if MATCH.mode == MODE_TEAM:
                    # ★团队战第二人入局：恢复"棋盘平摊"成员归属（85/84 口径）
                    split_team_manor_owners(team)
            if MATCH.mode == MODE_TEAM:
                # ★不再预建 → 把**占位 AI 所属队**的旗在本次入局时补齐（否则纯 AI 的 B/C 队没有领地）；
                #   必须在 `#1` 快照之前建好，本机网格才能带上。
                for _o2 in sorted(SLOT_TEAM):
                    if _o2 in MATCH.reals or _o2 == oid:
                        continue
                    _t2 = SLOT_TEAM[_o2]
                    if territory_score(_t2) == 0:
                        create_initial_territory(_t2, _o2, TEAM_SPAWNS[_t2],
                                                 manor_id=alloc_manor_id(_t2))
                        split_team_manor_owners(_t2)
            # ★(a) 回退（2026-10-11 18:40）：`#17` 的"设色"对**本机自己的旗**是**必要**的 ——
            #   用户实测"本地玩家看自己初始领地颜色错、房主看正常、重生才恢复" = 本机少了这次设色；
            #   而"孪生旗/残留格"已由**客户端 `GetManor(id)` 活旗判定 + `#13`/`#24` 清理**覆盖 ⇒
            #   不必再靠"剔自己的格"。恢复"剔格 + `#17` 补发"（补发的色已与 `#1` 条目同源 `_manor_color`）。
            grid, _migrated = build_join_grid(self.manor_index)
            manor_entries = build_manor_entries()
            # ★倒计时口径（2026-10-08）：`+10` = 剩余时间（GetTimeRemain）。用 **Match 级开始时间**算"剩余"，
            #   否则后加入者会拿到满 300s → 两个客户端的倒计时不同步（旧问题）。
            _remain = MATCH_LIMIT_MS
            if MATCH.join_ms:
                _remain = max(0, MATCH_LIMIT_MS - (now_ms() - MATCH.join_ms))
            succeed = build_answer_join_room_succeed(scene_id=1, map_field=0,
                                                      flag=(1 if MATCH.mode == MODE_LIMIT else 2),
                                                      field10=_remain,
                                                      manor_count=len(TEAM_SPAWNS),
                                                      manor_grid=grid, extra=manor_entries,
                                                      item_count=item_n, item_entries=item_entries)
            self.send_field(succeed)
            for _mig_m, _mig_id in _migrated.items():
                # ★本项目已迁移（per-life 新 id）：网格里已剔除 → 用 `#17` 给**本机**补发
                broadcast_manor_cells(_mig_m, manor_id=_mig_id, only=self)
            # ★★ 2026-10-11（关键补齐）：`build_join_grid` 把**本机自己的格**从 `#1` 网格里剔除了，
            #   而上面只补发"live != 基id"的旗 ⇒ **live == 基id 时，自己的格既不进网格也不补发** ✗
            #   ⇒ 客户端那些格仍挂在上一次会话的旧旗对象（或分散在 per-life 多面旗）上 ⇒ 幽灵/HUD% 掉/拖不出线。
            #   ⇒ 一律**全量补发一次自己的旗**（`#17` 会走 `AddManor`→工厂(已改为复用同一对象)→`Init`
            #   ⇒ 其覆盖到的格都会**改挂到"当前活旗 id"** ✓）。走 outbox 摊发，避免突发。
            try:
                if self.manor_index is not None:
                    broadcast_manor_cells(self.manor_index, manor_id=self.manor_id, only=self)
                    log.info("join: 自己的旗全量补发 #17 manor=%d(id=%d)", self.manor_index, self.manor_id)
            except Exception as _e:
                log.info("join: 自己旗补发失败 %s", _e)
            MATCH.reals[oid] = self
            MATCH.account_slot[account] = oid             # ★本局记录（重连复用坑位）
            write_field_state()                           # ★落盘给 World 判断有无空位（2026-10-09）
            ctx = load_field_contex(account)
            # ★修正队伍归属（2026-10-09）：见 `ctx_with_team` 注释。踩坑：`#2` 对真人整份下发存档 ctx，
            #   里面的 team 字段恒为 1 → 真人全被判成 A 队（颜色/排行榜）。
            ctx = ctx_with_team(ctx, team, manor_id=self.manor_id)
            self._ctx = ctx
            equip = int.from_bytes(ctx[14:16], "little") if len(ctx) >= 16 else 1
            # 主动技能：ctx +18 = skillID, +174 = skillMaxLevel
            skill_id = int.from_bytes(ctx[18:20], "little", signed=True) if len(ctx) >= 20 else 0
            skill_lvl = ctx[174] if len(ctx) > 174 else 1
            # 被动技能（ctx +175 i16[5] ID / +185 u8[5] 等级）→ 常驻 Magic（服务端侧生效）
            self.magic_perm = []
            for _k in range(min(5, MAX_PASSIVE_SKILL)):   # 仅前 3 槽有效（见 world_server 注释）
                if len(ctx) < 187:
                    break
                _pid = int.from_bytes(ctx[175 + 2 * _k:177 + 2 * _k], "little", signed=True)
                _plv = ctx[185 + _k] if len(ctx) > 185 + _k else 0
                _row = (SKILL_TABLE.get((_pid, _plv)) or SKILL_TABLE.get((_pid, 1))) if _pid else None
                if _row:
                    for (_mid, _tm, _p1, _p2, _p3, _p4) in _row["magics"]:
                        if _mid not in (1, 3):     # 速度/视野客户端本地处理
                            self.magic_perm.append((_mid, _p1, _p2, _p3, _p4))
            # 测试覆盖：RE0_TEST_PASSIVES="101:6,104:6,114:6"（绕过存档装备，便于验证 Magic 效果）
            for _spec in (os.environ.get("RE0_TEST_PASSIVES") or "").split(","):
                try:
                    _pid, _plv = (int(x) for x in _spec.strip().split(":"))
                except ValueError:
                    continue
                _row = SKILL_TABLE.get((_pid, _plv)) or SKILL_TABLE.get((_pid, 1))
                if _row:
                    for (_mid, _tm, _p1, _p2, _p3, _p4) in _row["magics"]:
                        if _mid not in (1, 3):
                            self.magic_perm.append((_mid, _p1, _p2, _p3, _p4))
            # 本局音乐类型（Magic 15）：ctx musicID(+16) → music.txt kind 集合；RE0_MUSIC_TYPE 可覆盖
            _mid = int.from_bytes(ctx[16:18], "little") if len(ctx) >= 18 else 0
            self.music_kinds = ({_MUSIC_TYPE_OVERRIDE} if _MUSIC_TYPE_OVERRIDE
                                else set(MUSIC_KINDS.get(_mid, ())))
            log.info("conv=%08x JOIN oid=%d team=%d PASSIVE=%s MUSIC id=%d kinds=%s",
                     self.conv, oid, team, self.magic_perm, _mid, sorted(self.music_kinds))
            # ★#2 玩家列表：本机 + 已在场真人 + 其余坑位的占位 AI
            self.send_field(build_notify_player_create(object_id=oid, pos=self.last_px,
                                                       name=ctx_name(ctx), account_id=account,
                                                       team_id=self.manor_id, equip_id=equip,
                                                       player_data=ctx))
            for _o, _s in list(MATCH.reals.items()):
                if _o == oid:
                    continue
                _c = _s._ctx
                self.send_field(build_notify_player_create(
                    object_id=_o, pos=_s.last_px, name=ctx_name(_c), account_id=_s.account,
                    team_id=manor_id_of(_s.manor_index),
                    equip_id=int.from_bytes(_c[14:16], "little") if len(_c) >= 16 else 1,
                    player_data=_c))
            _ai_present = (sorted(o for o in MATCH.ai_spawned if o not in MATCH.ai_dead_until)
                           if MATCH.mode == MODE_LIMIT
                           else [o for o in sorted(SLOT_TEAM) if o not in MATCH.reals])
            # ★占位 AI：团队战=补齐**所有**空坑（避免名单空洞→客户端卡死）；
            #   限时赛=只补**已按时间线生成**的（AI 渐增，见 `_limit_ai_ramp`）。
            for _o in _ai_present:
                if _o in MATCH.reals:
                    continue
                _t, _ix = SLOT_TEAM[_o], SLOT_IDX[_o]
                _sx, _sy = TEAM_SPAWNS[_t]
                _px = (min(MANOR_W - 1, _sx + (0 if MATCH.mode == MODE_LIMIT else 2 + 3 * _ix)), _sy)
                AI_POS[_o] = _px
                self.send_field(build_notify_player_create(
                    object_id=_o, pos=_px,
                    name=ai_display_name(_o),
                    account_id=0, team_id=manor_id_of(_t), equip_id=2 + _t))
            # ★广播顺序（2026-10-10 关键修正）：给**他人**的顺序必须是 **先 `#17`（新旗）→ 再 `#2`（玩家）**！
            #   对方客户端在 `#2` 里用 ctx `SPC_TEAM_ID` 去 `GetManor(id)` 绑定玩家 `+292`；若那一刻旗还不存在
            #   → `+292=null` → `CPlayer::OnSetPosition` 开头 `if (*(+292)==0) return` 直接跳过"线"逻辑
            #   → **对方永远看不到该玩家的轨迹线**（迟到者症状），旗颜色也只是"之后才建"的观感。
            #   本机路径本就是 `#1`/`#17` 在 `#2` 之前（所以本机正常）——这里把**他人**路径对齐。
            #   per-life 下新 id ≠ 旧旗 id → 随后 `#2` 的 `RemovePlayer` 只清旧旗，不影响新旗。
            _skip_others = (_reuse is not None) or (_prior is not None and not _takeover)
            _pmsg = (None if _skip_others else
                     build_notify_player_create(object_id=oid, pos=self.last_px, name=ctx_name(ctx),
                                                account_id=account, team_id=self.manor_id,
                                                equip_id=equip, player_data=ctx))
            if _new_spot is not None:
                # ★`#17`(新旗)+`#2`(玩家) **原子同批**：先建旗再绑人、中间不插帧 → 既保证 `+292` 绑定（能画线），
                #   又消除"建旗那一瞬被本地圈地踩到 → peer-kill 读无 owner 旗 → fault 0x124"的窗口（t28/t29/t30）。
                _mmsg = build_notify_manor_create(self.manor_id, _new_spot, TEAM_COLORS[team],
                                                  2 * TEAM_HALF + 1, 0)
                _send_manor_player(_mmsg, _pmsg, skip=self)
                log.info("conv=%08x 入局建旗广播(+#2 同批) manor=%d(id=%d) oid=%d at (%d,%d)", self.conv,
                         team, self.manor_id, oid, _new_spot[0], _new_spot[1])
            elif _restore_manor is not None and not _skip_others:
                # ★重连/重进：把该 manor 的全量领地补回给其他客户端（修"对方一侧看到我的领地丢失"）
                broadcast_manor_cells(_restore_manor, skip=self, manor_id=self.manor_id)
                if _pmsg is not None:
                    self.broadcast(_pmsg, exclude_self=True)
            elif _pmsg is not None:
                # ⚠️ 重连/重进（`_skip_others`）**不发**：对方客户端对"同 objectID 已存在"的 `#2` 会先
                #   `DestroyPlayer+CManor::RemovePlayer` 再重建 → 实测崩（t25/t26）。他们的旧角色本来就活着。
                self.broadcast(_pmsg, exclude_self=True)
            else:
                log.info("conv=%08x 重连：不给其他客户端发重建 #2（避免对方客户端销毁/重建崩溃）", self.conv)
            # ✗ A1（#4 回放重画线）已回退：实测客户端**不是靠 #4 画远程线**，线没回来；
            #   且自身 #4 回放疑致客户端卡死。彻底解决须 A2（客户端注入），见 changelog/TODO。
            # ★让本机进入“可玩”状态：handler 会 SetDirector(本机)+StartUp（镜头跟随、方向键可用）
            # ★+8 = 主动技能等级（写 fightcalc+36，CPlayer::UseSkill 默认技能等级就取它；
            #   不填 → GetSkill(id,0) 找不到 → 技能放不出）；+9 = skillID。
            self.send_field(build_notify_player_data(object_id=oid, equip_id=equip,
                                                     flag=skill_lvl, skill_value=skill_id))
            # 设对局内经验/等级（eSPT32_Exp=6 / Level=7）。必须在 #11(SetDirector) 之后，
            # 否则 CPlayerClientLua:OnSetActiveSkill 因 self~=director 被忽略 → 技能等级显示为空。
            # ⚠️ 升级路径会重置技能 CD，所以 #20 必须放在它后面。
            self.skill_id = skill_id
            self.send_field(build_notify_property_change(6, 0))
            self.send_field(build_notify_property_change(7, 1))
            # ★★ 重连/入局：把"面积/连击/击杀"这几项**本局累积值**补发给本人（2026-10-11 用户实测：
            #   重连后这些都不再同步回来、结算也没有 ⇒ 因为此前**只在事件发生时增量发**，重连不回补）。
            #   属性号（§8.5 表）：13=MaxAreaScore / 16=KillScore / 17=AreaScore / 18=ComboScore / 5=MaxComboCount
            _my_area = member_area(oid)
            self.send_field(build_notify_property_change(17, _my_area))                 # 当前面积分（HUD 左上角）
            self.send_field(build_notify_property_change(13, getattr(self, "area_max", _my_area)))
            self.send_field(build_notify_property_change(16, int(getattr(self, "kill_score", 0))))
            self.send_field(build_notify_property_change(18, int(getattr(self, "combo_score", 0))))
            self.send_field(build_notify_property_change(5, int(getattr(self, "combo_max", 0))))
            log.info("join: 分数回补 oid=%d area=%d kill=%d combo=%d maxCombo=%d",
                     oid, _my_area, int(getattr(self, "kill_score", 0)),
                     int(getattr(self, "combo_score", 0)), int(getattr(self, "combo_max", 0)))
            # ★#20 放最后：清掉升级路径可能重置的技能 CD，并启用技能键（默认 disabled）
            self.send_field(build_notify_cooldown_done(skill_id))
            # 经验地块（#25）：服务端指定 unit id，拾取由服务端判 #26（全 Match 共享）
            self.exp = 0
            self.level = 1
            self.send_field(build_notify_exp_manor_create(
                [(uid, cx, cy) for uid, (cx, cy) in MATCH.exp_units.items()]))
            log.info("-> F2C #25 NotifyExpManorCreate x%d", len(MATCH.exp_units))
            # （2026-10-08 移除 join 时的测试掉落：ids 语义纠正为**对象ID**，
            #   旧 ids [0,0,15,15,15] 系误用；掉落物现由击杀产生 → on_enemy_killed → _spawn_death_drops）
            # 说明：#22 NotifyObservedPlayer 是“观战”消息，会打开观战 UI，这里不发。
            if SEND_OBSERVED:
                self.send_field(build_notify_observed_player(account))
            self.finished = False          # 重进需重置（同一 conv 的会话会复用）
            self.join_ms = now_ms()
            self.joined = True
            self._join_ms = now_ms()          # ★入局时刻（`@ENEMYOUT` 1s 静默窗用；2026-10-11）
            # ★轨迹线同步（re0hook `#24 LineSync`，2026-10-11）：把**其他真人当前在手**的线格发**本人**重建。
            #   必须在 `#2`（建玩家）/`#11`（SetDirector）之后——re0hook handler 靠 `GetCharacterByID` 取人、
            #   读 `player+292` 取旗；两者缺一都会跳过该条线（不会崩）。
            _lines = collect_line_sync()
            # ★2026-10-11：给**每个在场真人**补一条 `nCells=0` 的"仅检查"条目 —— re0hook 的 `#24` handler
            #   对这类条目**只做"旗对象重绑"**（把 `player+292` 绑到真正拥有格子的那面旗）。原因：重绑
            #   原先只在"有轨迹线的玩家"条目上跑 ⇒ 没在画线的玩家（=`collect=(空)`）永远得不到重绑 ⇒
            #   "自己领地是幽灵/拖不出线/HUD 0%"。
            _have = {o for (o, *_r) in _lines}
            for _o2, _s2 in sorted(MATCH.reals.items()):
                if _o2 not in _have:
                    _lines.append((_o2, manor_id_of(_s2.manor_index), []))
            log.info("-> F2C #24 LineSync collect=%s", [(_o, _m, len(_c)) for _o, _m, _c in _lines] or "(空)")
            if _lines:
                self.send_field(build_line_sync(_lines))
            self.broadcast_score()
            log.info("-> F2C #1 AnswerJoinRoomSucceed (%d B) + #2 self/others/AI + #11 PlayerData(equip=%d) reals=%s",
                     len(succeed), equip, sorted(MATCH.reals))
        elif msg_id == C2F_NATIVE_MOVE_TO:
            # ★采样原始载荷：前 5 条 + **盾激活期间每秒 1 条**（解码 last_px 被谁覆盖）
            _shield = self.magic_active.get(7)
            _shielded = bool(_shield) and now_ms() < _shield[0]
            if getattr(self, "_move_log", 0) < 5 or (_shielded and now_ms() - getattr(self, "_move_log_ms", 0) > 1000):
                self._move_log = getattr(self, "_move_log", 0) + 1
                self._move_log_ms = now_ms()
                log.info("conv=%08x C2F #2 move raw=%s shield=%s", self.conv, payload[:20].hex(), _shielded)
            if len(body) >= 8:
                px = int.from_bytes(body[0:2], "little")   # posX (logic)
                py = int.from_bytes(body[2:4], "little")   # posY
                tx = int.from_bytes(body[4:6], "little")   # targetX (logic)
                ty = int.from_bytes(body[6:8], "little")   # targetY
                speed = int.from_bytes(body[8:10], "little") if len(body) >= 10 else 0   # this+56（速度）
                cx, cy = (px // 16) & 0xFF, (py // 16) & 0xFF
                tcx, tcy = (tx // 16) & 0xFF, (ty // 16) & 0xFF
                self.last_move_cells = (cx, cy, tcx, tcy)
                sx, sy = cx, cy
                # ★轨迹只沿"**上一位置 → 当前位置**"补格；**不朝 target 预走**（2026-10-09 实测）：
                #   `C2F #2` 的 target 是**滑动目标**（客户端将要去），pos 才是当前格。原来朝 target 逐格预走
                #   → 凭空生成客户端还没走到的轨迹格 → 对方走位扫过就"远端撞线"，而人根本不在附近。
                fx, fy = getattr(self, "_prev_cell", None) or (cx, cy)
                steps = 0
                while (fx, fy) != (cx, cy) and steps < 512:
                    if cx > fx:
                        nx, ny = fx + 1, fy
                    elif cx < fx:
                        nx, ny = fx - 1, fy
                    elif cy > fy:
                        nx, ny = fx, fy + 1
                    elif cy < fy:
                        nx, ny = fx, fy - 1
                    else:
                        break
                    res = self.advance((nx, ny))
                    # ★真人同格/对穿 → **双方同死**（用户 2026-10-09 确认）。必须**先于**撞线判定：
                    #   对方的"当前格"也一定在其 `trail_set` 里（`advance` 把当前格也入轨迹），
                    #   若先判撞线 → 只杀线主、撞人者活 → 空地正面对撞"随机死一个"（日志实测 TRAIL KILL 抢占 COLLIDE）。
                    if not self.dead and self._check_player_collide((nx, ny)):
                        break
                    # ★撞敌方轨迹线 → 线主死（切割击杀；用户 2026-10-09 确认）。判死则本段移动中止。
                    if not self.dead and self._check_trail_kill((nx, ny)):
                        break
                    if res and res[0] == "fill":
                        # 服务端算出的新增领地 → 正方形 #17 下发（本机绘制 + 其他人同步）
                        self.send_manor_fill(res[1])
                        self.check_ai_kills(res[1])
                        self.broadcast_score()
                    fx, fy = nx, ny
                    steps += 1
                self._prev_cell = (cx, cy)
                if self.last_px != (sx, sy):
                    self.last_move_ms = now_ms()   # ★对撞窗口：只有**真正位移**才刷新"我在动"
                self.last_px = (sx, sy)   # ★当前格取**消息里的 pos**（=客户端权威坐标）；
                                          #   不能用步进结果 cx,cy —— 客户端"一步"常是**整段滑动**（如 23→119），
                                          #   步进受 64 步上限截断，会把坐标算到 64 格开外（盾/拾取全错，2026-10-08 实证）
                # ★广播移动给别人（F2C #4）：**按轴向整段发一次**（编码支持一次 N 格）+ 客户端上报速度；
                #   逐格发会让对方把每格当成一次瞬移 → "朝某个方向瞬移到边缘"
                if tcx != sx:
                    self.broadcast(build_notify_player_move_to(self.object_id, from_px=(sx, sy),
                                                               to_px=(tcx, sy), speed=speed),
                                   exclude_self=True)
                if tcy != sy:
                    self.broadcast(build_notify_player_move_to(self.object_id, from_px=(tcx, sy),
                                                               to_px=(tcx, tcy), speed=speed),
                                   exclude_self=True)
            else:
                log.info("C2F #2 MoveTo short payload=%s", payload.hex())
        elif msg_id == C2F_POS_SYNC:
            # [3][u16 x][u16 y][u32 t] —— "位置/时间同步"。
            # ⚠️ 实测：按此解码出的 x 常为 0/乱跳（坐标系或偏移与假设不同）→ **不再用它更新 `last_px`**
            #    （`last_px` 只信 `C2F #2` 的移动目标格；否则"盾贴身判定/拾取距离"全错——2026-10-08 实证）。
            #    留 3 条采样日志，便于日后正确解码该消息。
            if getattr(self, "_possync_log", 0) < 3:
                self._possync_log = getattr(self, "_possync_log", 0) + 1
                log.info("conv=%08x C2F #3 pos-sync raw=%s (ignored for last_px)", self.conv, payload[:16].hex())
        elif msg_id == C2F_MANOR_UNIT:
            # C2F #4 = 客户端上报"已画的新地块" `[4][u8 x][u8 y][u8 val]`（稀疏，不用于分数）
            if len(payload) >= 4:
                self.on_client_manor_cell(payload[1], payload[2])
        elif msg_id == C2F_MANOR_CELLS:
            # ★方案C：客户端领地格增量上报（libShellClient 补丁：CManor::OnAddUnit/OnRemoveUnit）
            # [12][u8 count][count × (u8 x, u8 y, u8 op)]，op: 1=进领地、2=出领地
            # → TERRITORY 的唯一来源（服务端不再自算：CLIENT_AUTHORITATIVE=True）
            cnt = body[0] if body else 0
            if not self.joined:
                log.info("conv=%08x C2F #12 before join, ignore (%d cells)", self.conv, cnt)
            else:
                applied = 0
                for k in range(cnt):
                    o = 1 + k * 3
                    if o + 3 > len(body):
                        break
                    mx, my, op = body[o], body[o + 1], body[o + 2]
                    if mx >= MANOR_W or my >= MANOR_H:
                        continue
                    i2 = my * MANOR_W + mx
                    if op == 1:
                        self.last_report_cell = (mx, my)      # ★交叉校验位置（≈当前格）
                        # ★轨迹线单元过滤（2026-10-10 用户实测）：客户端 patch 会把**轨迹线**也当 manor unit
                        #   上报（日志实证：一条横排 21 格 = 玩家身后那条线）。若该格还在服务端 trail 里 →
                        #   只当轨迹数据，**不写 TERRITORY**（否则线格被当"自己领地" → `advance` 提前清 trail
                        #   →"旧线切不掉"、面积分被线长污染）。
                        if i2 in self.trail_set:
                            continue
                        # ★同队重复上报：两名队友共用一面领地旗（manorID 相同），**双方客户端都会报同一批格**
                        #   （方案B NOP 后每个玩家都走本地基类圈地）。若该格已**被本队成员持有**（owner）→
                        #   保持首次上报者（=真正产生该格的本地客户端；队友的报告是经服务端转发后迟到的重复）。
                        if TERRITORY_OWNER[i2] not in TEAM_MEMBER_OIDS[self.manor_index]:
                            # ★团队战：归属在**队员间按棋盘格平分**（限时赛=自己）；否则"真人上报、AI 不上报"
                            #   会让真人独吞整队领地分（用户 2026-10-11 实测）。
                            TERRITORY_OWNER[i2] = team_cell_owner(self.manor_index, mx, my, self.object_id)
                        TERRITORY[i2] = ((self.manor_index & 0x0F) << 4) | (self.color & 0x0F)
                        applied += 1
                    elif op == 2:
                        v = TERRITORY[i2]
                        if v == 0xFF or (v >> 4) == self.manor_index:  # 已被敌队覆盖则不回删（防竞态）
                            TERRITORY[i2] = 0xFF
                            TERRITORY_OWNER[i2] = 0xFF
                        # ★线单元移除（线被消费/清除时客户端也报 op=2）：同步从服务端 trail 去掉该格，
                        #   让"线"生命周期与客户端一致（配合上面的 op=1 过滤）。
                        self.trail_set.discard(i2)
                        applied += 1
                self.manor_report_batches += 1
                self.manor_report_cells += applied
                if self.manor_report_batches <= 3 or self.manor_report_batches % 300 == 0:
                    sample = [(body[1 + k * 3], body[2 + k * 3], body[3 + k * 3])
                              for k in range(min(cnt, 6)) if 1 + k * 3 + 3 <= len(body)]
                    log.info("conv=%08x C2F #12 manor report #%d cells=%d (total=%d srvArea=%d sample=%s px=%s)",
                             self.conv, self.manor_report_batches, applied,
                             self.manor_report_cells, territory_score(self.manor_index), sample, self.last_px)
        elif msg_id == C2F_RHYTHM:
            val = body[0] if body else 0
            self.rhythm = val
            if 0 <= val < 4:
                self.rhythm_counts[val] += 1
                # 复刻 CPlayer::NotifyRhythm：Fault 重置连击，否则连击+1 并累加连击分
                if val == FAULT_VALUATION:
                    self.combo = 0
                else:
                    self.combo += 1
                    if self.combo > self.max_combo:
                        self.max_combo = self.combo
                        # HUD 最高连击（F2C #23 → prop5）
                        self.send_field(build_notify_property_change(5, self.max_combo))
                    _d = ratio_by_count(self.combo)
                    if _d:
                        self.combo_score += _d
                        # ★连击分实时推 HUD（eSPT32_ComboScore=18；原来对局中从不推送 → 不涨）
                        self.send_field(build_notify_property_change(18, self.combo_score))
            # C2F #8 = 本机节奏判定（valuation 0..3），中继给其他人（F2C #7 NotifySetRhythmValue）
            self.broadcast(build_notify_set_rhythm_value(self.object_id, val), exclude_self=True)
        elif msg_id == C2F_USE_SKILL:
            # [10][u16 skillID][u8 level][u16 x][u16 y][u16 tx][u16 ty][u32] —— 技能使用
            # （实测 payload 0a 0600 06 c8034806...：skillID=6 在 body[0:2] 的 u16，level 在 body[2]）
            skill_id = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
            level = body[2] if len(body) >= 3 else 0
            # 技能 CD 用 skilllevel.txt 的 nCD（每个 skill×level 各自的值；constant.txt 的
            # SkillCD/SkillSpeed/SkillTime 是旧单技能系统的残留，不用）
            _row = SKILL_TABLE.get((skill_id, level)) or SKILL_TABLE.get((skill_id, 1))
            cd = _row["cd"] if _row else 15000
            # Magic：登记限时 buff；冷缩 = 被动 Magic20 + 本技能自带 Magic20
            _cdr = self.magic_cdr() + self._apply_skill_magics(skill_id, level)
            # ★Magic9 轨迹固化：服务端替施法者闭环（视觉 + 归属），见 `_cast_solidify`
            if _row and any(_m[0] == 9 for _m in _row["magics"]):
                self._cast_solidify()
            if MAGIC_CDR_IS_PERMILLE:
                cd = cd * (10000 - min(_cdr, 9000)) // 10000
            else:
                cd = max(1000, cd - _cdr)
            log.info("conv=%08x C2F #10 UseSkill skill=%d level=%d CD=%dms (cdr=%d) -> #19 broadcast, #20 later",
                     self.conv, skill_id, level, cd, _cdr)
            # ★F2C #19：**回发本机**（施法者本地也执行技能——离线那套逻辑：固化的领地视觉/判死、
            #   隐身/加速等本地表现；客户端按键只发 C2F #10，不本地执行）+ 广播给其他人看技能动作。
            _sk_msg = build_notify_use_skill(self.object_id, level, skill_id)
            self.send_field(_sk_msg)
            self.broadcast(_sk_msg, exclude_self=True)
            # 到点给本机回 #20 复位技能键（skillID 必须正确，否则客户端 CD 清不掉 → 无法再用）
            self.skill_cd[skill_id] = now_ms() + cd
        elif msg_id == C2F_SEND_SCRIPTED_CMD:
            # C2F #7 = CSendScriptedCmd（客户端脚本/GM）。方案B下客户端本地判死：
            #   本机死亡 → "@SELFOUT"；某个敌方(AI)死亡 → "@ENEMYOUT <objectID>"。
            import re
            if b"@SELFOUT" in payload:
                if self.dead and not self.finished:
                    # ★去重（第 7 轮·续）：服务端可能已通过 PvP 强杀（铁头等）判定本会话死亡 →
                    #   受害方客户端随后收到 #3 本地死亡再报的 @SELFOUT 必须忽略
                    log.info("conv=%08x SELFOUT ignored (already dead)", self.conv)
                    return
                # 方案B + **重生 B**：本机死亡 ≠ 队伍出局 —— 进入重生 CD（constant.txt Rebirth=3000ms），
                # 到点由服务端复活（重发 #2 + #11 + #20）。只有"全队同时死亡"才判出局（Match 级 `eval_teams_out()`）。
                # ★击杀归属（第 7 轮）：`@SELFOUT <killerOid>`（旧客户端无参数 → killer=0=无击杀者）
                _km = re.search(rb"@SELFOUT\s+(\d+)", payload)
                killer_oid = int(_km.group(1)) if _km else 0
                killer = None
                if killer_oid and killer_oid != self.object_id:
                    killer = MATCH.reals.get(killer_oid)
                    if killer is not None and (killer.finished or not killer.joined):
                        killer = None
                self.dead = True
                self.respawn_at = now_ms() + REBIRTH_MS
                self.exp = self.exp * DEATH_EXP_KEEP // 100      # ★死亡惩罚：掉部分经验 + 降级
                self.level = exp_to_level(self.exp)
                self.trail.clear()                   # ★死后清轨迹（防残留格被踩误杀；2026-10-09）
                self.trail_set.clear()
                self._prev_cell = None
                # 死亡广播：Die（动画，给别人；本机已本地处理 → skip=self）+ 延迟 destroy（清尸体/轨迹）
                self._kill_broadcast(self.object_id, killer_oid if killer else 0, skip=self)
                if killer is not None:
                    killer._credit_kill(self.object_id, base=self.last_px, level=self.level)
                    log.info("conv=%08x SELFOUT killed BY oid=%d (killer kills=%d killScore=%d)",
                             self.conv, killer_oid, killer.kill_count, killer.kill_score)
                else:
                    self._spawn_death_drops(self.object_id, base=self.last_px, level=self.level)   # 无击杀者（自杀等）
                log.info("conv=%08x C2F #7 SELFOUT -> died, respawn in %dms (killer=%s, #3 sent)",
                         self.conv, REBIRTH_MS, killer_oid if killer else "none")
                eval_teams_out()                # ★真人死亡也要触发出局判定（3 秒内全队死亡 → 出局）
            elif b"@ENEMYOUT" in payload:
                mm = re.search(rb"@ENEMYOUT\s+(\d+)(?:\s+(\d+))?", payload)
                oid = int(mm.group(1)) if mm else 0
                koid = int(mm.group(2)) if (mm and mm.group(2)) else 0
                if oid:
                    if now_ms() - getattr(self, "_join_ms", 0) < 1000:
                        # ★2026-10-11（用户口径·简版）：入局后 **1s 静默窗** —— 实测开局 +0.3s 客户端
                        #   误判"我杀了 B队AI"（@ENEMYOUT 5 1）→ 服务端照单计分（击杀者根本没动）。
                        #   完整版（距离/轨迹/领地依据的归属校验）思路见 TODO。
                        log.info("conv=%08x ENEMYOUT oid=%d killer=%d ignored（入局仅 %dms，静默窗）",
                                 self.conv, oid, koid, now_ms() - getattr(self, "_join_ms", 0))
                    else:
                        self.on_enemy_killed(oid, koid, skip=self)   # skip=上报者（它已本地判死）
            elif b"@SCORE" in payload:
                # 客户端上报 "@SCORE <nAllScore> <nAreaScore> <nComboScore> <nKillScore> <nKillCount>"
                # 两套数据一次带回：
                #   s* = GetScoreInfo 的 StruScore（服务端模式下恒 0）；p* = simple32 属性 + manor 节点数
                #   "@SCORE sAll sArea sCombo sKill sKillCnt pArea pKill pCombo pKillCnt pMaxCombo pNode"
                ms = re.findall(
                    rb"@SCORE\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)"
                    rb"\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", payload)
                if ms:
                    a = [int(x) for x in ms[0]]
                    s_all, s_area, s_combo, s_kill, s_killcnt = a[0:5]
                    p_area, p_kill, p_combo, p_killcnt, p_maxcombo, p_node = a[5:11]
                    # 方案B：只有体积（真实领地块数 pNode）可靠；击杀/连击由服务端计分（C2F#8 / @ENEMYOUT）
                    area = p_area or s_area or p_node
                    self.client_stru = {"area": area}
                    if getattr(self, "_last_score_log", None) != a:
                        self._last_score_log = a
                        log.info("conv=%08x @SCORE s=%s p=%s -> clientArea=%d (srv kill=%d combo=%d maxCombo=%d)",
                                 self.conv, a[0:5], a[5:11], area, self.kill_score, self.combo_score, self.max_combo)
                elif getattr(self, "_last_score_bad", None) != payload[:64]:
                    self._last_score_bad = payload[:64]
                    log.warning("conv=%08x @SCORE regex miss payload=%r", self.conv, payload[:64])
            elif b"@RHYTHM" in payload:
                # "@RHYTHM <maxCombo> <totle> <evaluate> <ary1..4>"
                ms = re.findall(rb"@RHYTHM\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", payload)
                if ms:
                    v = [int(x) for x in ms[0]]
                    prev = self.client_rhythm or {}
                    mc = v[0] or prev.get("maxCombo", 0)
                    tot, ary = v[1], v[3:7]
                    if tot == 0 and sum(self.rhythm_counts) > 0:
                        # 客户端 GetRhythmData 在服务端模式恒 0 -> 用服务端 tally 的 C2F #8 判定计数兜底
                        tot, ary = sum(self.rhythm_counts), list(self.rhythm_counts)
                    self.client_rhythm = {"maxCombo": mc, "totle": tot,
                                          "evaluate": v[2], "ary": ary}
                    if getattr(self, "_last_rhythm_log", None) != v:
                        self._last_rhythm_log = v
                        log.info("conv=%08x @RHYTHM raw=%s counts=%s -> maxCombo=%d totle=%d ary=%s",
                                 self.conv, v, self.rhythm_counts, mc, tot, ary)
                elif getattr(self, "_last_rhythm_bad", None) != payload[:64]:
                    self._last_rhythm_bad = payload[:64]
                    log.warning("conv=%08x @RHYTHM regex miss payload=%r", self.conv, payload[:64])
        else:
            log.info("unhandled C2F #%d payload=%s", msg_id, payload[:48].hex())


def main():
    import socket
    ap = argparse.ArgumentParser(description="粉刷匠大作战 Field 服务器（UDP+KCP）")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=15063)
    ap.add_argument("--log", default="INFO")
    ap.add_argument("--team-split", action="store_true",
                    help="真人分边：2 人=敌对（A1 vs B1）；默认关闭=同队（A1/A2）。也可用环境变量 RE0_TEAM_SPLIT=1")
    ap.add_argument("--log-file", default="", help="日志文件路径（默认 logs/field/field_yyyyMMdd_HHmmss.log）")
    ap.add_argument("--log-dir", default="", help="日志目录（仍用默认文件名）")
    args = ap.parse_args()
    global TEAM_SPLIT
    TEAM_SPLIT = bool(args.team_split) or bool(os.environ.get("RE0_TEAM_SPLIT"))
    log_path = setup_logging("field", args.log, args.log_file, args.log_dir)
    log.info("日志文件: %s", log_path)
    log.info("team-split=%s（真人占坑顺序 %s）", TEAM_SPLIT, _real_slot_order())

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.host, args.port))
    # Windows UDP 坑：收到 ICMP port-unreachable 后，后续 recvfrom 会抛 WSAECONNRESET(10054)
    # **并丢弃已入队的数据报**。一旦往一个已关闭的客户端端口发过包，就会开始丢客户端的数据报
    # → "服务端无响应/ping 上天"。必须关掉这个行为（SIO_UDP_CONNRESET）。
    try:
        import ctypes
        _SIO_UDP_CONNRESET = 0x9800000C
        _in = ctypes.c_ulong(0)      # FALSE: 关闭"ICMP 导致 recvfrom 报 10054"
        _ret = ctypes.c_ulong(0)
        _rc = ctypes.windll.ws2_32.WSAIoctl(sock.fileno(), _SIO_UDP_CONNRESET,
                                            ctypes.byref(_in), ctypes.sizeof(_in),
                                            None, 0, ctypes.byref(_ret), None, None)
        log.info("WSAIoctl SIO_UDP_CONNRESET rc=%s (0=ok)", _rc)
    except Exception as e:  # noqa: BLE001
        log.info("SIO_UDP_CONNRESET not applied: %s", e)
    log.info("Field server (UDP+KCP) listening on udp %s:%d", args.host, args.port)

    SESSIONS.clear()
    sock.settimeout(0.01)   # 短超时：让 #17 发送队列能按节奏摊开 + kcp.update 更频繁（稳 ping）
    last_bc = 0
    last_exp_chk = 0
    last_kcpstate = 0
    while True:
        now = now_ms()
        # 空闲会话回收：>30s 无任何数据报 → 移除（重连会新建会话；避免陈旧会话堆积/占坑）
        for _k, _s in list(SESSIONS.items()):
            if now - _s.last_seen_ms > 30000:
                SESSIONS.pop(_k, None)
                for _o in [o for o, rs in MATCH.reals.items() if rs is _s]:
                    # ★断线托管（**全局，不限模式**；2026-10-10 用户口径）：会话回收时**保留坑位与角色**，
                    #   **不销毁角色、不用新 AI 顶替**——坑位留 `MATCH.reals`（旧会话 last_px/领地仍有效），
                    #   AI 渐增/占位补位的 `_free` 会跳过它；对方客户端那份角色对象原样保留（停在原地）。
                    #   名牌"连接中/托管中"由客户端自驱（`FieldReconnectTime=3000` 客户端自己重连）。
                    _s.disconnected = True
                    MATCH.trusteeship.add(_o)
                    log.info("conv=%08x 掉线托管：保留坑位 %d（不销毁/不 AI 顶替）", _s.conv, _o)
                _maybe_close_match()                      # ★会话回收后：若已无未结算在场会话 → 关局
                write_field_state()                       # ★会话回收 → 更新 busy（2026-10-09）
                log.info("session removed (idle 30s): conv=%08x addr=%s", _s.conv, _s.addr)
        # 每轮：推进各会话 KCP、摊发排队的 #17、定期广播排行榜（兼作保活）
        for sess in list(SESSIONS.values()):
            if sess.joined:
                sess.drain_outbox(24)
                sess.kcp.update(now)
        # 结算宽限到点 → 落盘（等最后一批 #12 送达；见 _finish_match）
        for sess in list(SESSIONS.values()):
            if sess.joined and not sess.finished and sess.finish_deadline is not None and now >= sess.finish_deadline:
                sess._finish_commit()
        # 水晶/掉落拾取检测（~5Hz）：水晶走 Match 级仲裁（同队两人按"最近者"归属，2026-10-08 第7轮）
        if now - last_exp_chk >= 200:
            last_exp_chk = now
            check_exp_pickups()
            check_concrete_kills()       # ★铁头（Magic7）服务端碰撞判死（第 7 轮·续）
            check_collide_kills()        # ★真人同格对撞 → 双方同死（2026-10-09）
            for s in list(SESSIONS.values()):
                if s.joined and not s.finished:
                    s.check_drop_pickup()
        # ★延迟死亡清理广播（Die 动画放完后补 #3(id,0) 清尸体/轨迹/领地）
        if MATCH.pending_broadcasts:
            _due = [p for p in MATCH.pending_broadcasts if p[0] <= now]
            if _due:
                MATCH.pending_broadcasts = [p for p in MATCH.pending_broadcasts if p[0] > now]
                for s in list(SESSIONS.values()):
                    if s.joined and not s.finished:
                        for _p in _due:
                            if s is not _p[2]:          # 跳过 skip（该客户端已本地处理，防二次死亡）
                                s.send_field(_p[1])
        # KCP 状态巡检（诊断"服务端→客户端卡住"）：snd_una==snd_nxt=全部已 ACK；sndbuf/sndq=滞留；
        # rmtwnd=客户端窗口（0=客户端队列满不消费）；rcvq=服务端待消费。
        if now - last_kcpstate >= 2000:
            last_kcpstate = now
            for s in list(SESSIONS.values()):
                if s.joined and not s.finished:
                    k = s.kcp
                    log.info("KCPSTATE conv=%08x una=%d nxt=%d rcv=%d sndbuf=%d sndq=%d rcvq=%d rmtwnd=%d rto=%d probe=%d",
                             s.conv, k.snd_una, k.snd_nxt, k.rcv_nxt, len(k.snd_buf), len(k.snd_queue),
                             len(k.rcv_queue), k.rmt_wnd, k.srx_rto, k.probe)
        if now - last_bc >= 1000:
            last_bc = now
            _limit_ai_ramp()             # ★限时赛 AI 渐增（2026-10-10；团队模式下为 no-op）
            # 对局倒计时：到点 → 结算（类型 0=时间到）。这是最可靠的结束条件。
            # 对局倒计时（Match 级统一）：到点 → 所有会话**一起**结算（避免两客户端倒计时不同 / 先到的单独结算）
            if MATCH.join_ms and (now - MATCH.join_ms) >= MATCH_LIMIT_MS:
                for s in list(SESSIONS.values()):
                    if s.joined and not s.finished:
                        s._finish_match(0)
            for s in list(SESSIONS.values()):
                # 重生倒计时到点 → 复活（★出局队不复活）
                if s.joined and not s.finished and s.dead and now >= s.respawn_at:
                    if s.manor_index in MATCH.teams_out:
                        s.respawn_at = now + 3_600_000      # 出局 → 实质上不再重生（防每秒刷日志）
                        log.info("conv=%08x respawn skipped: team=%d out", s.conv, s.manor_index)
                    else:
                        s.respawn()
                # AI 重生（3s；Match 级 → 向所有会话广播 #2）
                for _oid in [o for o, t in MATCH.ai_dead_until.items() if now >= t]:
                    del MATCH.ai_dead_until[_oid]
                    AI_DEAD.discard(_oid)
                    if _oid in MATCH.reals:
                        continue                # ★坑位已被真人占用 → 不重生假人（防"假人夺舍"）
                    for _team, _members in enumerate(TEAM_MEMBER_OIDS):
                        if _oid in _members:
                            if _team in MATCH.teams_out:
                                log.info("AI respawn skipped: oid=%d team=%d out", _oid, _team)
                                break
                            _mid = manor_id_of(_team)
                            if MATCH.mode == MODE_LIMIT:
                                # ★限时赛：重生 = 新建 5×5 初始领地（与真人同口径）+ **新 manorID**；
                                #   没空地 → 15s 后重试
                                _mid = alloc_manor_id(_team)
                                _spot = create_initial_territory(_team, _oid, TEAM_SPAWNS[_team],
                                                                 manor_id=_mid, broadcast=False)
                                if _spot is None:
                                    # ★2026-10-10 用户口径：AI 无空地重生 = 像真人一样**直接出局**，不再重试
                                    #（原来 `+15s` 重试 → 用户看到"`/suicide` 后 AI 又回来"）。
                                    if _team not in MATCH.teams_out:
                                        MATCH.teams_out.add(_team)
                                        clear_manor_cells(_team)     # ★AI 出局同样清地（结算领地分归 0）
                                        MATCH.manor_live.pop(_team, None)
                                        _outmsg = build_notify_team_out(TEAM_COLORS[_team])
                                        for _s in list(SESSIONS.values()):
                                            if _s.joined and not _s.finished:
                                                _s.send_field(_outmsg)
                                        log.info("AI TEAM OUT team=%d（无空地重生）", _team)
                                        eval_teams_out()      # 触发"仅剩一队→幸存真人完胜"
                                    break
                                _sx, _sy = _spot
                            else:
                                _sx, _sy = _safe_spawn_cell(_team)     # ★安全格（别重生在敌方领地）
                            AI_POS[_oid] = (_sx, _sy)
                            log.info("AI respawn oid=%d team=%d at (%d,%d)", _oid, _team, _sx, _sy)
                            _m = build_notify_player_create(
                                object_id=_oid, pos=(_sx, _sy),
                                name=ai_display_name(_oid),
                                account_id=0, team_id=_mid, equip_id=2 + _team)
                            _mm = (build_notify_manor_create(_mid, (_sx, _sy), TEAM_COLORS[_team],
                                                             2 * TEAM_HALF + 1, 0)
                                   if MATCH.mode == MODE_LIMIT else None)
                            _send_manor_player(_mm, _m)       # ★`#17`+`#2` 原子同批
                            break
                # 技能冷却到点 → 给本机 #20（PostEndCooling 复位技能键）
                for sid in [k for k, until in s.skill_cd.items() if now >= until]:
                    log.info("conv=%08x skill CD done -> F2C #20 skillID=%d", s.conv, sid)
                    s.send_field(build_notify_cooldown_done(sid))
                    del s.skill_cd[sid]
            first = next((s for s in SESSIONS.values() if s.joined), None)
            if first is not None:
                first.broadcast_score()
        try:
            data, addr = sock.recvfrom(65535)
        except socket.timeout:
            continue
        except OSError as e:
            # Windows UDP 在收到 ICMP port-unreachable 后会抛 ConnectionResetError(10054)
            log.warning("recvfrom error: %s", e)
            continue
        try:
            # conv = 传输头后 KCP 段前 4 字节
            if len(data) >= 6 and data[0] >= 4:
                conv = struct.unpack_from("<I", data, 2)[0]
            else:
                conv = 0
            sess = SESSIONS.get((conv, addr))
            if sess is None:
                sess = FieldSession(conv, addr, sock)
                log.info("new session conv=%08x from %s", conv, addr)
            sess.on_datagram(addr, data)
        except Exception as e:  # noqa: BLE001
            log.exception("handle error: %s", e)


if __name__ == "__main__":
    # ★2026-10-11（用户口径）：**Field 重启后默认限时模式** —— 启动即把模式文件写成"限时"，
    #   这样客户端"自动重连"不会被塞进上一次的团战局（团战有"非同时进场/挡人"逻辑 → 重连慢的一方被卡）。
    #   World 在开局时会显式写自己的模式（团战 0 / 限时 1），仍然生效。
    #   ⚠️ 放在 `__main__` 里（而非模块导入时），避免影响自测进程的默认模式。
    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        (SAVE_DIR / "field_mode.json").write_text('{"mode": 1, "ts": 0}', "utf-8")
    except OSError:
        pass
    main()
