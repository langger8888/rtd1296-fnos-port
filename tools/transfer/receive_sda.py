import socket, serial, time, os, sys
OUT = r"./02_SATA系统盘_sda/sda_full_128035676160.img.zst"
PORT = 19007
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(('0.0.0.0', PORT)); srv.listen(1); srv.settimeout(60)
s = serial.Serial('COM5', 115200, timeout=0.1)
s.reset_input_buffer()
cmd = ("cd /; sync; echo 3 > /proc/sys/vm/drop_caches; echo START_$(date +%s); "
       "dd if=/dev/sda bs=1M iflag=direct status=none | zstd -1 -T4 -c | nc -N 192.168.1.100 19007; "
       "echo PIPE_RC=$?; echo END_$(date +%s); printf 'DONE%s\\n' MARK\r")
s.write(cmd.encode())
t0 = time.time(); total = 0; last = t0
conn, addr = srv.accept(); conn.settimeout(120)
with open(OUT, 'wb') as f:
    while True:
        d = conn.recv(4*1024*1024)
        if not d: break
        f.write(d); total += len(d)
        now = time.time()
        if now - last >= 15:
            print(f"[{now-t0:6.1f}s] received {total/1048576:.1f} MiB", flush=True)
            last = now
conn.close(); srv.close()
print(f"STREAM_DONE {total} bytes in {time.time()-t0:.1f}s", flush=True)
# read serial output until marker
t1 = time.time(); buf = b''
while time.time() - t1 < 30:
    d = s.read(4096)
    if d:
        buf += d
        if b'DONEMARK' in buf: break
print("SERIAL:", buf.decode('utf-8', 'replace')[-800:], flush=True)
s.close()
print("ALL_DONE", flush=True)
