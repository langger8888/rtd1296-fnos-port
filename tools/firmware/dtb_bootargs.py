#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dtb_bootargs.py —— 给 DTB /chosen/bootargs 追加任意参数，并更新固件表（同 patch_dtb_clk 思路）

用法:
  python dtb_bootargs.py <base_dtb> <base_tbl> <add_args> <out_dtb> <out_tbl>

- add_args: 例如 " libata.force=noncq"（开头带空格）
- base_dtb: 0xd000 对齐的 padded DTB（如 tftp_root/rtd1296-mea02-slim-clk2-padded.dtb）
- base_tbl: 512B 固件表（DTB 条目在 0x0B0，type=0x04800000）
- 输出: 追加参数后的 padded DTB(0xd000) 与更新了 DTB 条目 sha256 + 表 checksum 的固件表。
"""
import hashlib, struct, sys

DTB_SIZE = 0xD000
FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9
TBL_DTB_ENT = 0x0B0
TBL_KENT = 0x1B0


def walk_fdt(dtb):
    h = dict(zip(("magic", "totalsize", "off_struct", "off_strings", "off_rsvmap",
                  "version", "last_comp_version", "boot_cpuid_phys",
                  "size_strings", "size_struct"), struct.unpack(">10I", dtb[:40])))
    assert h["magic"] == FDT_MAGIC, "bad fdt magic"
    off_s, off_str, sz_s, sz_str = h["off_struct"], h["off_strings"], h["size_struct"], h["size_strings"]
    strings = dtb[off_str:off_str + sz_str]
    p, end = off_s, off_s + sz_s
    stack, found = [], None
    while p < end:
        tok = struct.unpack_from(">I", dtb, p)[0]
        p += 4
        if tok == FDT_BEGIN_NODE:
            nul = dtb.index(b"\x00", p)
            stack.append(dtb[p:nul].decode("ascii", "replace"))
            p = (nul + 1 + 3) & ~3
        elif tok == FDT_END_NODE:
            assert stack
            stack.pop()
        elif tok == FDT_PROP:
            plen, nameoff = struct.unpack_from(">II", dtb, p)
            p += 8
            nend = strings.index(b"\x00", nameoff)
            pname = strings[nameoff:nend].decode("ascii", "replace")
            if stack and stack[-1] == "chosen" and pname == "bootargs":
                found = {"val_abs": p, "len": plen, "value": bytes(dtb[p:p + plen])}
            p = (p + plen + 3) & ~3
        elif tok == FDT_NOP:
            pass
        elif tok == FDT_END:
            break
        else:
            raise ValueError("bad token %d @0x%x" % (tok, p - 4))
    assert found is not None, "chosen/bootargs not found"
    assert not stack, "unbalanced nodes %r" % stack
    return h, found


def main():
    base_dtb, base_tbl, add_args, out_dtb, out_tbl = sys.argv[1:6]
    add = add_args.encode("utf-8")
    assert add.startswith(b" "), "add_args should start with a space"

    buf = bytearray(open(base_dtb, "rb").read())
    assert len(buf) == DTB_SIZE, hex(len(buf))
    hdr, found = walk_fdt(buf)
    oldval = found["value"]
    assert oldval.endswith(b"\x00")
    oldstr = oldval[:-1]
    if add in oldstr:
        raise SystemExit("add_args already present: %r" % add)
    newval = oldstr + add + b"\x00"
    new_len = len(newval)
    # prop value must be 4-byte aligned in FDT: pad after NUL to 4-byte boundary
    pad = (-new_len) % 4
    ins_total = add + b"\x00" * (1 + pad)
    # We model: old value had len oldval (already 4-aligned since next token aligned)
    # new value occupies len(newval) + pad bytes in struct block.
    ins_at = found["val_abs"] + found["len"] - 1  # insert before terminating NUL
    new_len_field = new_len  # length includes NUL

    off_s, off_str, sz_s, sz_str = hdr["off_struct"], hdr["off_strings"], hdr["size_struct"], hdr["size_strings"]
    prefix = bytes(buf[:off_s])
    struct_b = bytes(buf[off_s:off_s + sz_s])
    strings_b = bytes(buf[off_str:off_str + sz_str])
    rel = ins_at - off_s
    new_struct = bytearray(struct_b[:rel] + ins_total + struct_b[rel:])
    tok_off = (found["val_abs"] - off_s) - 12
    assert struct.unpack_from(">I", new_struct, tok_off)[0] == FDT_PROP
    struct.pack_into(">I", new_struct, tok_off + 4, new_len_field)

    new_off_strings = off_str + len(ins_total)
    new_totalsize = (new_off_strings + sz_str + 3) & ~3
    assert new_totalsize <= DTB_SIZE, "DTB too big: 0x%x" % new_totalsize
    new_hdr = bytearray(prefix[:40])
    struct.pack_into(">I", new_hdr, 4, new_totalsize)
    struct.pack_into(">I", new_hdr, 12, new_off_strings)
    struct.pack_into(">I", new_hdr, 36, len(new_struct))
    new_prefix = bytes(new_hdr) + prefix[40:]

    new_dtb = bytearray(new_prefix + new_struct + strings_b)
    new_dtb += b"\x00" * (new_totalsize - len(new_dtb))
    assert len(new_dtb) == new_totalsize

    # self-check parse
    h2, f2 = walk_fdt(new_dtb)
    assert f2["value"] == newval, (f2["value"], newval)
    assert h2["totalsize"] == new_totalsize

    padded = bytes(new_dtb) + b"\x00" * (DTB_SIZE - len(new_dtb))
    open(out_dtb, "wb").write(padded)
    dsha = hashlib.sha256(padded).digest()
    print("bootargs:", newval[:-1].decode())
    print("valid dtb %d B, padded %d B, sha256=%s" % (len(new_dtb), len(padded), dsha.hex()))

    tbl = bytearray(open(base_tbl, "rb").read())
    assert tbl[:8] == b"VERONA__" and len(tbl) == 0x200
    B = TBL_DTB_ENT
    assert int.from_bytes(tbl[B:B + 4], "big") == 0x04800000, tbl[B:B + 4].hex()
    assert tbl[B + 0x0C] * 0x10000 + tbl[B + 0x0B] * 0x100 == 0x630000
    old_dsha = bytes(tbl[B + 0x1A:B + 0x3A])
    assert old_dsha == hashlib.sha256(bytes(buf)).digest(), "base tbl DTB sha != base dtb sha"
    tbl[B + 0x1A:B + 0x3A] = dsha
    ck = sum(tbl[0x0C:0x200]) % 65536
    tbl[8] = ck & 0xFF
    tbl[9] = (ck >> 8) & 0xFF
    tbl[10] = tbl[11] = 0
    assert sum(tbl[0x0C:0x200]) % 65536 == (tbl[8] | (tbl[9] << 8))
    orig = open(base_tbl, "rb").read()
    assert tbl[TBL_KENT:TBL_KENT + 0x40] == orig[TBL_KENT:TBL_KENT + 0x40]
    open(out_tbl, "wb").write(tbl)
    print("tbl: checksum=0x%04x sha256=%s" % (ck, hashlib.sha256(tbl).hexdigest()))


if __name__ == "__main__":
    main()
