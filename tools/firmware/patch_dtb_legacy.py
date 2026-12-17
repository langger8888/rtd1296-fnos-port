import pyfdt.pyfdt as pyfdt
import io

# 目标：把 ARS2 主 DTB 的 status 从 disabled 改成 okay（适配 A02）
# 需要改的节点清单（disabled -> okay）：
CHANGES = {
    'gmac@98016000': 'okay',           # 网口 RTL8168（最关键）
    'ehci@98013000': 'okay',           # USB2.0
    'ohci@98013400': 'okay',           # USB1.1
    'pcie@9804E000': 'okay',           # WiFi 走的 PCIe
    'pcie2@9803B000': 'okay',          # 第二 PCIe
    'sdmmc@98010400': 'okay',          # SD 卡槽
    'sdio@98010A00': 'okay',           # SDIO (WiFi)
    'rtk_dwc3_u2host@98013E00': 'okay',# USB 控制器
    'irda@98007400': 'okay',           # 红外
    'opp-400mhz': 'okay',              # 400MHz 频率档
    'rtk-gpio-regulator': 'okay',      # GPIO 供电
    # gmac@98060000 (hwnat) 改回 disabled（原厂 NAS 不用硬件NAT）
    'gmac@98060000': 'disabled',
}

IN_DTB = 'D:/Downloads/ars2_extract/ars2_main.dtb'
OUT_DTB = 'D:/Downloads/ars2_extract/ars2_main_a02.dtb'

with open(IN_DTB, 'rb') as f:
    data = f.read()

fdt = pyfdt.FdtBlobParse(io.BytesIO(data)).to_fdt()
root = fdt.get_rootnode()

# 先收集所有需要改的节点对象
nodes_found = {}
for path, obj in root.walk():
    name = obj.get_name() if hasattr(obj, 'get_name') else ''
    if name in CHANGES and isinstance(obj, pyfdt.FdtNode):
        nodes_found[name] = obj

print(f'找到 {len(nodes_found)} 个目标节点 (期望 {len(CHANGES)} 个)')
for name in CHANGES:
    if name not in nodes_found:
        print(f'  ⚠️ 未找到节点: {name}')

# 修改每个节点的 status 属性
changed_count = 0
for name, new_status in CHANGES.items():
    node = nodes_found.get(name)
    if node is None:
        continue
    # 找到 status 属性
    status_idx = None
    for i, sub in enumerate(node.subdata):
        if isinstance(sub, pyfdt.FdtProperty) and sub.get_name() == 'status':
            status_idx = i
            break
    if status_idx is None:
        print(f'  ⚠️ {name} 没有 status 属性')
        continue
    # 删除旧 status，插入新的
    raw = node.subdata[status_idx].to_raw()
    if isinstance(raw, bytes):
        old_status = raw.decode('ascii', errors='replace').rstrip('\x00')
    else:
        old_status = str(raw).rstrip('\x00')
    node.subdata.pop(status_idx)
    new_prop = pyfdt.FdtPropertyStrings('status', [new_status])
    node.subdata.insert(status_idx, new_prop)
    print(f'  ✅ {name}: {old_status} -> {new_status}')
    changed_count += 1

print(f'\n共修改 {changed_count} 处')

# 重新序列化成 DTB
new_dtb = fdt.to_dtb()
print(f'新 DTB 大小: {len(new_dtb)} 字节 (原始 {len(data)})')

with open(OUT_DTB, 'wb') as f:
    f.write(new_dtb)
print(f'已保存到 {OUT_DTB}')

# 校验：重新解析新 DTB，确认 status 改对了
print('\n=== 校验新 DTB ===')
fdt2 = pyfdt.FdtBlobParse(io.BytesIO(new_dtb)).to_fdt()
root2 = fdt2.get_rootnode()
print('魔数:', new_dtb[:4].hex())
for path, obj in root2.walk():
    name = obj.get_name() if hasattr(obj, 'get_name') else ''
    if name in CHANGES and isinstance(obj, pyfdt.FdtNode):
        for sub in obj.subdata:
            if isinstance(sub, pyfdt.FdtProperty) and sub.get_name() == 'status':
                raw = sub.to_raw()
                if isinstance(raw, bytes):
                    print(f'  {name}: status = "{raw.decode().rstrip(chr(0))}"')
                else:
                    print(f'  {name}: status = "{str(raw).rstrip(chr(0))}"')
