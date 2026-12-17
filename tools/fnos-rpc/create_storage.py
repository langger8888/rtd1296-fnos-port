import json, base64, subprocess, time, sys
exec(open("/tmp/ws_full2.py").read().split("def main()")[0])

f=FnOS()
r=f.enc_call("user.login", user="lang", password="<YOUR_FNOS_PASSWORD>", stay=2, deviceType=1, deviceName="linux", did="your-device-id")
print("LOGIN", r.get("result"), r.get("errno"))
p=subprocess.run(["openssl","enc","-d","-aes-256-cbc","-K",f.pX.encode().hex(),"-iv",f.hX.hex()],input=base64.b64decode(r["secret"]),capture_output=True,check=True)
f.sigkey=p.stdout; f.token=r["token"]
print("AUTH", json.dumps(f.signed_call("user.authToken", token=f.token, main=True))[:120])

# build encrypted stor.create request manually so we can read multiple progress msgs
reqid=f.nextid()
inner={"reqid":reqid,"req":"stor.create","level":1,"fstype":"btrfs","disks":["sda2"],"password":"<YOUR_FNOS_PASSWORD>","comment":"","si":f.si}
plain=json.dumps(inner,separators=(",",":"),ensure_ascii=False).encode()
enc=subprocess.run(["openssl","enc","-aes-256-cbc","-K",f.pX.encode().hex(),"-iv",f.hX.hex()],input=plain,capture_output=True,check=True).stdout
wrapper={"req":"encrypted","iv":f.hX_b64,"rsa":f.fX,"aes":base64.b64encode(enc).decode()}
f.ws.sendraw(json.dumps(wrapper,separators=(",",":")))
t0=time.time(); last=None
while time.time()-t0<90:
    try:
        m=json.loads(f.ws.recv(95))
    except Exception as e:
        print("RECV_ERR",type(e).__name__,e); break
    if m.get("reqid")!=reqid:
        continue
    print("MSG", round(time.time()-t0,1), json.dumps(m,ensure_ascii=False)[:400], flush=True)
    last=m
    if m.get("result")=="fail": break
    if m.get("result")=="succ" and (m.get("step") in ("done","Done") or m.get("storId")): break
print("DONE_LOOP")
