import socket, serial, time, os, sys
def fetch(remote, local, port=19002):
    os.makedirs(os.path.dirname(local), exist_ok=True)
    srv=socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR,1)
    srv.bind(('0.0.0.0',port)); srv.listen(1); srv.settimeout(30)
    s=serial.Serial('COM5',115200,timeout=0.1)
    s.reset_input_buffer()
    cmd=f"cat {remote} | nc -N 192.168.1.100 {port}; printf 'DONE%s\\n' MARK\r"
    s.write(cmd.encode())
    t0=time.time()
    conn,addr=srv.accept(); conn.settimeout(60)
    total=0
    with open(local,'wb') as f:
        while True:
            d=conn.recv(1024*1024)
            if not d: break
            f.write(d); total+=len(d)
    conn.close(); srv.close()
    # wait for marker
    t1=time.time()
    while time.time()-t1<15:
        d=s.read(4096)
        if d and b'DONEMARK' in d: break
    s.close()
    return total, time.time()-t0

if __name__=="__main__":
    remote,local=sys.argv[1],sys.argv[2]
    port=int(sys.argv[3]) if len(sys.argv)>3 else 19002
    tot,el=fetch(remote,local,port)
    print(f"OK {local} {tot} bytes in {el:.1f}s")
