"""
CPlayerDB 存档块构造（见 docs/playerdb-schema.md）。

总大小 9668B = 540B 全局头 + 18 个 block。
初始同步只发送每个 block 的 [offset+24, offset+size)，再整体 zlib 压缩。
"""
from __future__ import annotations
import time
import zlib

TOTAL_SIZE = 9668
BLOCK_HEAD = 24  # GetSBlockDataSize()

# (id, offset, size)
BLOCKS = [
    (0, 540, 353),    # CPlayerBaseData
    (1, 893, 156),    # CFirstEvent
    (2, 1049, 540),   # CHaveEquip
    (3, 1589, 2076),  # CHaveMusic
    (4, 3665, 172),   # CSeasonStarNum
    (5, 3837, 60),    # CGoldOnDay
    (6, 3897, 88),    # CResource
    (7, 3985, 1052),  # CWorldPrizeID
    (8, 5037, 128),   # CRhythmNoticeBar
    (9, 5165, 828),   # CDayCommendData
    (10, 5993, 328),  # CBattleFaceData
    (11, 6321, 112),  # CTreasureBoxData
    (12, 6433, 2076), # CFragmentData
    (13, 8509, 48),   # CPassiveSkill
    (14, 8557, 668),  # CDBSkillData
    (15, 9225, 172),  # CRaceScore
    (16, 9397, 132),  # CRollActivity
    (17, 9529, 139),  # CSignInActivity
]

# CPlayerBaseData(block0, offset 540) 关键字段偏移
BASE = 540
OFF_ACCOUNT = BASE + 24      # 97B
OFF_NICKNAME = BASE + 121    # 22B
OFF_CREATE_TIME = BASE + 143  # u32
OFF_LOGIN_TIME = BASE + 147   # u32
OFF_LOGOUT_TIME = BASE + 151  # u32
OFF_HEAD_ICON = BASE + 178    # u16


def new_buffer() -> bytearray:
    return bytearray(TOTAL_SIZE)


def set_str(buf: bytearray, off: int, size: int, s: str) -> None:
    b = s.encode("utf-8")[:size]
    buf[off:off + size] = b + b"\x00" * (size - len(b))


def set_u32(buf: bytearray, off: int, v: int) -> None:
    buf[off:off + 4] = int(v).to_bytes(4, "little", signed=False)


def set_u16(buf: bytearray, off: int, v: int) -> None:
    buf[off:off + 2] = int(v).to_bytes(2, "little", signed=False)


def make_new_character(account: str, nickname: str = "Painter") -> bytearray:
    """构造一个最小可用的新角色存档（其余字段全 0）。"""
    buf = new_buffer()
    set_str(buf, OFF_ACCOUNT, 97, account)
    set_str(buf, OFF_NICKNAME, 22, nickname)
    now = int(time.time())
    set_u32(buf, OFF_CREATE_TIME, now)
    set_u32(buf, OFF_LOGIN_TIME, now)
    set_u32(buf, OFF_LOGOUT_TIME, now)
    set_u16(buf, OFF_HEAD_ICON, 1)
    return buf


# ---- 临时全解锁（用于测试资产应用）----
# 参考 CPlayerDBMember.lua 的成员偏移；数组块布局：+24 count(u32)，+28 起元素。
def _set_count(buf: bytearray, off: int, n: int) -> None:
    set_u32(buf, off + 24, n)


def _put_u16_array(buf: bytearray, off: int, ids) -> None:
    for i, v in enumerate(ids):
        set_u16(buf, off + 28 + i * 2, v)


def _put_u8_array(buf: bytearray, off: int, ids) -> None:
    for i, v in enumerate(ids):
        buf[off + 28 + i] = v & 0xFF


def _put_u32_array(buf: bytearray, off: int, ids) -> None:
    for i, v in enumerate(ids):
        set_u32(buf, off + 28 + i * 4, v)


def make_rich_character(account: str, nickname: str = "Painter") -> bytearray:
    """最小新角色 + 临时全解锁（音乐/皮肤/表情/提示器/碎片/技能 + 货币/分数）。"""
    from .asset_ids import (
        MUSIC_IDS, EQUIP_IDS, BATTLEFACE_IDS, RHYTHM_NOTICE_BAR_IDS,
        FRAGMENT_IDS, CURRENCY_IDS, SKILL_IDS,
    )
    buf = make_new_character(account, nickname)
    big = 999_999_999

    # --- CPlayerBaseData ---
    if EQUIP_IDS:
        set_u16(buf, BASE + 159, EQUIP_IDS[0])           # CurEquipID
    set_u16(buf, BASE + 178, 1)                          # CurHeadIcon
    buf[BASE + 192] = 1                                  # InitData
    buf[BASE + 193] = RHYTHM_NOTICE_BAR_IDS[0] if RHYTHM_NOTICE_BAR_IDS else 0
    if SKILL_IDS:
        set_u32(buf, BASE + 194, SKILL_IDS[0])           # SkillID
    set_u32(buf, BASE + 166, big)                        # AllGameScore
    set_u32(buf, BASE + 170, big)                        # AllStar
    set_u32(buf, BASE + 210, big)                        # Exp
    for o in (214, 222, 230):                            # Endless/Limit/TeamGameScore (u64)
        buf[BASE + o:BASE + o + 8] = big.to_bytes(8, "little")

    # --- 数组块 ---
    _set_count(buf, 1049, len(EQUIP_IDS));          _put_u16_array(buf, 1049, EQUIP_IDS)          # CHaveEquip
    _set_count(buf, 1589, len(MUSIC_IDS));          _put_u16_array(buf, 1589, MUSIC_IDS)          # CHaveMusic
    _set_count(buf, 5037, len(RHYTHM_NOTICE_BAR_IDS)); _put_u8_array(buf, 5037, RHYTHM_NOTICE_BAR_IDS)  # CRhythmNoticeBar
    _set_count(buf, 3897, len(CURRENCY_IDS));       _put_u32_array(buf, 3897, [big] * len(CURRENCY_IDS))  # CResource
    # CFragmentData: {u32 id, u32 count}
    _set_count(buf, 6433, len(FRAGMENT_IDS))
    for i, fid in enumerate(FRAGMENT_IDS):
        set_u32(buf, 6433 + 28 + i * 8, fid)
        set_u32(buf, 6433 + 28 + i * 8 + 4, 999)
    # CBattleFaceData: {u8 id, u8 used}
    _set_count(buf, 5993, len(BATTLEFACE_IDS))
    for i, f in enumerate(BATTLEFACE_IDS):
        buf[5993 + 28 + i * 2] = f & 0xFF
        buf[5993 + 28 + i * 2 + 1] = 0
    # CDBSkillData: {u16 skill, u16 level, u8 state}
    _set_count(buf, 8557, len(SKILL_IDS))
    for i, sid in enumerate(SKILL_IDS):
        set_u16(buf, 8557 + 28 + i * 5, sid)
        set_u16(buf, 8557 + 28 + i * 5 + 2, 1)
        buf[8557 + 28 + i * 5 + 4] = 1
    # CFirstEvent (block1 @893) 位掩码：
    #   bit0=FirstRename(不弹服务器本免费改名), bit1=PlayGame,
    #   bit2=GetLimitModeOpenPrize(宝箱), bit3=GetTeamModeOpenPrize(技能/赛事, CouldUseSkill)
    _set_count(buf, 893, 1)
    set_u32(buf, 893 + 28, (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3))
    return buf


def pack_initial_sync(buf: bytearray, blocks=BLOCKS) -> bytes:
    """
    明文初始同步：u8 blockCount + { u8 index, u32 size, data(size) }。
    data 从 block 的 +24 开始。
    """
    out = bytearray([len(blocks)])
    for bid, off, size in blocks:
        data = bytes(buf[off + BLOCK_HEAD:off + size])
        out += bytes([bid])
        out += len(data).to_bytes(4, "little")
        out += data
    return bytes(out)


def compress_initial_sync(buf: bytearray, blocks=BLOCKS) -> bytes:
    """zlib(level 9) 压缩后的初始同步块，直接放进 CW2C_ValidateResult。"""
    return zlib.compress(pack_initial_sync(buf, blocks), 9)


def build_field_contex(buf: bytearray, account_id: int, team_id: int = 1, music_id: int = 0) -> bytes:
    """从存档构造 217 字节 SPlayerContex（供 Field 生成角色，字段布局见 responses.SPC_*）。"""
    from .responses import build_player_contex

    name = buf[BASE + 121:BASE + 143].split(b"\x00", 1)[0].decode("utf-8", "replace") or "Painter"
    head = int.from_bytes(buf[BASE + 178:BASE + 180], "little") or 1
    equip = int.from_bytes(buf[BASE + 159:BASE + 161], "little") or 1
    skill = int.from_bytes(buf[BASE + 194:BASE + 198], "little") & 0xFFFF

    # 主动技能等级：CDBSkillData(14) 里找 skill
    skill_lvl = 1
    cnt = int.from_bytes(buf[8557 + 24:8557 + 28], "little")
    for i in range(cnt):
        eoff = 8557 + 28 + i * 5
        if int.from_bytes(buf[eoff:eoff + 2], "little") == skill:
            skill_lvl = max(1, int.from_bytes(buf[eoff + 2:eoff + 4], "little"))
            break

    # 被动技能：CPassiveSkill(13) 最多 5 槽；等级从 CDBSkillData(14) 按 id 查
    # （2026-10-08 修：原来只搬第 1 槽且等级写死 1 → 场上只生效一个被动）
    passives = []
    pcnt = int.from_bytes(buf[8509 + 24:8509 + 28], "little")
    for _i in range(min(pcnt, 5)):
        _pid = int.from_bytes(buf[8509 + 28 + _i * 4:8509 + 32 + _i * 4], "little") & 0xFFFF
        if not _pid:
            continue
        _plv = 1
        for _j in range(cnt):
            _eoff = 8557 + 28 + _j * 5
            if int.from_bytes(buf[_eoff:_eoff + 2], "little") == _pid:
                _plv = max(1, int.from_bytes(buf[_eoff + 2:_eoff + 4], "little"))
                break
        passives.append((_pid, _plv))
    passive = passives[0][0] if passives else 0

    # 战斗表情：CBattleFaceData(10) = {u8 id, u8 used}[150]（条数 u32 @+24，条目 @+28，每个 2 字节）。
    # ★按**槽位原样**输出 150 个 int8：客户端 `CGameScene:CreatePlayerContex` 就是 `tblFaceID[i]=used?id:0`
    #   ——**槽位 = 触发场景**（出场/击杀/死亡…），压缩排列会让表情错位（2026-10-09 修）。
    faces = []
    fcnt = int.from_bytes(buf[5993 + 24:5993 + 28], "little")
    for i in range(150):
        _o = 5993 + 28 + i * 2
        _fid, _used = buf[_o], buf[_o + 1]
        faces.append(_fid if (i < fcnt and _fid and _used) else 0)

    return build_player_contex(account_id=account_id, name=name, team_id=team_id,
                               head_id=head, equip_id=equip, active_skill=skill,
                               active_level=skill_lvl, passive_skill=passive,
                               passive_level=1, faces=faces, passives=passives,
                               music_id=music_id)


if __name__ == "__main__":
    raw = make_new_character("dev", "Painter")
    packed = compress_initial_sync(raw)
    print("raw block count:", len(pack_initial_sync(raw)))
    print("compressed len :", len(packed), "->", packed[:16].hex())
    assert zlib.decompress(packed) == pack_initial_sync(raw)
    print("zlib round-trip OK")
