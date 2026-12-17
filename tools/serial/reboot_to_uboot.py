"""从 Linux shell 重启并停在 uboot 提示符"""
import paramiko, serial, time

# 1. SSH 发 reboot
c = paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect('192.168.1.101', 22, 'root', '<YOUR_FNOS_PASSWORD>', timeout=8)
try:
    c.exec_command('sync; reboot -f', timeout=5)
except Exception:
    pass
c.close()
print('[OK] 已发 reboot', flush=True)

# 2. 串口等待 uboot 提示符（uboot 启动很快，Linux 起来慢，取最早出现的 Realtek>）
ser = serial.Serial('COM3', 115200, timeout=0.3)
ser.reset_input_buffer()
buf = b''
deadline = time.time() + 60
got = False
while time.time() < deadline:
    n = ser.in_waiting
    if n:
        buf += ser.read(n)
        txt = buf.decode('utf-8', errors='replace')
        if 'Realtek>' in txt:
            print('[OK] 捕获到 uboot 提示符', flush=True)
            got = True
            break
        # 只保留尾部避免无限增长
        if len(buf) > 200000:
            buf = buf[-50000:]
    time.sleep(0.1)
if not got:
    print('[WARN] 60秒内未捕获 uboot 提示符', flush=True)

# 3. 发回车确认提示符活着
ser.write(b'\n'); time.sleep(0.4)
out = b''
for _ in range(10):
    if ser.in_waiting:
        out += ser.read(ser.in_waiting)
    time.sleep(0.1)
print('=== 当前串口 ===')
print(out.decode('utf-8', errors='replace')[-300:], flush=True)
ser.close()
