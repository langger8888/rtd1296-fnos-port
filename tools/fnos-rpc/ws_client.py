import socket, base64, os, json, time, hmac, hashlib, subprocess, string, random, sys

class WS:
    def __init__(self, host, port, path):
        self.s = socket.create_connection((host, port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        hdr = f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        self.s.sendall(hdr.encode())
        buf=b""
        while b"\r\n\r\n" not in buf: buf += self.s.recv(4096)
        head, rest = buf.split(b"\r\n\r\n",1); self.buf=rest
    def _read(self,n):
        while len(self.buf)<n:
            d=self.s.recv(65536)
            if not d: raise EOFError()
            self.buf+=d
        r,self.buf=self.buf[:n],self.buf[n:]; return r
    def sendraw(self,text):
        data=text.encode(); hdr=bytearray([0x81]); n=len(data)
        if n<126: hdr.append(0x80|n)
        elif n<65536: hdr.append(0x80|126); hdr+=n.to_bytes(2,"big")
        else: hdr.append(0x80|127); hdr+=n.to_bytes(8,"big")
        mask=os.urandom(4); hdr+=mask
        self.s.sendall(bytes(hdr)+bytes(b^mask[i%4] for i,b in enumerate(data)))
    def recv(self,timeout=30):
        self.s.settimeout(timeout); frames=[]
        while True:
            b1,b2=self._read(2); fin=b1&0x80; op=b1&0x0f; masked=b2&0x80; ln=b2&0x7f
            if ln==126: ln=int.from_bytes(self._read(2),"big")
            elif ln==127: ln=int.from_bytes(self._read(8),"big")
            mask=self._read(4) if masked else None
            p=self._read(ln)
            if mask: p=bytes(b^mask[i%4] for i,b in enumerate(p))
            if op==9:
                self.s.sendall(bytes([0x8a,0x80|len(p)])+os.urandom(4)); continue
            if op==8: raise EOFError("close")
            frames.append(p)
            if fin: break
        return b"".join(frames).decode("utf-8","replace")

class FnOS:
    def __init__(self, host="192.168.1.101", port=5666):
        self.ws=WS(host,port,"/websocket?type=main")
        self.counter=0
        # preflight
        r=self.raw_call("util.crypto.getRSAPub"); self.si=r.get("si"); pub=r.get("pub")
        r2=self.raw_call("util.getSI"); self.si=r2.get("si", self.si)
        self.pub=pub; self.si=self.si
        open("/tmp/fnos_pub.pem","w").write(pub)
        # session crypto material
        self.pX="".join(random.choice(string.ascii_letters+string.digits) for _ in range(32))
        self.hX=os.urandom(16)
        p=subprocess.run(["openssl","pkeyutl","-encrypt","-pubin","-inkey","/tmp/fnos_pub.pem","-pkeyopt","rsa_padding_mode:pkcs1"],input=self.pX.encode(),capture_output=True,check=True)
        self.fX=base64.b64encode(p.stdout).decode()
        self.hX_b64=base64.b64encode(self.hX).decode()
        self.sigkey=None
    def nextid(self):
        self.counter+=1; return "py%04d"%self.counter
    def raw_call(self, req, reqid=None, **kw):
        reqid=reqid or self.nextid()
        d={"reqid":reqid,"req":req}; d.update(kw)
        self.ws.sendraw(json.dumps(d,separators=(",",":"),ensure_ascii=False))
        while True:
            m=json.loads(self.ws.recv(30))
            if m.get("reqid")==reqid: return m
    def signed_call(self, req, **kw):
        reqid=self.nextid()
        d={"reqid":reqid,"req":req}; d.update(kw)
        if "token" in d: d["si"]=self.si
        s=json.dumps(d,separators=(",",":"),ensure_ascii=False)
        if self.sigkey:
            sig=base64.b64encode(hmac.new(self.sigkey, s.encode(), hashlib.sha256).digest()).decode()
            self.ws.sendraw(sig+s)
        else:
            self.ws.sendraw(s)
        while True:
            m=json.loads(self.ws.recv(60))
            if m.get("reqid")==reqid: return m
    def enc_call(self, req, **kw):
        reqid=self.nextid()
        inner={"reqid":reqid,"req":req}; inner.update(kw); inner["si"]=self.si
        plain=json.dumps(inner,separators=(",",":"),ensure_ascii=False).encode()
        p=subprocess.run(["openssl","enc","-aes-256-cbc","-K",self.pX.encode().hex(),"-iv",self.hX.hex()],input=plain,capture_output=True,check=True)
        aes=base64.b64encode(p.stdout).decode()
        wrapper={"req":"encrypted","iv":self.hX_b64,"rsa":self.fX,"aes":aes}
        self.ws.sendraw(json.dumps(wrapper,separators=(",",":")))
        while True:
            m=json.loads(self.ws.recv(60))
            if m.get("reqid")==reqid: return m

def main():
    f=FnOS()
    print("SI", str(f.si)[:60], "PUB", f.pub[:30].replace("\n","|"))
    r=f.enc_call("user.login", user="lang", password="<YOUR_FNOS_PASSWORD>", stay=2, deviceType=1, deviceName="linux", did="your-device-id")
    print("LOGIN", json.dumps(r,ensure_ascii=False)[:500])
    if r.get("secret"):
        sec=base64.b64decode(r["secret"])
        p=subprocess.run(["openssl","enc","-d","-aes-256-cbc","-K",f.pX.encode().hex(),"-iv",f.hX.hex()],input=sec,capture_output=True)
        print("SECRET_DEC rc",p.returncode,"plain",p.stdout[:80], p.stderr[:80])
        key=p.stdout
        f.sigkey=key; f.token=r["token"]
        print("SIGKEY_LEN",len(key), key.hex())
        a=f.signed_call("user.authToken", token=f.token, main=True)
        print("AUTH", json.dumps(a,ensure_ascii=False)[:300])
        lf=f.signed_call("stor.listFreeDisk")
        print("LISTFREE", json.dumps(lf,ensure_ascii=False)[:2000])
if __name__=="__main__": main()
