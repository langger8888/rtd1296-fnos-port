import paramiko
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("192.168.1.105", 22, "lang", "<YOUR_VM_PASSWORD>", timeout=10)

cmds = [
    ("memory 相关行", "grep -n memory ~/cm360-fnos/scripts/build-kernel.sh"),
    ("memory 校验段(上下文)", "sed -n '480,535p' ~/cm360-fnos/scripts/build-kernel.sh"),
    ("roundtrip 里的 memory 节点", "grep -A8 -i 'memory@' ~/cm360-fnos/build/rtd1296-mea02.dtb.roundtrip.dts | head -20"),
]
for label, cmd in cmds:
    print("====", label, "====")
    stdin, stdout, stderr = c.exec_command(cmd, timeout=20)
    print(stdout.read().decode("utf-8", "replace"))
c.close()
