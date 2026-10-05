"""
端到端握手自测：在本进程内起 World 服务，模拟客户端跑完整登录流程。
运行：python -m server.selftest
"""
from __future__ import annotations
import asyncio
import struct
import zlib

from .world_server import handle_client, DEFAULT_ACCOUNT_ID
from .protocol import read_frame, encode_frame

WORLD_CONNECT = 68
VALIDATE_RESULT = 0
VALIDATE_CLIENT = 0


def make_validate_client(account: str) -> bytes:
    acct = account.encode("utf-8")[:96].ljust(96, b"\x00")
    body = struct.pack("<III", 0x01020304, 0x00000000, 1028) + acct
    return encode_frame(struct.pack("<H", VALIDATE_CLIENT) + body)


async def main():
    server = await asyncio.start_server(handle_client, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    print(f"[+] world server on 127.0.0.1:{port}")

    reader, writer = await asyncio.open_connection("127.0.0.1", port)

    # 1) OnWorldConnect
    p = await read_frame(reader)
    assert int.from_bytes(p[:2], "little") == WORLD_CONNECT, p.hex()
    assert p[2] == 0, "expected empty declaration list"
    print("[+] got #68 COnWorldConnect, declarations =", p[2])

    # 2) heartbeat
    writer.write(bytes([0xFE])); await writer.drain()
    hb = await reader.readexactly(1)
    assert hb == bytes([0xFF]), hb
    print("[+] heartbeat 0xFE -> 0xFF OK")

    # 3) ValidateClient -> ValidateResult
    writer.write(make_validate_client("devtest")); await writer.drain()
    p = await read_frame(reader)
    msg_id = int.from_bytes(p[:2], "little")
    assert msg_id == VALIDATE_RESULT, hex(msg_id)

    server_id = int.from_bytes(p[2:4], "little")
    flag = int.from_bytes(p[4:6], "little")
    nature_ms = int.from_bytes(p[10:18], "little")
    account_id = int.from_bytes(p[30:38], "little")
    head_size = p[74]
    pd_len = int.from_bytes(p[75:79], "little")
    cdn_len = int.from_bytes(p[79:83], "little")
    assert head_size == 24, head_size
    assert cdn_len == 0, cdn_len
    player_db = p[87 + cdn_len:87 + cdn_len + pd_len]
    raw = zlib.decompress(player_db)
    block_count = raw[0]
    assert block_count == 18, block_count
    print(f"[+] got #0 ValidateResult: serverID={server_id} flag={flag} "
          f"accountID={account_id} nature={nature_ms}")
    print(f"[+] playerData {pd_len}B -> zlib -> {len(raw)}B, blocks={block_count}")

    # 4) SyncServerTime（最多等 1 个周期）
    writer.write(bytes([0xFE])); await writer.drain()
    # 心跳回应可能先到
    seen = []
    try:
        while True:
            q = await asyncio.wait_for(read_frame(reader), timeout=6.0)
            if q == bytes([0xFF]):
                continue
            m = int.from_bytes(q[:2], "little")
            seen.append(m)
            if m == 76:
                print("[+] got #76 CW2C_SyncServerTime time=",
                      int.from_bytes(q[2:10], "little"))
                break
    except asyncio.TimeoutError:
        print("[!] no SyncServerTime within 6s (seen=%s)" % seen)

    assert account_id == DEFAULT_ACCOUNT_ID
    writer.close()
    server.close()
    await server.wait_closed()
    print("[+] ALL OK")


if __name__ == "__main__":
    asyncio.run(main())
