# 飞牛 fnOS 在 RTD1296PB 上的移植（ETSME ME-A02 / GAIAL-ARM1）

一份完整的、可复现的 ARM 单板机移植记录：把飞牛 fnOS（原本只支持 x86）移植到 **Realtek RTD1296PB** 平台上，从 U-Boot 引导链分析、内核移植、设备树适配，到 Debian rootfs 启动、存储空间创建与系统加固。

![license](https://img.shields.io/badge/license-MIT-green.svg)
![arch](https://img.shields.io/badge/arch-arm64-blue.svg)
![kernel](https://img.shields.io/badge/kernel-6.6.54-orange.svg)

> **重要**：本项目是个人技术研究与学习记录，**不含任何飞牛 fnOS 的专有代码或镜像**，也不含任何编译好的二进制固件。所有 fnOS 组件、rootfs 版权归飞牛公司所有。使用者需自行合法获取相关镜像。本项目仅分享移植思路、设备树、补丁与工具脚本。

## 这是什么

一块 ETSME ME-A02 个人云（RTD1296PB / 4GB RAM / 8GB eMMC / 板载 SATA）从原厂 iStoreOS 成功移植到飞牛 fnOS 的全过程。移植的核心结论是：

- 6.6 内核树（`XpressReal/linux`）已包含 RTD1296 的绝大部分驱动，工作量被压缩成 **一份 DTS + 少量内核补丁 + 一份 config**。
- 网卡是 SoC 内置的 RTL8168（走 `r8169soc` 驱动），**不走 PCIe**；这纠正了最初"网卡挂 PCIe"的误判。
- 一块物理内存坏区（`0x88100000–0x8A100000`，32MiB）曾导致各种随机崩溃，最终用 DTB 的 `reserved-memory` / `ramhole` 预留规避——这是整个移植中最关键、最隐蔽的坑。
- fnOS 默认监听 IPv6，而本内核为精简体积禁用了 `CONFIG_IPV6`，导致面板起不来；通过补丁 nginx 内嵌模板 + systemd override 解决。

## 目标硬件

| 项目 | 规格 |
|---|---|
| 整机 | ETSME ME-A02 / GAIAL-ARM1 个人云 |
| SoC | Realtek RTD1296PB，4× Cortex-A53，arm64 |
| 内存 | 4GB DDR4（**注意坏区，见下**） |
| 存储 | 8GB eMMC（引导链）+ SATA SSD（系统盘） |
| 网卡 | RTL8168g（SoC 内置 GMAC） |
| 串口 | 板载 UART，115200 8N1（进 U-Boot 按 ESC） |

> 同方案理论上适用于任何 RTD1296 平台（如小睿 CM360 等），只需按各自原厂 DTS 调整板级节点。

## 仓库结构

```
.
├── docs/                  移植全过程文档（按阅读顺序编号）
│   ├── 00-technical-overview.md   总览：启动链 / 固件表 / 内存布局 / 关键修复
│   ├── 01-hardware.md             硬件逆向记录
│   ├── 02-port-analysis.md        可行性分析与路线图（核心）
│   ├── 03-dts-differences.md      DTS 差异清单
│   ├── 04-dts-roadmap.md          DTS 适配路线
│   ├── 05-deployment.md           从零部署刷机步骤
│   ├── 06-recovery.md             灾难恢复与排错
│   ├── 07-uboot-direct-flash.md    U-Boot 直刷方案
│   ├── 08-istoreos-restore.md     恢复原厂 iStoreOS
│   └── 09-build-environment.md    编译环境准备
├── kernel/                内核重编包
│   ├── build.sh                   一键：拉 6.6.54 树 → 打补丁 → 编译 → text_offset
│   ├── kernel.config              精简内核配置
│   └── patches/                   9 个板级补丁（eMMC/SMP/WDT/风扇/btrfs/ext4…）
├── dts/                   设备树源码
│   ├── gailal_arm1-original.dts   原厂 DTS（参考基准）
│   ├── rtd1296-mea02.dts          移植用 DTS
│   ├── clk2.dts / clk2_hole.dts   时钟与内存坏区规避版本
├── tools/                 工具脚本
│   ├── serial/                    串口 / U-Boot 交互
│   ├── firmware/                  固件表 / DTB / text_offset / uImage 处理
│   ├── diagnostics/               物理内存坏区检测（memtest3）、哈希比对
│   ├── transfer/                  TFTP / netcat 文件传输
│   ├── fnos-rpc/                  fnOS WebSocket RPC 客户端（加存储空间等）
│   └── rescue/                    救援 initramfs
└── LICENSE / .gitignore
```

## 快速start

### 1. 理解全局
先读 [`docs/00-technical-overview.md`](docs/00-technical-overview.md) 和 [`docs/02-port-analysis.md`](docs/02-port-analysis.md)，搞清启动链与固件表格式——这是后面一切操作的基础。

### 2. 准备编译环境
按 [`docs/09-build-environment.md`](docs/09-build-environment.md) 准备一台 Ubuntu 22.04（物理机或虚拟机），安装 `gcc-aarch64-linux-gnu` 等交叉编译工具。

### 3. 编译内核
```bash
cd kernel
bash build.sh 2>&1 | tee build.log
```
脚本会自动下载 `XpressReal/linux` @ `be79582cb`（6.6.54）内核树、应用 `patches/` 下 9 个补丁、恢复精简 config、编译 Image，并打上 U-Boot 需要的 `text_offset=0x280000` 补丁。
> ⚠️ 固件表对内核有 **16MiB 硬上限**，产物超过 `0xFFFFFF` 字节需进一步瘦身。

### 4. 生成固件表与 DTB
用 `tools/firmware/` 下的脚本生成固件表、给 DTB 打 `clk_ignore_unused` 和 `ramhole` 补丁。DTB 里的内存坏区预留**不能去掉**：
```dts
ramhole@88000000 {
    reg = <0x88000000 0x02200000>;
    no-map;
};
```

### 5. 刷机与启动
按 [`docs/05-deployment.md`](docs/05-deployment.md) 把内核、DTB、固件表通过 TFTP 写进 eMMC 裸区（DD 偏移见总览文档），把 rootfs 写进 SATA 盘。

## 关键坑（务必一读）

1. **物理内存坏区**：本板 `0x88100000–0x8A100000` 32MiB 不可写。用 `tools/diagnostics/memtest3.c` 可复现检测。不加 `ramhole` 会出现 `_compound_head` 崩溃、squashfs 解压失败、init 被杀等各种"玄学"问题。
2. **内核 16MiB 上限**：固件表表项只留 24bit 大小字段，内核超过 16MiB 无法刷入。
3. **text_offset**：ARM64 Image 头 `text_offset` 需改为 `0x280000`，否则 U-Boot `booti` 的 memmove 会覆盖自身。
4. **IPv6 / nginx**：精简内核禁用了 IPv6，而 fnOS nginx 模板写死 `listen [::]:5666`。需补丁 nginx 内嵌模板 + systemd override，并注意 fnOS 的自愈机制会还原改动。
5. **不要点系统更新**：这是 ARM 移植版，官方更新包面向 x86，会覆盖补丁导致无法启动。建议 `mask` 掉更新服务并屏蔽更新域名。
6. **PCIe / WiFi 未启用**：受内核体积与风险所限，本版未开 `CONFIG_PCIE_RTD`，故 RTL8822CE WiFi 不可用。原厂 DTS 里 PCIe 节点是完整的，后续可在此基础上启用。

## 关于二进制文件

本仓库**有意不包含**任何编译好的内核 Image、DTB 二进制、fnOS rootfs（`p2.img`）、整盘备份镜像（`.img.zst`/`.img.gz`）或配置/数据库备份——原因有二：

1. **版权**：fnOS 是闭源商业软件，其 rootfs/组件不宜再分发。
2. **体积**：整盘镜像达数 GB，超出 GitHub 单文件 100MB 限制。

文档（`docs/05-deployment.md`、`docs/06-recovery.md`）中提到的镜像文件名，是移植过程中的原始记录，**你需要按 `kernel/build.sh` 自行编译内核、并合法获取 fnOS 原始 rootfs** 来替换这些步骤。

## 致谢

- 参考项目 `xiaoabiao/CM360-RTD1296-fnnas`（MIT），提供了 RTD1296 跑通 fnOS 的关键思路。
- 内核基线 `XpressReal/linux`。
- 飞牛 fnOS 团队。

## 许可

本项目自身的代码与文档采用 [MIT License](LICENSE)。第三方组件（Linux 内核、U-Boot、fnOS）各遵循其原始许可。
