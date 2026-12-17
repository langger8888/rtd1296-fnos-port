"""串口 uboot 交互工具（每次调用：打开COM3 → drain → 发命令 → 读响应 → 关闭）
用法:
  python uboot.py --probe              # 只读探测当前状态
  python uboot.py "printenv" [wait]    # 发命令并读响应
"""
import serial, time, sys

PORT = "COM3"
BAUD = 115200

def main():
    args = sys.argv[1:]
    probe = "--probe" in args
    args = [a for a in args if a != "--probe"]
    cmd = args[0] if args else None
    wait = float(args[1]) if len(args) > 1 else 2.5

    ser = serial.Serial(PORT, BAUD, timeout=0.3)
    print(f"[OK] {PORT} @{BAUD}", flush=True)

    # 先 drain 现有缓冲（限速读空）
    time.sleep(0.3)
    pre = b""
    for _ in range(30):
        n = ser.in_waiting
        if n:
            pre += ser.read(n)
            time.sleep(0.05)
        else:
            break
    if pre:
        print("=== 探测到现有输出 ===", flush=True)
        print(pre.decode("utf-8", errors="replace"), flush=True)

    if cmd:
        ser.write((cmd + "\n").encode())
        print(f">>> 发送: {cmd}", flush=True)
        time.sleep(wait)
        out = b""
        # 持续读到静默
        idle = 0
        for _ in range(int(wait / 0.2) + 40):
            n = ser.in_waiting
            if n:
                out += ser.read(n)
                idle = 0
                time.sleep(0.1)
            else:
                idle += 1
                time.sleep(0.1)
                if idle >= 5:
                    break
        print("=== 响应 ===", flush=True)
        print(out.decode("utf-8", errors="replace"), flush=True)

    ser.close()

if __name__ == "__main__":
    main()
