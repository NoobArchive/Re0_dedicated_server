"""
KCP 协议实现（ikcp.c 精简移植，够 Field 用）。

Field 的 UDP 数据报 = 2 字节传输头 + KCP 段，传输头由 field_server 处理
（`[ (kcp_len>>8)+4 , kcp_len&0xFF ]`，见 sub_32A1E0）；本模块只处理 KCP 段。
"""
from __future__ import annotations
import struct

IKCP_RTO_NDL = 30
IKCP_RTO_MIN = 100
IKCP_RTO_DEF = 200
IKCP_RTO_MAX = 60000
IKCP_CMD_PUSH = 81
IKCP_CMD_ACK = 82
IKCP_CMD_WASK = 83
IKCP_CMD_WINS = 84
IKCP_ASK_SEND = 1
IKCP_ASK_TELL = 2
IKCP_WND_SND = 32
IKCP_WND_RCV = 128
IKCP_MTU_DEF = 1400
IKCP_ACK_FAST = 3
IKCP_INTERVAL = 100
IKCP_OVERHEAD = 24
IKCP_PROBE_INIT = 7000
IKCP_PROBE_LIMIT = 120000


def _diff(later: int, earlier: int) -> int:
    return ((later - earlier + 0x80000000) & 0xFFFFFFFF) - 0x80000000


class _Seg:
    __slots__ = ("conv", "cmd", "frg", "wnd", "ts", "sn", "una", "data",
                 "resendts", "rto", "fastack", "xmit")

    def __init__(self, conv=0, cmd=0, frg=0, wnd=0, ts=0, sn=0, una=0, data=b""):
        self.conv, self.cmd, self.frg, self.wnd = conv, cmd, frg, wnd
        self.ts, self.sn, self.una, self.data = ts, sn, una, data
        self.resendts = 0
        self.rto = IKCP_RTO_DEF
        self.fastack = 0
        self.xmit = 0

    def encode(self) -> bytes:
        return struct.pack("<IBBHIIII", self.conv, self.cmd, self.frg, self.wnd,
                           self.ts, self.sn, self.una, len(self.data)) + self.data


class Kcp:
    def __init__(self, conv: int, output):
        self.conv = conv
        self.output = output
        self.mtu = IKCP_MTU_DEF
        self.mss = self.mtu - IKCP_OVERHEAD
        self.snd_una = self.snd_nxt = self.rcv_nxt = 0
        self.ts_recent = self.ts_lastack = self.ts_probe = 0
        self.probe_wait = 0
        self.srx_rto = IKCP_RTO_DEF
        self.srx_minrto = IKCP_RTO_MIN
        self.snd_wnd, self.rcv_wnd, self.rmt_wnd = IKCP_WND_SND, IKCP_WND_RCV, IKCP_WND_RCV
        self.interval = IKCP_INTERVAL
        self.ts_flush = IKCP_INTERVAL
        self.nodelay = 0
        self.updated = False
        self.probe = 0
        self.snd_queue: list[_Seg] = []
        self.snd_buf: list[_Seg] = []
        self.rcv_buf: list[_Seg] = []
        self.rcv_queue: list[_Seg] = []
        self.acklist: list[tuple[int, int]] = []
        self.recv_data: list[bytes] = []      # 已重组、待上层取

    # ---- config ----
    def setmtu(self, mtu):
        if mtu >= 50:
            self.mtu = mtu
            self.mss = mtu - IKCP_OVERHEAD

    def wndsize(self, s, r):
        self.snd_wnd, self.rcv_wnd = max(s, 1), max(r, 1)

    def set_nodelay(self, nodelay, interval, resend, nc):
        self.nodelay = nodelay
        self.interval = IKCP_INTERVAL if nodelay == 0 else interval
        self.srx_minrto = IKCP_RTO_MIN
        if resend >= 0:
            self.srx_minrto = resend if resend < 30 else 30
        if nc:
            self.srx_minrto = nc if nc < 30 else nc
        if nodelay == 0:
            self.srx_minrto = IKCP_RTO_NDL

    def reset(self):
        """客户端重连（同 conv、新 KCP，sn 从 0 开始）时重置收发状态。"""
        self.snd_una = self.snd_nxt = self.rcv_nxt = 0
        self.ts_recent = self.ts_lastack = self.ts_probe = 0
        self.probe_wait = 0
        self.srx_rto = IKCP_RTO_DEF
        self.ts_flush = self.interval
        self.updated = False
        self.probe = 0
        self.rmt_wnd = IKCP_WND_RCV
        self.snd_queue.clear()
        self.snd_buf.clear()
        self.rcv_buf.clear()
        self.rcv_queue.clear()
        self.acklist.clear()
        self.recv_data.clear()

    def _wnd_unused(self):
        return max(0, self.rcv_wnd - len(self.rcv_queue))

    # ---- send ----
    def send(self, data: bytes):
        if not data:
            return
        if len(data) <= self.mss:
            self._enq(data, 0)
        else:
            frg = (len(data) + self.mss - 1) // self.mss
            for i in range(frg):
                self._enq(data[i * self.mss:(i + 1) * self.mss], frg - i - 1)

    def _enq(self, data, frg):
        self.snd_queue.append(_Seg(conv=self.conv, cmd=IKCP_CMD_PUSH, frg=frg, data=data))

    # ---- input a KCP segment ----
    def input(self, data: bytes):
        if len(data) < IKCP_OVERHEAD:
            return
        conv, cmd, frg, wnd, ts, sn, una, ln = struct.unpack_from("<IBBHIIII", data, 0)
        if conv != self.conv:
            return
        if cmd not in (IKCP_CMD_PUSH, IKCP_CMD_ACK, IKCP_CMD_WASK, IKCP_CMD_WINS):
            return
        self.rmt_wnd = wnd
        self._parse_una(una)
        if cmd == IKCP_CMD_ACK:
            self._parse_ack(sn)
        elif cmd == IKCP_CMD_PUSH:
            if _diff(sn, self.rcv_nxt) >= 0:
                seg = _Seg(conv, cmd, frg, wnd, ts, sn, una, data[IKCP_OVERHEAD:IKCP_OVERHEAD + ln])
                self._parse_data(seg)
        elif cmd == IKCP_CMD_WASK:
            self.probe |= IKCP_ASK_TELL
        # ★只对 PUSH 回 ACK（参考 ikcp）。此前对收到的 ACK 也回 ACK → 双方 ACK 乒乓死循环，
        #   刷爆链路并干扰正常的重传/窗口维护（丢包恢复几乎失效的元凶之一）。
        if cmd == IKCP_CMD_PUSH:
            self.acklist.append((sn, ts))
            if len(self.acklist) >= IKCP_ACK_FAST:
                self._flush_ack()
        self.updated = True

    def _parse_una(self, una):
        # ★★ 真凶修复：这里是"移除已确认段"，条件是 **sn < una 才移除**（保留 sn >= una 的未确认段）。
        #   原实现写成 `if _diff(una, s.sn) > 0`（保留 sn < una）→ 恰好**把未确认（含丢失）的段全删掉、
        #   把已确认的留下** → 一旦丢包，丢失段被静默丢弃、永不重传 → KCP 流在丢失点永久卡死 →
        #   "服务端静默几秒~十几秒/永久、ping 暴涨、掉线"（自愈=客户端重连重置 KCP）。
        self.snd_buf = [s for s in self.snd_buf if _diff(una, s.sn) <= 0]
        # ★修：snd_una 必须随对端累计 ACK 及时推进。此前只在 snd_buf 清空时才更新 →
        #   _move_snd() 的发送窗口卡在旧基准（snd_nxt >= snd_una + 128 即停发新数据），
        #   要等缓冲耗光才恢复 → 表现为"周期性几秒~十几秒：服务端逻辑收不到、ping 暴涨、随后自愈"。
        if _diff(una, self.snd_una) > 0:
            self.snd_una = una
        if not self.snd_buf:
            self.snd_una = self.snd_nxt
        if _diff(self.snd_una, self.snd_nxt) > 0:
            self.snd_una = self.snd_nxt

    def _parse_ack(self, sn):
        self.snd_buf = [s for s in self.snd_buf if not (s.sn == sn)]

    def _parse_data(self, seg):
        if _diff(seg.sn, self.rcv_nxt + self.rcv_wnd) >= 0:
            return
        if any(s.sn == seg.sn for s in self.rcv_buf):
            return
        self.rcv_buf.append(seg)
        self.rcv_buf.sort(key=lambda s: s.sn)
        while self.rcv_buf and self.rcv_buf[0].sn == self.rcv_nxt:
            self.rcv_queue.append(self.rcv_buf.pop(0))
            self.rcv_nxt += 1
        self._deliver()

    def _deliver(self):
        while self.rcv_queue:
            first = self.rcv_queue[0]
            if first.frg == 0:
                self.recv_data.append(first.data)
                self.rcv_queue.pop(0)
                continue
            if len(self.rcv_queue) < first.frg + 1:
                break
            data = b"".join(s.data for s in self.rcv_queue[:first.frg + 1])
            del self.rcv_queue[:first.frg + 1]
            self.recv_data.append(data)

    # ---- flush / update ----
    def _move_snd(self):
        while self.snd_queue:
            if _diff(self.snd_nxt, self.snd_una + min(self.snd_wnd, self.rmt_wnd)) >= 0:
                break
            seg = self.snd_queue.pop(0)
            seg.cmd = IKCP_CMD_PUSH
            seg.wnd = self._wnd_unused()
            seg.ts = self.ts_recent
            seg.sn = self.snd_nxt
            self.snd_nxt += 1
            self.snd_buf.append(seg)

    def _flush_ack(self):
        for sn, ts in self.acklist:
            seg = _Seg(self.conv, IKCP_CMD_ACK, 0, self._wnd_unused(), ts, sn, self.rcv_nxt)
            self.output(seg.encode())
        self.acklist = []

    def _send_probe(self, cmd):
        seg = _Seg(self.conv, cmd, 0, self._wnd_unused(), self.ts_recent, 0, self.rcv_nxt)
        self.output(seg.encode())

    def _flush(self, current):
        if not self.updated:
            return
        self.updated = False
        if self.rmt_wnd == 0:
            if self.probe_wait == 0:
                self.probe_wait = IKCP_PROBE_INIT
                self.ts_probe = current + self.probe_wait
            elif _diff(current, self.ts_probe) >= 0:
                self.probe_wait = min(self.probe_wait + self.probe_wait // 2, IKCP_PROBE_LIMIT)
                self.ts_probe = current + self.probe_wait
                self.probe |= IKCP_ASK_SEND
        else:
            self.ts_probe = 0
            self.probe_wait = 0
        if self.probe & IKCP_ASK_SEND:
            self._send_probe(IKCP_CMD_WASK)
        if self.probe & IKCP_ASK_TELL:
            self._send_probe(IKCP_CMD_WINS)
        self.probe = 0
        self._move_snd()
        self._flush_ack()
        for seg in list(self.snd_buf):
            need = False
            if seg.xmit == 0:
                need = True
                seg.xmit = 1
                seg.rto = self.srx_rto if self.nodelay == 0 else max(self.srx_minrto, self.srx_rto // 2)
                seg.resendts = current + seg.rto
            elif _diff(current, seg.resendts) >= 0:
                need = True
                seg.xmit += 1
                seg.rto = min(seg.rto + (self.srx_rto if self.nodelay == 0 else self.srx_rto // 2), IKCP_RTO_MAX)
                seg.resendts = current + seg.rto
            if need:
                seg.ts = current
                seg.wnd = self._wnd_unused()
                seg.una = self.rcv_nxt
                self.output(seg.encode())

    def update(self, current):
        current &= 0xFFFFFFFF
        self.ts_recent = current
        self._move_snd()
        # 立即发送新入 snd_buf 的段
        for seg in list(self.snd_buf):
            if seg.xmit == 0:
                seg.xmit = 1
                seg.rto = self.srx_rto if self.nodelay == 0 else max(self.srx_minrto, self.srx_rto // 2)
                seg.resendts = current + seg.rto
                seg.ts = current
                seg.wnd = self._wnd_unused()
                seg.una = self.rcv_nxt
                self.output(seg.encode())
        # 重传
        for seg in list(self.snd_buf):
            if seg.xmit and _diff(current, seg.resendts) >= 0:
                seg.xmit += 1
                seg.rto = min(seg.rto + (self.srx_rto if self.nodelay == 0 else self.srx_rto // 2), IKCP_RTO_MAX)
                seg.resendts = current + seg.rto
                seg.ts = current
                self.output(seg.encode())
        # ACK
        if self.acklist:
            self._flush_ack()
        if self.updated:
            self._flush(current)

    def send_now(self, data: bytes, current: int):
        """发送并立即输出（Field 小消息用）。"""
        self.send(data)
        self.ts_recent = current & 0xFFFFFFFF
        self._move_snd()
        for seg in list(self.snd_buf):
            if seg.xmit == 0:
                seg.xmit = 1
                seg.rto = self.srx_rto if self.nodelay == 0 else max(self.srx_minrto, self.srx_rto // 2)
                seg.resendts = self.ts_recent + seg.rto
                seg.ts = self.ts_recent
                seg.wnd = self._wnd_unused()
                seg.una = self.rcv_nxt
                self.output(seg.encode())
        if self.acklist:
            self._flush_ack()
