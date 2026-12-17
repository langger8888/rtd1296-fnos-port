#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过串口在板子 shell 里执行命令。
用法: python serial_sh.py <port> <cmdfile> <logfile> [marker_timeout]
cmdfile 每行一条命令；以 # 开头的行跳过。
每条命令后打印唯一 marker 以便确认执行结束。
"""
import os, sys, time, serial

port = sys.argv[1]
cmdfile = sys.argv[2]
logfile = sys.argv[3]
per_cmd = float(sys.argv[4]) if len(sys.argv) > 4 else 8.0

cmds = []
for line in open(cmdfile, encoding="utf-8"):
    s = line.strip()
    if not s or s.startswith("#"):
        continue
    cmds.append(s)

ser = serial.Serial(port, 115200, timeout=0.1)
ser.reset_input_buffer()
out = open(logfile, "wb")
out.write(b"### start %s\n" % time.strftime("%Y-%m-%d %H:%M:%S").encode())

def read_until(marker, timeout):
    buf = b""
    end = time.time() + timeout
    while time.time() < end:
        chunk = ser.read(8192)
        if chunk:
            buf += chunk
            if marker in buf:
                break
            end = time.time() + min(3.0, timeout)
    return buf

# 先回车清空
ser.write(b"\r\n")
read_until(b"# ", 2.0)

for i, c in enumerate(cmds):
    marker = ("__DONE_%d__" % i).encode()
    # 命令 + 分号回显 marker，避免依赖 prompt 正则
    full = ("%s; echo %s\r\n" % (c, marker.decode())).encode("utf-8")
    ser.write(full)
    buf = read_until(marker, per_cmd)
    # 等 marker 后再读一点尾巴
    tail = read_until(b"# ", 1.0)
    out.write(b"\n===== CMD[%d]: %s =====\n" % (i, c.encode("utf-8")))
    out.write(buf)
    out.write(tail)
    out.flush()
    print("===== CMD[%d]: %s =====" % (i, c))
    txt = (buf + tail).decode("utf-8", "replace")
    # 去掉回显行和 marker
    lines = [l for l in txt.splitlines() if "__DONE_%d__" % i not in l]
    # strip echoed command line at start
    print("\n".join(lines[-80:]))

out.write(b"\n### end\n")
out.close()
ser.close()
print("=== 已保存 %s ===" % logfile)
