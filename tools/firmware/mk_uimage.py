#!/usr/bin/env python3
"""把裸 arm64 Image 包成 legacy uImage（64 字节大端头），供 uboot bootm/booti 识别"""
import os, struct, sys, time, zlib

IH_MAGIC = 0x27051956
IH_OS_LINUX = 5
IH_ARCH_ARM64 = 22
IH_TYPE_KERNEL = 2
IH_COMP_NONE = 0
ARM64_MAGIC = 0x644d5241

def build_header(payload, load, ep, name):
    hdr = bytearray(64)
    struct.pack_into(">I", hdr, 0x00, IH_MAGIC)
    struct.pack_into(">I", hdr, 0x04, 0)                       # hcrc 先置 0
    struct.pack_into(">I", hdr, 0x08, int(time.time()))         # timestamp
    struct.pack_into(">I", hdr, 0x0C, len(payload))             # size
    struct.pack_into(">I", hdr, 0x10, load)
    struct.pack_into(">I", hdr, 0x14, ep)
    struct.pack_into(">I", hdr, 0x18, zlib.crc32(payload) & 0xFFFFFFFF)
    hdr[0x1C] = IH_OS_LINUX
    hdr[0x1D] = IH_ARCH_ARM64
    hdr[0x1E] = IH_TYPE_KERNEL
    hdr[0x1F] = IH_COMP_NONE
    nm = name.encode()[:31]
    hdr[0x20:0x20 + len(nm)] = nm
    struct.pack_into(">I", hdr, 0x04, zlib.crc32(bytes(hdr)) & 0xFFFFFFFF)
    return bytes(hdr)

def main():
    src, dst = sys.argv[1], sys.argv[2]
    load = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x03000000
    ep = int(sys.argv[4], 0) if len(sys.argv) > 4 else load
    payload = open(src, "rb").read()
    magic_le = struct.unpack_from("<I", payload, 0x38)[0]
    text_off = struct.unpack_from("<Q", payload, 0x08)[0]
    img_size = struct.unpack_from("<Q", payload, 0x10)[0]
    print(f"payload: {src} ({len(payload)} B)")
    print(f"  arm64 magic@0x38 = 0x{magic_le:08x} ({'OK' if magic_le==ARM64_MAGIC else 'BAD'})")
    print(f"  text_offset=0x{text_off:x}  image_size=0x{img_size:x}")
    hdr = build_header(payload, load, ep, os.path.basename(src))
    with open(dst, "wb") as f:
        f.write(hdr); f.write(payload)
    # 校验头
    h = open(dst, "rb").read(64)
    print(f"uImage: {dst} ({64+len(payload)} B = 64+{len(payload)})")
    print(f"  magic=0x{struct.unpack_from('>I',h,0)[0]:08x} os={h[0x1c]} arch={h[0x1d]} type={h[0x1e]} comp={h[0x1f]}")
    print(f"  load=0x{struct.unpack_from('>I',h,0x10)[0]:x} ep=0x{struct.unpack_from('>I',h,0x14)[0]:x} size={struct.unpack_from('>I',h,0x0c)[0]}")
    print(f"  hcrc_ok={struct.unpack_from('>I',h,4)[0]==zlib.crc32(h[:4]+b'\\x00'*4+h[8:])&0xFFFFFFFF}")

if __name__ == "__main__":
    main()
