# ETSME ME-A02 (GAIAL-ARM1) 硬件逆向记录

> 来源：TTL 串口（COM3 @ 115200）抓取的原厂完整开机日志
> 抓取时间：2026-12-16

## 一句话结论

原厂 MeOS 底层是 **OpenWrt（LEDE）**，内核 Linux 4.9.119，编译于 etsme 的 jenkins。
硬件全部是标准件（RTL8168 网卡 + 双 SATA + RTL8822CE WiFi），**刷 iStoreOS 的硬件障碍为零**，
唯一卡点是需要一个针对本板（GAIAL-ARM1）的 DTS。

## 硬件画像（实测）

| 项 | 值 | 日志证据 |
|---|---|---|
| SoC | Realtek RTD1296PB | RTK DCSYS / Chip 1296 revision b01 |
| CPU | 4×Cortex-A53 | Booting Linux on physical CPU 0x0 |
| 内存 | 4 GiB DDR4 | `DRAM: 4 GiB` (u-boot) |
| eMMC | 7.28 GiB，型号 `8GTF4R`，manid 0x15(三星) | `mmcblk0: mmc0:0001 8GTF4R 7.28 GiB` |
| eMMC 分区 | p1 p2 p3（MBR 格式）| `mmcblk0: p1 p2 p3` |
| 根分区 | root=/dev/mmcblk0p2 (squashfs) + overlay=mmcblk0p3 (ext4) | kernel cmdline |
| **网口** | **RTL8168g/8111g**（r8169 驱动，PCIe 总线）| `r8169 ... RTL8168g/8111g ... XID 10900800` |
| 网口总线 | gmac 挂在 98016000，走 PCIe slot 1 | `r8169 98016000.gmac eth0` |
| WiFi | RTL8822CE（RTW-rtl8822be，双频 phy0/phy1）| `RTW-rtl8822be ... rtl88x2be v5.2.21.5` |
| SATA | 双口 AHCI（ata1/ata2，6Gbps）| `ahci_rtk 9803f000.sata: 2 ports 6 Gbps` |
| USB | USB2.0 (ehci/ohci) + USB3.0 (xhci×2) | 多组 rtk-usb2phy/usb3phy |
| RTC | 9801b600.rtc（base year 2014）| `rtk-rtc` |
| 看门狗 | 98007680.watchdog | `rtk_wdt` |
| LED | aw9523b（I2C 扩展）| `aw9523b check id ok!!!` (u-boot) |
| 板号 | GAIAL-ARM1-V1.01 / GAIA1_ARM01_V101 | 主板丝印 |

## 关键寄存器/地址（写 DTS 用）

- gmac/网卡：`98016000` → RTL8168g (r8169)，PCIe
- SATA 控制器：`9803f000`（ahci_rtk）
- SATA PHY：`9803ff00`（phy-rtk-sata，phy0/phy1 都 init OK）
- eMMC：`9801xxxx`（rtkemmc，HS200，8-bit）
- RTC：`9801b600`
- 看门狗：`98007680`
- 热传感器：`9801d150` / `980124b4`
- USB3 DRD：`98020000`（dwc3_drd，DRD 模式，当前 peripheral）
- USB3 host：`981f0000`（u3host）/ `98029000`（u2host）
- USB2 host：`98013000`(ehci) / `98013400`(ohci)

## 分区布局（MBR）

| 分区 | 用途 | 文件系统 |
|---|---|---|
| mmcblk0p1 | 内核/DTB（u-boot 读）| — |
| mmcblk0p2 | rootfs | squashfs（只读）|
| mmcblk0p3 | overlay | ext4 |

## 启动链

bootcode → FSBL (0x10100000) → TEE/OP-TEE + BL31 (ATF) → LK → U-Boot 2015.07 →
kernel(4.9.119, OpenWrt) → squashfs rootfs + ext4 overlay

- u-boot：`U-Boot 2015.07-cc373be (Jun 17 2021)`
- BL31：v1.2 (Apr 27 2017)
- TEE：TEE OS v2.1（OP-TEE，etsme 定制，含 etsec 可信执行校验）
- fdt blob 地址：`0x2100000`

## 重要发现

1. **原厂系统就是 OpenWrt**：`gcc version 8.2.0 (OpenWrt GCC 8.2.0)`，编译路径含 `lede/build_dir/target-aarch64_cortex-a53`
2. **etsec 安全校验**：原厂有可信执行（etsec）校验 ELF 的 sha256，刷第三方系统需绕过/去除该机制
3. **网口走 PCIe**（不是 GMAC 内置 PHY），所以 RTL8168 走 r8169 驱动，iStoreOS 内核原生支持
4. **SATA 双口都 link down**：因为当前没插硬盘，正常现象，控制器本身工作正常
5. **SD 卡槽存在但没插卡**：`SD card does not exist`

## 下一步（DTS 适配路线）

1. ~~从 eMMC p1 提取原厂 DTB，反编译成 DTS~~ ✅ 已完成
2. 以 EasePi ARS2 的 iStoreOS 内核 + 自写 GAIAL-ARM1 DTS
3. 重点适配：gmac→RTL8168(PCIe)、双 SATA、RTL8822CE WiFi、USB DRD/host
4. 处理 etsec 可信启动（可能需要 bypass 或重签）

## ✅ 原厂 DTB 提取完成（2026-12-16）

**成果文件：**
- `gailal_arm1.dtb` — 原厂设备树二进制（50054 字节，MD5 `499e51fe9ec25e186fd88ee44fdf1ede`）
- `gailal_arm1.dts` — 反编译后的设备树源码（2187 行，95576 字节）

**提取方法：**
1. 进 u-boot 控制台（`Realtek#` 提示符，按 Esc 卡入）
2. `rtkemmc read 0x30000000 0x12398 0xd000` 从 eMMC 物理偏移 0x2473000 读 DTB 到内存
3. `md.b` 分段 hex dump（196 段 × 256 字节），串口抓取后还原
4. pyfdt 库 `dts_represent()` 反编译成 DTS

**DTB 头部字段（实锤）：**
| 字段 | 值 |
|---|---|
| magic | d00dfeed ✅ |
| totalsize | 0xc386 = 50054 字节 |
| version | 17 |
| off_dt_struct | 0xe8 |
| off_dt_strings | 0xb05c |
| size_dt_struct | 0xaf74 |
| size_dt_strings | 0xf2a |

**关键节点确认（写 DTS 蓝本）：**
- **gmac@98016000**：`compatible="Realtek,r8168"`，rtl-config=1，mac-version=0x2a，rgmii-voltage=1，ext-phy-id=1（外挂 PHY），clocks=etn_250m/etn_sys，resets=gmac/gphy，status=okay
- **gmac@98060000**：`Realtek,rtd1295-hwnat`（硬件 NAT），status=**disabled**
- **sata@9803F000**：`Realtek,ahci-sata`，双 port（sata-port@0/@1），各有独立 reset
- **sata_phy@9803FF60**：`Realtek,rtk-sata-phy`，phy0/phy1
- **emmc@98012000**：`Realtek,rtk1295-emmc`
- **sdmmc@98010400**：`Realtek,rtk1295-sdmmc`
- **pcie@9804E000**：PCIe 控制器（网卡走这里）

**MAC 地址：**
- 以太网 MAC：`XX:XX:XX:XX:XX:XX`（u-boot ethaddr，小端序）
- 机身标签 MAC：`E4:67:1E:1D:49:A1`

**关键结论：**
原厂 DTS 已完整拿到，gmac 节点用的是外挂 PHY（ext-phy-id=1，走 PCIe 的 RTL8168），
这与 iStoreOS 的 r8169 驱动完全兼容。接下来写 DTS 就是"照着原厂标准答案改"。
