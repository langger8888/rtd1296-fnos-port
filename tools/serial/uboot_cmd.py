import serial,time,sys,re
cmd=sys.argv[1]
maxw=float(sys.argv[2]) if len(sys.argv)>2 else 15.0
s=serial.Serial('COM5',115200,timeout=0.1)
s.reset_input_buffer()
s.write(cmd.encode()+b'\r\n')
t0=time.time(); buf=b''; last=time.time()
while time.time()-t0<maxw:
    d=s.read(4096)
    if d:
        buf+=d; last=time.time()
        # look for prompt after command echo
        if buf.count(b'Realtek> ')>=1 and buf.rstrip().endswith(b'Realtek>'):
            break
    else:
        if buf and time.time()-last>1.5 and buf.rstrip().endswith(b'Realtek>'):
            break
s.close()
txt=buf.decode('utf-8','replace').replace('\r','')
print(txt)
