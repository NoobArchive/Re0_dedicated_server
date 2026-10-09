"""
Gamma shell 帧与消息 ID 定义。

帧格式（见 docs/world-protocol.md §2）：
  普通帧 : [u8 lenHi][u8 lenLo][payload]        # len = payload 长度，大端，< 0xFD00
  超长帧 : [0xFD][u32 LE len][payload]
  心跳   : 单字节 0xFE（请求） / 0xFF（回应）

payload 首 2 字节为消息 ID（小端）。
"""
from __future__ import annotations
import struct

# ---- 传输层首字节标记 ----
FRAME_EXTENDED = 0xFD
HEARTBEAT_REQ = 0xFE
HEARTBEAT_RPL = 0xFF
MAX_PLAIN = 0xFD00

# ---- World2Client 消息 ID（Lua 表 + Native） ----
W2C_NOTIFY_PROPERTY_CHANGED = 1
W2C_FIELD_INFO = 4
W2C_TEAM_RESULT = 5
W2C_SYNC_TEAM_INFO = 6
W2C_ANSWER_SEARCH_PLAYERS = 11
W2C_ANSWER_MODIFY_CHAR_NAME = 16
W2C_ANSWER_CHANGE_HEAD_ICON = 19
W2C_ANSWER_START_MATCH_TEAM = 17
W2C_ANSWER_STOP_MATCH_TEAM = 18
W2C_ANSWER_JOIN_GAME = 26
W2C_ANSWER_QUERY_PLAYER_BASE_DATA = 40
W2C_ANSWER_GET_ALL_RECORD_NEW = 48
W2C_ANSWER_RAINBOW_GOLD = 52
W2C_ANSWER_ACCELERATE_TREASURE_BOX = 54
W2C_ANSWER_FUSION = 56
W2C_GET_FRAGMENT = 57
W2C_ANSWER_CHECK_ENTER_ROOM = 58
W2C_ANSWER_UNLOCK_TREASURE_BOX = 61
W2C_ANSWER_RACE_STATE = 83
W2C_ANSWER_DECLARATION = 69
W2C_ANSWER_MODIFY_CHAR_NAME = 16
W2C_ANSWER_BUY_SKIN = 42
W2C_ANSWER_BUY_BATTLE_FACE = 50
W2C_NOTIFY_DELOCK_RESULT = 78
W2C_NOTIFY_UPGRADE_SKILL_RESULT = 79
W2C_NOTIFY_GAME_SWITCH = 90
W2C_ON_WORLD_CONNECT = 68           # 连接后服务端主动下发
W2C_ANSWER_SIGN_IN_ACTIVITY_STATE = 70
W2C_ANSWER_ROLL_ACTIVITY_STATE = 71
W2C_ANSWER_VIP_PRIZE = 81
# Native（不在 Lua 表）
W2C_VALIDATE_RESULT = 0
W2C_NOTIFY_MONTH_CHANGED = 39
W2C_SYNC_SERVER_TIME = 76

# ---- 文件上传/图片 ----
W2C_ANSWER_UPLOAD_JPG_IMAGE = 15
W2C_ANSWER_DELETE_PICTURE = 30
W2C_NOTIFY_REFRESH_HEAD_IMG = 33
W2C_ANSWER_PICTURE_DATA = 34

# ---- Rank（2000+）----
W2C_R2C_MIN = 2000
W2C_ANSWER_FOLLOWEES_RANK = 2000
W2C_ANSWER_WORLD_RECORD = 2001
W2C_ANSWER_WORLD_MAX_RECORD = 2002

# ---- Social（3000+）----
W2C_S2C_NOTIFY_FRIEND_INIT_DATA = 3001   # 触发客户端 SocialLoginSucc

# ---- Client2World 消息 ID ----
C2W_VALIDATE_CLIENT = 0
C2W_QUERY_EXIT_GAME = 1
C2W_RENAME = 2
C2W_QUERY_ACTIVATE_CODE = 7
C2W_CREATE_TEAM = 8
C2W_JOIN_TEAM = 9
C2W_QUERY_PLAYER_BASE_DATA = 37
C2W_GET_ALL_RECORD_NEW = 41
C2W_SEND_WORLD_GM_CMD = 42
C2W_QUERY_RAINBOW_GOLD = 49
C2W_CHECK_ENTER_ROOM = 57
C2W_START_MATCH_TEAM = 19
C2W_STOP_MATCH_TEAM = 20
C2W_LEAVE_TEAM = 21
C2W_JOIN_GAME = 25
C2W_DECLARATION = 69
C2W_BUY_SKIN = 5
C2W_USING_SKIN = 6
C2W_BUY_BATTLE_FACE = 45
C2W_USE_BATTLE_FACE = 46
C2W_SET_MUSIC = 10
C2W_ALTER_USE_SKILL = 50
C2W_UNLOCK_TREASURE_BOX = 52
C2W_ACCELERATE_TREASURE_BOX = 53
C2W_COULD_OPEN_TREASURE_BOX = 54
C2W_OPEN_TREASURE_BOX = 55
C2W_FUSION = 56
C2W_DIACARD_TREASURE_BOX = 64
C2W_ALTER_PASSIVE_SKILL = 71
C2W_UPGRADE_SKILL = 72
C2W_DELOCK_SKILL = 73
C2W_ALTER_SIGNATURE = 81
C2W_CHANGE_HEAD_ICON = 22
C2W_USE_RHYTHM_NOTICE_BAR = 44
C2W_ALTER_FIRST_EVENT = 75
C2W_ALTER_PLAYER_INFO = 80
C2W_UPLOAD_PICTURE = 17
C2W_DELETE_PICTURE = 18
C2W_QUERY_PICTURE_DATA = 31

# ---- Rank（2000+）----
C2W_QUERY_FOLLOWEES_RANK = 2000
C2W_QUERY_WORLD_RECORD = 2001
C2W_QUERY_WORLD_MAX_RECORD = 2002
C2W_QUERY_ACTIVITY = 70
C2W_GUEST_UPGRADE = 74
C2W_QUERY_VIP_PRIZE = 77

C2W_NAMES = {
    0: "ValidateClient", 1: "QueryExitGame", 2: "Rename",
    7: "QueryActivateCode", 8: "CreateTeam", 9: "JoinTeam",
    37: "QueryPlayerBaseData", 41: "GetAllRecordNew", 42: "SendWorldGMCmd",
    49: "QueryRainbowGold", 57: "CheckEnterRoom", 69: "Declaration",
    70: "QueryActivity", 74: "GuestUpgrade", 77: "QueryVipPrize",
}


def encode_frame(payload: bytes) -> bytes:
    """把 payload（含 u16 消息 ID）包装成 Gamma shell 帧。"""
    n = len(payload)
    if n < MAX_PLAIN:
        return struct.pack(">H", n) + payload
    return bytes([FRAME_EXTENDED]) + struct.pack("<I", n) + payload


def make_packet(msg_id: int, body: bytes = b"") -> bytes:
    """payload = u16 LE 消息 ID + body。"""
    return struct.pack("<H", msg_id) + body


async def read_frame(reader) -> bytes | None:
    """
    从 asyncio StreamReader 读一个完整的 shell 帧。
    返回 payload；心跳返回 b"" 并调用方需另行处理方向。
    连接关闭返回 None。
    """
    b0 = await reader.readexactly(1)
    first = b0[0]
    if first == HEARTBEAT_REQ:
        return bytes([HEARTBEAT_REQ])
    if first == HEARTBEAT_RPL:
        return bytes([HEARTBEAT_RPL])
    if first == FRAME_EXTENDED:
        raw = await reader.readexactly(4)
        n = struct.unpack("<I", raw)[0]
    else:
        b1 = await reader.readexactly(1)
        n = (first << 8) | b1[0]
    payload = await reader.readexactly(n) if n else b""
    return payload


class Buf:
    """最小读写帮助：小端整数 + 定长 UTF-8 字符串。"""

    def __init__(self, data: bytes = b""):
        self.data = bytearray(data)
        self.pos = 0

    # --- 写 ---
    def u8(self, v): self.data += struct.pack("<B", v & 0xFF); return self
    def u16(self, v): self.data += struct.pack("<H", v & 0xFFFF); return self
    def u32(self, v): self.data += struct.pack("<I", v & 0xFFFFFFFF); return self
    def u64(self, v): self.data += struct.pack("<Q", v & 0xFFFFFFFFFFFFFFFF); return self
    def raw(self, b): self.data += b; return self
    def fixed_str(self, s: str, size: int):
        b = s.encode("utf-8")[:size]
        self.data += b + b"\x00" * (size - len(b))
        return self
    def bytes(self) -> bytes: return bytes(self.data)

    # --- 读 ---
    def _take(self, n):
        b = self.data[self.pos:self.pos + n]; self.pos += n; return b
    def ru8(self): return self._take(1)[0] if self.pos < len(self.data) else 0
    def ru16(self):
        b = self._take(2); return struct.unpack("<H", b.ljust(2, b"\x00"))[0]
    def ru32(self):
        b = self._take(4); return struct.unpack("<I", b.ljust(4, b"\x00"))[0]
    def ru64(self):
        b = self._take(8); return struct.unpack("<Q", b.ljust(8, b"\x00"))[0]
    def rstr(self, n): return self._take(n).split(b"\x00", 1)[0].decode("utf-8", "replace")
