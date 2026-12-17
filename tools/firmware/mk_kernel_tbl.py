#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_kernel_tbl.py <base_tbl> <new_kernel> <out_tbl>
只更新固件表里内核条目（0x1B0，type=0x02800000）的 size 与 sha256，并重算表 checksum。"""
import hashlib, sys

base, kern, out = sys.argv[1:4]
tbl = bytearray(open(base, "rb").read())
assert len(tbl) == 0x200 and tbl[:8] == b"VERONA__"
k = open(kern, "rb").read()
sz = len(k)
assert sz < 0x1000000, "kernel >= 16MB: 0x%x" % sz
B = 0x1B0
assert int.from_bytes(tbl[B:B + 4], "big") == 0x02800000, tbl[B:B + 4].hex()
assert tbl[B + 0x0C] * 0x10000 + tbl[B + 0x0B] * 0x100 == 0xB35000
old = tbl[B + 0x14] << 16 | tbl[B + 0x13] << 8 | tbl[B + 0x12]
tbl[B + 0x12] = sz & 0xFF
tbl[B + 0x13] = (sz >> 8) & 0xFF
tbl[B + 0x14] = (sz >> 16) & 0xFF
tbl[B + 0x1A:B + 0x3A] = hashlib.sha256(k).digest()
ck = sum(tbl[0x0C:0x200]) % 65536
tbl[8] = ck & 0xFF
tbl[9] = (ck >> 8) & 0xFF
tbl[10] = tbl[11] = 0
assert sum(tbl[0x0C:0x200]) % 65536 == (tbl[8] | (tbl[9] << 8))
orig = open(base, "rb").read()
assert tbl[0xB0:0xF0] == orig[0xB0:0xF0], "DTB entry changed!"
open(out, "wb").write(tbl)
print("kernel size 0x%x -> 0x%x (%d B), sha256=%s" % (old, sz, sz, hashlib.sha256(k).hexdigest()))
print("tbl checksum=0x%04x sha256=%s" % (ck, hashlib.sha256(tbl).hexdigest()))
