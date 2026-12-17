"""重启后立即狂发中断键，抢占 uboot 提示符"""
import paramiko, serial, time

c = paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect('192.168.1.101', 22, 'root', '<YOUR_FNOS_PASSWORD>', timeout=8)
try:
    c.exec_command('sync; reboot -f', timeout=5)
except Exception:
    pass
c.close()
print('[OK] reboot 已发，开始抢占', flush=True)

ser = serial.Serial('COM3', 115200, timeout=0.2)
ser.reset_input_buffer()
buf = b''
got = False
deadline = time.time() + 40
# 疯狂发中断键：Ctrl+C + 回车 + 空格，持续30秒
send_until = time.time() + 25
while time.time() < deadline:
    if time.time() < send_until:
        for k in [b'\x03', b'\r']:
            ser.write(k)
    n = ser.in_waiting
    if n:
        buf += ser.read(n)
        txt = buf.decode('utf-8', errors='replace')
        if 'Realtek>' in txt:
            # 确认是真提示符（后面跟着空格或换行）
            idx = txt.rfind('Realtek>')
            tail = txt[idx:idx+15]
            print(f'[OK] 捕获 uboot 提示符: {tail!r}', flush=True)
            got = True
            break
        if len(buf) > 300000:
            buf = buf[-80000:]
    time.sleep(0.05)

if got:
    time.sleep(0.3)
    ser.reset_input_buffer()
    ser.write(b'\r'); time.sleep(0.5)
    out = b''
    for _ in range(8):
        if ser.in_waiting: out += ser.read(ser.in_waiting)
        time.sleep(0.1)
    print('=== 确认 ===')
    print(out.decode('utf-8','replace')[-200:], flush=True)
else:
    print('[WARN] 未抢占到 uboot，可能已进系统', flush=True)
    print(buf.decode('utf-8','replace')[-300:], flush=True)
ser.close()
