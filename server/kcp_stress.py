"""kcp.py 压力回归测试：A/B 双实例 + 模拟丢包，检验序号/窗口不变量与完整送达。

用法：python server/kcp_stress.py
（修复记录：`_parse_una` 过滤条件曾写反 → 丢包即丢段、流永久卡死；本测试可复现该缺陷。）
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kcp import Kcp, _diff  # noqa: E402


def make_pair(loss=0.0, seed=1):
    rnd = random.Random(seed)
    qa, qb = [], []
    A = Kcp(1, lambda seg: qa.append(seg))
    B = Kcp(1, lambda seg: qb.append(seg))
    A.setmtu(1023)
    B.setmtu(1023)
    A.set_nodelay(1, 10, 2, 1)
    B.set_nodelay(1, 10, 2, 1)
    A.wndsize(128, 128)
    B.wndsize(128, 128)
    return A, B, qa, qb, rnd


def invariants(name, K):
    if _diff(K.snd_una, K.snd_nxt) > 0:
        return "%s: snd_una(%d) > snd_nxt(%d)" % (name, K.snd_una, K.snd_nxt)
    sns = [s.sn for s in K.snd_buf]
    if len(sns) != len(set(sns)):
        return "%s: DUPLICATE sn in snd_buf: %s" % (name, sorted(sns))
    if sns:
        if max(sns) >= K.snd_nxt:
            return "%s: snd_buf has sn(%d) >= snd_nxt(%d)" % (name, max(sns), K.snd_nxt)
        if min(sns) < K.snd_una:
            return "%s: snd_buf has sn(%d) < snd_una(%d)" % (name, min(sns), K.snd_una)
    if K.snd_una == K.snd_nxt and len(K.snd_buf) != 0:
        return "%s: una==nxt(%d) but snd_buf=%d" % (name, K.snd_nxt, len(K.snd_buf))
    return None


def run(loss, seed, steps=4000):
    A, B, qa, qb, rnd = make_pair(loss, seed)
    now = 0
    recv = bytearray()
    sent_payloads = []
    for i in range(steps):
        now += 10
        if rnd.random() < 0.35:
            n = rnd.randrange(1, 5) * 25
            payload = bytes([i & 0xFF]) * n
            sent_payloads.append(payload)
            A.send_now(payload, now)
        for seg in qa:
            if rnd.random() >= loss:
                B.input(seg)
        qa.clear()
        for seg in qb:
            if rnd.random() >= loss:
                A.input(seg)
        qb.clear()
        A.update(now)
        B.update(now)
        for d in B.recv_data:
            recv += d
        B.recv_data = []
        A.recv_data = []
        for K, name in ((A, "A"), (B, "B")):
            v = invariants(name, K)
            if v:
                print("[VIOLATION] loss=%.2f seed=%d step=%d: %s" % (loss, seed, i, v))
                return False
    for _ in range(3000):
        now += 10
        for seg in qa:
            B.input(seg)
        qa.clear()
        for seg in qb:
            A.input(seg)
        qb.clear()
        A.update(now)
        B.update(now)
        for d in B.recv_data:
            recv += d
        B.recv_data = []
        if len(recv) >= sum(len(p) for p in sent_payloads) and not qa and not qb:
            break
    expect = b"".join(sent_payloads)
    if recv != expect:
        print("[DATA MISMATCH] loss=%.2f seed=%d: got %d bytes, expect %d bytes"
              % (loss, seed, len(recv), len(expect)))
        return False
    return True


def main():
    fails = 0
    for loss in (0.0, 0.02, 0.05, 0.15, 0.30):
        for seed in range(1, 6):
            if run(loss, seed):
                print("ok loss=%.2f seed=%d" % (loss, seed))
            else:
                fails += 1
    print("FAILS:", fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
