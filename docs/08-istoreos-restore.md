# ETSME ME-A02 iStoreOS 恢复手册

> 备份时间：2026-12-16 18:48
> 备份对象：整块 `/dev/mmcblk0`（7.28 GiB），压缩 341 MB
> 目的：飞牛 fnOS 移植试验前的完整回滚点

## 一、备份清单（已全部交叉验证）

| 文件 | 说明 | 校验 |
|---|---|---|
| `istoreos_a02_full_20261216_184839.img.gz` | **整盘镜像**（首选恢复源），解压 7.28 GiB | sha256 `63d0e76de646a0a8875f583f216355df5171da07e9512a9f6d9da87768ba8242` |
| `istoreos_a02_full_20261216_184839.img` | 同上，已解压的 raw 镜像 | 从 gz 解出，gzip 校验通过 |
| `istoreos_a02_full_20261216_184839.img.gz.sha256` | 压缩镜像校验值 | — |
| `istoreos_a02_info_20261216_184839.txt` | 分区表/挂载/网络/fstab/dockerd 快照 | — |
| `boot_critical/` | 从镜像切出的引导三件套（见下） | 与当年刷入值逐字节一致 |

引导关键区交叉验证结果（备份镜像 vs 当前系统已知值）：

| 区域 | eMMC 偏移 | 块号 | 大小 | sha256 | 结果 |
|---|---|---|---|---|---|
| 固件表 VERONA__ | 0x620000 | 0x3100 | 0x200 | e4cb1a7df8bc95fb... | magic/checksum=0x65c4/seqnum=5 ✅ |
| DTB | 0x630000 | 0x3180 | 0xd000 | `61feca...982a` | 完全一致 ✅ |
| 内核 | 0xb35000 | 0x59a8 | 0xf0d000 | `e178fa...50f6` | 完全一致 ✅ |
| MBR | 0x0 | 0 | 512B | 签名 `55aa` | 正常 ✅ |

`boot_critical/` 内文件（与 `../tftp_root/` 当年刷入文件逐字节一致）：
- `fw_tbl.bin` (512B)
- `dtb_padded.dtb` (52K)
- `kernel_padded.Image` (16M)

## 二、当前分区布局（备份时快照）

```
/dev/mmcblk0        7.3G
├─ p1  160M   (无挂载，内核/DTB 原始区)
├─ p2  160M   squashfs  /rom
├─ p3  5G     ext4      /rom/overlay   ← 所有已装软件/配置在这里
├─ p4  1.9G   ext4      /mnt/mmc0-4    ← 备用区
├─ boot0 4M / boot1 4M / rpmb 512K
低区：hwsetting @ blk#0x100 (0x20000)，分区表之外 ★ 不能抹
```

rootfs 是 squashfs 只读 + overlay，cmdline 关键片段：
`root=/dev/mmcblk0p2 rootfstype=squashfs overlay=/dev/mmcblk0p3 overlayfs=ext4 mem=3879M`

## 三、恢复方案（按损坏程度由轻到重）

### 场景 A：只是内核/DTB/固件表刷坏（最常见，起不来但 uboot 在）

进 u-boot console（串口 COM3 115200，开机按 Esc 卡住），配网后按块写回：

```
setenv ipaddr 192.168.1.250
setenv serverip 192.168.1.100
ping 192.168.1.100

tftp 0x30000000 fw_tbl.bin
rtkemmc write 0x30000000 0x3100 0x200

tftp 0x30000000 dtb_padded.dtb
rtkemmc write 0x30000000 0x3180 0xd000

tftp 0x30000000 kernel_padded.Image
rtkemmc write 0x30000000 0x59a8 0xf0d000

reset
```

- TFTP 根目录：`C:\Users\39060\WorkBuddy\2026-12-16-09-41-48\tftp_root\`（另备一份 `backups/boot_critical/`）
- 现成自动化脚本：`full_recover.py`（连 COM3、tftp、写固件表+DTB、重启验证）
- 注意：`full_recover.py` 里 DTB 文件名是 `ars2_main_a02_fixed_padded.dtb`，与备份切出的 `dtb_padded.dtb` 内容相同，二者 sha256 一致，可互换

### 场景 B：overlay(p3) 损坏 / 系统能起但软件配置全丢

整盘镜像回写 p3（在能进系统的临时环境、或从 uboot 用 rtkemmc 按块写）：

```
# 若能从 u-boot 操作（p3 起始块号需按 fdisk 实测，备份时 p3=5G）
# 更稳妥：用一台临时 Linux 挂上 eMMC，直接 dd 镜像的对应分区
dd if=istoreos_a02_full_20261216_184839.img of=/dev/mmcblk0p3 bs=1M \
   skip=<镜像内p3起始MiB> seek=0
```

先在 PC 上用 `gdisk -l` / `fdisk -l` 读镜像分区表拿准确偏移，别手算。

### 场景 C：整个 eMMC 低区被抹（hwsetting/bootcode/u-boot 全没了，最坏情况）

这是唯一需要整盘镜像 + Mask ROM / USB 下载模式的场景：

1. 板子进 Mask ROM 下载模式（ROM Monitor 串口 Ctrl+Q + YMODEM，或 SoC USB 下载口）
2. 把 `istoreos_a02_full_20261216_184839.img` 整盘 dd / 线刷回 `/dev/mmcblk0`
3. 断电重启

★ **绝不要**只写前 1MiB 的自造数据——hwsetting 在 blk#0x100，抹错必砖。

## 四、真·验证状态（诚实说明）

- ✅ **数据层**：镜像 gzip 校验通过；引导三件套 sha256 与当前系统逐字节一致
- ✅ **文件层**：切出的引导文件与 tftp_root 当年刷入文件一致
- ⚠️ **流程层**：尚未做一次"先刷坏再恢复"的完整演练（会中断当前系统）
  - 但场景 A 的恢复路径就是当年刷机的同一套动作，`full_recover.py` 已成功跑过
  - 如需 100% 确认，可择机做一次演练：故意把 DTB 写成一个无效文件 → 跑恢复 → 验证重启

## 五、恢复前必做

1. 确认 PC TFTP 服务起来、IP 为 192.168.1.100
2. 串口 COM3 独占（关掉 MobaXterm / 其它 `cat`/`screen` 进程）
3. 手边备好本手册和镜像 sha256
4. 断电重上电前，确认镜像文件仍在、未损坏：`certutil -hashfile <img.gz> SHA256`
