#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_fnos_tbl.py —— fnOS 阶段内核（内嵌 initramfs + fnOS 所需模块）同步进固件表

输入（tftp_root/）:
  fw_tbl_slim_xz_uart.bin          基础表（seq=5；DTB 条目指向 clk2，不用改）
  Image-6.6-fnos-toff.bin          新内核 16,089,096 B（0xf58008）
输出:
  tftp_root/fw_tbl_fnos.bin + fnos_port/out/ 同名副本
"""
import hashlib, os

ROOT = r"."
TFTP = os.path.join(ROOT, "tftp_root")
OUT = os.path.join(ROOT, "fnos_port", "out")

BASE_TBL = os.path.join(TFTP, "fw_tbl_slim_xz_uart.bin")
NEW_KERNEL = os.path.join(TFTP, "Image-6.6-fnos-toff.bin")
NEW_DTB = os.path.join(TFTP, "rtd1296-mea02-slim-clk2-padded.dtb")
DST_TBL = os.path.join(TFTP, "fw_tbl_fnos.bin")

DTB_ENT, DTB_SZ = 0x0B0, 0xD000
KENT = 0x1B0


def set_size(tbl, base, sz):
    assert sz < 0x1000000
    tbl[base + 0x12] = sz & 0xFF
    tbl[base + 0x13] = (sz >> 8) & 0xFF
    tbl[base + 0x14] = (sz >> 16) & 0xFF


def get_size(tbl, base):
    return tbl[base + 0x14] << 16 | tbl[base + 0x13] << 8 | tbl[base + 0x12]


def main():
    tbl = bytearray(open(BASE_TBL, "rb").read())
    assert tbl[:8] == b"VERONA__" and len(tbl) == 0x200
    dtb = open(NEW_DTB, "rb").read()
    kern = open(NEW_KERNEL, "rb").read()
    assert len(dtb) == DTB_SZ
    ksz = len(kern)
    assert ksz < 0x1000000, f"kernel {ksz} >= 16MB limit"
    dsha, ksha = hashlib.sha256(dtb).digest(), hashlib.sha256(kern).digest()

    # DTB 条目（应已为 clk2）
    assert int.from_bytes(tbl[DTB_ENT:DTB_ENT + 4], "big") == 0x04800000
    assert tbl[DTB_ENT + 0x0C] * 0x10000 + tbl[DTB_ENT + 0x0B] * 0x100 == 0x630000
    assert get_size(tbl, DTB_ENT) == DTB_SZ
    assert bytes(tbl[DTB_ENT + 0x1A:DTB_ENT + 0x3A]) == dsha, "DTB sha mismatch vs clk2"
    tbl[DTB_ENT + 0x1A:DTB_ENT + 0x3A] = dsha

    # 内核条目
    assert int.from_bytes(tbl[KENT:KENT + 4], "big") == 0x02800000
    assert tbl[KENT + 0x0C] * 0x10000 + tbl[KENT + 0x0B] * 0x100 == 0xB35000
    old = get_size(tbl, KENT)
    set_size(tbl, KENT, ksz)
    tbl[KENT + 0x1A:KENT + 0x3A] = ksha

    ck = sum(tbl[0x0C:0x200]) % 65536
    tbl[8] = ck & 0xFF
    tbl[9] = (ck >> 8) & 0xFF
    tbl[10] = tbl[11] = 0
    assert sum(tbl[0x0C:0x200]) % 65536 == (tbl[8] | (tbl[9] << 8))

    open(DST_TBL, "wb").write(tbl)
    open(os.path.join(OUT, os.path.basename(DST_TBL)), "wb").write(tbl)
    print(f"DTB   : {len(dtb)} B sha256={dsha.hex()}")
    print(f"KERNEL: {ksz} B (0x{ksz:x}) sha256={ksha.hex()}")
    print(f"kernel size 0x{old:x} -> 0x{ksz:x}")
    print(f"{DST_TBL}: checksum=0x{ck:04x} seq={tbl[0xd]} sha256={hashlib.sha256(tbl).hexdigest()}")
    orig = open(BASE_TBL, "rb").read()
    for b in (0xF0, 0x130, 0x170):
        assert tbl[b:b + 0x40] == orig[b:b + 0x40], hex(b)
    print("other entries unchanged; OK")


if __name__ == "__main__":
    main()
