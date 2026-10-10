"""
粉刷匠大作战 World 主服务器（最小骨架）。

实现内容：
  * 连接建立后主动下发 Lua #68 COnWorldConnect（空公告）
  * 收到 Lua #0 CValidateClient 后回 Native #0 CW2C_ValidateResult
    （服务器时间 + accountID + zlib 压缩的 CPlayerDB）
  * 周期性下发 Native #76 CW2C_SyncServerTime
  * 处理 Gamma 心跳 0xFE -> 0xFF
  * 其余消息打印记录，暂不回复

用法：
    python -m server.world_server --host 0.0.0.0 --port 15062
"""
from __future__ import annotations
import argparse
import asyncio
import json
import logging
import os
import time
from pathlib import Path

from .protocol import (
    Buf, encode_frame, make_packet, read_frame,
    HEARTBEAT_REQ, HEARTBEAT_RPL,
    W2C_ON_WORLD_CONNECT, W2C_VALIDATE_RESULT, W2C_SYNC_SERVER_TIME,
    C2W_VALIDATE_CLIENT, C2W_NAMES,
    C2W_QUERY_PLAYER_BASE_DATA, C2W_GET_ALL_RECORD_NEW,
    C2W_QUERY_RAINBOW_GOLD, C2W_CHECK_ENTER_ROOM, C2W_DECLARATION,
    C2W_QUERY_ACTIVITY, C2W_CREATE_TEAM, C2W_JOIN_TEAM, C2W_LEAVE_TEAM,
    C2W_START_MATCH_TEAM, C2W_STOP_MATCH_TEAM, C2W_JOIN_GAME,
    C2W_USING_SKIN, C2W_BUY_SKIN, C2W_ALTER_SIGNATURE, C2W_FUSION,
    C2W_UNLOCK_TREASURE_BOX, C2W_ACCELERATE_TREASURE_BOX,
    C2W_COULD_OPEN_TREASURE_BOX, C2W_OPEN_TREASURE_BOX,
    C2W_UPGRADE_SKILL, C2W_DELOCK_SKILL,
    C2W_RENAME, C2W_CHANGE_HEAD_ICON, C2W_USE_RHYTHM_NOTICE_BAR,
    C2W_BUY_BATTLE_FACE, C2W_USE_BATTLE_FACE, C2W_ALTER_PLAYER_INFO, C2W_ALTER_FIRST_EVENT,
    C2W_UPLOAD_PICTURE, C2W_DELETE_PICTURE, C2W_QUERY_PICTURE_DATA,
    C2W_QUERY_FOLLOWEES_RANK, C2W_QUERY_WORLD_RECORD, C2W_QUERY_WORLD_MAX_RECORD,
    C2W_ALTER_USE_SKILL, C2W_ALTER_PASSIVE_SKILL, C2W_SET_MUSIC,
)
from .playerdb import compress_initial_sync, make_rich_character
from .logging_setup import setup_logging
from .responses import (
    build_answer_get_all_record_new, build_answer_query_player_base_data,
    build_answer_rainbow_gold, build_answer_check_enter_room,
    build_answer_declaration, build_answer_sign_in_activity_state,
    build_answer_roll_activity_state,
    build_team_result, build_sync_team_info, build_answer_start_match_team,
    build_answer_stop_match_team, build_answer_join_game,
    build_notify_property_changed, build_notify_game_switch,
    build_answer_buy_skin, build_answer_fusion, build_notify_delock_result,
    build_notify_upgrade_skill_result, build_answer_unlock_treasure_box,
    build_answer_accelerate_treasure_box, build_get_fragment,
    build_answer_modify_char_name, build_field_info, build_notify_kick, build_answer_change_head_icon,
    build_answer_buy_battle_face,
    build_answer_upload_jpg_image, build_answer_delete_picture, build_answer_picture_data,
    build_answer_followees_rank, build_answer_world_record, build_answer_world_max_record,
    build_notify_friend_init_data,
    build_notify_balance_finished,
    DEFAULT_NICKNAME,
)

log = logging.getLogger("world")

SERVER_ID = 1
DEFAULT_ACCOUNT_ID = 1000000001  # 10 位，客户端会补零显示
SYNC_INTERVAL = 5.0  # 秒
SAVES: dict[str, bytearray] = {}   # account -> CPlayerDB 缓冲（会话内持久）
PICTURES: dict[str, dict[int, bytes]] = {}   # account -> {pictureType: jpg bytes}
SAVE_DIR = Path(__file__).resolve().parent.parent / "saves"

# ---- SDK account → 游戏内 UID ----
# 修（2026-10-08）：原先所有账号共用 DEFAULT_ACCOUNT_ID → ctx/会话/ladder 全撞车，第二个客户端进不了 Field。
# 数字账号直接取数值（与存档文件名一致，即原版方案）；非数字则顺序分配并持久化到 saves/account_uids.json。
ACCOUNT_UIDS: dict[str, int] = {}
_NEXT_UID = [DEFAULT_ACCOUNT_ID]


def _load_account_uids():
    try:
        p = SAVE_DIR / "account_uids.json"
        if p.exists():
            ACCOUNT_UIDS.update({k: int(v) for k, v in json.loads(p.read_text("utf-8")).items()})
            if ACCOUNT_UIDS:
                _NEXT_UID[0] = max(ACCOUNT_UIDS.values()) + 1
            log.info("loaded %d account->uid mapping(s)", len(ACCOUNT_UIDS))
    except Exception as e:  # noqa: BLE001
        log.warning("account_uids.json load failed: %s", e)


def account_uid(account: str) -> int:
    """SDK account → 唯一 UID（数字账号 = 其数值；非数字顺序分配并持久化）。"""
    if account and account in ACCOUNT_UIDS:
        return ACCOUNT_UIDS[account]
    if account.isdigit():
        uid = int(account) & 0xFFFFFFFF
    else:
        uid = _NEXT_UID[0]
        _NEXT_UID[0] += 1
    if account:
        ACCOUNT_UIDS[account] = uid
        if not account.isdigit():
            try:
                SAVE_DIR.mkdir(parents=True, exist_ok=True)
                (SAVE_DIR / "account_uids.json").write_text(json.dumps(ACCOUNT_UIDS), "utf-8")
            except OSError as e:
                log.warning("account_uids.json save failed: %s", e)
    return uid


GAME_SWITCH = 0xFFFFFFFF           # #90 全开位掩码
FIELD_HOST = "10.0.2.2"            # Field 服务器地址（#4 CFieldInfo 下发；NAT 下宿主固定为 10.0.2.2）
FIELD_PORT = 15063
FIELD_KEY = "0000000000000001"     # 16 位十六进制 check key
BASE_OFF = 540                     # CPlayerBaseData offset2BufferStart
OFF_CUR_EQUIP = 159                # 相对 block0
OFF_SIGNATURE = 274                # 相对 block0
OFF_HAVE_EQUIP = 1049              # CHaveEquip block

# ValidateClient 载荷：id(2) + verLow(4) + verHigh(4) + extraSize(4) + Account(96)...
_VALIDATE_ACCOUNT_OFF = 14
_VALIDATE_ACCOUNT_LEN = 96


def parse_validate_account(payload: bytes) -> str:
    raw = payload[_VALIDATE_ACCOUNT_OFF:_VALIDATE_ACCOUNT_OFF + _VALIDATE_ACCOUNT_LEN]
    return raw.split(b"\x00", 1)[0].decode("utf-8", "replace")


def save_nickname(save: bytearray | None) -> str:
    if save is None:
        return DEFAULT_NICKNAME
    raw = save[BASE_OFF + 121:BASE_OFF + 143].split(b"\x00", 1)[0]
    return raw.decode("utf-8", "replace") or DEFAULT_NICKNAME


def save_headicon(save: bytearray | None) -> int:
    if save is None:
        return 1
    return int.from_bytes(save[BASE_OFF + 178:BASE_OFF + 180], "little") or 1


def save_skill_id(save: bytearray | None) -> int:
    if save is None:
        return 0
    return int.from_bytes(save[BASE_OFF + 194:BASE_OFF + 198], "little") & 0xFFFF


def save_skill_max_level(save: bytearray | None) -> int:
    sid = save_skill_id(save)
    if save is None or not sid:
        return 1
    cnt = int.from_bytes(save[8557 + 24:8557 + 28], "little")
    for i in range(cnt):
        eoff = 8557 + 28 + i * 5
        if int.from_bytes(save[eoff:eoff + 2], "little") == sid:
            return max(1, int.from_bytes(save[eoff + 2:eoff + 4], "little"))
    return 1


# constant.txt PassvieSkillNum=3：实际生效的被动数上限。
# （客户端 `Max_Passive_Skill_Num=5` 只是数据/协议槽位数；技能界面/游戏内逻辑都用
#   `for i = 1, GetPassvieSkillNum()` 只遍历前 3 槽 → 后 2 槽为预留。）
MAX_PASSIVE_SKILL = 3

# 账号 → 当前选曲（C2W_SetMusic #10；即客户端 user.ini 的 MusicID）
ACCOUNT_MUSIC: dict[int, int] = {}


def write_field_contex(account_id: int, save: bytearray | None) -> None:
    """把玩家在场上的 SPlayerContex（217B）落盘，供 Field 生成角色。"""
    if save is None:
        return
    try:
        from .playerdb import build_field_contex
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        music = ACCOUNT_MUSIC.get(account_id, 0)
        (SAVE_DIR / f"{account_id}.ctx").write_bytes(
            build_field_contex(save, account_id, music_id=music))
    except Exception as e:  # noqa: BLE001
        log.warning("write field contex failed: %s", e)


def _load_saves():
    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        n = 0
        for f in SAVE_DIR.glob("*.bin"):
            SAVES[f.stem] = bytearray(f.read_bytes())
            n += 1
        log.info("loaded %d save(s) from %s", n, SAVE_DIR)
    except OSError as e:
        log.warning("load saves failed: %s", e)


def _persist(account: str, save: bytearray):
    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        (SAVE_DIR / f"{account}.bin").write_bytes(bytes(save))
    except OSError as e:
        log.warning("persist save failed: %s", e)


# ---- 本局模式（Field 新局读取）2026-10-10 ----
# 0 = 团队战（3 队 × 2，nRoomType=2）；1 = 限时赛 / 自由混战 FFA（nRoomType=1，10 人）
FIELD_MODE_PATH = SAVE_DIR / "field_mode.json"
MRT_LIMIT = 0          # eMRT_Limit（CCreateTeam.nType）
MRT_TEAM = 1           # eMRT_Team


def _write_field_mode(mode: int):
    try:
        FIELD_MODE_PATH.parent.mkdir(parents=True, exist_ok=True)
        FIELD_MODE_PATH.write_text(
            json.dumps({"mode": mode, "ts": int(time.time() * 1000)}), "utf-8")
    except OSError as e:  # noqa: BLE001
        log.warning("field_mode write failed: %s", e)


# ---- 战斗表情（CBattleFaceData @5993：u32 条数 @+24，条目 {u8 id, u8 used}[150] @+28）2026-10-09 ----
FACE_BASE = 5993
FACE_MAX = 150
_FACE_CNT = FACE_BASE + 24
_FACE_DATA = FACE_BASE + 28


def _face_find(save: bytearray, index: int):
    """表情 `index` 在存档中的**偏移**（未拥有 → None）。"""
    n = int.from_bytes(save[_FACE_CNT:_FACE_CNT + 4], "little")
    for i in range(min(n, FACE_MAX)):
        o = _FACE_DATA + i * 2
        if save[o] == index:
            return o
    return None


def _face_add(save: bytearray, index: int):
    """获得表情（`id=index, used=0`）；已满 → None。"""
    n = int.from_bytes(save[_FACE_CNT:_FACE_CNT + 4], "little")
    if n >= FACE_MAX:
        return None
    o = _FACE_DATA + n * 2
    save[o] = index & 0xFF
    save[o + 1] = 0
    save[_FACE_CNT:_FACE_CNT + 4] = (n + 1).to_bytes(4, "little")
    return o


# `config/resource/battleface.txt` 的 **nID → nKind**（1=出场 / 2=击杀 / 3=死亡；每类只能装备一个）
FACE_KINDS = {1: 3, 2: 2, 3: 1, 4: 1, 5: 2, 6: 3, 7: 3, 8: 1, 9: 2, 10: 3, 11: 1, 12: 2}


def _face_block(save: bytearray) -> bytes:
    """CBattleFaceData 块内容（u32 条数 + 条目），供 World `#1 NotifyPropertyChanged` 回推。"""
    n = int.from_bytes(save[_FACE_CNT:_FACE_CNT + 4], "little")
    return n.to_bytes(4, "little") + bytes(save[_FACE_DATA:_FACE_DATA + n * 2])


def _face_set_used(save: bytearray, index: int, kind: int, used: int) -> bool:
    """装备/卸下表情；`used=1` 时 **同类（nKind）内独占**（同类其它先卸下）。未拥有则先获得。"""
    o = _face_find(save, index)
    if o is None:                                  # 未拥有 → 宽容放行（直接获得）
        o = _face_add(save, index)
    if o is None:
        return False
    if used:
        save[o + 1] = 1
        for _fid, _fk in FACE_KINDS.items():
            if _fk == kind and _fid != index:
                _o2 = _face_find(save, _fid)
                if _o2 is not None:
                    save[_o2 + 1] = 0
    else:
        save[o + 1] = 0
    return True


def build_on_world_connect() -> bytes:
    body = bytes([0])
    return encode_frame(make_packet(W2C_ON_WORLD_CONNECT, body))


def build_validate_result(account: str, account_id: int, save: bytearray | None = None,
                          is_new: bool = False) -> bytes:
    now_ms = int(time.time() * 1000)
    player_db = compress_initial_sync(save if save is not None else make_rich_character(account))

    b = Buf()
    b.u16(W2C_VALIDATE_RESULT)
    b.u16(SERVER_ID)          # +2  serverID
    b.u16(1 if is_new else 0) # +4  ==1 表示"新角色"（客户端据此弹改名/新手流程）；老角色必须发 0
    b.u32(0)                  # +6  unknown
    b.u32(0)                  # +10 zoneTime (i32)
    b.u64(now_ms)             # +14 serverNatureTime(ms)  ★客户端 SetNatureTime 读的是 +14 的 u64
    b.u64(now_ms)             # +22 curUpdateTime(ms)
    b.u64(account_id)         # +30 accountID
    b.u32(0)                  # +38 unknown
    b.fixed_str("", 32)       # +42 pictureKey(32)
    b.u8(24)                  # +74 blockDataHeadSize
    b.u32(len(player_db))     # +75 playerDataLen
    b.u32(0)                  # +79 imgCDNLen
    b.u32(0)                  # +83 trailingFlag
    # +87: imgCDN(0) + playerData
    b.raw(player_db)
    payload = b.bytes()
    assert payload[0:2] == W2C_VALIDATE_RESULT.to_bytes(2, "little")
    return encode_frame(payload)


def build_sync_server_time() -> bytes:
    b = Buf()
    b.u16(W2C_SYNC_SERVER_TIME)
    b.u64(int(time.time() * 1000))
    return encode_frame(b.bytes())


async def sync_time_loop(writer: asyncio.StreamWriter):
    try:
        while True:
            await asyncio.sleep(SYNC_INTERVAL)
            writer.write(build_sync_server_time())
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        return


async def send_field_info_later(writer: asyncio.StreamWriter, delay: float):
    """匹配成功后延迟下发 #4 CFieldInfo，把客户端引到 Field 服务器。"""
    try:
        await asyncio.sleep(delay)
        writer.write(build_field_info(FIELD_HOST, FIELD_PORT, FIELD_KEY))
        await writer.drain()
        log.info("-> #4 CFieldInfo %s:%d key=%s", FIELD_HOST, FIELD_PORT, FIELD_KEY)
    except (ConnectionError, asyncio.CancelledError):
        return


# 账号 → 当前 World 连接的 writer（用于结算下发）
ACCOUNT_WRITERS: dict[int, asyncio.StreamWriter] = {}

# ---- 匹配预备窗 + roster（2026-10-09）------------------------------------
# 目标：同批匹配的真人**同时**进 Field，并把名单（Field 坑位 → 账号）预写文件交给 Field，
#       避免"先后进场 / 后加入顶替 / 名单空洞"。
MATCH_PREP_WINDOW = 10.0                       # 预备窗（秒）：窗口结束时统一下发 #4
MATCH_ROSTER_PATH = SAVE_DIR / "match_roster.json"
FIELD_STATE_PATH = SAVE_DIR / "field_state.json"
_mm_queue: dict[int, asyncio.StreamWriter] = {}     # account_id -> writer（本窗口内）
_mm_task: "asyncio.Task | None" = None


def _field_busy():
    """Field 是否正在对局（读 `saves/field_state.json`，60s 内有效）→ `(busy, {账号})`。

    2026-10-09：Field 每次进场/结算/回收会话都会刷新该文件。World 在预备窗结束时据此判断"还有没有空位"：
    在对局中 → 本批里**不在局**的账号直接收 `CNotifyKick(43)`（MessageBox："服务器当前在线人数已达上限…"），
    避免它们连到 Field 才被 `#10` 气泡拒（呈现方式不对）。
    """
    try:
        d = json.loads(FIELD_STATE_PATH.read_text("utf-8"))
    except (OSError, ValueError):
        return False, set()
    if int(time.time() * 1000) - int(d.get("ts", 0)) > 60000:
        return False, set()
    try:
        accounts = {int(a) for a in (d.get("accounts") or [])}
    except (TypeError, ValueError):
        accounts = set()
    return bool(d.get("busy")), accounts


def _mm_policy_order():
    """真人占坑顺序（与 Field 口径一致）：默认同队优先 `(1,4,2,5,3,6)`；`RE0_TEAM_SPLIT` → 一人一队 `(1,2,3,4,5,6)`。"""
    return (1, 2, 3, 4, 5, 6) if os.environ.get("RE0_TEAM_SPLIT") else (1, 4, 2, 5, 3, 6)


async def _mm_flush_after_window(delay: "float | None" = None):
    """预备窗到点：写 roster 文件 + 给队列里每个连接同时下发 `#4 CFieldInfo`。

    `delay` 显式传入时用它（0 = **满员提前关窗**，TODO ①）。
    """
    global _mm_task
    await asyncio.sleep(MATCH_PREP_WINDOW if delay is None else delay)
    _mm_task = None
    queue = dict(_mm_queue)
    _mm_queue.clear()
    if not queue:
        return
    order = _mm_policy_order()
    busy, busy_accounts = _field_busy()
    slots = {}
    overflow = []
    for i, account in enumerate(queue):
        if i >= len(order):                      # 没有空闲位置（本场最多 len(order)=6 人）
            overflow.append(account)
            continue
        slots[str(order[i])] = account
    if busy:
        # ★Field 对局进行中：不覆盖运行中名单；只有"已在局"的账号可再进（由 Field 的 account_slot 放行），
        #   其余直接 World 侧拒（MessageBox）。2026-10-09
        log.info("-> Field 对局进行中（busy, 在局=%s）→ 本批超员直接拒绝", sorted(busy_accounts))
    else:
        try:
            MATCH_ROSTER_PATH.parent.mkdir(parents=True, exist_ok=True)
            MATCH_ROSTER_PATH.write_text(json.dumps({"ts": int(time.time() * 1000), "slots": slots}), "utf-8")
            log.info("-> roster %s slots=%s (window %.0fs)", MATCH_ROSTER_PATH.name, slots, MATCH_PREP_WINDOW)
        except OSError as e:  # noqa: BLE001
            log.warning("roster write failed: %s", e)
    for account, w in queue.items():
        try:
            if account in overflow or (busy and account not in busy_accounts):
                # ★没有空位 → 拒绝并提示（World `CNotifyKick(43)` → 客户端 MessageBox）
                w.write(build_notify_kick())
                await w.drain()
                log.info("-> CNotifyKick(服务器爆满/对局中) -> account=%d (busy=%s, 已满 %d 人)",
                         account, busy, len(slots))
                continue
            w.write(build_field_info(FIELD_HOST, FIELD_PORT, FIELD_KEY))
            await w.drain()
            log.info("-> #4 CFieldInfo -> account=%d (prep window closed)", account)
        except (ConnectionError, asyncio.CancelledError):
            pass


async def field_result_poller():
    """全局唯一轮询：读 `saves/field_result_<account>.json`，向该账号**当前** World 连接下发 `#27` 结算。

    注：之前每个连接各起一个轮询会互相抢同一个文件（探测连接抢先读走 → writer 已断 → 静默失败），
    故改为全局单轮询；且只有该账号有活动连接时才消费文件。
    """
    while True:
        await asyncio.sleep(1.0)
        for p in SAVE_DIR.glob("field_result_*.json"):
            try:
                account = int(p.stem.split("_")[-1])
            except ValueError:
                continue
            writer = ACCOUNT_WRITERS.get(account)
            if writer is None:
                continue
            try:
                data = json.loads(p.read_text("utf-8"))
                p.unlink()
            except Exception:  # noqa: BLE001
                continue
            try:
                writer.write(build_notify_balance_finished(
                    settlement_type=data.get("settlementType", 2),
                    team_rank=data.get("teamRank", 0),
                    player_rank=data.get("playerRank", 0),
                    run_time=data.get("runTime", 0),
                    all_score=data.get("allScore", 0),
                    area_score=data.get("areaScore", 0),
                    combo_score=data.get("comboScore", 0),
                    kill_score=data.get("killScore", 0),
                    kill_count=data.get("killCount", 0),
                    teams=data.get("teams", []),
                    rhythm=data.get("rhythm"),
                    battle_info=data.get("battleInfo", []),
                ))
                await writer.drain()
                log.info("-> #27 CNotifyBalanceFinished account=%d score=%s",
                         account, data.get("allScore"))
            except (ConnectionError, asyncio.CancelledError):
                continue


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    peer = writer.get_extra_info("peername")
    log.info("client connected: %s", peer)
    account = ""
    account_id = DEFAULT_ACCOUNT_ID
    sync_task: asyncio.Task | None = None
    save: bytearray | None = None
    my_team_type = MRT_TEAM           # ★本连接创建的"队伍类型"（0=限时/FFA 1=团队；CCreateTeam 设置）

    try:
        # 1) 连接后主动下发 OnWorldConnect
        writer.write(build_on_world_connect())
        await writer.drain()

        while True:
            payload = await read_frame(reader)
            if payload is None:
                break

            # 心跳（单字节）
            if payload == bytes([HEARTBEAT_REQ]):
                writer.write(bytes([HEARTBEAT_RPL]))
                await writer.drain()
                continue
            if payload == bytes([HEARTBEAT_RPL]):
                continue

            if len(payload) < 2:
                log.warning("short payload: %s", payload.hex())
                continue

            msg_id = int.from_bytes(payload[:2], "little")
            body = payload[2:]

            if msg_id == C2W_VALIDATE_CLIENT:
                account = parse_validate_account(payload)
                account_id = account_uid(account)   # ★每个 SDK 账号独立 UID（ctx/会话/ladder 不再撞车）
                log.info("CValidateClient account=%r -> uid=%d (%d bytes)", account, account_id, len(body))
                save = SAVES.get(account)
                is_new = save is None
                if save is None:
                    save = make_rich_character(account)
                    SAVES[account] = save
                write_field_contex(account_id, save)
                writer.write(build_validate_result(account, account_id, save, is_new=is_new))
                writer.write(build_notify_game_switch(GAME_SWITCH))
                writer.write(build_notify_friend_init_data())
                await writer.drain()
                log.info("sent CW2C_ValidateResult + #90 GameSwitch=0x%X + Social #3001 FriendInitData", GAME_SWITCH)
                if sync_task is None:
                    sync_task = asyncio.create_task(sync_time_loop(writer))
                    ACCOUNT_WRITERS[account_id] = writer
            elif msg_id == C2W_QUERY_ACTIVITY:
                writer.write(build_answer_sign_in_activity_state())
                writer.write(build_answer_roll_activity_state())
                await writer.drain()
                log.info("-> #70 CAnswerSignInActivityState + #71 CAnswerRollActivityState")
            elif msg_id == C2W_DECLARATION:
                writer.write(build_answer_declaration())
                await writer.drain()
                log.info("-> #69 CAnswerDeclaration (empty)")
            elif msg_id == C2W_GET_ALL_RECORD_NEW:
                writer.write(build_answer_get_all_record_new())
                await writer.drain()
                log.info("-> #48 CAnswerGetAllRecordNew")
            elif msg_id == C2W_QUERY_PLAYER_BASE_DATA:
                writer.write(build_answer_query_player_base_data())
                await writer.drain()
                log.info("-> #40 CAnswerQueryPlayerBaseData")
            elif msg_id == C2W_QUERY_RAINBOW_GOLD:
                writer.write(build_answer_rainbow_gold())
                await writer.drain()
                log.info("-> #52 CAnswerRainbowGold")
            elif msg_id == C2W_CHECK_ENTER_ROOM:
                room_type = body[0] if body else 0
                writer.write(build_answer_check_enter_room(room_type, 0))
                await writer.drain()
                log.info("-> #58 CAnswerCheckEnterRoom roomType=%d", room_type)
            elif msg_id in (C2W_CREATE_TEAM, C2W_JOIN_TEAM):
                if msg_id == C2W_CREATE_TEAM:
                    team_type = body[0] if body else 0
                    result_type = 0
                else:
                    team_type = body[8] if len(body) >= 9 else 0
                    result_type = 1
                my_team_type = team_type       # ★记住本连接的模式（限时/团队）
                member = {"account_id": account_id, "name": save_nickname(save),
                          "head_icon": save_headicon(save),
                          "skill_id": save_skill_id(save),
                          "skill_max_level": save_skill_max_level(save),
                          "captain": True, "ready": False}
                writer.write(build_team_result(1, team_type, result_type, 0))
                writer.write(build_sync_team_info(1, team_type, [member], 0))
                await writer.drain()
                log.info("-> #5 CTeamResult + #6 CSyncTeamInfo (type=%d)", team_type)
            elif msg_id == C2W_LEAVE_TEAM:
                writer.write(build_team_result(0, 0, 2, 0))
                await writer.drain()
                log.info("-> #5 CTeamResult (leave)")
            elif msg_id == C2W_START_MATCH_TEAM:
                global _mm_task
                if my_team_type == MRT_LIMIT:
                    # ★限时赛 / FFA（nRoomType=1）：**没有匹配队列** —— 立刻写模式 + 下发 `#17`+`#4`，
                    #   直接进 Field（2026-10-10）。Field 侧按 `saves/field_mode.json` 跑 240s/10 人/AI 渐增。
                    _write_field_mode(1)
                    writer.write(build_answer_start_match_team())
                    writer.write(build_field_info(FIELD_HOST, FIELD_PORT, FIELD_KEY))
                    await writer.drain()
                    log.info("-> #17+#4 限时赛(FFA) 立即进 Field: account=%d", account_id)
                else:
                    _write_field_mode(0)
                    writer.write(build_answer_start_match_team())
                    await writer.drain()
                    _mm_queue[account_id] = writer
                    _cap = len(_mm_policy_order())
                    if len(_mm_queue) >= _cap and _mm_task is not None:
                        # ★满员提前关窗（TODO ①）：队列已达本场容量 → 不等满 10s，立即结束预备窗
                        _mm_task.cancel()
                        _mm_task = asyncio.create_task(_mm_flush_after_window(0))
                        log.info("-> #17 预备窗提前结束（已满 %d 人）", len(_mm_queue))
                    elif _mm_task is None:
                        _mm_task = asyncio.create_task(_mm_flush_after_window())
                    log.info("-> #17 CAnswerStartMatchTeam（预备窗 %.0fs 内聚合，当前 %d 人）",
                             MATCH_PREP_WINDOW, len(_mm_queue))
            elif msg_id == C2W_STOP_MATCH_TEAM:
                _mm_queue.pop(account_id, None)
                writer.write(build_answer_stop_match_team())
                await writer.drain()
                log.info("-> #18 CAnswerStopMatchTeam")
            elif msg_id == C2W_JOIN_GAME:
                other = int.from_bytes(body[0:8], "little") if len(body) >= 8 else 0
                tid = int.from_bytes(body[8:16], "little") if len(body) >= 16 else 0
                writer.write(build_answer_join_game(other, tid, 0))
                await writer.drain()
                log.info("-> #26 CAnswerJoinGame account=%d team=%d", other, tid)
            elif msg_id == C2W_BUY_BATTLE_FACE and save is not None:
                # CBuyBattleFace: u8 index → 回复 #50 AnswerBuyBattleFace(index, result, cause)
                # （无经济系统：直接获得、不扣费；result=0 成功 / 100 货币不足（客户端提示））
                idx = body[0] if body else 0
                result = 0
                if _face_find(save, idx) is None and _face_add(save, idx) is None:
                    result = 100                       # 表情位已满（兜底）
                if result == 0:
                    _persist(account_id, save)
                writer.write(build_answer_buy_battle_face(idx, result, 0))
                if result == 0:
                    # 同步让客户端拿到新表情（否则商城列表要重登才更新）
                    writer.write(build_notify_property_changed(10, [(24, _face_block(save))]))
                await writer.drain()
                log.info("-> #50 CAnswerBuyBattleFace index=%d result=%d", idx, result)
            elif msg_id == C2W_USE_BATTLE_FACE and save is not None:
                # CUseBattleFace: u8 index, u8 type(=nKind), u8 used
                # ★同类内独占（2026-10-09 修）：battleface.txt 的 nKind（1=出场/2=击杀/3=死亡）每类只能装备一个；
                #   旧实现是**全局独占**（装一个把其它全关）→ 商城"设置不对"。
                #   写档后用 `#1 NotifyPropertyChanged(block 10)` 回推整块 → 客户端 `UpdateFromServer` 刷新 DB/界面。
                idx = body[0] if body else 0
                kind = body[1] if len(body) >= 2 else 0
                used = body[2] if len(body) >= 3 else 0
                if _face_set_used(save, idx, kind, used):
                    _persist(account_id, save)
                    writer.write(build_notify_property_changed(10, [(24, _face_block(save))]))
                    await writer.drain()
                log.info("-> UseBattleFace index=%d kind=%d used=%d（同类内独占; #1 回推块10）",
                         idx, kind, used)
            elif msg_id == C2W_USING_SKIN and save is not None:
                skin_id = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                data = skin_id.to_bytes(2, "little")
                save[BASE_OFF + OFF_CUR_EQUIP:BASE_OFF + OFF_CUR_EQUIP + 2] = data
                writer.write(build_notify_property_changed(0, [(OFF_CUR_EQUIP, data)]))
                await writer.drain()
                log.info("-> #6 UsingSkin id=%d (+#1 diff)", skin_id)
            elif msg_id == C2W_ALTER_SIGNATURE and save is not None:
                sig = body[:76].ljust(76, b"\x00")
                save[BASE_OFF + OFF_SIGNATURE:BASE_OFF + OFF_SIGNATURE + 76] = sig
                writer.write(build_notify_property_changed(0, [(OFF_SIGNATURE, sig)]))
                await writer.drain()
                log.info("-> #81 AlterSignature (+#1 diff)")
            elif msg_id == C2W_BUY_SKIN and save is not None:
                skin_id = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                b_off = OFF_HAVE_EQUIP
                cnt = int.from_bytes(save[b_off + 24:b_off + 28], "little")
                if 0 <= cnt < 256:
                    save[b_off + 28 + cnt * 2:b_off + 28 + cnt * 2 + 2] = skin_id.to_bytes(2, "little")
                    save[b_off + 24:b_off + 28] = (cnt + 1).to_bytes(4, "little")
                    writer.write(build_notify_property_changed(
                        2, [(24, (cnt + 1).to_bytes(4, "little")),
                            (28 + cnt * 2, skin_id.to_bytes(2, "little"))]))
                writer.write(build_answer_buy_skin(skin_id, 1))
                await writer.drain()
                log.info("-> #42 BuySkin id=%d", skin_id)
            elif msg_id == C2W_FUSION:
                fid = int.from_bytes(body[0:4], "little") if len(body) >= 4 else 0
                if save is not None and fid:
                    b_off = OFF_HAVE_EQUIP
                    cnt = int.from_bytes(save[b_off + 24:b_off + 28], "little")
                    have = {int.from_bytes(save[b_off + 28 + i * 2:b_off + 30 + i * 2], "little")
                            for i in range(cnt)}
                    if fid not in have and cnt < 256:
                        save[b_off + 28 + cnt * 2:b_off + 30 + cnt * 2] = fid.to_bytes(2, "little")
                        save[b_off + 24:b_off + 28] = (cnt + 1).to_bytes(4, "little")
                        writer.write(build_notify_property_changed(
                            2, [(24, (cnt + 1).to_bytes(4, "little")),
                                (28 + cnt * 2, fid.to_bytes(2, "little"))]))
                writer.write(build_answer_fusion(fid, 1))
                await writer.drain()
                log.info("-> #56 CAnswerFusion id=%d (+skin)", fid)
            elif msg_id == C2W_SET_MUSIC:
                # [10][i16 nMusicID]：客户端当前选曲（user.ini 的 MusicID）→ 存下并写进 ctx
                # （ctx 的 musicID 会随 #2 NotifyPlayerCreate 带给所有客户端：观战也能看到音乐；
                #   Field 用它 + music.txt 的 kind 判定 Magic 15 音乐类被动）
                mid = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                if mid:
                    ACCOUNT_MUSIC[account_id] = mid
                    write_field_contex(account_id, save)
                log.info("-> SetMusic id=%d", mid)
            elif msg_id == C2W_DELOCK_SKILL:
                sid = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                if save is not None:
                    b_off = 8557
                    cnt = int.from_bytes(save[b_off + 24:b_off + 28], "little")
                    for i in range(cnt):
                        eoff = b_off + 28 + i * 5
                        if int.from_bytes(save[eoff:eoff + 2], "little") == sid:
                            save[eoff + 4] = 2   # eSDST_Unlock
                            writer.write(build_notify_property_changed(14, [(28 + i * 5 + 4, bytes([2]))]))
                            break
                writer.write(build_notify_delock_result(3))
                await writer.drain()
                log.info("-> #78 DelockResult skill=%d", sid)
            elif msg_id == C2W_UPGRADE_SKILL:
                sid = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                if save is not None:
                    b_off = 8557
                    cnt = int.from_bytes(save[b_off + 24:b_off + 28], "little")
                    for i in range(cnt):
                        eoff = b_off + 28 + i * 5
                        if int.from_bytes(save[eoff:eoff + 2], "little") == sid:
                            lvl = int.from_bytes(save[eoff + 2:eoff + 4], "little") + 1
                            save[eoff + 2:eoff + 4] = lvl.to_bytes(2, "little")
                            writer.write(build_notify_property_changed(14, [(28 + i * 5 + 2, lvl.to_bytes(2, "little"))]))
                            break
                writer.write(build_notify_upgrade_skill_result(True))
                await writer.drain()
                log.info("-> #79 UpgradeSkillResult skill=%d", sid)
            elif msg_id == C2W_ALTER_USE_SKILL and save is not None:
                sid = int.from_bytes(body[0:4], "little") if len(body) >= 4 else 0
                save[BASE_OFF + 194:BASE_OFF + 198] = sid.to_bytes(4, "little")
                write_field_contex(account_id, save)
                writer.write(build_notify_property_changed(0, [(194, sid.to_bytes(4, "little"))]))
                await writer.drain()
                log.info("-> AlterUseSkill id=%d (+#1)", sid)
            elif msg_id == C2W_ALTER_PASSIVE_SKILL and save is not None:
                # [71][i16 skillID]：再点已选中的被动 = 取消（toggle）；最多 5 个（2026-10-08 修：
                # 原来只有"加入"分支 → UI 选中后无法取消）
                sid = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                b_off = 8509   # CPassiveSkill block13
                cnt = int.from_bytes(save[b_off + 24:b_off + 28], "little")
                slots = [int.from_bytes(save[b_off + 28 + i * 4:b_off + 32 + i * 4], "little")
                         for i in range(min(cnt, 5))][:MAX_PASSIVE_SKILL]
                if sid and sid in slots:
                    slots.remove(sid)
                elif sid and len(slots) < MAX_PASSIVE_SKILL:
                    slots.append(sid)
                save[b_off + 24:b_off + 28] = len(slots).to_bytes(4, "little")
                for i in range(5):
                    v = slots[i] if i < len(slots) else 0
                    save[b_off + 28 + i * 4:b_off + 32 + i * 4] = v.to_bytes(4, "little")
                block = len(slots).to_bytes(4, "little") + b"".join(
                    (slots[i] if i < len(slots) else 0).to_bytes(4, "little") for i in range(5))
                writer.write(build_notify_property_changed(13, [(24, block)]))
                write_field_contex(account_id, save)      # 同步刷新场上 ctx（否则要重登才生效）
                await writer.drain()
                log.info("-> AlterPassiveSkill id=%d -> slots=%s payload=%s",
                         sid, slots, body.hex())
            elif msg_id == C2W_QUERY_FOLLOWEES_RANK:
                entry = {"account_id": account_id, "name": save_nickname(save),
                         "head_icon": save_headicon(save)}
                writer.write(build_answer_followees_rank([entry]))
                await writer.drain()
                log.info("-> #2000 AnswerFolloweesRank name=%r", entry["name"])
            elif msg_id == C2W_QUERY_WORLD_RECORD:
                rt = body[0] if body else 0
                entry = {"account_id": account_id, "name": save_nickname(save),
                         "head_icon": save_headicon(save), "value": 1, "value2": 0}
                writer.write(build_answer_world_record(rt, [entry]))
                await writer.drain()
                log.info("-> #2001 AnswerWorldRecord type=%d", rt)
            elif msg_id == C2W_QUERY_WORLD_MAX_RECORD:
                nm = save_nickname(save)
                rows = [(nm, 12345), (nm, 6789), (nm, 4321)]
                writer.write(build_answer_world_max_record(rows))
                await writer.drain()
                log.info("-> #2002 AnswerWorldMaxRecord name=%r", nm)
            elif msg_id == C2W_UPLOAD_PICTURE:
                ptype = body[0] if body else 0
                psize = int.from_bytes(body[1:5], "little") if len(body) >= 5 else 0
                if account:
                    PICTURES.setdefault(account, {})[ptype] = bytes(body[5:5 + psize])
                writer.write(build_answer_upload_jpg_image(0))
                await writer.drain()
                log.info("-> #15 UploadJpgImage type=%d size=%d (stored)", ptype, psize)
            elif msg_id == C2W_QUERY_PICTURE_DATA:
                stats = [(t, 1) for t in sorted(PICTURES.get(account, {}).keys())]
                writer.write(build_answer_picture_data(stats))
                await writer.drain()
                log.info("-> #34 PictureData %s", stats)
            elif msg_id == C2W_DELETE_PICTURE:
                ptype = body[0] if body else 0
                PICTURES.get(account, {}).pop(ptype, None)
                writer.write(build_answer_delete_picture(0))
                await writer.drain()
                log.info("-> #30 DeletePicture type=%d", ptype)
            elif msg_id == C2W_UNLOCK_TREASURE_BOX:
                box_id = int.from_bytes(body[0:4], "little") if len(body) >= 4 else 0
                get_time = int.from_bytes(body[4:8], "little") if len(body) >= 8 else 0
                pos = int.from_bytes(body[8:12], "little") if len(body) >= 12 else 0
                writer.write(build_answer_unlock_treasure_box(box_id, get_time, pos))
                await writer.drain()
                log.info("-> #61 UnlockTreasureBox box=%d", box_id)
            elif msg_id == C2W_ACCELERATE_TREASURE_BOX:
                box_id = int.from_bytes(body[0:4], "little") if len(body) >= 4 else 0
                writer.write(build_answer_accelerate_treasure_box(box_id, 0))
                await writer.drain()
                log.info("-> #54 AccelerateTreasureBox box=%d", box_id)
            elif msg_id in (C2W_OPEN_TREASURE_BOX, C2W_COULD_OPEN_TREASURE_BOX):
                box_id = int.from_bytes(body[0:4], "little") if len(body) >= 4 else 0
                pos = int.from_bytes(body[8:12], "little") if len(body) >= 12 else 0
                writer.write(build_get_fragment(box_id, 0, pos, []))
                await writer.drain()
                log.info("-> #57 GetFragment box=%d", box_id)
            elif msg_id == C2W_RENAME and save is not None:
                name = body[:22].split(b"\x00", 1)[0].decode("utf-8", "replace")
                nb = name.encode("utf-8")[:22].ljust(22, b"\x00")
                save[BASE_OFF + 121:BASE_OFF + 143] = nb
                writer.write(build_answer_modify_char_name(0, name))
                writer.write(build_notify_property_changed(0, [(121, nb)]))
                writer.write(build_answer_followees_rank([{"account_id": account_id, "name": name,
                                                          "head_icon": save_headicon(save)}]))
                await writer.drain()
                log.info("-> #16 CAnswerModifyCharName name=%r (+#2000 refresh)", name)
            elif msg_id == C2W_CHANGE_HEAD_ICON and save is not None:
                index = int.from_bytes(body[0:2], "little") if len(body) >= 2 else 0
                d = index.to_bytes(2, "little")
                save[BASE_OFF + 178:BASE_OFF + 180] = d
                writer.write(build_answer_change_head_icon(index, 0))
                writer.write(build_notify_property_changed(0, [(178, d)]))
                writer.write(build_answer_followees_rank([{"account_id": account_id,
                                                          "name": save_nickname(save), "head_icon": index or 1}]))
                await writer.drain()
                log.info("-> #19 CAnswerChangeHeadIcon index=%d (+#2000 refresh)", index)
            elif msg_id == C2W_USE_RHYTHM_NOTICE_BAR and save is not None:
                index = body[0] if body else 0
                save[BASE_OFF + 193] = index
                writer.write(build_notify_property_changed(0, [(193, bytes([index]))]))
                await writer.drain()
                log.info("-> UseRhythmNoticeBar index=%d (+#1)", index)
            elif msg_id == C2W_ALTER_PLAYER_INFO and save is not None:
                data = bytes([body[0] if len(body) >= 1 else 0,
                              body[1] if len(body) >= 2 else 0,
                              body[2] if len(body) >= 3 else 0,
                              body[3] if len(body) >= 4 else 0])
                save[BASE_OFF + 270:BASE_OFF + 274] = data
                writer.write(build_notify_property_changed(0, [(270, data)]))
                await writer.drain()
                log.info("-> AlterPlayerInfo sex=%d age=%d con=%d area=%d (+#1)", data[0], data[1], data[2], data[3])
            elif msg_id == C2W_ALTER_FIRST_EVENT and save is not None:
                ev = int.from_bytes(body[0:2], "little", signed=True) if len(body) >= 2 else 0
                if 0 <= ev < 384:
                    ary, bit = ev // 32, ev % 32
                    off = 893 + 28 + ary * 4
                    cur = int.from_bytes(save[off:off + 4], "little") | (1 << bit)
                    d = cur.to_bytes(4, "little")
                    save[off:off + 4] = d
                    writer.write(build_notify_property_changed(1, [(28 + ary * 4, d)]))
                    await writer.drain()
                    log.info("-> AlterFirstEvent index=%d (+#1)", ev)
            elif msg_id in C2W_NAMES:
                log.info("C2W #%d %s (%d bytes)", msg_id, C2W_NAMES[msg_id], len(body))
            else:
                log.info("C2W #%d unknown (%d bytes) hex=%s", msg_id, len(body), body[:80].hex())
            if account and save is not None:
                _persist(account, save)
    except asyncio.IncompleteReadError:
        pass
    except ConnectionError:
        pass
    finally:
        if sync_task:
            sync_task.cancel()
        if ACCOUNT_WRITERS.get(account_id) is writer:
            ACCOUNT_WRITERS.pop(account_id, None)
        log.info("client disconnected: %s", peer)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def amain(host: str, port: int):
    _load_saves()
    _load_account_uids()
    asyncio.create_task(field_result_poller())
    server = await asyncio.start_server(handle_client, host, port)
    addrs = ", ".join(str(s.getsockname()) for s in server.sockets or [])
    log.info("World server listening on %s", addrs)
    async with server:
        await server.serve_forever()


def main():
    global FIELD_HOST, FIELD_PORT, FIELD_KEY
    ap = argparse.ArgumentParser(description="粉刷匠大作战 World 服务端")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=15062)
    ap.add_argument("--field-host", default=FIELD_HOST)
    ap.add_argument("--field-port", type=int, default=FIELD_PORT)
    ap.add_argument("--field-key", default=FIELD_KEY)
    ap.add_argument("--log", default="INFO")
    ap.add_argument("--log-file", default="", help="日志文件路径（默认 logs/world/world_yyyyMMdd_HHmmss.log）")
    ap.add_argument("--log-dir", default="", help="日志目录（仍用默认文件名）")
    args = ap.parse_args()
    FIELD_HOST, FIELD_PORT, FIELD_KEY = args.field_host, args.field_port, args.field_key
    log_path = setup_logging("world", args.log, args.log_file, args.log_dir)
    log.info("日志文件: %s", log_path)
    try:
        asyncio.run(amain(args.host, args.port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
