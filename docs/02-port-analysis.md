# ETSME ME-A02 移植飞牛 fnOS — 可行性分析与路线图

> 分析日期：2026-12-16
> 参考项目：`xiaoabiao/CM360-RTD1296-fnnas`（小睿 CM360，RTD1296 2G，已跑通 fnOS 1.2.0302 + Linux 6.6.54）
> 基线内核树：`XpressReal/linux` @ `be79582cb`（6.6.54，Realtek 全家桶驱动树）
> 本板：ETSME ME-A02 / GAIAL-ARM1，RTD1296PB，**4GB DDR4**，8GB eMMC，RTL8168 网卡 + RTL8822CE WiFi

## 一、核心结论

**可以移植，且工作量比预想小。** CM360 项目把"移植几万行驱动"压缩成了"写一份 DTS + 少量补丁 + 一份 config"，因为 6.6 树里 129x 的驱动齐全、只是板级 DTS 空。我们要做的是**照着 CM360 的作业，为 ME-A02 写第二份 DTS**。

**最大认知修正**：网卡不走 PCIe。之前根据启动日志 `r8169 98016000.gmac` 推断"网卡挂 PCIe slot1"，经 DTS 逐字段比对，**你的 GMAC 与 CM360 是同一个 SoC 内置 RTL8168 IP 核**，驱动 `r8169soc.c`（config `R8169SOC`），不走 PCIe。真正需要 PCIe 的只有 WiFi（RTL8822CE）。

## 二、硬件逐项对比（ME-A02 vs CM360）

| 子系统 | ME-A02（本板） | CM360（已跑通） | 可复用性 |
|---|---|---|---|
| SoC | RTD1296PB | RTD1296 | 同系列 ✅ |
| 内存 | **4GB DDR4**（mem=3879M） | 2GB DDR4 | 需改 DDR 参数/DTS memory 节点 ⚠️ |
| eMMC | 8GTF4R 7.28G HS200 | 8GTF4 7.28G HS200 | 同款，直接复用 ✅ |
| **网卡** | gmac@98016000 `Realtek,r8168`，reg 98016000+98007000，IRQ SPI22，mac-ver 0x2a，output-mode=0 | gmac@98016000 `realtek,rtd129x-r8169soc`，reg 完全相同，IRQ 相同，mac-ver 0x2a，不给 output-mode（默认内嵌PHY） | **同 IP 核，照抄即可** ✅ |
| SATA | ahci@9803F000 双口，phy@9803FF60 | sata@9803F000 双口 | 控制器相同；**盘位供电 GPIO 需按本板原厂 DTB 查** ⚠️ |
| PCIe | pcie@9804E000 slot1（status=okay，含完整 PHY 参数）；pcie2@9803B000 slot2 | **未启用**（CONFIG_PCIE_RTD not set） | 本板独有新工作 ⚠️ |
| WiFi | RTL8822CE（挂 PCIe） | 无 | 本板独有新工作 ⚠️ |
| USB | DWC3 DRD/host + ehci/ohci | 3 口 USB 已跑通（usb-manager + port0/1/2） | 拓扑不同，参考 CM360 方法补节点 ⚠️ |
| 串口 | UART0 115200 | UART0 115200（进系统后 57600） | ✅ |
| 低区 | hwsetting@blk#0x100 + etsec 校验 | 同样 hwsetting@0x100，无 etsec 说明 | 需保留本板引导链，不套 CM360 低区 ⚠️ |

## 三、内核侧盘点（6.6.54 树）

已确认存在的驱动/配置：

| 需求 | CONFIG | 状态 | 说明 |
|---|---|---|---|
| SoC 网卡 | `CONFIG_R8169SOC` | 树里有（CM360 已用） | 驱动 `r8169soc.c`，依赖 ARCH_REALTEK |
| PCIe 主机控制器 | `CONFIG_PCIE_RTD` | **树里有 `pcie-rtd.c`（CM360 没开）** | 本板 WiFi 需要，届时要开 |
| eMMC | `MMC_RTK_EMMC` + 补丁 0001/0002 | CM360 已验证 | 一次点亮 HS200 |
| SMP 四核 | 补丁 0003 | 必需 | spin-table 寄存器必须用 ioremap+32位写 |
| reboot | 补丁 0004 | 必需 | 给 wdt 加 .restart |
| RAID/LVM | MD_RAID0/1/10、DM_* | CM360 config 已有 | fnOS 建存储空间必需 |
| 文件系统 | BTRFS/XFS/F2FS/NTFS3/CIFS/NFSD | CM360 config 已有 | 存储池必需 |

.fnOS 私有 ABI：`trim-compat` 用户态兼容层，CM360 已开源，可直接复用。

## 四、工作量拆解（按依赖顺序）

### 阶段 1：纸面准备（不碰板子，现已完成大半）
- [x] 提取本板原厂 DTS（`gailal_arm1.dts`，2187 行）
- [x] 拿到 CM360 DTS + 内核 config + 6 个补丁 + 方法论文档
- [x] 逐字段比对网卡/eMMC/SATA/PCIe/USB，确认差异点
- [ ] 以 CM360 DTS 为骨架，写 `rtd1296-mea02.dts`（改内存 4G、网卡照抄、SATA 供电 GPIO、USB 拓扑）

### 阶段 2：本地编译（不碰板子）
- [ ] 拉 XpressReal/linux @ be79582cb，打 6 个补丁
- [ ] 基于 CM360 config 叠加本板选项（开 PCIE_RTD、R8169SOC）
- [ ] 编译 Image + DTB，本地验证编译通过

### 阶段 3：安全上板验证（此刻有完整备份兜底）
- [ ] 用现有 iStoreOS 的 uboot/TFTP 路径，把新 Image+DTB 刷到**备用启动位**或先只测 DTB（保留现有内核可回退）
- [ ] 验证：串口起内核 → 四核起来 → eMMC 识别 → **网卡 ping 通**（这一步最关键，验证网卡复用判断）
- [ ] 验证 PCIe 枚举出 RTL8822CE

### 阶段 4：fnOS 落地
- [ ] 下载官方 ARM 镜像（fnnas.com/download-arm）
- [ ] 替换 rootfs（btrfs 子卷方案，保留回滚子卷）
- [ ] 部署 trim-compat 兼容层 + deploy-modmeta.sh
- [ ] 面板/存储空间/Docker/SMART 逐项验收

## 五、风险清单与回退点

| 风险 | 等级 | 回退方式 |
|---|---|---|
| 刷内核/DTB 后起不来 | 中 | 有整盘备份；uboot TFTP 写回引导三件套（`backups/恢复手册.md` 场景A） |
| 网卡不通 | 中 | 照 CM360 网卡节点调 output-mode/时钟；大不了回 iStoreOS |
| PCIe/WiFi 点不亮 | 中高 | 可先放弃 WiFi，用有线；不影响 fnOS 主体 |
| fnOS 私有 ABI 问题 | 低 | trim-compat 已开源验证 |
| 低区被抹（hwsetting） | 高 | 严禁手抹；真发生用 Mask ROM 整盘刷回（场景C） |

**回退保障**：`backups/` 下有完整整盘镜像 + 引导三件套 + 恢复手册，已交叉验证引导区 sha256 逐字节一致。

## 六、阶段 1 进展（2026-12-16 19:04）

**已完成**：`fnos_port/rtd1296-mea02.dts`（17KB，第一版）— 以 CM360 DTS 为骨架，逐节点对照本板原厂 DTS 改写。

已实例化的节点：osc27m/memory(3段4G)/cpus/spin-table、uart0、wdt、cc+ic 时钟、iso+misc 的 irq-mux 与 GPIO、**GMAC(网卡)**、**eMMC**、**SATA 双口**、chip-info、pinctrl。

**逐项核对的关键差异**：
- 内存：3 段布局（0x0+0x98000000 / 0x98200000+0x66e00000 / 0xff800000+0x7f0000）= 3.99GiB，避开 SoC MMIO 区
- SATA port0 供电 = misc_gpio 56（0x45/0x38）；**port1 = iso_gpio 15**（0x31/0x0f）——与 CM360 的 misc_gpio19 不同，本板是 Realtek 官方接法，按原厂 DTB
- GMAC 寄存器/IRQ/版本与 CM360 逐字段相同 → 直接复用 r8169soc 节点
- PCIe slot1 原厂 status=okay，带完整 phys_a/phys_b PHY 数据 → 文档里留了金坐标，本版先不开

**验证状态**：
- ✅ 静态检查：大括号配对、19 个 label 引用全部有定义、无缺分号
- ⚠️ 完整 dtc 编译：未完成——本机 Windows 无法 checkout 内核树（Linux 大小写冲突文件 aux.c/AUX.c），WSL 被安全策略拦截。依赖头文件已下到 `fnos_port/ref/inc/`，待有 Linux 环境时编译
- DTS 基于 CM360 已实机验证的模板改写，结构可靠性高

**参考文件**（`fnos_port/ref/`）：
- `rtd1296-cm360.dts`（1350 行，CM360 完整板级 DTS）
- `cm360-kernel.config`（8735 行）
- `inc/`（rtd1296.dtsi / rtd129x.dtsi / dt-bindings 头文件）

## 七、阶段 2 完成：内核编译成功（2026-12-16 20:54）

Linux 编译环境（VM Ubuntu 22.04.5）已就绪，内核树 + 9 补丁 + config 叠加 + 编译全部跑通。

**产物**（已拉回本地 `fnos_port/out/`）：
| 文件 | 大小 | 格式 | sha256 |
|---|---|---|---|
| `Image-6.6-nostub` | 42,065,928 (41M) | **纯裸 Image**（推荐上板用） | `9a7c39d962de13bff841dd38512da204aca00aaf921cb72e23bbba3120e4ba33` |
| `Image-6.6` | 43,303,424 (43M) | EFI stub PE 头（备选，A02 bootr 可能不吃） | `cb6061439a098f81c2db2dcad0ea055f4887f4e18897424322eb8bfab40bca53` |
| `rtd1296-mea02.dtb` | 7,648 | DTB | `86cb580fcc3eb4267f636b82...` |
| `rtd1296-mea02.dtb.roundtrip.dts` | 9,669 | 反编译校验用 | — |

内核版本：`6.6.54-gbe79582cba58-dirty`（aarch64-linux-gnu-gcc 11.4.0）

**DTB 编译校验通过**：dtc 无错误；反编译硬断言全过（GMAC 节点 realtek,rtd129x-r8169soc / eMMC / SATA 双端口 / 4 时钟 4 复位 / uart0 clocks+中断 / 三段式内存）；仅 4 个无害 unit-address 警告（CM360 原版也有）。这是 Windows 上做不到的关键验证，现已完成。

### ★ 引导链关键发现（上板前必须理解）

**CM360 与 ME-A02 的引导方式根本不同，不能照抄部署步骤：**
- **CM360**：标准 U-Boot 2015.07，从 eMMC p1 的 **ext4 分区**读 `Image-6.6.uimage`（legacy uImage，load=0x03000000）+ `bootm` 启动；必须套 uImage 壳（脚本 `make-uimage.py`）
- **ME-A02**：`bootcmd=bootr`（Realtek 私有命令），从固件表 type=0x02 条目（blk 0x300 → eMMC 0x3000000）读**纯裸 Image**，加载到 `kernel_loadaddr=0x03000000`；DTB 从 0x2100000 加载；TEE→LK→kernel 链
- 证据：当前能启动的内核头 `00003114 00000000...`（ARM64 跳转指令，`00003114` 小端=`b +0xc4000`），无 uImage magic；备份镜像在 0x3000000 与 0xb35000 两处均为此裸 Image

**因此新内核必须是纯裸 Image**——这就是额外编译 `Image-6.6-nostub` 的原因：
- 默认 arm64 defconfig 带 `CONFIG_EFI=y` → `select EFI_STUB` → Image 开头是 MZ/PE 头（`4d5a40fa...`），入口 0x2040000，`code0` 不是有效跳转指令 → bootr 直接跳会失败
- 关掉 `CONFIG_EFI`（连带 EFI_STUB）后重编，头部 `1f2003d5 27847914`（NOP + 跳转），符合 bootr 期望；[0x38] ARM64 magic 0x644d5241 完好
- 关 EFI 不影响功能：本板是 U-Boot+TEE 引导，不用 UEFI；飞牛 rootfs 也不需要 EFI

### 上板前的待办（尚未做，需用户确认）
1. **安全刷入**：用现有 uboot + TFTP，把 `Image-6.6-nostub` 刷到 eMMC 固件表内核位（0x3000000 区），DTB 刷到 0x2100000；**同步改固件表 sha256**，否则 etsec 校验拒绝
2. 先验：串口看 6.6 内核能否起、网卡 `r8169soc` 是否 probe、SATA 是否认盘
3. rootfs 是阶段 4（fnOS），bootargs 暂不含 root 参数（与 CM360 一致，符合分阶段计划）
4. 回退：`backups/恢复手册.md` 场景 A —— 原内核/DTB/固件表三件套已备份，TFTP 写回即可

**全程有整盘备份兜底。风险集中在引导链适配，不是 DTS 本身（已编译校验通过）。**

---

## 八、上板实测与决定性障碍（2026-12-16 晚）

### 8.1 内存启动验证结果：bootr 劫持，纯内存启动不可行
- TFTP 把裸 Image / uImage + DTB 加载进内存后，`booti` 报 `Wrong Image Format`（uboot 2015.07 只认 legacy uImage/FIT），套上 legacy uImage 头后 `bootm` 能加载，但**接着 `Resetting CPU` 走 Realtek 完整信任链**（BL31→LK→bootr）。
- bootr 从 eMMC 固定偏移重新读内核+DTB，**覆盖内存里 TFTP 传的内容**，最终跑回原 4.9 内核。
- 结论：**A02 无法用标准 bootm/booti 做内存启动**——必须从 eMMC 加载。验证全程 eMMC 未写，原系统完好。

### 8.2 ★ 决定性障碍：固件表 size 字段硬件上限 ≈16MB
逆向 `VERONA__` 表（@0x620000，条目从 0xb0 起每条 0x40）完全破解编码：

- **偏移**：`eMMC偏移 = t[base+0x0c]×0x10000 + t[base+0x0b]×0x100`（例：内核 = 0xb3×0x10000 + 0x50×0x100 = 0xb35000 ✓）
- **size**：`size = t[base+0x14]×0x10000 + t[base+0x13]×0x100`（例：内核 = 0xf0×0x10000 + 0xd0×0x100 = 0xf0d000 ✓）
- **sha256** @ base+0x1a（32字节）
- **checksum** @ 0x08 = `sum(t[0x0c:0x200]) % 65536`

**硬限制**：size 的高位字节 `t[+0x14]` 只有 1 字节（最大 0xff），所以单条目 size 上限 ≈ **16.7MB**。
新内核 **40MB（0x281e008）需要 t[+0x14]=0x281 > 0xff，无法编码**。

启动日志实证 bootloader 严格按固件表读：
```
FW Image to 0x03000000, size=0x00f0d000 → fr 0x00b35000   ← 内核：eMMC 0xb35000, 15.8MB
FW Image to 0x02100000, size=0x0000d000 → fr 0x00630000   ← DTB: eMMC 0x630000, 0xd000
```

### 8.3 eMMC 布局（实测）
| 区域 | 起始 | 大小 | 说明 |
|---|---|---|---|
| 未分区区 | 0 - 121792块 (0-59.5MB) | 59.5MB | 固件表/DTB/内核/其他固件都在此 |
| p1 | 121792块 (59.5MB) | 80MB | ext4 |
| p2 | 449472块 (219.5MB) | 160MB | squashfs /rom |
| p3 | 777152块 (380MB) | 2.5GB | ext4 overlay |
| p4 | 11264000块 (5.5GB) | 977MB | ext4 /mnt/mmc0-4 |

内核从 0xb35000 起，40MB 会延伸到 0x3353000——覆盖 41-58MB 的其他固件（未分区区内），且固件表根本无法表达这个 size。

### 8.4 结论与可选路线
**当前编译的 6.6 内核（40MB）无法通过 A02 的固件表机制刷入。** 三条现实路径：
1. **给内核瘦身到 <16MB**：重建 6.6 内核，裁剪驱动/调试符号/模块，用 gzip/lz4 压缩（`CONFIG_KERNEL_*` + uImage 压缩），目标 <15.8MB。工作量中等，最贴合现有引导链。
2. **改 bootloader/LK 的加载逻辑**：让它从 ext4 分区读大内核（像 CM360 那样 `ext4load` + `bootm`），需改低区 u-boot/env，风险高（低区是砖板雷区）。
3. **放弃 6.6，维持 iStoreOS 4.9**：保守，功能不扩展。

**推荐路线 1**（内核压缩瘦身），需回 VM 重新配置编译。

---

## 九、路线 1 已执行完成：6.6 内核瘦身到 15.15MB（2026-12-16 晚）

### 9.1 结果
基于"arm64 defconfig 全量基线"做**减法**（比重建最小基线安全），五轮编译：

| 轮次 | 主要动作 | =y 数 | Image 大小 |
|---|---|---|---|
| 起点 | 黄金 config（defconfig 全量基线） | 2915 | 41M (42,065,928 B) |
| 1 | 关 DRM/SND/WLAN/BT/KVM/XFS/CIFS/NFS/多余 USB 与 I2C/SPI 控制器 | 2558 | 34.9M |
| 2 | 关 67 个非 Realtek `ARCH_*` 平台（清掉 rk/imx/tegra 时钟表）+ KALLSYMS_ALL | 1724 | 22.3M |
| 3 | 关 KALLSYMS 全符号表、PMIC/MFD regulator、HID/INPUT、NFSD、杂项 PHY/crypto | 1602 | 19.5M |
| 4 | 关 block/SCSI 冗余、非必需 crypto 算法（PCI 主体保留） | 1559 | 18.9M |
| 5 | `-Os` 体积优化 + 关全部调试/追踪/诊断选项 | 1531 | **15.88M (15,884,296 B)** |
| 补 | 恢复无线栈（WLAN=y，CFG80211/MAC80211/RTW88 全 =m） | 1560 | **15,884,296 B（不变）** |

**最终 15,884,296 B ≈ 15.15 MiB**，padding 到 0x100 对齐 = 0xF26100（15,884,544 B），
固件表 size 编码 `[0x12..0x14]=00 61 f2`，高位 0xf2 ≤ 0xff，**可编码**。

### 9.2 关键约束与验证
- **PCI 主体必须保留**：实测关 `CONFIG_PCI` 会连带丢掉 `R8169SOC`（GMAC 网卡），且 PCIe 无线网卡需要它。第四轮加"必需符号守卫"自动拦截并回退。
- **无线栈不占裸 Image 空间**：`CFG80211/MAC80211/RTW88*` 做成 `=m` 模块，驱动 `.ko` 共 7 个已导出到 `fnos_port/out/wlan_modules/`，后续塞进 fnOS rootfs 即可。
- **用户态 ABI 一律保留**：`BINFMT_SCRIPT/MULTIUSER/SYSVIPC/POSIX_TIMERS/COMPAT` 是 Docker/fnOS 强依赖，未裁。
- **fnOS 必需项全程守卫**：btrfs/ext4/overlay/squashfs/zstd/mdadm/eMMC/SATA/GMAC/netfilter/bridge/8250 串口，每轮 olddefconfig 后校验，丢失即中止回退。
- **踩坑**：`olddefconfig` 不带 `CROSS_COMPILE` 会导致编译器能力探测漂移，make 时 `syncconfig` 交互询问 `ARM64_PTR_AUTH_KERNEL (NEW)` 并在无 TTY 时卡死 31 分钟。修复：统一带 `CROSS_COMPILE` 且 `yes "" |` 兜底。

### 9.3 刷写包（已就绪，未执行刷写）
`tftp_root/` 下三件套，checksum/sha256 全部复核通过：

| 文件 | 大小 | 说明 |
|---|---|---|
| `fw_tbl_slim.bin` | 512 B | 新固件表，checksum=0x63db；条目4 size=0xf26100 |
| `Image-6.6-slim.bin` | 15,884,544 B | 裸 ARM64 Image（非 MZ/EFI stub），padding 版 |
| `rtd1296-mea02-slim-padded.dtb` | 53,248 B | 6.6 DTB padding 到 0xd000 |

- 内核 padding sha256：`d8705746...b8b1`；DTB padding sha256：`6b179d05...dc27`
- 内核写 eMMC 0xb35000 ~ 0x1a5b100（未分区区内，未覆盖 41-58MB 其它固件 / rootfs 0xdb78000）
- **下一步**：进 u-boot，用已验证的 TFTP + `rtkemmc write` 流程刷这三件套；真刷前需用户确认。

---

## 十、真刷 eMMC 已执行、启动阻塞、已完整回退（2026-12-16 深夜）

### 10.1 刷写与回读验证（全部通过）
用 `fnos_port/uboot_session.py` 会话式工具，网络 `ipaddr 192.168.1.250 / serverip 192.168.1.100`（不 saveenv），
`rtkemmc write/read dma_addr blk_addr byte_size`，u-boot **有 `cmp` 无 `crc32`**，整块 `cmp.b` 比对即最强回读验证：

| 项 | blk | size | 回读 |
|---|---|---|---|
| 固件表 | 0x3100 | 0x200 | 512 B 一致 |
| 6.6 DTB | 0x3180 | 0xd000 | 53248 B 一致 |
| 6.6 内核 | 0x59a8 | 0xf26100 | 16 批写入后整块 15,884,544 B 一致 |

TFTP 15.9MB 约 1.7~1.8 MiB/s。bootr 正确读到新表（`Kernel: FW Image to 0x03000000, size=0x00f26100 fr 0x00b35000`）。

### 10.2 启动阻塞与取证
重启后串口静默、ping 不通、板子卡死（Watchdog Disabled）。两次失败日志均为 5044 字节且几乎逐字节相同。

- 对照 `serial_log.txt` 正常 4.9 启动，**171-175 行也有** `Wrong Image Format` / `ERROR: can't get kernel image!` / `ClassifyBoot Bonding num = 0x00000001` / `[FW]Bring up hwsetting`；
  `etsme_a02_boot_backup.bin` 内 u-boot 二进制含字符串 `Wrong Image Format for do_booti command`(@0x7ee34)、`ERROR: can't get kernel image!`、`Booting using the fdt blob at %#08lx`(@0x848cb)。
  → **这些是启动流程噪音（booti 首次尝试必失败），不是错误**。
- 真正差异：正常启动随后有 `## Flattened Device Tree blob at 02100000` → `Booting using the fdt blob at 0x2100000` → Linux 4.9，两次失败都没有。
- 固件表逐字节比对：除 DTB/内核 sha 与内核 size 两字节外**无任何其它字段改动**，排除固件表问题。
- **新根因假设**：Realtek bootr 按自家 4.9 内核约定跳 `0x30000000 + 0x280000 = 0x30280000`（原厂 Image 头 text_offset=0x280000，该偏移处确有代码）；6.6 Image `text_offset=0`、入口在 0x30000000，跳错地址 → 静默死机。把 6.6 头 code0 从 `nop` 改成 `b`（`Image-6.6-slim-compat.bin`，只改 8 字节）实测**无效**，佐证入口不是靠 code0 识别。
- 下一轮方向：逆向 bootr 的入口地址计算逻辑（用 `etsme_a02_boot_backup.bin` 反汇编），或构造 uImage / 前置 stub 镜像满足入口约定。

### 10.3 完整回退（已验证）
按用户选择执行一键回退，32 条命令逐项 `cmp.b` 全通过：原厂固件表 `fw_tbl_new.bin`(checksum 0x65c4)、原 DTB(0xd000)、4.9 内核(0xf0d000)，
并从 7.3GB 整盘备份中提取 0x1a42000 处 0x19100 字节原始尾部（全 0）写回，消除 6.6 内核多写的 100KB 残留。

重启验证：**Linux 4.9.282+ (OpenWrt GCC 7.5.0) 正常启动**，squashfs 根、ext4 overlay、sda1、SATA SSD、r8169 link up 全部正常；`192.168.1.101` ping 通、SSH 22 可达。板子完全恢复 iStoreOS 原状态。

产物：`fnos_port/out/{restore_orig,flash_compat,boot_verify,boot_verify_compat,boot_verify_round1}.log`、
`fnos_port/cmd_{net,flash_compat,restore_orig}.txt`、`tftp_root/restore_*`（回退包常驻，随时可用）。

---

## 十一、根因定位（2026-12-17 上午，笔记本离线分析）

### 11.1 结论：不是 bootr 的问题，是 U-Boot `booti_setup()` 的 `text_offset`
从源码 `jjm2473/rtd129x-uboot`（rtk-2015.07，同一代码基线）交叉核对，并用 capstone 反汇编 `etsme_a02_boot_backup.bin` 内的 U-Boot（文件偏移 0x20e00 ↔ 链接地址 0x20000，delta 0xe00，大小 0x7b760）验证：

- `common/cmd_bootm.c` `do_booti` → `booti_setup()`（反汇编 0x2b394→inline 0x2b420–0x2b4f4）核心逻辑：
  ```c
  dst = gd->bd->bi_dram[0].start + le32_to_cpu(ih->text_offset);
  if (images->ep != dst) {
      src = (void *)images->ep; images->ep = dst;
      memmove((void *)dst, src, le32_to_cpu(Image_Size));
  }
  ```
- `dram.c` / `board.c`：`bi_dram[0].start = CONFIG_SYS_SDRAM_BASE = 0`。
- 原厂 4.9 内核 Image 头：`code0=0x14310000`、`text_offset=0x280000`、`image_size=0xdfe000`
  → `dst = 0 + 0x280000 = 0x280000`，`memmove(0x280000, 0x3000000, 0xdfe000)`，跳 `ep=0x280000` ✓
- 6.6 瘦身内核 Image 头：`code0=0xd503201f(nop)`、`code1=0x1430f027`、`text_offset=0`、`image_size=0x1070000`
  → `dst = 0 + 0 = 0x0`，`memmove(0x0, 0x3000000, 0x1070000)`
  → **从地址 0 开始覆盖整个 U-Boot（0x20000~0x9b760）、栈与 global_data → 跳 0 → 静默死机/看门狗**。
- 这解释了为什么“改 code0 为 `b` 的兼容版”无效：**根本没走到 `boot_jump_linux()`**，死在 booti_setup 的 memmove。
- 同时确认失败日志里的 `Wrong Image Format for do_booti` / `can't get kernel image!` 是流程噪音（正常 4.9 启动日志同样有）。

### 11.2 修复：只改 Image 头 text_offset（与原生 arm64 协议兼容）
`fnos_port/patch_text_offset.py`：把 `tftp_root/Image-6.6-slim.bin` 偏移 `+0x08` 的 8 字节 `text_offset` 从 `0` 改为 `0x280000`（其余字节零改动），
并同步更新固件表“内核”条目（条目 4）的 sha256、重算固件表 checksum。

理由与安全性：
- 2MB 对齐（0x280000 是 0x200000 的整数倍），满足 arm64 booting.rst；
- 新布局 0x280000~0x12F0000，与原厂内核 0x280000~0x1070000 近似，不碰 DTB@0x2100000、TEE、U-Boot；
- 6.6 `head.S` 自行清零 BSS（`adr_l x0, __bss_start`），text_offset 只影响“加载到哪里、从哪里跳”。

产物（均已自检）：
| 文件 | 大小 | sha256 | 备注 |
|---|---|---|---|
| `tftp_root/Image-6.6-slim-toff.bin` | 15,884,544 | `d8ab9522368f49d113b6ebfcb477d183b7e1551c599b7aeccb3127ddb5a01e10` | 仅 1 字节差异（offset 10=0x0a，0x08 处起小端 `00 00 28 00 00 00 00 00`） |
| `tftp_root/fw_tbl_slim_toff.bin` | 512 | `b67b006b4c394651fa90e912750d06a748938d1410e4ae4843c1ba736ad90b6a` | checksum `0x63ef`，seq 改 5 使 Normal 优先 |
| `fnos_port/out/Image-6.6-slim-toff.bin`、`fnos_port/out/fw_tbl_slim_toff.bin` | — | 同上 | 备份副本 |

自检：`python fnos_port/verify_pkg.py` → `fw_tbl_slim_toff.bin` **ALL OK**（magic、checksum、DTB sha、kernel sha 均与 tftp_root 文件一致）；
`python -m py_compile fnos_port/{patch_text_offset,verify_pkg,uboot_session,boot_verify}.py` 均通过。

### 11.3 待执行的刷写流程（板子接上笔记本后）
1. 笔记本线序：IP `192.168.1.100/24`（网线直连板子 LAN），起 TFTP 服务 `python tftp_serve.py`（根目录 `tftp_root/`）；
   串口 `UBOOT_PORT` 环境变量指定（默认 `COM3`）。
2. 板子断电，串口按住 `ESC` 上电进 U-Boot，先 `setenv ipaddr 192.168.1.250; setenv serverip 192.168.1.100`（不 `saveenv`）。
3. `python fnos_port/uboot_session.py cmd_flash_toff.txt out/flash_toff.log`：
   - 固件表（0x3100/0x200）＋ DT B（0x3180/0xd000）写入并回读 `cmp.b` 逐字节校验；
   - `Image-6.6-slim-toff.bin` 分 16 段写 0x59a8 起（前 15 段 0x100000、末段 0x26100），最后整段回读 `cmp.b 0xf26100` 校验；
   - 该脚本只写 eMMC，不会触发重启。
4. `reset` 复位，`python fnos_port/boot_verify.py out/boot_verify_toff.log 180` 抓 180 秒串口日志，看是否出现 6.6 的 `earlycon` 输出（DTS `chosen.bootargs` 已带 `console=ttyS0,115200 earlycon=uart8250,mmio32,0x98007800,115200,27000000 loglevel=8 ignore_loglevel`）。
5. 失败则 `cmd_restore_orig.txt`（固件表 `fw_tbl_new.bin`、原 DTB、原 4.9 内核 + 末尾 0x19100）一键回到 iStoreOS（本轮已验证可回退）。

状态：**补丁包已就绪，尚未真刷**（板子不在笔记本旁；本轮为纯离线逆向+打包，无任何硬件改动）。
注：新内核包不写 `0x1a42000` 之后的尾部，原 4.9 内核在 `0x1a42000` 起的 0x19100 残留为 6.6 首次试刷时写过；回退脚本会恢复该尾部。

---

## 十二、2026-12-17 上午实机验证：两轮刷写，6.6 已跑进内核 init（卡在挂 rootfs）

### 12.1 第一轮（text_offset 修复真刷）：6.6 内核成功执行，1.84s 后串口失声
- 笔记本新网段 192.168.1.100/24；U-Boot 临时静态 IP **192.168.1.250**（`fnos_port/cmd_net_123.txt`，不 saveenv，断电重进要重发）；串口 **COM5**（CH340，`UBOOT_PORT=COM5`）。
- U-Boot `ping 192.168.1.100` → `Using r8168#0 device / host is alive`，TFTP 15.8MB 下载正常（~400 KiB/s）。
- `cmd_flash_toff.txt` 拆两段执行（A/B）：固件表 0x3100/0x200、DTB 0x3180/0xd000 写后 `cmp.b` 均通过；内核 15,884,544B 分 16 段写 0x59a8 起，回读 `cmp.b` → `Total of 15884544 byte(s) were the same`。
- `reset` 后串口日志 `out/boot_verify_toff.log`(26,865B)：**6.6.54 成功启动** — 4 核 SMP（CPU1-3 Booted）、`earlycon: uart8250`、GIC、eMMC HS200 8GTF4R 7.28GiB + p1-p4、r8169soc eth0、rtk_ahci 9803f000.sata、btrfs 等全 probe 正常；cmdline = DTS bootargs + bootr 追加 `init=/etc/init root=/dev/mmcblk0p2 rootfstype=squashfs overlay=/dev/mmcblk0p3 overlayfs=ext4 rootwait loglevel=8 mem=3879M`。
- 日志停在：
  ```
  [    1.802331] clk: Disabling unused clocks
  [    1.841693] clk_en_ur0: clk_regmap_gate_disable_unused   ← 最后一行
  ```
  UART0 gate clock 被 `clk_disable_unused()` 关掉 → console 失声（内核仍在走）。DTB uart0 已有 `clocks=<&ic RTD1295_ISO_CLK_EN_UR0>`、`status=okay`，`.config` 也有 `CONFIG_SERIAL_8250_DW=y`，但 8250 驱动没认领该 gate（probe 未绑定，另查）。

### 12.2 第二轮（DTB 加 `clk_ignore_unused` 真刷）：越过时钟清理，卡在 squashfs xz
- `fnos_port/patch_dtb_clk.py`：在 `chosen/bootargs` 的 NUL 前插 ` clk_ignore_unused`（18B + 2B 对齐填充 = 20B），重建 struct 区并更新 header（totalsize 0x1df4 / off_strings 0x1b88 / size_struct 0x1b20），padded 到 0xd000：
  - `tftp_root/rtd1296-mea02-slim-clk-padded.dtb` sha256 `a4c83ffe745dca48dabda2e0c925a4478e4bfb111a506e23db71f9b86158a23c`
  - `tftp_root/fw_tbl_slim_clk.bin` checksum `0x6730`（DTB 条目 sha 更新，内核条目未动）；`verify_pkg.py` → **ALL OK**
  - `cmd_flash_clk.txt`：只刷表+DTB，COM5 两项 `cmp.b` 全过。
- `reset` 后 `out/boot_verify_clk.log`(28,551B)：`clk: Not disabling unused clocks`，**越过 1.84s**，走到：
  ```
  [    1.839409] Filesystem uses "xz" compression. This is not supported
  [    1.904194] No filesystem could mount root, tried:
  [    1.904200]  squashfs
  [    1.913925] Kernel panic - not syncing: VFS: Unable to mount root fs on unknown-block(179,2)
  ```
- **根因**：瘦身内核 squashfs 只有 zlib（快照 `.config`：`CONFIG_SQUASHFS=y`、`CONFIG_SQUASHFS_ZLIB=y`、**`# CONFIG_SQUASHFS_XZ is not set`**），挂不了 iStoreOS p2 的 xz-squashfs。`CONFIG_XZ_DEC=y`、`CONFIG_DECOMPRESS_XZ=y` 已在 → **只需重编开 `CONFIG_SQUASHFS_XZ=y`**，体积增几十~100KB，16MB 上限（余 892KB）足够。
  （`Warning: unable to open an initial console` 是未挂 rootfs 无 /dev/console，不是串口驱动失败。）

### 12.3 下一步
1. 用快照 `kernel/.config` + 9 补丁 + `XpressReal/linux` 6.6.54（`be79582cba58`，cm360 `04bb585`）重编内核：仅改 `CONFIG_SQUASHFS_XZ=y`（顺带查 8250_dw 为何没绑 uart0），`make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- Image`，再 pad + `text_offset=0x280000` 补丁 → 新固件表 → 刷写。
2. 编译环境：昨晚 VM 在台式机，本笔记本无 VM 镜像、无 WSL 发行版、无 Docker → 装 WSL Ubuntu 22.04 或新建 VirtualBox Ubuntu VM；依赖见 `fnos_port/虚拟机与编译环境准备.md`。
3. 之后需处理 bootr 追加的 `root=/dev/mmcblk0p2 rootfstype=squashfs …` 写死在 cmdline 末尾的问题（切 fnOS rootfs 时，可借重编一并做 initramfs 等）。
4. 板子当前停在 panic，刷下一版前需断电按住 ESC 回 U-Boot。

---

## 十三、2026-12-17 下午：6.6.54 完整启动进 iStoreOS 用户态（串口 shell + 网络全通）

### 13.1 两轮修复与结果
1. **squashfs-xz 内核**（`Image-6.6-squashfs-xz-toff.bin`，15,884,296B）：只开 `CONFIG_SQUASHFS_XZ=y`；挂上了 iStoreOS rootfs（p2 squashfs），但用户态卡在 ubus：瘦身时 `CONFIG_UNIX` 被关（`# CONFIG_UNIX is not set`），AF_UNIX 不可用 → `procd: failed to initgroups() ... Address family not supported`。
2. **UNIX + 串口修复包（最终可用）**：
   - 内核：在 `kernel/.config` 加 `CONFIG_UNIX=y` 增量重编 → `tftp_root/Image-6.6-squashfs-xz-unix-toff.bin`（15,951,880B / 0xf36808，sha256 `70e78fac…01c421`，text_offset=0x280000）。
   - DTB：`rtd1296-mea02.dts` 的 `&uart0` 加 `/delete-property/ resets;`（tb 里 uart0 的 `resets=<&iso_reset ...>` 指向的 `reset-controller@88` 与 `clock-controller@0` 地址区重叠，`simple-reset` probe `-16` 失败 → 8250_dw 一直 `-EPROBE_DEFER`，ttyS0 不注册、`/dev/console` 缺失）；bootargs 保留 `clk_ignore_unused`。VM 内 dtc 重编 → `tftp_root/rtd1296-mea02-slim-clk2-padded.dtb`（有效 7632B / 填充 53248B，sha256 `f1179307…507dcc`）。
   - 固件表：`tftp_root/fw_tbl_slim_xz_uart.bin`（checksum `0x668d`，seq 5）；`verify_pkg.py` ALL OK。
   - 刷写命令：`fnos_port/cmd_flash_uart_a.txt`（固件表+DTB+内核下载）与 `cmd_flash_uart_b.txt`（内核 16 段写 eMMC + 整段回读 `cmp.b 0xf36808`），COM5 实测全部通过。
   - 日志：`fnos_port/out/{flash_uart_a,flash_uart_b,boot_verify_uart}.log`。

### 13.2 启动后状态（串口 + 示例网段）
- `uname -a`：`Linux iStoreOS 6.6.54-gbe79582cba58-dirty #2 SMP PREEMPT Thu Dec 17 10:28:01 CST 2026 aarch64 GNU/Linux`
- proc 正常：`procd`/`ubus`/`netifd`/`dropbear`/`uhttpd` 全起；串口回车直接给 `root@iStoreOS:/#` shell（`fnos_port/serial_sh.py` 可脚本化执行命令，日志 `fnos_port/out/sh_*.log`）。
- 网络：`br-lan`（`eth0` 原厂网段为 `192.168.1.x`）；临时加同网段 IP 到 `br-lan` 后笔记本 ping 通、22 端口 dropbear 在线。重启后临时 IP 消失（未改 `/etc/config/network`）。
- 存储：`sda1`（SATA 128GB ext4）与 `mmcblk0p3`/`p4` 正常挂载；`/proc/filesystems` 有 btrfs/ext4/squashfs；mdadm personalities 全部在位；内存 3.78G。
- cmdline（关键约束）：`/proc/cmdline` = DTB bootargs + bootr 追加的
  `init=/etc/init root=/dev/mmcblk0p2 rootfstype=squashfs overlay=/dev/mmcblk0p3 overlayfs=ext4 rootwait loglevel=8 mem=3879M`
  → **切 fnOS rootfs 不能靠 cmdline root=**（bootr 写死追加 squashfs/init=/etc/init），方案：内核内嵌 initramfs（`CONFIG_INITRAMFS_SOURCE`），`/init` 自己挂 btrfs 并 switch_root。
- 残留唯一报错：`simple-reset 98007088.reset-controller failed -16`（已无 resets 引用，无害）。

### 13.3 分区块布局实测
`mmcblk0`（512B 扇区）：p1 121792 / 327680（iStoreOS），p2 449472 / 327680（iStoreOS squashfs root），p3 777152 / 10485760（5GiB overlay），p4 11264000 / 4003841（~1.9GiB data），尾部余 2047 扇区。
- 6.6 内核 raw 在 eMMC `0xb35000` 起（fw 表条目 src），DTB `0x630000`，固件表 `0x620000`（512B@blk 0x3100）。
- fnOS rootfs 方案：先**在 SATA `sda1` 试跑**（保留 eMMC iStoreOS 回退）→ 成功后再落 eMMC（可合并 p3+p4 得 ~7076MiB 单分区）。

### 13.4 fnOS 阶段已确认资料
- 参考仓库 `xiaoabiao/CM360-RTD1296-fnnas`（已下载到 `fnos_port/ref/cm360-repo/`：README、docs/02、03、05、build-images.sh、slim-p2.sh、build-initramfs.sh、trim-compat、fnos-kernel-compat、emmc-root 等脚本）。
- **fnOS 1.2.0302 rootfs**：v1.2.0302 release 的 `p2.img.gz`（1,725,593,911B，MD5 `fb12e1eb8817021afaec5033cba3921f`，解压 7,508,852,736B btrfs label "rootfs"，已由 CM360 适配过 fstab/cm360-firstboot/modules 元数据）。VM 已下载至 `/root/fnos/p2.img`（loop 可挂）。下载走 gh-proxy（VM 内 ~10MB/s）。
- fnOS 需要的额外内核配置（当前瘦身 config 缺）：`OPENVSWITCH`、`CRYPTO_LZ4/LZO`、`XFS_FS`、`F2FS_FS`、`CIFS`、`NFSD`、`VXLAN`（余待核 DM_CRYPT 等）；建议做成 `=m` 放进 rootfs `/lib/modules/6.6.54-gbe79582cba58-dirty/`，不占 16MB Image 上限（当前余 825KB，glibc 静态 initramfs 约 +200~300KB 可接受）。
- rootfs 里 trim-compat 在 v1.2.0302 旧包里未内置 → 后续用 release 的 `cm360-trim-compat-1.2.0302.tar.gz` 补装。
- 虚拟机（192.168.1.105，root 密钥 `for_vm/your_ssh_key`）为 Ubuntu 22.04.5，编译树 `/root/mea02-build/kernel`（6.6.54 已编过 xz/unix 两轮），可增量重编。


## 第十四节 2026-12-17 15:5x：fnOS 成功启动并打通 Web 面板/SSH（IPv6 禁用环境的 nginx 修复）

- 现状：**fnOS（6.6.54-gbe79582cba58 #3 内核 + 带 ramhole DTB）+ SDA1 btrfs rootfs 已实机启动到 systemd**，主机名 `trim`，eth0 DHCP 获得 `192.168.1.101/24`，root SSH（22）与 Web 面板（`http://192.168.1.101:5666`，HTTP 200）均正常，重启后仍保持。
- 账户与 SSH：fnOS rootfs 原 root 在 shadow 中为 `!` 锁定且无普通用户。救援 chroot 中执行 `echo 'root:<YOUR_ROOT_PASSWORD>' | chpasswd` 解锁（root 口令临时设为 `<YOUR_ROOT_PASSWORD>`），追加 `your-device-id` 公钥到 `/root/.ssh/authorized_keys`，并创建 `ln -s /lib/systemd/system/ssh.service /etc/systemd/system/multi-user.target.wants/ssh.service` 启用 SSH。
- 卡点根因：内核未编 IPv6（CONFIG_IPV6=n），`trim_nginx` 启动时 `nginx: [emerg] socket() [::]:5666 failed (97: Address family not supported by protocol)`，每 ~12s 重启失败；5666/80/443 均不监听。
- fnOS 自愈机制（重要）：`network_service` 的 `NgxMonitor`（日志 `/usr/trim/logs/network_service.log` 出现 `Nginx checksum has changed. c3625bf... -> 71148df...`）每 30s 校验 `/usr/trim/nginx/sbin/nginx`，发现变化会把修改版移到 `nginx.bak` 并还原原版（c3625bf48302f509d2f074fa1350b4a2）；其还原源为 `/usr/trim/share/.restore/ng.zip` 内 `nginx`（原版）。另外 nginx 二进制内嵌 `ngx_http_trim_recover_module`，每次启动/`-t` 会用内嵌模板**重写** `/usr/trim/nginx/conf/nginx.conf`（写死 `listen [::]:5666/5667/80/443 ipv6only=on`），所以直接改 nginx.conf 会被覆盖。
- 最终修复：
  1. 对 nginx ELF 做等长字节补丁：把内嵌模板中 4 条 `listen [::]:...` 字符串首字节 `l` 改为 `#`（文件偏移 1363321/1363417/1363513/1363609），补丁版 md5 `71148df29006b7e06e7ef8657ed56c91`，启动/`-t` 时会生成纯 IPv4 的 nginx.conf。
  2. 将补丁版放到不受监控的 `/usr/local/sbin/nginx-noipv6`；用 `/etc/systemd/system/trim_nginx.service.d/override.conf` 覆盖 ExecStartPre/ExecStart 为 `nginx-noipv6 -p /usr/trim/nginx -c /usr/trim/nginx/conf/nginx.conf [-t]`；原版 `/usr/trim/nginx/sbin/nginx` 保持原样，自愈机制不再触发。
  3. `systemctl daemon-reload && systemctl start trim_nginx` 后 master 为 `nginx-noipv6`，监听 `0.0.0.0:5666/5667/80/443`，HTTP 200。
- 救援环境方法（保留）：U-Boot 下 `setenv ipaddr 192.168.1.250; setenv serverip 192.168.1.100; setenv netmask 255.255.255.0; setenv initrd_high ffffffffffffffff`（必须设 initrd_high 防 lmb_alloc_base 0xffff.. 溢出 hang）；TFTP 加载 `rtd1296-mea02-slim-clk2-hole-padded.dtb@0x2100000`、手工 uImage `rescue.uimg@0x4000000`（type=3 ramdisk/arch=22 arm64/comp=1 gzip，hcrc+dcrc CRC32 正确）、`Image-6.6-fnos-toff.bin@0x30000000`；`booti 0x30000000 0x4000000 0x2100000` → 进入救援 init（rescue_init 改 exec /bin/bash）→ chroot rootfs。救援环境内 `ip link set eth0 up; ip addr add 192.168.1.211/24 dev eth0` + `sshd -p 2222 -o PermitRootLogin=yes -o UsePasswordAuth=no -o UsePAM=no`。
- 仍遗留/风险：SDA1 顺序缓冲读偶发 1 个 4KB 页返回旧数据（O_DIRECT 正确，eMMC 无此现象），未根治；对 btrfs rootfs 元数据/文件缓存的潜在影响需后续观察。失败但非关键的服务：exim4、led-set、nmbd、nut-monitor、nut-server、set_gpio-init、upower。
- 下一步建议：浏览器打开 `http://192.168.1.101:5666` 完成 fnOS 初始化/创建管理员；SSH 可用 `ssh -i ./for_vm/your_ssh_key root@192.168.1.101`。长期建议：修 SATA 读异常（或改 rootfs 读路径/内核参数）、并考虑后续在内核里评估更干净的 IPv6/nginx 方案。
