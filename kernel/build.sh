#!/bin/bash
# ============================================================================
# ME-A02 (ETSME, RTD1296PB) 6.6.54 内核重编 —— 仅新增 CONFIG_SQUASHFS_XZ=y
#
# 背景：2026-12-17 实机验证，瘦身内核已能启动（SMP/eMMC/SATA/GMAG 均 OK），
#       但挂 iStoreOS rootfs 时报：
#         Filesystem uses "xz" compression. This is not supported
#       因为最终 .config 只开了 CONFIG_SQUASHFS_ZLIB，没开 CONFIG_SQUASHFS_XZ
#       （CONFIG_XZ_DEC=y 本来就在核里）。
# 本脚本：拉 6.6.54 内核树 + 打 9 个补丁 + 恢复最终瘦身 .config
#       + 打开 CONFIG_SQUASHFS_XZ=y + 编译 Image
#       + 对 Image 打 text_offset=0x280000 补丁（U-Boot booti_setup 需要）
#
# 用法（在 Ubuntu 22.04 里）：
#   tar xzf mea02_build_pack.tar.gz
#   cd mea02_build_pack
#   bash build.sh 2>&1 | tee build.log
#
# 产物：~/mea02-build/out/Image-6.6-squashfs-xz-toff.bin
#       （完成后把该文件拷回 Windows 的 .\for_vm\ 即可）
# 依赖：能上网；apt 安装 build-essential flex bison bc libssl-dev libelf-dev
#       libncurses-dev git curl xz-utils python3 gcc-aarch64-linux-gnu
# ============================================================================
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
BASE="$HOME/mea02-build"
JOBS="${JOBS:-$(nproc)}"
say() { echo "[$(date '+%H:%M:%S')] $*"; }
die() { echo "[ERROR] $*" >&2; exit 1; }

# ---- 0. 依赖 ----------------------------------------------------------------
need_install=""
for t in make gcc flex bison bc git curl tar xz python3 aarch64-linux-gnu-gcc; do
  command -v "$t" >/dev/null 2>&1 || need_install="$need_install $t"
done
# libssl / libelf 头文件也要有
[ -f /usr/include/openssl/ssl.h ] || need_install="$need_install libssl-dev"
if [ -n "$need_install" ]; then
  say "apt 安装依赖（需要 sudo 密码时请输入）：$need_install"
  sudo apt-get update
  sudo apt-get install -y build-essential flex bison bc libssl-dev libelf-dev libncurses-dev \
    git curl ca-certificates xz-utils python3 gcc-aarch64-linux-gnu device-tree-compiler
fi
command -v aarch64-linux-gnu-gcc >/dev/null 2>&1 || die "缺 aarch64-linux-gnu-gcc"
say "编译器: $(aarch64-linux-gnu-gcc --version | head -1)"

mkdir -p "$BASE" "$BASE/out"
cd "$BASE"

# ---- 1. 拉 6.6.54 内核树 (XpressReal/linux @ be79582cb，约 200MB) ------------
if [ ! -f kernel/Makefile ]; then
  if [ ! -f linux.tar.gz ] || ! tar tzf linux.tar.gz >/dev/null 2>&1; then
    rm -f linux.tar.gz
    say "下载内核源码 tarball (约 200MB，2~5 分钟)..."
    curl -fL --retry 3 --retry-delay 5 -o linux.tar.gz \
      https://codeload.github.com/XpressReal/linux/tar.gz/be79582cb || die "内核下载失败"
  fi
  tar tzf linux.tar.gz >/dev/null 2>&1 || die "linux.tar.gz 不完整"
  say "解压..."
  rm -rf kernel && mkdir kernel
  tar xzf linux.tar.gz -C kernel --strip-components=1
  [ -f kernel/Makefile ] || die "解压后缺 Makefile"
fi
say "内核树就位: $BASE/kernel"

# ---- 2. 打 9 个板级补丁（0000..0008；0005/0006 已知重叠，冲突忽略） ----------
say "应用板级补丁..."
shopt -s nullglob
for p in "$HERE"/patches/000*.patch; do
  n="$(basename "$p")"
  if patch -d kernel -p1 --dry-run --forward --silent --no-backup-if-mismatch < "$p" >/dev/null 2>&1; then
    patch -d kernel -p1 --forward --silent --no-backup-if-mismatch < "$p"
    say "  [apply ] $n"
  elif patch -d kernel -p1 --dry-run --reverse --silent --no-backup-if-mismatch < "$p" >/dev/null 2>&1; then
    say "  [skip  ] $n (已应用)"
  else
    case "$n" in
      0005-*|0006-*) say "  [ignore] $n (0005/0006 重叠，按原流程忽略)" ;;
      *) die "补丁应用失败: $n" ;;
    esac
  fi
done
shopt -u nullglob

# ---- 3. 恢复最终瘦身 .config，并打开 SQUASHFS_XZ -----------------------------
cp "$HERE/kernel.config" kernel/.config
python3 - <<'PY'
import re
p = "kernel/.config"
s = open(p, encoding="utf-8", errors="replace").read()
# 1) 打开 squashfs xz
s2, n = re.subn(r"(?m)^# CONFIG_SQUASHFS_XZ is not set$", "CONFIG_SQUASHFS_XZ=y", s)
assert n == 1, f"SQUASHFS_XZ line not found exactly once (n={n})"
# 2) 固定 LOCALVERSION，使 uname -r 仍为 6.6.54-gbe79582cba58-dirty
s2, n = re.subn(r'(?m)^CONFIG_LOCALVERSION=""$', 'CONFIG_LOCALVERSION="-gbe79582cba58-dirty"', s2)
assert n == 1, f"LOCALVERSION line not found exactly once (n={n})"
open(p, "w", encoding="utf-8").write(s2)
print("  config patched: CONFIG_SQUASHFS_XZ=y, LOCALVERSION=-gbe79582cba58-dirty")
PY
say "olddefconfig..."
make -s -C kernel ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig

say "关键配置核对:"
for k in CONFIG_SQUASHFS CONFIG_SQUASHFS_ZLIB CONFIG_SQUASHFS_XZ CONFIG_XZ_DEC \
         CONFIG_BTRFS_FS CONFIG_EXT4_FS CONFIG_OVERLAY_FS CONFIG_SERIAL_8250_DW \
         CONFIG_MMC_RTK_EMMC CONFIG_AHCI_RTK CONFIG_R8169SOC CONFIG_PCI; do
  v="$(grep -E "^$k=" kernel/.config || true)"
  [ -n "$v" ] || die "关键配置缺失: $k"
  echo "  $v"
done

# ---- 4. 编译 Image -----------------------------------------------------------
LOG="$BASE/build_$(date +%Y%m%d_%H%M%S).log"
say "开始编译 Image (-j$JOBS)，日志 $LOG ..."
if ! make -C kernel ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -j"$JOBS" Image >"$LOG" 2>&1; then
  echo "---- 编译报错尾部 ----"; tail -30 "$LOG"; die "make Image 失败"
fi
say "编译完成: $(date '+%H:%M:%S')，kernelrelease=$(make -s -C kernel ARCH=arm64 kernelrelease | tail -1)"

# ---- 5. 拷贝 + text_offset=0x280000 + 自检 ----------------------------------
OUT_RAW="$BASE/out/Image-6.6-squashfs-xz"
OUT_BIN="$BASE/out/Image-6.6-squashfs-xz-toff.bin"
cp kernel/arch/arm64/boot/Image "$OUT_RAW"
cp "$OUT_RAW" "$OUT_BIN"
python3 - "$OUT_BIN" <<'PY'
import struct, sys, hashlib
p = sys.argv[1]
b = bytearray(open(p, "rb").read())
magic = struct.unpack_from("<I", b, 0x38)[0]
assert magic == 0x644D5241, f"not ARM64 Image magic={magic:08x}"
code0 = struct.unpack_from("<I", b, 0)[0]
code1 = struct.unpack_from("<I", b, 4)[0]
toff, isize = struct.unpack_from("<QQ", b, 8)
print("orig header: code0=%08x code1=%08x text_offset=0x%x image_size=0x%x file=%d" % (code0, code1, toff, isize, len(b)))
struct.pack_into("<Q", b, 8, 0x280000)
open(p, "wb").write(b)
print("patched text_offset=0x280000 -> U-Boot dst/ep=0x280000, end=0x%x" % (0x280000 + isize))
print("sha256:", hashlib.sha256(b).hexdigest())
if len(b) > 0xFFFFFF:
    print("!!!! 警告: 文件 %d 字节 > 0xFFFFFF (16MB-1) 固件表单条目上限，需要进一步瘦身 !!!!" % len(b))
PY

echo
say "===== 全部完成 ====="
ls -l "$OUT_RAW" "$OUT_BIN"
echo "请把 $OUT_BIN 拷回 Windows 的 .\\for_vm\\ 目录（VMware 共享文件夹 / 拖拽 / scp 均可）。"
