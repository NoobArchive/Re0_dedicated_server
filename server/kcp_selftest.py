# -*- coding: utf-8 -*-
"""KCP 自测：两个实例互发数据。运行：python -m server.kcp_selftest"""
from .kcp import Kcp


def main():
    to_b, to_a = [], []
    A = Kcp(0x1234, lambda s: to_b.append(s))
    B = Kcp(0x1234, lambda s: to_a.append(s))
    for k in (A, B):
        k.set_nodelay(1, 10, 2, 1)
        k.setmtu(1023)
        k.wndsize(128, 128)

    A.send_now(b"hello world", 1000)
    assert to_b, "A 没有产生输出"
    for s in list(to_b):
        B.input(s)
    to_b.clear()
    B.update(1001)
    print("B.recv_data =", B.recv_data)
    assert B.recv_data and B.recv_data[0] == b"hello world", B.recv_data

    # B 回一条
    B.send_now(b"pong", 1002)
    assert to_a, "B 没有产生输出"
    for s in list(to_a):
        A.input(s)
    to_a.clear()
    A.update(1003)
    print("A.recv_data =", A.recv_data)
    assert A.recv_data and A.recv_data[0] == b"pong", A.recv_data

    # 大消息分片
    big = bytes(range(256)) * 20   # 5120 bytes > mss
    A.send_now(big, 2000)
    for s in list(to_b):
        B.input(s)
    to_b.clear()
    B.update(2001)
    assert any(d == big for d in B.recv_data), "大消息未重组"
    print("KCP selftest OK")


if __name__ == "__main__":
    main()
