"""
登录后各 W2C 应答的构造（字段顺序严格按 Lua 的 OnUnpack/OnNetReply）。

参考 PrtShellWorld2Client.lua：
  #48 CAnswerGetAllRecordNew
  #40 CAnswerQueryPlayerBaseData
  #52 CAnswerRainbowGold
  #58 CAnswerCheckEnterRoom
"""
from __future__ import annotations

import struct

from .protocol import (
    Buf, encode_frame,
    W2C_ANSWER_GET_ALL_RECORD_NEW, W2C_ANSWER_QUERY_PLAYER_BASE_DATA,
    W2C_ANSWER_RAINBOW_GOLD, W2C_ANSWER_CHECK_ENTER_ROOM,
    W2C_ANSWER_DECLARATION, W2C_ANSWER_SIGN_IN_ACTIVITY_STATE,
    W2C_ANSWER_ROLL_ACTIVITY_STATE,
    W2C_TEAM_RESULT, W2C_SYNC_TEAM_INFO, W2C_ANSWER_START_MATCH_TEAM,
    W2C_ANSWER_STOP_MATCH_TEAM, W2C_ANSWER_JOIN_GAME,
    W2C_NOTIFY_PROPERTY_CHANGED, W2C_NOTIFY_GAME_SWITCH,
    W2C_ANSWER_BUY_SKIN, W2C_ANSWER_FUSION, W2C_NOTIFY_DELOCK_RESULT,
    W2C_NOTIFY_UPGRADE_SKILL_RESULT, W2C_ANSWER_UNLOCK_TREASURE_BOX,
    W2C_ANSWER_ACCELERATE_TREASURE_BOX, W2C_GET_FRAGMENT,
    W2C_ANSWER_MODIFY_CHAR_NAME,
    W2C_FIELD_INFO, W2C_ANSWER_CHANGE_HEAD_ICON,
    W2C_ANSWER_UPLOAD_JPG_IMAGE, W2C_ANSWER_PICTURE_DATA, W2C_ANSWER_DELETE_PICTURE,
    W2C_ANSWER_FOLLOWEES_RANK, W2C_ANSWER_WORLD_RECORD, W2C_ANSWER_WORLD_MAX_RECORD,
    W2C_S2C_NOTIFY_FRIEND_INIT_DATA,
)

CHARNAME_BYTE_SIZE = 21          # 客户端读 CHARNAME_BYTE_SIZE + 1 = 22
SIGNATURE_BYTE_SIZE = 75         # Char_Signature_Byte_Size = 3*25，客户端读 +1 = 76
ALL_GRADE_RECORD_COLUMN = 9      # All_GRADE_RECORD_COLUMN

DEFAULT_NICKNAME = "Painter"
DEFAULT_HEAD_ICON = 1
DEFAULT_SIGNATURE = ""


def build_answer_get_all_record_new() -> bytes:
    """
    #48 CAnswerGetAllRecordNew。
    客户端先按 9 条记录×4 u32 读（= Today/Week/History × 3 模式），
    再读 5 个 u32（无尽时长/竞速分）。全 0 即可。
    """
    b = Buf()
    b.u16(W2C_ANSWER_GET_ALL_RECORD_NEW)
    for _ in range(ALL_GRADE_RECORD_COLUMN * 4):   # 36 u32
        b.u32(0)
    b.u32(0)  # nEndlessTimeToday
    b.u32(0)  # nEndlessTimeWeek
    b.u32(0)  # nEndlessTimeHistory
    b.u32(0)  # nRaceScoreDay
    b.u32(0)  # nRaceScoreWeek
    return encode_frame(b.bytes())


def build_answer_query_player_base_data(nickname: str = DEFAULT_NICKNAME,
                                        head_icon: int = DEFAULT_HEAD_ICON,
                                        signature: str = DEFAULT_SIGNATURE) -> bytes:
    """#40 CAnswerQueryPlayerBaseData（被查询玩家资料）。"""
    b = Buf()
    b.u16(W2C_ANSWER_QUERY_PLAYER_BASE_DATA)
    b.fixed_str(nickname, CHARNAME_BYTE_SIZE + 1)
    b.u16(head_icon)          # nHeadIcon
    b.u32(0)                  # nBeCommendCount
    b.u32(0)                  # nLadderStarCount
    b.u8(1)                   # nOnLineStatus
    b.u8(0)                   # nSex
    b.u8(0)                   # nAge
    b.u8(0)                   # nConstellation
    b.u8(0)                   # nArea
    b.fixed_str(signature, SIGNATURE_BYTE_SIZE + 1)
    return encode_frame(b.bytes())


def build_answer_rainbow_gold(day: int = 0, history: int = 0) -> bytes:
    """#52 CAnswerRainbowGold（OnUnpack 为空，直接在 OnNetReply 里读 2 个 u32）。"""
    b = Buf()
    b.u16(W2C_ANSWER_RAINBOW_GOLD)
    b.u32(day)
    b.u32(history)
    return encode_frame(b.bytes())


def build_answer_check_enter_room(room_type: int, result: int = 0) -> bytes:
    """#58 CAnswerCheckEnterRoom：u8 roomType, u8 result（0=允许进入）。"""
    b = Buf()
    b.u16(W2C_ANSWER_CHECK_ENTER_ROOM)
    b.u8(room_type)
    b.u8(result)
    return encode_frame(b.bytes())


def build_answer_declaration() -> bytes:
    """#69 CAnswerDeclaration：u8 声明条数 = 0（无公告/活动声明）。"""
    b = Buf()
    b.u16(W2C_ANSWER_DECLARATION)
    b.u8(0)
    return encode_frame(b.bytes())


def build_answer_sign_in_activity_state(cur_day_stamp: int = 0, sign_in_value: int = 0,
                                        sign_in_flag: int = 1, first_login: bool = False) -> bytes:
    """#70 CAnswerSignInActivityState：u32/u32/u8/bool。"""
    b = Buf()
    b.u16(W2C_ANSWER_SIGN_IN_ACTIVITY_STATE)
    b.u32(cur_day_stamp)
    b.u32(sign_in_value)
    b.u8(sign_in_flag)
    b.u8(1 if first_login else 0)
    return encode_frame(b.bytes())


def build_answer_roll_activity_state(roll_index: int = 0, can_roll: bool = False,
                                     left_times: int = 0) -> bytes:
    """#71 CAnswerRollActivityState：u8/bool/u8。"""
    b = Buf()
    b.u16(W2C_ANSWER_ROLL_ACTIVITY_STATE)
    b.u8(roll_index)
    b.u8(1 if can_roll else 0)
    b.u8(left_times)
    return encode_frame(b.bytes())


# ---------------- 组队 / 匹配 ----------------

def build_team_result(team_id: int, team_type: int, type_: int, result: int) -> bytes:
    """#5 CTeamResult：u64 teamID, u8 teamType, u8 type, u8 result。"""
    b = Buf()
    b.u16(W2C_TEAM_RESULT)
    b.u64(team_id)
    b.u8(team_type)
    b.u8(type_)
    b.u8(result)
    return encode_frame(b.bytes())


def build_sync_team_info(team_id: int, team_type: int, members, left_time: int = 0) -> bytes:
    """
    #6 CSyncTeamInfo：u64 teamID, u32 count, u8 type, u32 leftTime,
    每成员: u64 accountID, name(22), u16 headIcon, u16 musicID, u32 ladderStar,
            u16 skillID, u8 skillMaxLevel, u8 pos, u32 matchStartTime,
            bool captain, bool ready, bool disable
    members: list of dict(account_id, name, head_icon, music_id, ladder_star,
                          skill_id, skill_max_level, pos, match_start_time,
                          captain, ready, disable)
    """
    b = Buf()
    b.u16(W2C_SYNC_TEAM_INFO)
    b.u64(team_id)
    b.u32(len(members))
    b.u8(team_type)
    b.u32(left_time)
    for m in members:
        b.u64(m.get("account_id", 0))
        b.fixed_str(m.get("name", DEFAULT_NICKNAME), CHARNAME_BYTE_SIZE + 1)
        b.u16(m.get("head_icon", DEFAULT_HEAD_ICON))
        b.u16(m.get("music_id", 0))
        b.u32(m.get("ladder_star", 0))
        b.u16(m.get("skill_id", 0))
        b.u8(m.get("skill_max_level", 1))
        b.u8(m.get("pos", 0))
        b.u32(m.get("match_start_time", 0))
        b.u8(1 if m.get("captain") else 0)
        b.u8(1 if m.get("ready") else 0)
        b.u8(1 if m.get("disable") else 0)
    return encode_frame(b.bytes())


def build_answer_start_match_team() -> bytes:
    """#17 CAnswerStartMatchTeam（无 payload）。"""
    return encode_frame(Buf().u16(W2C_ANSWER_START_MATCH_TEAM).bytes())


def build_answer_stop_match_team() -> bytes:
    """#18 CAnswerStopMatchTeam（无 payload）。"""
    return encode_frame(Buf().u16(W2C_ANSWER_STOP_MATCH_TEAM).bytes())


# ---- 拒绝提示（踢人）2026-10-09 --------------------------------------------------
# `type` 取自客户端 `config/login_err_msg.xml`（= `CKickMsgConfig`，**1..61**，desc 指向 dictionary 文本ID）：
#   `43 = eVRT_ServerOverload` → `desc=2000002a` = "服务器当前在线人数已达上限，请稍后重新尝试登陆"。
# ⚠️ 注意：**World 的 `CNotifyKick` 用 MessageBox 呈现**（推荐）；**Field 的 `#10 CNotifyFieldKick`
#    只走 `g_App:HideMsg`（气泡）+ 断线**（官方用于反作弊踢人：MessageBox 是断线通用提示 `1c000021`，
#    HideMsg 显示具体原因，如 `20000035` 位置移动错误）。故"没有位置"的提示**优先走 World**。
KICK_TYPE_SERVER_OVERLOAD = 43          # eVRT_ServerOverload


def build_notify_kick(notify_type: int = KICK_TYPE_SERVER_OVERLOAD) -> bytes:
    """Lua `CNotifyKick`（World `eW2C_NotifyKick = 2`）：u16 id + u16 notifyType。
    → 客户端 `CKickMsgConfig:GetErrMsg(type)` **MessageBox**（拒绝新连接用；推荐路径）。"""
    return encode_frame(Buf().u16(2).u16(notify_type & 0xFFFF).bytes())


def build_notify_field_kick(notify_type: int = KICK_TYPE_SERVER_OVERLOAD) -> bytes:
    """Lua `CNotifyFieldKick`（Field `eF2C_NotifyFieldKick = 10`）：**1 字节 id** + u16 notifyType。
    → 客户端 `g_App:HideMsg(GetErrMsg(type))` **气泡** + `ShellCmdClose()`（断开 Field 连接）；
    无 MessageBox（那是断线的通用提示）。仅作**兜底**（优先在 World 侧拒绝）。"""
    return bytes([10]) + (notify_type & 0xFFFF).to_bytes(2, "little")


def build_answer_join_game(account_id: int, team_id: int, result: int = 0) -> bytes:
    """#26 CAnswerJoinGame：u64 accountID, u64 teamID, u8 result。"""
    b = Buf()
    b.u16(W2C_ANSWER_JOIN_GAME)
    b.u64(account_id)
    b.u64(team_id)
    b.u8(result)
    return encode_frame(b.bytes())


# ---------------- 存档增量 / 资产 / 技能 / 宝箱 ----------------

def build_notify_property_changed(block_index: int, diffs) -> bytes:
    """
    #1 CNotifyPropertyChanged（chunkType=0 Char）。
    diffs: [(offset_relative_to_block, data_bytes), ...]
    客户端把每段写到 buffer[offset2BufferStart + offset]。
    """
    b = Buf()
    b.u16(W2C_NOTIFY_PROPERTY_CHANGED)
    b.u8(0)                    # m_nChunkType = eTrunkType_Char
    b.u16(block_index)
    b.u16(len(diffs))
    for off, data in diffs:
        b.u16(off)
        b.u16(len(data))
        b.raw(data)
    return encode_frame(b.bytes())


def build_notify_game_switch(mask: int) -> bytes:
    """#90 CNotifyGameSwitch：u32 位掩码（见 ClientConstValueDefine.lua）。"""
    b = Buf()
    b.u16(W2C_NOTIFY_GAME_SWITCH)
    b.u32(mask)
    return encode_frame(b.bytes())


def build_answer_modify_char_name(result: int, name: str = "") -> bytes:
    """#16 CAnswerModifyCharName：u8 result, name(22)。"""
    b = Buf()
    b.u16(W2C_ANSWER_MODIFY_CHAR_NAME)
    b.u8(result)
    b.fixed_str(name, CHARNAME_BYTE_SIZE + 1)
    return encode_frame(b.bytes())


def build_answer_buy_skin(skin_id: int, result: int = 1) -> bytes:
    """#42 CAnswerBuySkin：u16 skinID, u8 result（1=成功）。"""
    b = Buf()
    b.u16(W2C_ANSWER_BUY_SKIN)
    b.u16(skin_id)
    b.u8(result)
    return encode_frame(b.bytes())


def build_answer_buy_battle_face(index: int = 0, result: int = 0, cause: int = 0) -> bytes:
    """#50 CAnswerBuyBattleFace：u8 index, u8 result, u8 causeIndex。

    客户端 `CAnswerBuyBattleFace:OnNetReply`：`result==100` → 货币不足提示（`nojinbi`/`fenxiangbibuzu`）；
    否则 → "biaoqinggoumaichenggong" 购买成功提示。**没有** Use 的回复消息（使用靠客户端本地更新 + 存档提交）。
    """
    return encode_frame(Buf().u8(W2C_ANSWER_BUY_BATTLE_FACE).u8(index & 0xFF)
                        .u8(result & 0xFF).u8(cause & 0xFF).bytes())


def build_answer_fusion(fusion_id: int, result: int = 1) -> bytes:
    """#56 CAnswerFusion：u32 fusionID, u8 result（1=成功）。"""
    b = Buf()
    b.u16(W2C_ANSWER_FUSION)
    b.u32(fusion_id)
    b.u8(result)
    return encode_frame(b.bytes())


def build_notify_delock_result(type_: int = 3) -> bytes:
    """#78 CNotifyDelockResult：u8 type（3=成功）。"""
    b = Buf()
    b.u16(W2C_NOTIFY_DELOCK_RESULT)
    b.u8(type_)
    return encode_frame(b.bytes())


def build_notify_upgrade_skill_result(succ: bool = True) -> bytes:
    """#79 CNotifyUpgradeSkillResult：bool。"""
    b = Buf()
    b.u16(W2C_NOTIFY_UPGRADE_SKILL_RESULT)
    b.u8(1 if succ else 0)
    return encode_frame(b.bytes())


def build_answer_unlock_treasure_box(box_id: int, get_time: int, pos_index: int) -> bytes:
    """#61 CAnswerUnlockTreasureBox：u32 boxID, u32 getTime, u32 posIndex。"""
    b = Buf()
    b.u16(W2C_ANSWER_UNLOCK_TREASURE_BOX)
    b.u32(box_id)
    b.u32(get_time)
    b.u32(pos_index)
    return encode_frame(b.bytes())


def build_answer_accelerate_treasure_box(box_id: int, result: int = 0) -> bytes:
    """#54 CAnwerAccelerateTreasureBox：u32 boxID, u8 result。"""
    b = Buf()
    b.u16(W2C_ANSWER_ACCELERATE_TREASURE_BOX)
    b.u32(box_id)
    b.u8(result)
    return encode_frame(b.bytes())


def build_get_fragment(box_id: int, exp_add: int, pos_index: int, props) -> bytes:
    """#57 CGetFragment：u32 boxID, u32 expAdd, u32 posIndex, u8 count, {u8 type,u32 index,u32 count}*。"""
    b = Buf()
    b.u16(W2C_GET_FRAGMENT)
    b.u32(box_id)
    b.u32(exp_add)
    b.u32(pos_index)
    b.u8(len(props))
    for t, idx, cnt in props:
        b.u8(t)
        b.u32(idx)
        b.u32(cnt)
    return encode_frame(b.bytes())


def build_answer_change_head_icon(index: int, result: int = 0) -> bytes:
    """#19 CAnswerChangeHeadIcon：u16 index, u8 result（0=成功）。"""
    b = Buf()
    b.u16(W2C_ANSWER_CHANGE_HEAD_ICON)
    b.u16(index)
    b.u8(result)
    return encode_frame(b.bytes())


def build_field_info(address: str, port: int, check_key: str = "0000000000000001",
                     reconnect: int = 0) -> bytes:
    """
    #4 CFieldInfo：把客户端引到 Field 服务器。
    载荷：char[64] address, u16 port, u32 keyLow, u32 keyHigh, u8 reconnect。
    check_key 为 16 位十六进制字符串（高32位在前），见 Help.lua WriteUnit64String。
    """
    key = check_key.rjust(16, "0")
    low = int(key[8:16], 16)
    high = int(key[0:8], 16)
    b = Buf()
    b.u16(W2C_FIELD_INFO)
    b.fixed_str(address, 64)
    b.u16(port)
    b.u32(low)
    b.u32(high)
    b.u8(reconnect)
    return encode_frame(b.bytes())


# ---------------- 图片（自定义头像） ----------------

def build_answer_upload_jpg_image(result: int = 0) -> bytes:
    """#15 CAnswerUploadJpgImage：u8 result（0=成功）。"""
    b = Buf()
    b.u16(W2C_ANSWER_UPLOAD_JPG_IMAGE)
    b.u8(result)
    return encode_frame(b.bytes())


def build_answer_delete_picture(result: int = 0) -> bytes:
    """#30 CAnswerDeletePicture：u8 result（0=成功）。"""
    b = Buf()
    b.u16(W2C_ANSWER_DELETE_PICTURE)
    b.u8(result)
    return encode_frame(b.bytes())


def build_answer_picture_data(statuses) -> bytes:
    """#34 CAnswerPictureData：u8 count, {u8 index, u8 status}*。statuses: [(index,status)]"""
    b = Buf()
    b.u16(W2C_ANSWER_PICTURE_DATA)
    b.u8(len(statuses))
    for idx, st in statuses:
        b.u8(idx)
        b.u8(st)
    return encode_frame(b.bytes())


# ---------------- Rank（2000+） ----------------

def build_answer_followees_rank(entries) -> bytes:
    """#2000 CAnswerFolloweesRank。entries: list[dict]。"""
    b = Buf()
    b.u16(W2C_ANSWER_FOLLOWEES_RANK)
    b.u32(len(entries))
    for e in entries:
        b.u64(e.get("account_id", 0))
        b.fixed_str(e.get("name", DEFAULT_NICKNAME), CHARNAME_BYTE_SIZE + 1)
        b.u16(e.get("head_icon", DEFAULT_HEAD_ICON))
        b.u32(e.get("star", 0))
        b.u32(e.get("season_max", 0))
        for k in ("endless_day", "endless_week", "endless_history",
                  "limit_day", "limit_week", "limit_history",
                  "team_day", "team_week", "team_history"):
            b.u32(e.get(k, 0))
        for k in ("e_day_area", "e_day_time", "e_week_area", "e_week_time",
                  "e_hist_area", "e_hist_time"):
            b.u32(e.get(k, 0))
        for k in ("race_day", "race_week", "race_month"):
            b.u32(e.get(k, 0))
    return encode_frame(b.bytes())


def build_answer_world_record(rank_type: int, entries) -> bytes:
    """#2001 CAnswerWorldRecord。entries: list[dict]。"""
    b = Buf()
    b.u16(W2C_ANSWER_WORLD_RECORD)
    b.u8(rank_type)
    b.u32(len(entries))
    for e in entries:
        b.u64(e.get("account_id", 0))
        b.fixed_str(e.get("name", DEFAULT_NICKNAME), CHARNAME_BYTE_SIZE + 1)
        b.u16(e.get("head_icon", DEFAULT_HEAD_ICON))
        b.u32(e.get("value", 0))
        b.u32(e.get("value2", 0))
    return encode_frame(b.bytes())


def build_answer_world_max_record(rows) -> bytes:
    """#2002 CAnswerWorldMaxRecord。rows: [(name, score), (name, score), (name, score)]。"""
    b = Buf()
    b.u16(W2C_ANSWER_WORLD_MAX_RECORD)
    for name, score in rows:
        b.fixed_str(name, CHARNAME_BYTE_SIZE + 1)
        b.u32(score)
    return encode_frame(b.bytes())


def build_notify_balance_finished(settlement_type: int = 2, team_rank: int = 0,
                                  player_rank: int = 0, is_observer: bool = False,
                                  old_star: int = 0, newest_star: int = 0,
                                  max_coin: int = 0xFFFFFFFF, run_time: int = 0,
                                  all_score: int = 0, area_score: int = 0,
                                  combo_score: int = 0, kill_score: int = 0,
                                  kill_count: int = 0, teams=None, rhythm=None,
                                  battle_info=None) -> bytes:
    """#27 CNotifyBalanceFinished：World→客户端，**结束对局**。

    客户端 `OnNetReply`：`RoomOver()` + 关闭 Field 连接 + 弹结算。
    结构见 `PrtShellWorld2Client.lua:OnUnpack` +
    `CBufferStream.UnpackStruScore/UnpackRhythmData`：
      StruScore : u32 all,allCoin,area,combo,kill; u8 killCount; u32 node,pickUp;
                  u32[4] maxGrade; u8 serialKillType; u32 serialKillCoin,maxKillCoin
      RhythmData: u32 maxCombo,totle; u8 evaluate; u32[4] aryCount
      teams     : [[{account_id,name,object_id,equip_id,head_icon_id,ladder_star,all_score}, ...], ...]
    `settlement_type`：0=时间到 1=圈地全图 2=其他人都死(团灭) 3=当前结束。
    """
    b = Buf()
    b.u16(27)
    b.u8(settlement_type)
    b.u32(team_rank)
    b.u32(player_rank)
    b.u8(1 if is_observer else 0)
    b.u32(old_star); b.u32(newest_star); b.u32(max_coin); b.u32(run_time)
    # StruScore
    b.u32(all_score); b.u32(0); b.u32(area_score); b.u32(combo_score); b.u32(kill_score)
    b.u8(kill_count)
    b.u32(0); b.u32(0)             # nNodeCount, nPickUpCoin
    for _ in range(4):             # aryMaxGrade[eHG_Count=4]
        b.u32(0)
    b.u8(0)                        # nSerialKillType
    b.u32(0); b.u32(0)             # serialKillCoin, maxKillCoin
    # RhythmData
    if rhythm:
        b.u32(rhythm.get("maxCombo", 0)); b.u32(rhythm.get("totle", 0))
        b.u8(rhythm.get("evaluate", 0))
        ary = list(rhythm.get("ary", []))[:4]
        for v in (ary + [0, 0, 0, 0])[:4]:
            b.u32(v)
    else:
        b.u32(0); b.u32(0); b.u8(0)   # maxCombo, totle, evaluate
        for _ in range(4):            # aryCount[eVal_Count=4]
            b.u32(0)
    # ⚠️ 客户端 `OnUnpack` 先读 **两个 u32 计数**（nBattleInfoCount、nSettlementTeamCount），
    #    之后才读 battleInfo 数组、再读 teams 数组——顺序不能错。
    battle_info = battle_info or []
    teams = teams or []
    b.u32(len(battle_info))
    b.u32(len(teams))
    for e in battle_info:
        b.fixed_str(e.get("killer_name", ""), CHARNAME_BYTE_SIZE + 1)
        b.fixed_str(e.get("deader_name", ""), CHARNAME_BYTE_SIZE + 1)
        b.u16(e.get("killer_equip", 0))
        b.u16(e.get("deader_equip", 0))
        b.u16(e.get("count", 1))
        b.u64(e.get("killer_account", 0))
        b.u64(e.get("deader_account", 0))
        b.u16(e.get("killer_object", 0))
        b.u16(e.get("deader_object", 0))
    for players in teams:
        b.u32(len(players))
        for p in players:
            b.u64(p.get("account_id", 0))
            b.fixed_str(p.get("name", DEFAULT_NICKNAME), CHARNAME_BYTE_SIZE + 1)
            b.u16(p.get("object_id", 0))
            b.u16(p.get("equip_id", 0))
            b.u16(p.get("head_icon_id", 0))
            b.u32(p.get("ladder_star", 0))
            b.u32(p.get("all_score", 0))
    return encode_frame(b.bytes())


def build_notify_friend_init_data() -> bytes:
    """
    Social #3001 CNotifyFriendInitData（空好友列表）。
    客户端收到后 dispatch "SocialLoginSucc" → 创建排行榜窗口并查询 #2000。
    """
    b = Buf()
    b.u16(W2C_S2C_NOTIFY_FRIEND_INIT_DATA)
    b.u32(0)  # followeeCount
    b.u32(0)  # followerCount
    b.u32(0)  # blacklistCount
    b.u32(0)  # followerTotalCount
    b.u32(0)  # newFollowerCount
    b.u8(0)   # bRefuseFollowers
    return encode_frame(b.bytes())


# ---------------- Field：CF2C_AnswerJoinRoomSucceed ----------------

def rle_encode(data: bytes) -> bytes:
    """
    Gamma 的 RLE（CF2C_AnswerJoinRoomSucceed 地块数据用）：
      高 bit 清 0: [count(0..127)] [byte]  -> 重复 count 次
      高 bit 置 1: [0x80|count] [count 字节] -> 原样复制
    """
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        # 重复段
        j = i
        while j < n and data[j] == data[i] and (j - i) < 127:
            j += 1
        if j - i >= 3:
            out.append(j - i)
            out.append(data[i])
            i = j
            continue
        # 原样段
        j = i
        while j < n and (j - i) < 127:
            if j + 2 < n and data[j] == data[j + 1] == data[j + 2]:
                break
            j += 1
        out.append(0x80 | (j - i))
        out += data[i:j]
        i = j
    return bytes(out)


def build_answer_join_room_succeed(scene_id: int = 1, map_field: int = 1, flag: int = 0,
                                   field10: int = 0, manor_count: int = 0,
                                   item_count: int = 0, manor_grid: bytes = b"",
                                   extra: bytes = b"", item_entries: bytes = b"") -> bytes:
    """
    CF2C_AnswerJoinRoomSucceed（Field 原生消息 #1）的载荷，**不含** [BE16 len]/KCP 封装。
    结构（见 docs/field-protocol.md §6.3）：
      u8 msgID=1, u64 sceneID(+1), u8 roomType(+9), u32(+10),
      u8 manorCount(+14), u16 itemCount(+15), u32 manorCompLen(+17), manorData...
    """
    body = bytearray([1])                       # msg id
    body += scene_id.to_bytes(4, "little")      # +1  sceneID 低32
    body += map_field.to_bytes(4, "little")     # +5  sceneID 高32
    body += bytes([flag & 0xFF])                # +9  roomType
    body += field10.to_bytes(4, "little")       # +10
    body += bytes([manor_count & 0xFF])         # +14
    body += item_count.to_bytes(2, "little")    # +15
    comp = rle_encode(manor_grid)
    body += len(comp).to_bytes(4, "little")     # +17
    body += comp                                # +21
    body += extra                               # manor 条目
    body += item_entries                        # 道具段（在 manor 条目之后）
    return bytes(body)


# SPlayerContex（217 字节）字段偏移（逆向自 CGameScene::AddRandomAI + CPlayer::OnObjectCreated
# + CGameScene::GetPlayerByAccountID）
SPC_SIZE = 0xD9
SPC_ACCOUNT_ID = 0       # u64  账号 ID（GetPlayerByAccountID 用它匹配；AI 为 0）
SPC_TEAM_ID = 8          # u32  所属 manor/队伍 ID
SPC_HEAD_ID = 12         # i16  头像
SPC_EQUIP_ID = 14        # i16  装备/皮肤（OnEquipUpdated 决定身体外观）
SPC_MUSIC_ID = 16        # i16  曲子
SPC_ACTIVE_SKILL = 18    # i16  主动技能 ID
SPC_FACE = 20            # u8[150] 战斗表情（battleface）ID 列表
SPC_FACE_COUNT = 150
SPC_STAR_NUM = 170       # i32  段位星数
SPC_ACTIVE_LEVEL = 174   # u8   主动技能等级（>=1）
SPC_PASSIVE_SKILL = 175  # i16[5] 被动技能 ID
SPC_PASSIVE_LEVEL = 185  # u8[5]  被动技能等级
SPC_MATCH_TIME = 190     # i32  匹配时间
SPC_EQUIP_PASSIVE_TOP = 194  # u8  装备被动技能等级
SPC_NAME = 195           # char[22] 名字（NUL 结尾）


def build_player_contex(account_id: int = 0, name: str = "Painter", team_id: int = 1,
                        head_id: int = 1, equip_id: int = 1, music_id: int = 0,
                        active_skill: int = 0, passive_skill: int = 0,
                        active_level: int = 1, passive_level: int = 1,
                        star_num: int = 0, faces=None, passives=None) -> bytes:
    """构造 SPlayerContex（217 字节）。字段布局同客户端 `CGameScene:CreatePlayerContex`。"""
    ctx = bytearray(SPC_SIZE)
    ctx[SPC_ACCOUNT_ID:SPC_ACCOUNT_ID + 8] = (account_id & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
    ctx[SPC_TEAM_ID:SPC_TEAM_ID + 4] = (team_id & 0xFFFFFFFF).to_bytes(4, "little")
    ctx[SPC_HEAD_ID:SPC_HEAD_ID + 2] = (head_id & 0xFFFF).to_bytes(2, "little")
    ctx[SPC_EQUIP_ID:SPC_EQUIP_ID + 2] = (equip_id & 0xFFFF).to_bytes(2, "little")
    ctx[SPC_MUSIC_ID:SPC_MUSIC_ID + 2] = (music_id & 0xFFFF).to_bytes(2, "little")
    ctx[SPC_ACTIVE_SKILL:SPC_ACTIVE_SKILL + 2] = (active_skill & 0xFFFF).to_bytes(2, "little")
    for i, f in enumerate(faces or []):
        if i < SPC_FACE_COUNT:
            ctx[SPC_FACE + i] = f & 0xFF
    ctx[SPC_STAR_NUM:SPC_STAR_NUM + 4] = (star_num & 0xFFFFFFFF).to_bytes(4, "little")
    ctx[SPC_ACTIVE_LEVEL] = active_level & 0xFF
    ctx[SPC_PASSIVE_SKILL:SPC_PASSIVE_SKILL + 2] = (passive_skill & 0xFFFF).to_bytes(2, "little")
    ctx[SPC_PASSIVE_LEVEL] = passive_level & 0xFF
    # ★5 个被动槽（passives=[(id, level), ...]）——覆盖上面的单槽写法（2026-10-08 修）
    for _i, (_pid, _plv) in enumerate(passives or []):
        if _i >= 5:
            break
        ctx[SPC_PASSIVE_SKILL + 2 * _i:SPC_PASSIVE_SKILL + 2 + 2 * _i] = (_pid & 0xFFFF).to_bytes(2, "little")
        ctx[SPC_PASSIVE_LEVEL + _i] = _plv & 0xFF
    ctx[SPC_EQUIP_PASSIVE_TOP] = 1
    nb = name.encode("utf-8")[:21]
    ctx[SPC_NAME:SPC_NAME + len(nb)] = nb
    return bytes(ctx)


def build_notify_player_create(object_id: int = 1, type_: int = 0,
                               pos=(80, 80), name: str = "Painter",
                               account_id: int = 0, team_id: int = 1,
                               equip_id: int = 1, player_data: bytes = b"") -> bytes:
    """
    CF2C_NotifyPlayerCreate（Field 原生 #2，共 222 字节）：
      u8 msgID=2, u8 objectID, u8 type(SetPlayerState), u8 posX, u8 posY,
      0xD9 SPlayerContex。
    """
    body = bytearray([2, object_id & 0xFF, type_ & 0xFF, pos[0] & 0xFF, pos[1] & 0xFF])
    if not player_data:
        player_data = build_player_contex(account_id=account_id, name=name,
                                          team_id=team_id, equip_id=equip_id)
    body += player_data[:SPC_SIZE].ljust(SPC_SIZE, b"\x00")
    return bytes(body)


def build_notify_observed_player(account_id: int) -> bytes:
    """CF2C_NotifyObservedPlayer（Field 原生 #22，共 9 字节）：+1 u64 accountID。
    这是**观战**消息（handler 会 CGameMain::SetObserveGame(true)），不要对本机玩家发。"""
    return bytes([22]) + (account_id & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")


def build_notify_player_data(object_id: int = 1, equip_id: int = 1, echo: int = 0,
                             flag: int = 0, skill_value: int = 0,
                             props=None) -> bytes:
    """
    CF2C_NotifyPlayerData（Field 原生 #11，共 101 字节）—— 让某个玩家进入“可玩”状态。
    逆向自 handler `0x38a298`：GetCharacterByID → CGameAppClient::SetDirector(player)
    （vtable+176）→ CPlayerClient::StartUp(equip) → DisableSendMsg(false) →
    22 个 Simple32 属性 → InitSkillButton。**对哪个玩家发，镜头就切到谁**（本机只发自己）。
    ```
    +0  u8   msgID=11
    +1  u8   objectID
    +2  u16  equipID（StartUp 参数）
    +4  u32  echo（handler 会原样回 5 字节 ack：[1][echo]）
    +8  u8   flag（写到 render+36）
    +9  u32  skill 相关（InitSkillButton）
    +13 u32[22] Simple32 属性
    ```
    """
    props = list(props) if props else [0] * 22
    if len(props) < 22:
        props += [0] * (22 - len(props))
    b = bytearray([11, object_id & 0xFF])
    b += (equip_id & 0xFFFF).to_bytes(2, "little")               # +2
    b += (echo & 0xFFFFFFFF).to_bytes(4, "little")               # +4
    b += bytes([flag & 0xFF])                                    # +8
    b += (skill_value & 0xFFFFFFFF).to_bytes(4, "little")        # +9
    for i in range(22):                                          # +13
        b += (props[i] & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(b)


def build_notify_sys_score(entries, director_id: int = 0) -> bytes:
    """
    CF2C_NotifySysScore（Field 原生 #14）：+1 u16 directorID（0→用观察者）、+3 u32 count，
    +7 count × {u16 objectID, u32 score}。客户端 `CGameMainLua:UpdateRank` 用它刷新右上角排行榜。
    entries: [(objectID, score), ...]
    """
    b = bytearray([14])
    b += (director_id & 0xFFFF).to_bytes(2, "little")
    b += len(entries).to_bytes(4, "little")
    for oid, score in entries:
        b += (oid & 0xFFFF).to_bytes(2, "little")
        b += (score & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(b)


def build_notify_property_change(index: int, value: int) -> bytes:
    """CF2C_NotifyPropertyChange（Field 原生 #23，6 字节）：[u8 23][u8 propIndex][u32 value]。
    客户端 handler 对本机 director 调 `CPlayer::SetSimple32Property(propIndex, value)`，
    会触发 `NotifySimple32PropertyChanged` → 刷新 HUD。
    属性号：0=PickUpCoin, 1=KillCount, 5=MaxComboCount, 16=KillScore, 17=AreaScore, 18=ComboScore。"""
    return bytes([23, index & 0xFF]) + (value & 0xFFFFFFFF).to_bytes(4, "little")


def build_notify_collide_drop_out(player_object_id: int, item_object_id: int) -> bytes:
    """CF2C_NotifyCollideDropOut（Field 原生 #9，5 字节）：[u8 9][u16 playerObjID][u16 itemObjID]
    → 拾取掉落物：`AddFlyEffect` + `CPlayer::OnCollideDropOut(player, item)`。"""
    return (bytes([9]) + (player_object_id & 0xFFFF).to_bytes(2, "little")
            + (item_object_id & 0xFFFF).to_bytes(2, "little"))


def build_notify_collide_exp_unit(item_object_id: int, player_object_id: int) -> bytes:
    """CF2C_NotifyCollideExpUnit（Field 原生 #26，4 字节）：[u8 26][u16 itemObjID][u8 playerID]
    → 经验球拾取：`AddFlyEffect` + `CItem::OnCircle(item, nullptr, player)`。"""
    return bytes([26]) + (item_object_id & 0xFFFF).to_bytes(2, "little") + bytes([player_object_id & 0xFF])


def build_notify_use_skill(object_id: int, level: int, skill_id: int) -> bytes:
    """CF2C_UseSkill（Field 原生 #19，5 字节）：[u8 19][u8 objectID][u8 level][u16 skillID]
    → 客户端对指定玩家调 `CPlayer::UseSkill(player, skillID, level, true)`（其他人的技能动作）。"""
    return (bytes([19, object_id & 0xFF, level & 0xFF])
            + (skill_id & 0xFFFF).to_bytes(2, "little"))


def build_notify_cooldown_done(skill_id: int) -> bytes:
    """CF2C_NotifyCooldownDone（Field 原生 #20，3 字节）：[u8 20][u16 skillID]。
    → `CFightCalculator::ClearSkillCooldown` + app vtable+220（`PostEndCooling` 重新启用技能键）。
    技能键默认 disabled，必须收到它才会被启用。"""
    return bytes([20]) + (skill_id & 0xFFFF).to_bytes(2, "little")


def build_notify_exp_manor_create(units) -> bytes:
    """CF2C_NotifyExpManorCreate（Field 原生 #25）：
      `[u8 25][u32 count][count×u16 id][count×u32 pos]`，pos = logic 像素 `(i16 x, i16 y)`。
    客户端 handler → `CGameScene::CreatExpUnit(id, pos)`（模型 15=经验盒）。
    与 `#8` 不同，**unit 的 objectID 由服务端指定**，因此服务端能精确发 `#26` 拾取。
    units: [(id, cx, cy), ...]（cx/cy 为格子坐标）。"""
    units = list(units)
    b = bytearray([25])
    b += len(units).to_bytes(4, "little")
    for uid, _cx, _cy in units:
        b += (uid & 0xFFFF).to_bytes(2, "little")
    for _uid, cx, cy in units:
        b += struct.pack("<hh", cx * 16 + 8, cy * 16 + 8)
    return bytes(b)


def build_notify_team_out(color: int) -> bytes:
    """CF2C_NotifyTeamOut（Field 原生 #16，2 字节）：[u8 16][u8 color]
    → 客户端 `CNotifyTeamOut:OnNetReply` → `COutInfoWnd:ShowInfo(color)`（出局横幅，3 秒）。
    color = 队伍颜色（1/3/7）。"""
    return bytes([16, color & 0xFF])


def build_notify_set_rhythm_value(object_id: int, value: int) -> bytes:
    """
    CF2C_NotifySetRhythmValue（Field 原生 #7，共 4 字节）：
      +0 u8 msgID=7, +1 u8 (id & 0x3F) | (flags<<6), +2 u8 x, +3 u8 y。
    handler 调 `player->vtable+116(flags, &(x,y))`。用于把某玩家的节奏值中继给别人。
    """
    return bytes([7, object_id & 0x3F, value & 0xFF, 0])


# ---------------- Field：RE0 自定义 #24 LineSync（轨迹线同步，2026-10-11） ----------------

LINE_SYNC_ID = 24          # ★自选 id：原生表 0..30 里 **24 号槽位空**（原生未注册、Lua 也未用）→ 只填槽、不动容量

def build_line_sync(lines) -> bytes:
    """RE0 `#24 LineSync`：把**各玩家当前在手**的轨迹线一次性下发给**入局/重连者本人**。

    载荷（客户端 re0hook 的 C handler 解析；见 `Re0_dedicated_client/re0hook/re0hook.c`）：
    ```
    u8  msgID = 24
    u8  nLines
    nLines × {
        u8  objectID          // 玩家（真人）对象ID
        u8  nCells            // 该玩家轨迹格数（1..255；**建议 >= 2**，见下）
        nCells × (u8 x, u8 y) // 轨迹格（0..119），**按行走顺序**
    }
    ```
    ⚠️ 为什么必须 ≥2 格：客户端重建线时首格走 `CManor::CreateLineFromCrossPos(manor, player, peer, unit)`
    →`CManorLine::AddUnit(unit, peer)`；**peer 为 NULL 且线为空**时 `CManorNode::GetLast()` 返回 NULL →
    `*(WORD*)(NULL+14)` 读 0x0E 崩溃。故服务端**对首格给出第二格作 peer**（等价于 `#1` 的 `startDir`
    指向线内下一格）。1 格的轨迹直接跳过（客户端那条线会在再走一格后自然出现）。
    ⚠️ 客户端只在"该玩家已存在（`#2` 已建）+ 其 `+292` 已绑旗"时才能建线 → 本消息必须在 `#2`/`#11` 之后发。
    """
    b = bytearray([LINE_SYNC_ID & 0xFF])
    lines = list(lines or ())
    b.append(len(lines) & 0xFF)
    for _item in lines:
        # ★每条 = `oid, manor_id, cells`（2026-10-11：加 u32 manor_id —— 客户端据此把 `player+292`
        #   改绑到"服务端认为该玩家应有的那面旗"，修 per-life 新 id 造成的"我的旗只拥有一部分格"）
        if len(_item) == 3:
            _oid, _mid, _cells = _item
        else:
            _oid, _cells = _item
            _mid = 0
        _cs = list(_cells)
        n = min(len(_cs), 255)
        b.append(int(_oid) & 0xFF)
        b += (int(_mid) & 0xFFFFFFFF).to_bytes(4, "little")
        b.append(n)
        for (x, y) in _cs[:n]:
            b += bytes([int(x) & 0xFF, int(y) & 0xFF])
    return bytes(b)


CLEAR_MANOR_ID = 13        # ★自选 id：原生表 0..30 里 **13 号槽位空**（原生未注册、Lua 也未用）

def build_clear_manor(cells, manor_id: int = 0) -> bytes:
    """RE0 `#13 ClearManor`：让客户端把**这些格子**清掉（治幽灵领地）。

    载荷 `u8 msgID=13, u32 manorID, u16 nCells, nCells×(u8 x, u8 y)`（单包 ≤255 格，≈518B）。
    客户端清格判据（2026-10-11 定稿，避免误伤"已被别人合法占用"的格）：
      ① 该格所属旗的 **id == 本消息的 manorID** → 清（含"同 id 不同对象"的情形）；
      ② 该格所属旗是**已销毁/残留**（`GetManor(id) != owner`）→ 清；
      ③ 其它**活旗** → **不清**（否则会把"刚圈好的地"清成空地皮，实测）。
    """
    cs = list(cells)
    n = min(len(cs), 255)
    b = bytearray([CLEAR_MANOR_ID])
    b += (int(manor_id) & 0xFFFFFFFF).to_bytes(4, "little")
    b += n.to_bytes(2, "little")
    for (x, y) in cs[:n]:
        b += bytes([int(x) & 0xFF, int(y) & 0xFF])
    return bytes(b)


def build_item_entry(item_id: int, x: int, y: int, ctx: bytes | None = None) -> bytes:
    """
    `AnswerJoinRoomSucceed` 道具段条目：`u16 id, 0x18(24B) SItemContext, float x, float y`。
    ⚠️ 位置是 **float 位模式**（handler 把它们直接当 `CreateItem` 的 a3/a4，
    `CreateMapItem` 传的是 `(float)logic` 的位），不是整数。
    `CItem::OnObjectCreated` 把 24B ctx 拷到 player+124；`CItemClient` 用 ctx[0:2](u16)
    去 `CModelConfig(=map/mapitem.txt)::GetModelCon` 取模型 → 所以 **ctx[0:2] = mapitem.nModID**。
    """
    if ctx is None:
        c = bytearray(24)
        c[0:2] = (int(item_id) & 0xFFFF).to_bytes(2, "little")
        ctx = bytes(c)
    b = bytearray()
    b += (int(item_id) & 0xFFFF).to_bytes(2, "little")
    b += bytes(ctx[:24]).ljust(24, b"\x00")
    b += struct.pack("<f", float(x))
    b += struct.pack("<f", float(y))
    return bytes(b)


def build_notify_player_kill(object_id: int) -> bytes:
    """CF2C_NotifyPlayerKill（Field 原生 #15，8 字节）：+1 u16（killer objectID）。

    handler → `scene->vtable+256(u16)`（击杀提示/音效）。**颜色/文本由客户端本地决定。**
    """
    return bytes([15]) + (int(object_id) & 0xFFFF).to_bytes(2, "little") + b"\x00" * 5


def build_notify_create_golds(objects, base_px=None) -> bytes:
    """
    CF2C_NotifyCreateGolds（Field 原生 #8）：服务端创建掉落物。
    结构（逆自 handler 0x38860c）：`u8 msgID=8, i16 x, i16 y, u8 count,
    count×u16 objID, count×(i16 x, i16 y)`。
    handler 调 `CGameScene::DropOut(pos, count, ids, positions)` → 每个 id 调 `CreateItem`。
    objects: [(obj_id, x, y), ...]；obj_id = **对象ID**（服务端指定；客户端按它注册 → #9 拾取寻址用）。
    ★positions（objects[i][1..2]）= **格坐标**：客户端 `GetLogicCenterOnPixel(x,y)` 会转成
    `(x*16+8, y*16+8)` 逻辑像素再 `MoveTo`（直接传像素会飞出地图！2026-10-08 实机修正）。
    base_px: (bx, by) 逻辑像素，仅作物品飞散起点（不传则用 objects[0] 的格坐标——只适合测试）。
    模型不由本包决定：客户端 DropOut 按 `GetRoomType()` 选 `SItemContext[0]` = 15（团队房，经验盒外观）/ 0（通房）。
    """
    n = len(objects)
    b = bytearray([8])
    if not n:
        b += (0).to_bytes(2, "little", signed=True)
        b += (0).to_bytes(2, "little", signed=True)
        b += bytes([0])
        return bytes(b)
    _bx, _by = base_px if base_px else (objects[0][1], objects[0][2])
    b += int(_bx).to_bytes(2, "little", signed=True)   # base x（像素）
    b += int(_by).to_bytes(2, "little", signed=True)   # base y（像素）
    b += bytes([n & 0xFF])
    for iid, _x, _y in objects:
        b += (int(iid) & 0xFFFF).to_bytes(2, "little")
    for _iid, x, y in objects:
        b += int(x).to_bytes(2, "little", signed=True)
        b += int(y).to_bytes(2, "little", signed=True)
    return bytes(b)


def build_notify_manor_create(manor_id: int, cell, color: int, size_blocks: int = 1,
                              valuation: int = 0) -> bytes:
    """
    CF2C_NotifyManorCreate（Field 原生 #17，18 字节）：
      +0  u8 msgID=17
      +1  u32 manorID
      +5  i16 x（像素，内部 `&0xFFF0` 对齐到 16）
      +7  i16 y（像素）
      +9  u32 sizePixels（= size_blocks*16）
      +13 u32 unitValue
      +17 u8 color
    handler → `CGameScene::AddManor(id, packed(x,y), size, value, color)`；`size!=0` 时
    → `CManor::Init(pos, size, value)`：以 (x,y) 像素为中心填 `size/16` 格见方。
    **`size=16`（size_blocks=1）时正好 1 格**；`size_blocks=5` 一条就是 5×5。
    manor 已存在则复用（扩展同一块领地；+17 颜色被忽略）。

    ⚠️ 参数语义（2026-10-10 IDA 复核，`libShellClient` `CManor::Init`/`CManor::AddManorUnit`）：
    **+13 是 unit 的 valuation**（原样进 `CManorUnit::SetValuation`，**不是颜色**；0=`InitRhythmID`，
    线=3）——乱填（如颜色值）会出"幽灵长条/假领地"（NEXT-SESSION-7 实测）。颜色走 **+17**（建 manor 时用）。
    """
    b = bytearray([17])
    b += (int(manor_id) & 0xFFFFFFFF).to_bytes(4, "little")
    b += (int(cell[0]) * 16).to_bytes(2, "little", signed=True)
    b += (int(cell[1]) * 16).to_bytes(2, "little", signed=True)
    b += (int(size_blocks) * 16).to_bytes(4, "little")
    b += (int(valuation) & 0xFFFFFFFF).to_bytes(4, "little")
    b += bytes([int(color) & 0xFF])
    return bytes(b)


def build_notify_player_move_to(object_id: int, from_px=(0, 0), to_px=(0, 0),
                                speed: int = 0) -> bytes:
    """
    CF2C_NotifyPlayerMoveTo（Field 原生 #4，共 7 字节）。
    客户端解码（flags=0）：from=(16*a2[5]+8, 16*a2[6]+(a2[3]&0xF))，
    to=FormatPixelToLogicCenter(16*a2[5], 16*a2[6]+16*a2[2])。坐标是**格索引**(0..119)。
    """
    fx, fy = from_px[0] & 0xFF, from_px[1] & 0xFF
    tx, ty = to_px[0] & 0xFF, to_px[1] & 0xFF
    dx, dy = tx - fx, ty - fy
    b3 = (speed & 0x0F) << 4          # 高半字节=速度低 4 位；低半字节=from 的亚格偏移（取 0）
    b4 = (speed >> 4) & 0xFF
    # flags（a2[1]&0xC0）：0x00=下(+y) 0x40=右(+x) 0x80=上(-y) 0xC0=左(-x)
    #   （负方向：客户端用 `4095*b2` → 16*4095 ≡ -16 (mod 2^16)，即 -1 格/单位）
    if dx == 0 and dy != 0:
        flags, mag = (0x00, dy) if dy > 0 else (0x80, -dy)
    elif dy == 0 and dx != 0:
        flags, mag = (0x40, dx) if dx > 0 else (0xC0, -dx)
    else:                              # 非轴对齐（服务端逐格走，正常不会出现）→ 退化为下移 1 格
        flags, mag = 0x00, 1
    return bytes([4, (object_id & 0x3F) | flags, mag & 0xFF, b3, b4, fx, fy])


def build_notify_player_destroy(object_id: int, killer_id: int = 0) -> bytes:
    """CF2C_NotifyPlayerDestroy（Field 原生 #3，3 字节）：`[u8 3][u8 objectID][u8 killerID]`。

    killerID!=0 → 客户端对该角色 `KilledByPlayer + Die`；killerID==0 → `DestroyPlayer + CManor::RemovePlayer`
    （移除角色并**清掉其轨迹线**）。实测：真人死亡不同步会导致对方轨迹线不消失 + 重生重建同 oid 时崩溃。
    """
    return bytes([3, object_id & 0xFF, killer_id & 0xFF])


def build_notify_player_stop(object_id: int, px=(0, 0)) -> bytes:
    """CF2C_NotifyPlayerStop（Field 原生 #5，共 4 字节）：+1 id, +2 pixelX, +3 pixelY。"""
    return bytes([5, object_id & 0xFF, px[0] & 0xFF, px[1] & 0xFF])
