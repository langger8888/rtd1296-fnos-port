# ETSME A02 刷 iStoreOS —— 完整刷机方案（u-boot + TFTP 直刷）

> 日期：2026-12-16
> 状态：方案已定，待执行
> 前置：已确认 A02 与 ARS2 固件偏移完全一致

---

## 一、核心结论（为什么这条路能走通）

经过完整逆向，确认了三个决定性事实：

1. **`install.img` 是 tar 包**，内含文件对应 eMMC 固定偏移（`layout.txt` 定义）
2. **A02 原厂和 ARS2 的固件表（`VERONA__`）是同一格式**，且关键偏移**完全一致**
3. **A02 和 ARS2 是同一套 RTD1296 方案**，内存映射、CPU 唤醒、外设地址全同

这意味着：**ARS2 的内核（emmc.Image）可以直接跑在 A02 上**，唯一要改的是 DTB（网口 PHY 接法差异），而 DTB 我们已经改好了（`ars2_main_a02.dtb`）。

## 二、eMMC 刷写偏移（已确认，两边一致）

| 固件 | type | eMMC 偏移 | 大小 | 来源文件 |
|---|---|---|---|---|
| 主内核 | 0x02 | **0x3000000** | ~14MB | `emmc.Image` |
| 主 DTB | 0x04 | **0x2100000** | ~49KB | `rtd-129x.dtb`（→ 替换成 `ars2_main_a02.dtb`） |
| audio | 0x07 | 0x1b00000 | ~913KB | `bluecore.audio` |
| 救援 DTB | 0x03 | 0x2140000 | ~56KB | `rescue.emmc.dtb` |
| 救援 rootfs | 0x05 | 0x30000000 | 4MB | rescue cpio |
| 根分区 | — | 0x8000000 | 134MB | `rootfs.bin` (squashfs) |
| etc 分区 | — | 0x10000000 | ext4 | `etc.bin` |

**最小可行刷写**：只需刷 **主内核（0x3000000）+ 主 DTB（0x2100000）**，rootfs 用原厂的分区（原厂也是 squashfs + ext4，且 A02 原厂 rootfs 在 0x8000000 与 ARS2 相同）。

## 三、etsec 校验（必须绕过的坎）

A02 固件表里每个条目带 **sha256**（etsec/TEE 校验），u-boot 启动时会校验内核/DTB 的哈希。直接刷 ARS2 内核，哈希对不上会被拒绝。

**对策（按推荐顺序）：**

### 方案 1：改写 A02 固件表的 sha256（推荐，改动最小）
- 刷完内核+DTB 后，重新计算它们的 sha256
- 写回 A02 固件表（0x620000 Normal 表）对应条目的 sha256 字段
- 风险：etsec 可能用硬件密钥签名，不单纯是 sha256 比对（需实测）

### 方案 2：整套换 ARS2 bootloader
- 把 ARS2 的 u-boot + ATF/BL31 全套刷进去
- 这样 etsec 校验的就是 ARS2 自签的东西
- 风险：bootloader 换错 = 变砖，必须保证有原厂 boot 备份（已有）

### 方案 3：u-boot 环境变量关闭校验
- 如果 u-boot 支持 `verify=no` 之类的开关
- 需先确认 A02 的 u-boot 有没有这个能力

## 四、执行步骤（方案 1，最保守）

### 前置准备
1. 确认 u-boot 里 `rtkemmc` 有 `write` 子命令（`help rtkemmc`）
2. 解包 `install.img`，拿到 `emmc.Image`（内核）和 `rtd-129x.dtb`
3. 把 `ars2_main_a02.dtb` 准备好（就是适配版 DTB）
4. 电脑起 TFTP 服务器，放这三个文件

### 刷写步骤（在 u-boot 命令行）
```
# 1. 配网络
setenv ipaddr 192.168.1.250
setenv serverip 192.168.1.100
# 2. 拉内核到内存，写 eMMC
tftp 0x30000000 emmc.Image
rtkemmc write 0x30000000 0x3000 0x???   # 偏移 0x3000000/512 = 0x18000 块
# 3. 拉 DTB，写 eMMC
tftp 0x30000000 ars2_main_a02.dtb
rtkemmc write 0x30000000 0x1080 0x???   # 偏移 0x2100000/512 = 0x10800 块
# 4. 更新固件表 sha256（待定，需先测 etsec 是否真的校验）
```

> ⚠️ 精确的块号、size 参数需在 u-boot 里用 `help rtkemmc` 确认命令格式后再填。

### 关键风险与保护
- **已有原厂 boot 完整备份**（`etsme_a02_boot_backup.bin`，MD5 校验通过）
- 只刷内核+DTB，**不动 bootloader 和分区表**，即使失败也能进 u-boot 重来
- 每刷一步先 `rtkemmc read` 回来比对校验

## 五、下一步要做的

1. **进 u-boot，`help rtkemmc` 确认 write 子命令存在及其参数格式**
2. 解包 install.img 拿内核文件
3. 起 TFTP 服务器
4. 按上述步骤刷内核 + DTB
5. 测试启动，看网口是否亮

---

## 附：已验证的技术细节

### 固件表条目结构（64字节/条，大端 type）
```
[+0]  u32 type    = 0x0X800000 (X=2内核,3救援DTB,4主DTB,5救援rootfs,7audio)
[+4]  u32 reserved
[+8]  u24 块号(小端,单位0x10000)  [+11] u8 flag
[+12] u32 size(块数,单位512B)
[+16] u32 ...
[+20] u32 ...
[+24] u32 ...
[+0x1a] sha256[32]   ← etsec 校验值
```

### type → 偏移 对照（A02 与 ARS2 一致）
| type | 块号 | 偏移 | 固件 |
|---|---|---|---|
| 0x02 | 0x300 | 0x3000000 | 主内核 |
| 0x03 | 0x214(ARS2)/0x210(A02) | 救援DTB |
| 0x04 | 0x210 | 0x2100000 | 主DTB |
| 0x05 | 0x220(A02) | 0x2200000 | 救援rootfs |
| 0x07 | 0x1b0 | 0x1b00000 | audio |
