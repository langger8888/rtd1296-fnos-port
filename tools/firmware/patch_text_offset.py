#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_text_offset.py —— bootr 卡死根因修复：给 6.6 瘦内核打 text_offset 补丁

根因（源码 + 反汇编双重确认）：
  Realtek U-Boot 2015.07 (rtd129x) 的 booti_setup():
      dst = gd->bd->bi_dram[0].start + (u32)ih->text_offset;
      if (images->ep != dst) { src = ep; ep = dst; memmove(dst, src, Image_Size); }
  - 本板 CONFIG_SYS_SDRAM_BASE = 0 → bi_dram[0].start = 0
  - 原厂 4.9 内核 text_offset = 0x280000 → memmove(0x280000, 0x3000000, 0xdfe000) 后从 0x280000 启动 ✓
  - 6.6 内核 text_offset = 0 → dst = 0 → memmove(0x0, 0x3000000, 0x1070000)
    把 U-Boot 自身 (0x20000~0x9b760)、栈、gd 全部覆盖 → 当场静默死机
    （之前改 code0 无效：根本没走到跳转那一步）

修复：把 Image 头 +0x08 的 text_offset 从 0 改成 0x280000（与原厂 4.9 同款摆位）。
  之后 U-Boot 会把 Image 搬到 0x280000 并从 0x280000 进入（2MB 对齐基准=0，符合 arm64 启动协议），
  占用 0x280000~0x12F0000（18.9MB），与原厂 0.28~17.3MB 布局几乎一致，不与 U-Boot/DTB(0x2100000)/TEE 冲突。
同步：重算固件表条目4（内核）sha256 + 表 checksum，产出新刷写包。
"""
import hashlib, os, struct, sys

ROOT = r"."
TFTP = os.path.join(ROOT, "tftp_root")
OUT = os.path.join(ROOT, "fnos_port", "out")
os.makedirs(OUT, exist_ok=True)

NEW_TOFF = 0x280000
SRC_IMG = os.path.join(TFTP, "Image-6.6-slim.bin")
SRC_TBL = os.path.join(TFTP, "fw_tbl_slim.bin")
DST_IMG = os.path.join(TFTP, "Image-6.6-slim-toff.bin")
DST_TBL = os.path.join(TFTP, "fw_tbl_slim_toff.bin")

img = bytearray(open(SRC_IMG, "rb").read())
assert len(img) == 15884544, len(img)

magic = struct.unpack_from("<I", img, 0x38)[0]
code0, code1 = struct.unpack_from("<II", img, 0)
toff, isize = struct.unpack_from("<QQ", img, 0x08)
print(f"src Image: {len(img)} B  code0={code0:08x} code1={code1:08x} text_offset=0x{toff:x} image_size=0x{isize:x} magic@38={magic:08x}")
assert magic == 0x644D5241, "not ARM64 Image"
assert toff == 0, "expected text_offset=0 in pre-patch image"
assert isize == 0x1070000, hex(isize)

# 补丁：只改 8 字节 text_offset
struct.pack_into("<Q", img, 0x08, NEW_TOFF)
assert struct.unpack_from("<QQ", img, 0x08)[0] == NEW_TOFF

dst_ep = 0 + NEW_TOFF                 # bi_dram[0].start(0) + text_offset
end = dst_ep + isize
print(f"patched: text_offset=0x{NEW_TOFF:x} -> U-Boot dst/ep=0x{dst_ep:x}, Image_Size=0x{isize:x}, range 0x{dst_ep:x}~0x{end:x}")
assert 0x9b760 < dst_ep < 0x2100000, "dst 与 U-Boot 或 DTB 区冲突"
assert end < 0x2100000, "内核映像尾部碰到 DTB(0x2100000)"

open(DST_IMG, "wb").write(img)
sha_img = hashlib.sha256(img).hexdigest()
print(f"Image-6.6-slim-toff.bin: {len(img)} B sha256={sha_img}")

# 固件表：条目4 (0x1b0, type 0x02800000) 更新 sha256，重算 checksum
tbl = bytearray(open(SRC_TBL, "rb").read())
assert tbl[:8] == b"VERONA__" and len(tbl) == 0x200
B4 = 0x1B0
assert int.from_bytes(tbl[B4:B4+4], "big") == 0x02800000
sz = tbl[B4+0x14] << 16 | tbl[B4+0x13] << 8 | tbl[B4+0x12]
assert sz == len(img), f"size mismatch 0x{sz:x} vs {len(img):x}"
tbl[B4+0x1a:B4+0x3a] = hashlib.sha256(img).digest()
ck = sum(tbl[0x0C:0x200]) % 65536
tbl[8] = ck & 0xFF
tbl[9] = (ck >> 8) & 0xFF
tbl[10] = tbl[11] = 0
open(DST_TBL, "wb").write(tbl)
print(f"fw_tbl_slim_toff.bin: checksum=0x{ck:04x} sha256={hashlib.sha256(tbl).hexdigest()}")

# 自检：解码新表全部条目
print("\n=== 新固件表条目 ===")
for base in [0xB0, 0xF0, 0x130, 0x170, 0x1B0]:
    e = tbl[base:base+0x40]
    typ = int.from_bytes(e[0:4], "big")
    sz2 = e[0x14] << 16 | e[0x13] << 8 | e[0x12]
    src = e[0x0C] * 0x10000 + e[0x0B] * 0x100
    print("  type=0x%08x src=0x%x size=0x%x sha=%s" % (typ, src, sz2, e[0x1a:0x3a].hex()[:24] + ".."))

# 拷一份到 fnos_port/out 归档
for name in (os.path.basename(DST_IMG), os.path.basename(DST_TBL)):
    open(os.path.join(OUT, name), "wb").write(open(os.path.join(TFTP, name), "rb").read())

# 反解校验：patched 头 16 字节
h = bytes(img[:16])
print("\npatched header[0:16] =", h.hex(" "))
print("OK")
