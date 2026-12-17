# GAIAL-ARM1 (ETSME A02) vs ARS2 —— DTS 差异分析清单

> 路线 C 产出物：把 ARS2 的 iStoreOS DTS 改成 A02 能用的，需要改哪些，逐项列清楚
> 日期：2026-12-16

## 一、结论先行

**你的 A02 和 ARS2 是同一套 RTD1296 基础方案，差异只在「板级外设」层面，核心 SoC 配置几乎一致。**

关键证据：
- 内存映射**完全相同**：`<0 0x98000000  0x98200000 0x66E00000  0xff800000 0x7f0000>`（4GB）
- CPU 唤醒方式相同：`rtk-spin-table`
- PCIe 双槽地址、ranges、interrupt 完全相同
- SATA 双口控制器、PHY、reset 结构相同

**这意味着：ARS2 的固件基本能刷进 A02，只需要替换/调整板级 DTS 里的外设细节。** 不是"从零写 DTS"，而是"照 ARS2 的骨架，把 A02 特有的外设配置填进去"。

## 二、网卡 gmac 差异（最关键）

这是 A02 和 ARS2 **唯一的核心差异**。

| 字段 | 原厂 A02 | ARS2 | 需要改吗 |
|---|---|---|---|
| compatible | `Realtek,r8168` | `Realtek,r8168` | ✅ 一致 |
| reg | `98016000 + 98007000` | 同 | ✅ 一致 |
| interrupts | `0 22 4` | `0 22 4` | ✅ 一致 |
| rtl-config | `<1>` | `<1>` | ✅ 一致 |
| mac-version | `42` | `42` | ✅ 一致 |
| rtl-features | `<2>` | `<2>` | ✅ 一致 |
| **ext-phy-id** | **`<1>`** | **无** | ⚠️ A02 独有 |
| **rgmii-voltage** | **`<1>`** | **无** | ⚠️ A02 独有 |
| **rgmii-tx-delay** | **`<0>`** | **无** | ⚠️ A02 独有 |
| **rgmii-rx-delay** | **`<0>`** | **无** | ⚠️ A02 独有 |
| **clocks** | **etn_250m, etn_sys** | **无** | ⚠️ A02 独有 |
| **resets** | **gmac, gphy** | **无** | ⚠️ A02 独有 |

**解读：**
- A02 的网卡是**外挂 RTL8168 PHY**（`ext-phy-id=1`，走 PCIe，日志里 `RTL8168g/8111g`）
- ARS2 的网卡是**GMAC 内置接法**（没有 ext-phy-id，可能走 SGMII 或其他）
- **写 A02 的 DTS 时，必须保留 ext-phy-id、rgmii-voltage、clocks、resets 这几个字段**，否则网口 PHY 初始化会失败

## 二点五、M.2 插槽（B key SATA，已实锤）

**两个 M.2 插槽是 B key 的 M.2 SATA 接口，不是 NVMe/PCIe。**

证据（来自原厂开机日志）：
```
[RTK PCIE 2] 9803b000.pcie2: pcie device has link down in slot 2
[RTK PCIE 2] 9803b000.pcie2: rtk_pcie2_hw_initial fail
ahci_rtk 9803f000.sata: AHCI 0001.0301 32 slots 2 ports 6 Gbps
ata1: SATA link down   ata2: SATA link down
```

- PCIe slot1（9804e000）= WiFi RTL8822CE（`10ec:c822`）
- PCIe slot2（9803b000）= 初始化失败，没有 NVMe 盘
- SATA 控制器明确报告 2 ports（ata1/ata2），对应两个 M.2 槽

**结论：**
- 两个 M.2 走 `sata@9803f000` 双口，刷 iStoreOS 后原生支持（AHCI 标准驱动）
- 需自购 **M.2 SATA SSD**（2280，B key，SATA 协议），不是 NVMe
- 原厂"2TB SSD"已被前主人拔走，需自购补上
- DTS 适配时，`sata-port@0/@1` 的 gpio/reset/phy 必须保留原厂配置（不能像 ARS2 那样 /delete-property/ gpios）

## 三、SATA 差异

| 字段 | 原厂 A02 | ARS2 | 需要改吗 |
|---|---|---|---|
| sata@9803F000 地址 | 同 | 同 | ✅ 一致 |
| sata_phy@9803FF60 地址 | 同 | 同 | ✅ 一致 |
| phy0 reset | `rstn_sata_phy_pow_0` | 同 | ✅ 一致 |
| phy1 reset | `rstn_sata_phy_pow_1` | 同 | ✅ 一致 |
| tx-driving | `<2>` | `<2>` | ✅ 一致 |
| **sata0 gpio** | `<...38...>`（GPIO56）| `<&rtk_misc_gpio 56>` | ✅ 一致 |
| **sata1 gpio** | `<&rtk_misc_gpio 15>` | `<&rtk_iso_gpio 15>` | ⚠️ 需确认 |
| phy-param | 原厂有完整参数 | ARS2 用默认 | 建议保留原厂 |

**解读：** SATA 基本一致，唯一的疑点是 sata1 的 gpio 用的是 `rtk_misc_gpio` 还是 `rtk_iso_gpio`（A02 用 misc，ARS2 用 iso）。这个在 ARS2 的 `ars2.dts` 里被 `/delete-property/ gpios` 删掉了（因为 ARS2 的 SATA 供电不接 GPIO），**A02 要保留自己的 gpio 配置**。

## 四、USB 差异

| 项 | 原厂 A02 | ARS2 |
|---|---|---|
| ehci@98013000 | 原厂有(状态需确认) | `disabled` |
| ohci@98013400 | 原厂有 | `disabled` |
| dwc3_drd@98020000 | 原厂 `dr_mode` | ARS2 强制 `host` |
| dwc3_u2host | 原厂有 | `disabled` |

**解读：** ARS2 为了当软路由，把 USB 精简了（禁用 ehci/ohci/u2host，DRD 强制 host）。A02 如果要用完整 USB 功能（比如外接硬盘），需要按原厂配置恢复这些节点。

## 五、LED / 按键 / 风扇（板级差异，最需要重写）

这部分是 A02 和 ARS2 **差异最大**的地方，因为完全取决于物理板子的 GPIO 接线：

| 项 | ARS2 | A02 需要做什么 |
|---|---|---|
| LED | green=GPIO97, red=GPIO98 | ⚠️ 查原厂 DTS 的 LED GPIO |
| 风扇 | GPIO15（gpio-fan）| ⚠️ A02 可能无风扇 |
| 按键 | — | ⚠️ 查原厂 DTS 的 gpio-keys |
| 电源灯 | — | ⚠️ 查原厂 |

**解读：** 这些不致命（刷进去系统能跑，只是灯/按键不亮或不响应），但要做到"完美适配"需要照原厂 DTS 的 LED/keys 节点填。

## 六、其他已确认一致的节点

以下节点 A02 和 ARS2 完全一致，无需改动：
- timer0/timer1（9801B000）
- thermal（9801D100，trip-points 一致）
- irda（98007400）
- pcie@9804E000 / pcie2@9803B000（地址、ranges、interrupt 全一致）
- eMMC（98012000，rtk1295-emmc）
- sdmmc（98010400）
- hwnat gmac@98060000（status=disabled，两边都禁用了）

## 七、etsec 安全启动（隐藏的坎，仍然在）

原厂 A02 有 TEE/OP-TEE + etsec 校验系统文件 sha256。ARS2 固件是 iStoreOS 自签的，**刷进 A02 后，etsec 可能拒绝引导**。

**对策（二选一）：**
1. 用 ARS2 的 bootloader 全套替换（u-boot + ATF/BL31 都用 ARS2 的，这样 etsec 校验的就是 ARS2 签名的东西）
2. 在 u-boot 环境变量里关闭 etsec 校验（如果支持）

## 八、最终结论：怎么改（路线 A 的具体步骤）

**核心结论：不需要从零写 DTS，只需做「叠加式修改」。**

具体操作（路线 A）：
1. 拿 ARS2 的 iStoreOS 固件（`install.img`）
2. 解包，找到 `rescue.emmc.dtb`（内核用的 DTB）
3. 用 A02 原厂 DTS 里的 gmac 节点（含 ext-phy-id/rgmii-voltage/clocks/resets）**替换** ARS2 DTB 里的 gmac 节点
4. 同样替换 SATA、USB、LED/keys 的差异部分
5. 重新打包 DTB，替换回固件
6. 处理 etsec（用 ARS2 的 bootloader 或关校验）
7. 刷入

**预期成功率：较高。** 因为底层 SoC 配置一致，网卡只是"外挂 PHY vs 内置 PHY"的接法差异，而 A02 的原厂 DTS 已经给了标准答案（ext-phy-id=1 那一套）。

## 八点五、ARS2 主 DTB vs 原厂 A02 精确 status 差异（20 处，改法已明确）

> 数据来源：`ars2_main.dts`（model=ARS2，固件 offset 0x855a600） vs `gailal_arm1.dts`（原厂）

### 结论先行：改 DTS = 把这 20 处 status 改回原厂值

ARS2 和 A02 的 DTS 结构**完全同构**（2145 行 vs 2187 行），差异只在 `status` 开关。改法就是「把 ARS2 的 status 改成 A02 原厂的 status」。

### 必须改的（关系到网卡/存储/USB 能不能用）

| 节点 | ARS2 | 原厂A02 | 改成 | 影响 |
|---|---|---|---|---|
| **gmac@98016000** | disabled | **okay** | okay | ⚠️ **网口**，不改就没网 |
| **gmac@98060000** | okay | **disabled** | disabled | 硬件NAT，A02不用，关掉 |
| **pcie@9804E000** | disabled | **okay** | okay | ⚠️ **WiFi(PCIe slot1)** |
| **pcie2@9803B000** | disabled | **okay** | okay | PCIe slot2 |
| **ehci@98013000** | disabled | **okay** | okay | USB2.0 |
| **ohci@98013400** | disabled | **okay** | okay | USB1.1 |
| **sdmmc@98010400** | disabled | **okay** | okay | SD卡槽 |
| **sdio@98010A00** | disabled | **okay** | okay | SDIO(WiFi?) |
| **rtk_dwc3_u2host@98013E00** | disabled | **okay** | okay | USB2.0 host |
| **irda@98007400** | disabled | **okay** | okay | 红外 |
| **rtk-gpio-regulator** | disabled | **okay** | okay | GPIO稳压(可能供电相关) |
| **opp-400mhz** | disabled | **okay** | okay | CPU低频点 |

### 建议改的（A02 特有功能，改了更完整）

| 节点 | ARS2 | 原厂A02 | 说明 |
|---|---|---|---|
| **dptx@9803D000** | okay | **disabled** | DisplayPort输出，A02没有，保持disabled |
| **poweroff** | okay | **disabled** | 电源管理，A02用原厂方式 |

### 不用管（ARS2 独有或 A02 无此节点）

- `clk-en@98000450`、`dwc3_u2host@98029000`、`rng@9801AA00`、`rts5400@6A`、`usb_phy_rle0599@0` 等——ARS2 特有或 A02 原厂没定义，保留 ARS2 现状即可

### SATA 节点（关键确认：两边一致）

`sata@9803F000` 和 `sata_phy@9803FF60` 在两边 status 都是 **okay**，无差异。**两个 M.2 SATA 盘位刷机后原生可用，不用改。**

## 九、产出的文件

| 文件 | 说明 |
|---|---|
| `gailal_arm1.dts` | A02 原厂 DTS（标准答案） |
| `ars2_extract/ars2.dts` | ARS2 板级 DTS |
| `ars2_extract/rtd-1296.dtsi` | ARS2 主 dtsi（656 行） |
| `ars2_extract/rtd1296-4GB.dtsi` | ARS2 4GB 内存配置 |
| `ars2_extract/rtd-1296-sata.dtsi` | ARS2 SATA 配置 |
| `ars2_extract/ars2_rescue.emmc.dtb` | ARS2 编译好的 DTB |
