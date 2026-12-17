#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""u-boot 串口会话工具：一次打开 COM3，按序发命令，实时回显并保存日志。
用法: python uboot_session.py <命令文件> [日志文件]
命令文件每行格式: <等待秒数>|<命令>       (# 开头为注释)
"""
import serial, time, sys, os

PORT = os.environ.get("UBOOT_PORT", "COM3")   # 笔记本上串口号可能不同: set UBOOT_PORT=COMx
BAUD = 115200

def main():
    cmdf = sys.argv[1]
    logf = sys.argv[2] if len(sys.argv) > 2 else None
    lines = [l.rstrip("\r\n") for l in open(cmdf, encoding="utf-8")
             if l.strip() and not l.lstrip().startswith("#")]

    ser = serial.Serial(PORT, BAUD, timeout=0.2)
    print(f"[OK] {PORT} @{BAUD}", flush=True)
    time.sleep(0.3)
    ser.reset_input_buffer()
    all_out = bytearray()

    def pump(seconds):
        t0 = time.time()
        while time.time() - t0 < seconds:
            n = ser.in_waiting
            if n:
                chunk = ser.read(n)
                all_out.extend(chunk)
                sys.stdout.write(chunk.decode("utf-8", errors="replace"))
                sys.stdout.flush()
            time.sleep(0.03)

    try:
        for line in lines:
            if "|" not in line:
                continue
            w, c = line.split("|", 1)
            wait = float(w)
            if c:
                ser.write((c + "\r\n").encode())
                print(f"\n>>> [{wait:.0f}s] {c}", flush=True)
            pump(wait)
    finally:
        ser.close()
        if logf:
            os.makedirs(os.path.dirname(logf) or ".", exist_ok=True)
            open(logf, "w", encoding="utf-8", errors="replace").write(
                all_out.decode("utf-8", errors="replace"))
            print(f"\n=== 日志已存 {logf} ===", flush=True)

if __name__ == "__main__":
    main()
