"""内存启动验证：booti 从内存启动 6.6 内核，抓启动日志（不碰 eMMC）
前提：DTB 已在 0x2100000，内核已在 0x30000000，且 bootargs 未被 uboot 覆盖
注意：DTS 自带完整 bootargs（含 earlycon），不要在 uboot setenv 覆盖它！
"""
import serial, time

PORT = "COM3"
BAUD = 115200


def main():
    ser = serial.Serial(PORT, BAUD, timeout=0.3)
    try:
        # drain
        time.sleep(0.3)
        for _ in range(20):
            if ser.in_waiting:
                ser.read(ser.in_waiting)
                time.sleep(0.05)
            else:
                break

        # 确认 bootargs 未定义（让 DTS 自带的含 earlycon 的 bootargs 生效）
        ser.write(b"printenv bootargs\n")
        time.sleep(0.5)

        # 直接用 booti 启动，不覆盖 bootargs
        ser.write(b"booti 0x30000000 - 0x2100000\n")
        print(">>> 已发 booti 0x30000000 - 0x2100000", flush=True)

        out = bytearray()
        t0 = time.time()
        last_print = t0
        while time.time() - t0 < 90:
            n = ser.in_waiting
            if n:
                out += ser.read(n)
            now = time.time()
            if now - last_print >= 10:
                print(f"  [{int(now-t0)}s] 已收 {len(out)} 字节", flush=True)
                last_print = now
            time.sleep(0.05)

        txt = out.decode("utf-8", "replace")
        open("mem_boot_log.txt", "w", encoding="utf-8", errors="replace").write(txt)
        print(f"\n=== 共收 {len(out)} 字节，关键行 ===", flush=True)
        keys = ("Linux version", "Booting Linux", "earlycon", "r8169", "rtd129x",
                "ata", "SATA", "mmc", "panic", "Kernel panic", "Freeing",
                "spin-table", "CPU", "Clock", "console", "Unable to mount",
                "smp", "Secondary", "Starting kernel", "detected")
        for line in txt.splitlines():
            if any(k.lower() in line.lower() for k in keys):
                print(line, flush=True)
    finally:
        ser.close()


if __name__ == "__main__":
    main()
