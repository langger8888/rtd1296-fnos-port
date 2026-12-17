#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_xz_tbl.py —— 用新编的 6.6.54+squashfs-xz 内核更新固件表（不动 DTB 条目）

前提：
  - 当前固件表 tftp_root/fw_tbl_slim_clk.bin（seq=5，DTB 已指向 clk 版）
  - 新内核 tftp_root/Image-6.6-squashfs-xz-toff.bin（已打 text_offset=0x280000）
输出：
  - tftp_root/fw_tbl_slim_xz.bin + fnos_port/out/fw_tbl_slim_xz.bin
"""
import hashlib, os

ROOT = r"."
TFTP = os.path.join(ROOT, "tftp_root")
OUT = os.path.join(ROOT, "fnos_port", "out")

SRC_TBL = os.path.join(TFTP, "fw_tbl_slim_clk.bin")
NEW_KERNEL = os.path.join(TFTP, "Image-6.6-squashfs-xz-toff.bin")
DST_TBL = os.path.join(TFTP, "fw_tbl_slim_xz.bin")

KENT = 0x1B0
OLD_SZ = 0xF26100


def main():
    tbl = bytearray(open(SRC_TBL, "rb").read())
    assert tbl[:8] == b"VERONA__" and len(tbl) == 0x200
    k = open(NEW_KERNEL, "rb").read()
    new_sz = len(k)
    assert new_sz < 0x1000000, hex(new_sz)
    new_sha = hashlib.sha256(k).digest()

    # 校验条目 5（内核）：type 0x02800000、旧 size=0xf26100、src=0xb35000（blk 0x59a8）
    e = tbl[KENT:KENT + 0x40]
    assert int.from_bytes(e[0:4], "big") == 0x02800000
    assert e[0x0C] * 0x10000 + e[0x0B] * 0x100 == 0xB35000
    old_sz = e[0x14] << 16 | e[0x13] << 8 | e[0x12]
    assert old_sz == OLD_SZ, hex(old_sz)

    # 写新 size（24-bit 小端 @0x12..0x14）和新 sha256（@0x1a..0x39）
    tbl[KENT + 0x12] = new_sz & 0xFF
    tbl[KENT + 0x13] = (new_sz >> 8) & 0xFF
    tbl[KENT + 0x14] = (new_sz >> 16) & 0xFF
    tbl[KENT + 0x1A:KENT + 0x3A] = new_sha

    # 重算 checksum
    ck = sum(tbl[0x0C:0x200]) % 65536
    tbl[8] = ck & 0xFF
    tbl[9] = (ck >> 8) & 0xFF
    tbl[10] = tbl[11] = 0
    assert sum(tbl[0x0C:0x200]) % 65536 == (tbl[8] | (tbl[9] << 8))

    # 自检：除内核条目 size/sha、checksum 外其余字节未变
    orig = open(SRC_TBL, "rb").read()
    diffs = [i for i in range(0x200) if tbl[i] != orig[i]]
    assert all(0x1C2 <= i <= 0x1E9 or 8 <= i <= 11 for i in diffs), [hex(i) for i in diffs]

    open(DST_TBL, "wb").write(tbl)
    open(os.path.join(OUT, os.path.basename(DST_TBL)), "wb").write(tbl)
    print(f"kernel: {new_sz} B (0x{new_sz:x}) sha256={new_sha.hex()}")
    print(f"entry5: size 0x{old_sz:x} -> 0x{new_sz:x}, sha updated")
    print(f"{DST_TBL}: checksum=0x{ck:04x} seq={tbl[0xd]} sha256={hashlib.sha256(tbl).hexdigest()}")
    print("diffs vs src table:", [hex(i) for i in diffs][:8], "...", len(diffs), "bytes")


if __name__ == "__main__":
    main()
