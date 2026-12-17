# GAIAL-ARM1 (ETSME A02) 刷 iStoreOS —— DTS 适配路线图

> 目标：把这台 RTD1296PB 盒子刷成 iStoreOS（OpenWrt 底子）
> 核心成果：已拿到原厂 DTS（`gailal_arm1.dts`，2187 行），这是写适配 DTS 的标准答案
> 日期：2026-12-16

## 一、现状盘点（已确认的事实）

### 1. 硬件（全标准件，无障碍）

| 部件 | 芯片 | 内核驱动 | 状态 |
|---|---|---|---|
| 网卡 | RTL8168g（PCIe，外挂 PHY） | r8169 | ✅ 原生支持 |
| SATA | 双口 AHCI（9803F000） | ahci | ✅ |
| WiFi | RTL8822CE | rtw88 | ✅ |
| USB | 2.0 + 3.0 DRD/host | 标准 | ✅ |
| eMMC | 三星 8GTF4R 8GB | mmc | ✅ |
| 内存 | 4GB DDR4 | — | ✅ |

### 2. 原厂系统底子

- 内核 Linux 4.9.119，**gcc 8.2.0 (OpenWrt GCC)** —— 原厂就是 OpenWrt/LEDE
- u-boot 2015.07
- 根分区 squashfs + overlay ext4
- 分区 p1/p2/p3（MBR）

### 3. 已拿到的原厂 DTS 关键信息

**内存映射（memory@0）：**
```
reg = <0x00000000 0x98000000    ← 0~2.375GB (低区)
       0x98200000 0x66e00000    ← 2.375GB~4GB (高区)
       0xff800000 0x007f0000>   ← 8MB (ATF/预留区)
```

**CPU 唤醒方式：`rtk-spin-table`**（不是 PSCI，这点关键）

**网卡 gmac@98016000：**
```
compatible = "Realtek,r8168"
reg = <0x98016000 0x1000  0x98007000 0x1000>
ext-phy-id = <1>           ← 外挂 PHY
rgmii-voltage = <1>
resets = "gmac", "gphy"
```

**SATA（双口，独立 reset + phy）：**
- sata@9803F000，ahci-sata，sata-port@0 / @1
- sata_phy@9803FF60，phy0/phy1，各有独立 reset 和 tx-driving

**PCIe 两槽：**
- pcie@9804E000（slot1，网卡挂这里，`Realtek,rtk-pcie-slot1`）
- pcie2@9803B000（slot2）

## 二、DTS 适配的核心难点（按重要性排序）

### 难点 1：内核版本差异（最大障碍）

原厂内核是 **4.9**，而 iStoreOS 当前用的是 **5.10 / 5.15 / 6.x** 内核。

- 4.9 的 DTS 是「老式」写法，很多 `compatible` 字符串、`phandle`、属性名在 5.x 内核里变了
- Realtek RTD1296 的 mainline 支持很差——**mainline 内核里根本没有 RTD1296 的完整支持**
- 这意味着 iStoreOS 官方镜像**不含 RTD1296 内核**

**结论：不能直接用 iStoreOS 官方镜像刷。** 需要的是「RTD1296 + 5.x/6.x 内核」的定制编译，这正是 EasePi ARS2 那个项目做的事。

### 难点 2：bootloader 兼容

原厂 u-boot 2015.07 用 `rtk-spin-table` 唤醒 CPU，加载的是 4.9 内核的启动参数。

- iStoreOS 的新内核需要配套的 bootloader 配合（ATF/BL31 版本、设备树加载方式）
- 可能需要替换 bootloader，或适配启动参数

### 难点 3：etsec 安全启动校验

原厂有 TEE/OP-TEE + etsec，校验系统文件 sha256。

- 刷第三方系统时，etsec 可能拒绝引导未签名内核
- 需要 bypass（改 u-boot 环境变量、或去除校验逻辑）

## 三、三条可行的路线（难度递增）

### 路线 A：走 EasePi ARS2 的现成内核 + 换 DTS（推荐，最现实）

EasePi 官方给 ARS2（同为 RTD1296PB）做了完整的 iStoreOS 移植，**内核、驱动、bootloader 全套现成**。

**要做的事：**
1. 拿 ARS2 的 iStoreOS 固件包（含 RTD1296 定制内核 + 配套 u-boot）
2. 用我们的原厂 DTS，**替换 ARS2 固件里的 DTS**
3. 关键：把 ARS2 板子特有的引脚（LED/按键/网口 PHY 选择）改成 GAIAL-ARM1 的
4. 重新打包，刷入

**难点：** 需要 ARS2 固件的解包/打包工具，以及理解两边 DTS 的差异。但比从零编译内核简单得多。

### 路线 B：从 RTD1296 开源内核编译（工程量大）

参考 `xiaoabiao/CM360-RTD1296-fnnas` 这类项目，自编译：
1. 拿 RTD1296 的 5.x 内核源码（Realtek 有放 BSP，或社区移植）
2. 打上 GAIAL-ARM1 的 DTS
3. 编译内核 + 打包 iStoreOS 用户空间
4. 处理 bootloader、ATF 全套

**难点：** 这是板级 Linux 移植，需要交叉编译环境、逐项调试，工作量以「天」计。

### 路线 C：先只做「DTS 差异分析」（当前就能做，零风险）

**不需要刷机、不需要编译**，先把关键功课做扎实：

1. 下载 ARS2 的 iStoreOS 固件，提取它的 DTS
2. 和我们的原厂 DTS 逐节点 diff
3. 输出一份「GAIAL-ARM1 相对 ARS2 需要改哪些」的精确清单
4. 这样路线 A 或 B 动手时，就是照着清单改，而不是盲改

## 四、我建议的下一步

**先走路线 C**——把 ARS2 的 DTS 拿到，和原厂 DTS 做 diff，输出精确的适配清单。

理由：
- 零风险（纯分析，不动设备、不刷机）
- 产出物（差异清单）是路线 A/B 的必经之路
- 能提前暴露"哪些引脚对不上、哪些要重写"，避免刷进去才发现网口不亮

### 需要你做的

1. 确认走哪条路线（我推荐 C → 再决定 A 还是 B）
2. 如果走 C，我需要先拿到 EasePi ARS2 的 iStoreOS 固件（或它的 DTS），这个我可以上网找
3. 或者你手头如果已经有 ARS2 固件，直接发我

---

## 附：当前项目文件清单

| 文件 | 说明 |
|---|---|
| `gailal_arm1.dtb` | 原厂设备树二进制（50054 字节） |
| `gailal_arm1.dts` | 反编译设备树源码（2187 行） |
| `ETSME_A02_硬件逆向记录.md` | 硬件逆向全记录 |
| `serial_*.py` | 串口抓取/交互脚本（过程产物） |
| `tftp_server.py` | TFTP 服务器（备用，未用上） |
