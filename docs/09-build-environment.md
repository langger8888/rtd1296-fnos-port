# 飞牛移植 · 编译虚拟机准备

> 用途：编译 RTD1296 6.6 内核 + DTS（交叉编译 arm64）
> 日期：2026-12-16

---

## 一、选哪个镜像

**推荐：Ubuntu 22.04.5 LTS（Desktop amd64）**

为什么不选更新的 24.04：

| 考量 | 22.04.5 | 24.04.5 |
|---|---|---|
| 交叉工具链 `gcc-aarch64-linux-gnu` | GCC 11，编译 6.6 内核成熟稳定 | GCC 13/14，编老内核偶有 warning-as-error 坑 |
| Python | 3.10，老构建脚本通吃 | 3.12，去掉 distutils，部分 OpenWrt/飞牛脚本会炸 |
| 资料/踩坑 | 最多，报错好搜 | 相对少 |
| 支持周期 | LTS，到 2032（ESM） | LTS，到 2034 |

编译内核这活儿，**稳定压倒最新**。22.04 是踩坑最少的选择。

如果你更想要轻量、纯命令行，可用 `ubuntu-22.04.5-live-server-amd64.iso`（2.0G），但桌面版开终端/看文件更省事，体积 4.4G，建议直接桌面版。

---

## 二、下载（任选一个源，国内优先）

镜像目录（浏览器打开挑文件）：
- 清华：`https://mirrors.tuna.tsinghua.edu.cn/ubuntu-releases/22.04/`
- 中科大：`https://mirrors.ustc.edu.cn/ubuntu-releases/22.04/`
- 阿里云：`https://mirrors.aliyun.com/ubuntu-releases/22.04/`
- 官方：`https://releases.ubuntu.com/22.04/`

直链（desktop amd64，4.4G）：

```
https://mirrors.tuna.tsinghua.edu.cn/ubuntu-releases/22.04/ubuntu-22.04.5-desktop-amd64.iso
https://mirrors.ustc.edu.cn/ubuntu-releases/22.04/ubuntu-22.04.5-desktop-amd64.iso
https://mirrors.aliyun.com/ubuntu-releases/22.04/ubuntu-22.04.5-desktop-amd64.iso
```

> 路径用 `22.04/` 而非 `22.04.5/`——前者是稳定目录，永远指向最新 point release，不会失效。

下载后校验（可选但建议）：

```bash
# 在同目录执行，对照 SHA256SUMS 文件里 desktop-amd64.iso 那一行
sha256sum ubuntu-22.04.5-desktop-amd64.iso
```

---

## 三、虚拟机配置（VirtualBox / VMware 通用）

| 项 | 建议 | 说明 |
|---|---|---|
| CPU | **4 核** | 编译用 `make -j4` |
| 内存 | **8 GB**（最低 4 GB） | 交叉编译内核 + 后面编 fnOS rootfs，4G 勉强 |
| 磁盘 | **80 GB**（最低 60 GB） | 内核树 ~2G、git 历史、编译产物、rootfs |
| 网络 | NAT 即可 | 装包要联网；不需要被外部访问 |
| 显卡/显存 | 默认 | 不必折腾 |
| 安装方式 | 最小安装，别装办公软件 | 干干净净的编译机 |

装完系统后**先别急着配环境**——告诉我装好了，我把编译脚本和依赖命令一起给你（或我直接指导你在里面跑）。

---

## 四、装好后要装的东西（备用，等我确认后再跑）

```bash
sudo apt update
sudo apt install -y \
  build-essential flex bison libssl-dev libncurses-dev bc \
  git device-tree-compiler \
  gcc-aarch64-linux-gnu qemu-user-static \
  libelf-dev libdw-dev rsync curl wget
```

交叉编译关键环境变量（后面编译命令会用到）：

```bash
export ARCH=arm64
export CROSS_COMPILE=aarch64-linux-gnu-
```

---

## 五、整体流程回顾

1. ✅ 完整备份 + 恢复手册（已有，兜底）
2. ✅ DTS 第一版 `fnos_port/rtd1296-mea02.dts`（静态检查通过）
3. ⏳ **你：装 Ubuntu 22.04 虚拟机**（当前步骤）
4. 我：指导在虚拟机里拉内核树 + 打 6 个补丁 + 叠加 config + 编译 Image/DTB
5. 编译通过后，问你是否上板刷备用启动位验证（有备份兜底，可回退）

全程不碰板子，直到编译通过并征得你同意。
