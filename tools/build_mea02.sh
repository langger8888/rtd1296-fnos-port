#!/bin/bash
# =====================================================================
# build_mea02.sh —— 在 Ubuntu 22.04 虚拟机里编译 ME-A02 的内核 + DTB
#
# 策略：clone CM360 仓库当脚手架（脚本 + 9 个补丁现成），
#       把 ME-A02 的 DTS 放进 boards/rtd1296-mea02/，
#       用 local.conf 改板名，调用其验证过的脚本完成：
#         setup-deps.sh  → 拉 6.6.54 内核树 + 打补丁
#         build-kernel.sh → arm64 defconfig + Realtek 符号叠加 + 编译
#
# 用法：bash build_mea02.sh        （在 VM 的 ~ 目录跑）
# 产出：~/cm360/build/{Image, rtd1296-mea02.dtb, ...}
# =====================================================================
set -e

REPO_DIR="$HOME/cm360-fnos"
BOARD="rtd1296-mea02"
DTS_SRC="$HOME/mea02-dts-stash/rtd1296-mea02.dts"   # DTS 暂存仓库外，避免污染 clone 目录

say() { echo "[$(date '+%H:%M:%S')] $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

say "===== ME-A02 内核编译开始 ====="

# ---- 0. 依赖复核 ------------------------------------------------------
for t in git make flex bison bc gcc-aarch64-linux-gnu dtc; do
  case "$t" in
    gcc-aarch64-linux-gnu) command -v aarch64-linux-gnu-gcc >/dev/null 2>&1 || die "缺 $t" ;;
    *) command -v "$t" >/dev/null 2>&1 || die "缺 $t" ;;
  esac
done
say "依赖 OK；内核源码树将由 setup-deps.sh 拉取（约 200MB）"

# ---- 1. clone CM360 脚手架 --------------------------------------------
if [ -d "$REPO_DIR" ] && [ ! -d "$REPO_DIR/.git" ]; then
  say "清理残留的非 git 目录 $REPO_DIR"
  rm -rf "$REPO_DIR"
fi
if [ ! -d "$REPO_DIR/.git" ]; then
  say "clone CM360-RTD1296-fnnas 脚手架..."
  git clone --depth 1 https://github.com/xiaoabiao/CM360-RTD1296-fnnas.git "$REPO_DIR" \
    || die "clone 失败，检查网络"
else
  say "脚手架已存在，跳过 clone"
fi
cd "$REPO_DIR"

# ---- 2. 放 ME-A02 的板级 DTS ------------------------------------------
[ -f "$DTS_SRC" ] || die "找不到 ME-A02 DTS: $DTS_SRC（先从 Windows 传进来）"
mkdir -p "boards/$BOARD"
cp "$DTS_SRC" "boards/$BOARD/$BOARD.dts"
say "DTS 已放入 boards/$BOARD/ ($(wc -l < "boards/$BOARD/$BOARD.dts") 行)"

# ---- 3. 改脚本硬编码的 DTS/DTB 名 + local.conf ------------------------
# build-kernel.sh 里 DTB_NAME=rtd1296-cm360.dtb 是硬赋值（覆盖 local.conf），
# 且第 1 步 cp 的 DTS 名也写死。直接 sed 替换为 mea02。
BK="scripts/build-kernel.sh"
[ -f "$BK" ] || die "找不到 $BK（项目结构变了？）"
sed -i 's/rtd1296-cm360\.dts/rtd1296-mea02.dts/g; s/rtd1296-cm360\.dtb/rtd1296-mea02.dtb/g' "$BK"
say "build-kernel.sh 的 DTS/DTB 名已替换为 mea02"

cat > local.conf <<'EOF'
BOARD=rtd1296-mea02
JOBS=3
EOF
say "local.conf 已写入（BOARD=$BOARD, JOBS=3）"

# ---- 4. 拉内核树（codeload tarball，绕开 git clone）+ 打补丁 -----------
KDIR="$REPO_DIR/build/kernel"
# setup-deps.sh 用 git clone --filter=blob:none，国内网络会 RPC 408 断流；
# 改用 codeload 下载 commit 快照（纯 HTTP，实测稳定 2MB/s），patch 脚本不依赖 git。
if [ ! -f "$KDIR/Makefile" ]; then
  if [ -f /tmp/linux-test.tar.gz ]; then
    # 复用诊断时下载的文件（若完整）
    if tar tzf /tmp/linux-test.tar.gz >/dev/null 2>&1; then
      say "复用已下载的 tarball"
      cp /tmp/linux-test.tar.gz /tmp/kernel-mea02.tar.gz
    else
      rm -f /tmp/linux-test.tar.gz
    fi
  fi
  if [ ! -f /tmp/kernel-mea02.tar.gz ]; then
    say "从 codeload 下载 6.6.54 内核树（约 200MB，2-4 分钟）..."
    curl -sSL --retry 3 -o /tmp/kernel-mea02.tar.gz \
      https://codeload.github.com/XpressReal/linux/tar.gz/be79582cb \
      || die "codeload 下载失败"
  fi
  say "校验并解压内核树..."
  tar tzf /tmp/kernel-mea02.tar.gz >/dev/null 2>&1 || die "tarball 不完整"
  mkdir -p "$KDIR"
  tar xzf /tmp/kernel-mea02.tar.gz -C "$KDIR" --strip-components=1 \
    || die "解压失败"
  say "内核树就位: $(make -s -C "$KDIR" ARCH=arm64 kernelrelease 2>/dev/null | tail -1)"
else
  say "内核树已存在，跳过下载"
fi

# 打补丁（0005/0006 冲突是已知历史遗留，忽略之）
say "应用 9 个内核补丁（PATCH_IGNORE_FAIL=1 处理 fan 冲突）..."
PATCH_IGNORE_FAIL=1 ./scripts/apply-kernel-patches.sh || die "补丁应用失败"

# ---- 5. 编译 -----------------------------------------------------------
# build-kernel.sh 会从 boards/$BOARD/ 拷 DTS，用 defconfig + Realtek 符号编译
say "编译 Image + DTB（首次约 10-20 分钟，后续增量几分钟）..."
./scripts/build-kernel.sh 2>&1 | tee build_mea02.log || die "编译失败，看 build_mea02.log"

# ---- 6. 产出核对 --------------------------------------------------------
echo
say "===== 编译完成，产物 ====="
ls -lh build/ | head -30
KREL=$(make -s -C "$REPO_DIR/build/kernel" ARCH=arm64 kernelrelease 2>/dev/null | tail -1)
say "内核版本串: $KREL"
say "Image:      $(ls -lh build/Image* 2>/dev/null | head -1)"
say "DTB:        $(ls -lh build/rtd1296-mea02.dtb 2>/dev/null)"
say ""
say "下一步：把 Image + dtb 通过 TFTP 传到板子上验证（先只测启动+网卡，不动 rootfs）"
