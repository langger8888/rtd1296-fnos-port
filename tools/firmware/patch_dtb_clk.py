#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_dtb_clk.py —— 给 6.6 DTB 的 chosen/bootargs 追加 clk_ignore_unused

背景：6.6.54 首次跑起来后日志停在：
    [    1.802331] clk: Disabling unused clocks
    [    1.841693] clk_en_ur0: clk_regmap_gate_disable_unused   ← 最后一行
uart0 的 gate clock 被 clk_disable_unused() 关掉 -> 串口失声。
DTB 中 uart0 已有 clocks=<&ic RTD1295_ISO_CLK_EN_UR0>，但 6.6 里驱动环节没认领该 gate
（8250 驱动未绑定），因此用内核参数 clk_ignore_unused 全局保留未用时钟。

做法：解析 FDT，找到 /chosen 下的 bootargs 属性，在原字符串 NUL 前插入
      " clk_ignore_unused"（18 字节），加长 struct block，修正 header 偏移/大小。
      strings block 不变。输出 padded 到 0xd000 的 DTB 和新固件表（更新 DTB 条目 sha + checksum）。
"""
import hashlib, os, struct

ROOT = r"."
TFTP = os.path.join(ROOT, "tftp_root")
OUT = os.path.join(ROOT, "fnos_port", "out")

SRC_DTB = os.path.join(TFTP, "rtd1296-mea02-slim-padded.dtb")
SRC_TBL = os.path.join(TFTP, "fw_tbl_slim_toff.bin")
DST_DTB = os.path.join(TFTP, "rtd1296-mea02-slim-clk-padded.dtb")
DST_TBL = os.path.join(TFTP, "fw_tbl_slim_clk.bin")

DTB_SIZE = 0xD000
INSERT = b" clk_ignore_unused"
PAD = (-len(INSERT)) % 4            # FDT 属性值 4 字节对齐 → 需补 2 字节

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9


def parse_header(b):
    h = struct.unpack(">10I", b[:40])
    keys = ("magic", "totalsize", "off_struct", "off_strings", "off_rsvmap",
            "version", "last_comp_version", "boot_cpuid_phys",
            "size_strings", "size_struct")
    return dict(zip(keys, h))


def walk_fdt(dtb):
    """返回 (hdr, bootargs 属性信息 dict)。
    属性信息: {'node_path':..., 'value_start': 在 dtb 中的绝对偏移, 'len': 原 len, 'value': bytes}
    同时做完整结构校验（token 遍历到 FDT_END 且不越界）。
    """
    hdr = parse_header(dtb)
    assert hdr["magic"] == FDT_MAGIC, "bad fdt magic"
    off_s, off_str = hdr["off_struct"], hdr["off_strings"]
    sz_s = hdr["size_struct"]
    strings = dtb[off_str:off_str + hdr["size_strings"]]
    p = off_s
    end = off_s + sz_s
    stack = []
    found = None
    prop_count = 0
    while p < end:
        tok = struct.unpack_from(">I", dtb, p)[0]
        p += 4
        if tok == FDT_BEGIN_NODE:
            nul = dtb.index(b"\x00", p)
            name = dtb[p:nul].decode("ascii", "replace")
            stack.append(name)
            p = (nul + 1 + 3) & ~3
        elif tok == FDT_END_NODE:
            assert stack, "END_NODE without BEGIN_NODE"
            stack.pop()
        elif tok == FDT_PROP:
            plen, nameoff = struct.unpack_from(">II", dtb, p)
            p += 8
            nend = strings.index(b"\x00", nameoff)
            pname = strings[nameoff:nend].decode("ascii", "replace")
            prop_count += 1
            val = dtb[p:p + plen]
            if stack and stack[-1] == "chosen" and pname == "bootargs":
                found = {"val_abs": p, "len": plen, "value": val,
                         "path": "/" + "/".join(stack)}
            p = (p + plen + 3) & ~3
        elif tok == FDT_NOP:
            pass
        elif tok == FDT_END:
            break
        else:
            raise ValueError(f"unknown fdt token {tok} @0x{p-4:x}")
    assert p == end or p == end + 4 or p <= end + 4, f"unexpected struct end {p:x} vs {end:x}"
    assert found is not None, "chosen/bootargs not found"
    assert not stack, f"unbalanced nodes: {stack}"
    return hdr, found, prop_count


def main():
    buf = bytearray(open(SRC_DTB, "rb").read())
    assert len(buf) == DTB_SIZE, len(buf)
    hdr, found, nprops = walk_fdt(buf)
    print("ORIG header:", {k: hex(v) for k, v in hdr.items()})
    print(f"bootargs @0x{found['val_abs']:x} len={found['len']} path={found['path']}")
    oldval = found["value"]
    assert oldval.endswith(b"\x00"), "bootargs not NUL-terminated"
    oldstr = oldval[:-1]
    print("ORIG bootargs:", oldstr.decode())

    if b"clk_ignore_unused" in oldstr:
        raise SystemExit("already has clk_ignore_unused")

    ins_at = found["val_abs"] + found["len"] - 1      # 在结尾 NUL 之前插入
    newval = oldstr + INSERT + b"\x00"
    new_len = len(newval)
    ins_total = INSERT + b"\x00" * PAD

    # 重建整个有效 DTB
    off_s, off_str, sz_s = hdr["off_struct"], hdr["off_strings"], hdr["size_struct"]
    sz_str = hdr["size_strings"]
    prefix = bytes(buf[:off_s])
    struct_b = bytes(buf[off_s:off_s + sz_s])
    strings_b = bytes(buf[off_str:off_str + sz_str])
    rel = ins_at - off_s                              # 插入点在 struct block 内的偏移
    new_struct = bytearray(struct_b[:rel] + ins_total + struct_b[rel:])
    # 修正该 PROP token 的 len 字段：token 在 val_abs-12 处（4B token + 4B len + 4B nameoff）
    tok_off = (found["val_abs"] - off_s) - 12
    tok = struct.unpack_from(">I", new_struct, tok_off)[0]
    assert tok == FDT_PROP, hex(tok)
    struct.pack_into(">I", new_struct, tok_off + 4, new_len)

    new_off_strings = off_str + len(ins_total)
    new_totalsize = new_off_strings + sz_str
    new_totalsize = (new_totalsize + 3) & ~3
    new_size_struct = len(new_struct)
    new_hdr = bytearray(prefix[:40])
    struct.pack_into(">I", new_hdr, 4, new_totalsize)
    struct.pack_into(">I", new_hdr, 8, off_s)
    struct.pack_into(">I", new_hdr, 12, new_off_strings)
    struct.pack_into(">I", new_hdr, 32, sz_str)
    struct.pack_into(">I", new_hdr, 36, new_size_struct)
    new_prefix = bytes(new_hdr) + prefix[40:]

    new_dtb = bytearray(new_prefix + new_struct + strings_b)
    new_dtb += b"\x00" * (new_totalsize - len(new_dtb))
    assert len(new_dtb) == new_totalsize
    # 自检：删回插入段后与原 DTB 有效区逐字节一致
    assert bytes(new_dtb[40:off_s]) == bytes(buf[40:off_s])   # rsvmap 区不变（header 已改大小字段）
    tmp = bytearray(new_struct)
    del tmp[rel:rel + len(ins_total)]
    struct.pack_into(">I", tmp, tok_off + 4, found["len"])   # 恢复原 len 字段后应与原 struct 完全一致
    assert bytes(tmp) == struct_b
    assert bytes(new_dtb[new_off_strings:new_off_strings + sz_str]) == strings_b

    # 重新解析新 DTB 验证
    hdr2, found2, _ = walk_fdt(new_dtb)
    print("NEW  header:", {k: hex(v) for k, v in hdr2.items()})
    print("NEW  bootargs:", found2["value"][:-1].decode())
    assert b"clk_ignore_unused" in found2["value"]
    assert found2["value"] == newval
    assert hdr2["totalsize"] == new_totalsize

    # padded 到 0xd000 再算 sha（固件表条目按整个 0xd000 区块校验）
    padded = bytes(new_dtb) + b"\x00" * (DTB_SIZE - len(new_dtb))
    assert len(padded) == DTB_SIZE
    open(DST_DTB, "wb").write(padded)
    open(os.path.join(OUT, "rtd1296-mea02-slim-clk.dtb"), "wb").write(new_dtb)
    sha = hashlib.sha256(padded).hexdigest()
    print(f"\n{DST_DTB}: {len(padded)} B (valid dtb {len(new_dtb)} B) sha256={sha}")

    # 固件表：DTB 条目 base 0x0B0 (type 0x04800000) 更新 sha256；重算 checksum
    tbl = bytearray(open(SRC_TBL, "rb").read())
    assert tbl[:8] == b"VERONA__" and len(tbl) == 0x200
    B = 0x0B0
    assert int.from_bytes(tbl[B:B + 4], "big") == 0x04800000
    sz = tbl[B + 0x14] << 16 | tbl[B + 0x13] << 8 | tbl[B + 0x12]
    assert sz == DTB_SIZE, hex(sz)
    tbl[B + 0x1A:B + 0x3A] = bytes.fromhex(sha)
    ck = sum(tbl[0x0C:0x200]) % 65536
    tbl[8] = ck & 0xFF
    tbl[9] = (ck >> 8) & 0xFF
    tbl[10] = tbl[11] = 0
    assert sum(tbl[0x0C:0x200]) % 65536 == (tbl[8] | (tbl[9] << 8))
    open(DST_TBL, "wb").write(tbl)
    open(os.path.join(OUT, os.path.basename(DST_TBL)), "wb").write(tbl)
    print(f"{DST_TBL}: checksum=0x{ck:04x} sha256={hashlib.sha256(tbl).hexdigest()}")
    # 确认内核条目未动
    assert tbl[0x1B0:0x1F0] == bytes(open(SRC_TBL, "rb").read())[0x1B0:0x1F0]
    print("kernel entry unchanged; OK")


if __name__ == "__main__":
    main()
