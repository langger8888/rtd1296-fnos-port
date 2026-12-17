# ETSME ME-A02 (RTD1296PB) 飞牛 fnOS 移植部署方案 · 总览与硬件要求

> 适用对象：任何一台与下列硬件完全一致的 ETSME ME-A02 设备。
> 目标：把一台原厂状态（iStoreOS）或空白的 ME-A02，快速、可重复地刷成与备份源机完全一致的 fnOS 飞牛私有云系统。

---

## 一、目标硬件规格

| 项目 | 规格 | 说明 |
|---|---|---|
| 整机型号 | ETSME ME-A02（一糖/易拓 ME-A02 个人云） | 丝印/外壳 ME-A02 |
| SoC | Realtek RTD1296PB，4×Cortex-A53（r0p4，MIDR `0x410fd034`） | 与 RTD1295 系列同源 |
| 内存 | 4 GB（4 颗颗粒，板载） | **注意：部分机器（含本机）物理内存 `0x88100000–0x8A100000`（32 MiB）为坏区/不可写**，必须靠 DTB `ramhole` 预留规避，见下文 |
| eMMC | 8GTF4R，标称 8 GB，可见 `7,818,182,656` 字节（7.28 GiB） | 原厂 iStoreOS 分区表为 DOS/MBR（label-id `0xa4c016f7`）：p1 160MiB（原始 boot/firmware 数据，无文件系统）、p2 160MiB squashfs（iStoreOS 只读根）、p3 5GiB ext4（overlay）、p4 ~1.9GiB ext4 |
| SATA 盘 | 128 GB SSD（本机为 ATA `128GB SSD`，序列号 `REDACTED`，`/dev/sda`，`128,035,676,160` 字节） | 接在 RTD1296 原生 SATA AHCI 上；系统盘 |
| 网卡 | RTL8168g（`eth0` @ `0x98016000`），千兆 | 部署时接与电脑同一局域网 |
| 调试串口 | 板载 UART，**115200 8N1** | 本机接在 COM5（Windows 路径可能因机器不同而异） |
| 电源/按键 | 12V DC，板载复位键 | 串口发送 ESC 需在复位/上电阶段抢 U-Boot |

> 相同硬件判定：ME-A02 / RTD1296PB / 4GB RAM / 8GB eMMC / 板载 2×M.2 SATA（本机使用其中一个接 128GB SSD）。
> 若内存坏区位置不同的个体，需按本方案说明重新生成带 `ramhole` 的 DTB（见《01 部署步骤》附录）。

---

## 二、最终系统布局（备份时的状态）

### 2.1 启动链（eMMC 原始区域，不走分区表）

RTD1296 启动链：BootROM → FSBL/bootcode → BL31/TEE → LK → U-Boot 2015.07-cc373be → `bootcmd=bootr` → 读 eMMC 固件表 → 加载 DTB 与内核。

| 区域 | eMMC 裸偏移 | 512B 块号 | 大小 | 内容 / 校验 |
|---|---|---|---|---|
| MBR + bootcode/FSBL/BL31/LK/U-Boot | `0x000000–0x61FFFF` | 0–0x30FF | ~6.1 MiB | 原厂引导链，勿动 |
| 固件表（Normal，seq=5） | `0x620000` | `0x3100` | 512 B | `fw_tbl_fnos_hole.bin`，sha256 `6a8d7d58acc9d7360f1bd49fe9d1938f639148afa498e1d60d11fcaf03e56d28`，checksum=0x68A5 |
| Golden 备份固件表（seq=4，未改） | `0x628000` | `0x3140` | 512 B | 原 iStoreOS 表，可作回退 |
| DTB | `0x630000` | `0x3180` | `0xD000` (53,248 B) | `rtd1296-mea02-slim-clk2-hole-padded.dtb`，sha256 `d48cb69e480f0ceba3939abad993b42ae2553f69ee74dd90bb344951a4c25c1f` |
| 内核（fnOS #3） | `0xB35000` | `0x59A8`（即十进制 2869） | `0xF58008` (16,089,096 B) | `Image-6.6-fnos-toff.bin`，sha256 `4d14edfb21cd20cadf82a54a476c6f6fea96535b70b8f1e7a7ed9271fca547ce`，`text_offset` 已改写为 `0x280000` |
| eMMC 分区 p1 起点 | `0x3B78000` | 121792 | — | 上述 fnOS 启动三件套全部位于 p1 起点之前，不覆盖任何 eMMC 分区 |

固件表关键字段（供排错核对）：
- 表内条目 `0xB0`：DTB（type `0x04800000`，源偏移 `0x630000`，size `0xD000`）
- 表内条目 `0x1B0`：内核（type `0x02800000`，源偏移 `0xB35000`，size 24-bit @ `+0x12`，sha256 @ `+0x1A`，checksum=sum(tbl[0xC:0x200]) % 65536 小端 @ `+0x08`）
- 内核头 `text_offset`（偏移 `+0x08`）被改为 `0x280000`，加载/跳转到 `0x280000` 避免 U-Boot `booti` 的 memmove 覆盖自身
- DTB 加载地址 U-Boot 为 `0x2100000`，内核加载到 `0x30000000`
- DTB 内核命令行（chosen bootargs）实际值：
  `console=ttyS0,115200 earlycon=uart8250,mmio32,0x98007800,115200,27000000 loglevel=8 ignore_loglevel clk_ignore_unused mem=3879M`
  （U-Boot 自身 `kernelargs` 里的 `root=/dev/mmcblk0p2...` 是 iStoreOS 用的；fnOS 内核内嵌 initramfs 会自行找 btrfs `rootfs` 挂载，不依赖这些参数）

### 2.2 DTB 内存保留（关键！）

DTB 的 `reserved-memory` 节点包含：

```dts
ramhole@88000000 {
    reg = <0x88000000 0x02200000>;   /* 34 MiB，覆盖实测坏区 0x88100000–0x8A100000 并前后各留 1MiB */
    no-map;
};
```

- 现象：不加此保留时，内核把 32MiB 坏页分配出去，会随机出现 `_compound_head` / `follow_page_mask` 崩溃、squashfs 解压失败、tmpfs SIGBUS、init 被杀重启等，看似千奇百怪，根因都是物理内存坏区。
- 加上后内核日志：`OF: reserved mem: 0x88000000..0x8a1fffff (34816 KiB) nomap non-reusable ramhole@88000000`，`/proc/iomem` 显示 `88000000-8a1fffff : reserved`，`MemTotal` 约 3,747,844 kB。
- snapshot：`btrfs`、tmpfs 3.4GB、SATA 6GB 缓冲读压力测试全部通过。

### 2.3 SATA 系统盘 `/dev/sda`（GPT，label-id `2F87267F-271E-4808-932C-9E85F9B8369E`）

| 分区 | 起始扇区 | 大小 | 内容 |
|---|---|---|---|
| `sda1` | 2048（1 MiB） | 134,217,728 扇区 = 64 GiB | btrfs `rootfs`，UUID `d10a1f53-0389-43d1-95da-471b90d8b727`，`subvol=/root`（subvolid 256）挂载 `/`；原 `p2.img` 镜像写入后在线 `btrfs filesystem resize 68719476736 /` 扩到 64G；当前已用约 2.4GB |
| `sda2` | 134,219,776 | 115,849,216 扇区 = 55.21 GiB | 类型 `Linux RAID`，`md0`（raid1，1 盘，Basic）UUID `d82096e6:95cbaaf4:8b9fa401:3846dbd9` → PV `/dev/md0` → VG `trim_553a3210_7dfb_40d7_b513_c60969a3d931`（UUID `xzKE7N-OQiu-uD6j-0uXw-wM00-i1gK-DkjGdG`）→ LV `0`（`<55.21g`）→ `/dev/mapper/trim_553a3210_7dfb_40d7_b513_c60969a3d931-0`，btrfs fsid `2bc5fd5a-30fb-45f9-a057-a39f0c31fd15`，挂载 `/vol1`（存储空间 1，可用约 54G，当前空） |
| 其余 | — | 约 24 KiB（GPT 尾备份） | — |

- `/etc/fstab` 只挂根：
  `UUID=d10a1f53-0389-43d1-95da-471b90d8b727 / btrfs defaults,noatime,compress=zstd 0 1`
  `tmpfs /tmp tmpfs defaults,nosuid 0 0`
- fnOS 数据库 `trim` 的 `mount` 表有 1 条记录：`id=1, uuid='trim_553a3210_7dfb_40d7_b513_c60969a3d931-0'`，开机 `triminit` 据此维护 `/vol1` 并自动挂载（`/vol1/1000` 为管理员 uid=1000 的 btrfs 子卷，并有 `/fs/1000/{nfs,ftp}/vol1/1000` 等符号/挂载点）。
- 用户与账号：管理员 `lang`（uid 1000，密码见《00 总览》/敏感信息节）；`root` 临时密码 `<YOUR_ROOT_PASSWORD>`，`/root/.ssh/authorized_keys` 含本机部署用公钥（`your_ssh_key`）；`ssh.service` 已启用；Web 面板 `http://192.168.1.101:5666`。
- 系统版本：fnOS `1.2.0302`（`/usr/trim/etc/version`），内核 `6.6.54-gbe79582cba58-dirty #3 SMP PREEMPT Thu Dec 17 10:58:57 CST 2026 aarch64`，Debian 12 bookworm 根文件系统。

### 2.4 关键软件修复（已包含在整盘镜像与配置包中）

1. **内核禁用 IPv6**（`CONFIG_IPV6=n`）→ fnOS 的 nginx 默认配置监听 `[::]:5666` 会启动失败。
   - fnOS 自带两层自愈：`nginx` ELF 内嵌 `trim_recover` 模块每次 `-t`/启动会按模板重写 `/usr/trim/nginx/conf/nginx.conf`（模板写死 4 条 `listen [::]:...`）；`network_service` 的 `NgxMonitor` 每 ~30s 校验 `/usr/trim/nginx/sbin/nginx` 并会用 `/usr/trim/share/.restore/ng.zip` 把改过的 nginx 还原。
   - 修复方式（已做）：对 `/usr/trim/nginx/sbin/nginx` 内嵌模板中的 4 条 `listen [::]:` 首字节 `l`→`#`（等长字节补丁，补丁版 md5 `71148df29006b7e06e7ef8657ed56c91`）；把补丁版放到不受监控的 `/usr/local/sbin/nginx-noipv6`；用 `/etc/systemd/system/trim_nginx.service.d/override.conf` 覆盖 `ExecStartPre/ExecStart` 使用该二进制（`-p /usr/trim/nginx -c /usr/trim/nginx/conf/nginx.conf`）；原版 `/usr/trim/nginx/sbin/nginx` 保持不动，自愈机制不再触发。`trim_nginx` 监听 `0.0.0.0:5666/5667/80/443`。
2. **SSH 启用**：`ln -sf /lib/systemd/system/ssh.service /etc/systemd/system/multi-user.target.wants/ssh.service`；`root` 解锁并设临时密码；写入 `authorized_keys`。
3. **存储空间 1**：`/vol1`（sda2 55.2G，Basic/btrfs），DB `mount` 表 id=1。

---

## 三、备份目录内容清单（本文件夹）

```
./
├─ README_总说明.md                        ← 本文件（先看这里）
├─ SHA256SUMS.txt                          ← 全部大文件校验清单（sha256）
├─ 01_eMMC启动区与整盘\
│   ├─ emmc_boot_64MiB.bin                 ← eMMC 前 64MiB 原始镜像（含引导链/固件表/DTB/内核），可直接 dd 回写
│   ├─ emmc_boot_64MiB.bin.sha256
│   ├─ emmc_full_7818182656.img.zst        ← eMMC 整盘当前状态镜像（zstd 压缩，解压 7,818,182,656 B；含 iStoreOS 原分区）
│   ├─ emmc_full_7818182656.img.zst.sha256
│   ├─ emmc_parttable.sfdisk               ← eMMC MBR 分区表
│   ├─ 原始iStoreOS备份\                   ← 2026-12-16 备份的原厂整盘镜像（gz 357MB）+ info + sha256（想回退原厂时用）
├─ 02_SATA系统盘_sda\
│   ├─ sda_full_128035676160.img.zst       ← 128GB SSD 整盘当前状态原始镜像（zstd 压缩；解压正好 128,035,676,160 B）
│   ├─ sda_full_128035676160.img.zst.sha256
│   ├─ sda_parttable.sfdisk                ← 当前 GPT 分区表（64G sda1 + 55.2G sda2）
│   ├─ sda_btrfs_metadata.txt              ← btrfs/LVM/md0 状态记录
│   └─ sda_pt_before_119G原始分区表.txt    ← 调整前（单分区 119.2G）的分区表备份
├─ 03_配置与数据库\
│   ├─ fnos_configs_20261217.tar.gz        ← 关键配置/补丁/日志（/etc、/usr/trim/etc、nginx-noipv6、override.conf、/root/.ssh、/usr/trim/share/.restore、syslog/auth.log 等，2494 个文件）
│   ├─ trim_pg_dumpall.sql.gz             ← PostgreSQL 全库导出（trim/appcenter/ai_manager/trim_connect/open_gateway）
│   └─ meta_*.txt                          ← 分区/LVM/mdadm/btrfs/服务/dmesg 等现场快照
└─ 部署方案\
    ├─ 00_部署方案总览与硬件要求.md         ← 硬件/布局/原理/产物清单
    ├─ 01_从零部署刷机步骤.md               ← 拿到相同硬件如何从头刷成 fnOS（三条路线，含完整命令与校验）
    ├─ 02_灾难恢复与排错.md                 ← 变砖/换盘/丢存储空间/SSH/nginx 等的恢复步骤与已知坑
    ├─ 产物\
    │   ├─ 当前工作三件套\                  ← 刷 eMMC 用的 fnOS 引导三件套（内核+DTB+固件表，已验证哈希）
    │   ├─ vm_art\p2.img.gz                 ← 原始 fnOS rootfs 1.2.0302 镜像（7,508,852,736 B，gz 1.7GB）
    │   ├─ VM编译产物\                      ← 全部编译产物/中间镜像/日志（fnos_art、build_out、configs、tools、logs）
    │   └─ tftp_root_全部历史产物\           ← 移植期间所有 TFTP 产物（含各版本尝试文件，按需取用）
    ├─ 源码与补丁\
    │   ├─ 内核重编包\                      ← 9 个内核补丁 patches/0000..0008、build.sh、kernel.config、README
    │   ├─ DTS与中间镜像\                   ← clk2.dts、clk2_hole.dts、slim dtb、Image-6.6-squashfs-xz 等
    │   └─ uboot与参考源码\                 ← U-Boot/RTD 相关参考源码与工具（re 目录）
    ├─ 工具脚本\
    │   ├─ fnos_port脚本\                   ← 串口/TFTP/刷写/分析/DTB 修补/内核表生成脚本（Python）
    │   └─ (fetch_nc.py、ws_fnos.py、ws_full2.py、create_storage.py 等存取与 RPC 脚本)
    └─ 原始记录与日志\                      ← 飞牛移植分析.md、硬件逆向记录、DTS 路线、刷机方案、恢复手册、日志等完整记录
```

### 备份文件校验（核心，详见 `SHA256SUMS.txt`）

| 文件 | 大小 | SHA256 |
|---|---|---|
| `emmc_boot_64MiB.bin` | 67,108,864 B | `5c905fcf99f85ebe4064f2a6dee1b831a784773f4e3db98ef4b6b54d8272e5a9` |
| `emmc_full_7818182656.img.zst` | 345,404,320 B | `2e0e61dc75c92f4a88f6358bc53548803b7b3260606104d221ae9e0671efca6a` |
| `Image-6.6-fnos-toff.bin` | 16,089,096 B | `4d14edfb21cd20cadf82a54a476c6f6fea96535b70b8f1e7a7ed9271fca547ce` |
| `rtd1296-mea02-slim-clk2-hole-padded.dtb` | 53,248 B | `d48cb69e480f0ceba3939abad993b42ae2553f69ee74dd90bb344951a4c25c1f` |
| `fw_tbl_fnos_hole.bin` | 512 B | `6a8d7d58acc9d7360f1bd49fe9d1938f639148afa498e1d60d11fcaf03e56d28` |
| `p2.img.gz`（原始 rootfs） | 1,725,593,911 B | `154a08ecab05ebaec3ac917891ef5087290811c73b6791fdddfefd168030ce01` |
| `sda_full_128035676160.img.zst` | 2,314,307,791 B | `72dbf72d3300ce0023a3f1b6315d6ebedd0c6b48aa779be004a29b0b95c4e577` |
| `fnos_configs_20261217.tar.gz` | 80,532,959 B | `b5d7b0ff32756beeb9171bbe773fba3f0f1d71c03f7c949eccc1c2161327494d` |
| `trim_pg_dumpall.sql.gz` | 21,948 B | `5fff2b3901c65554850f4a0decd31ca7c1a1e144562363727f369e84fa315d35` |

> 镜像均为**精确字节级**：`emmc_full` 解压后必须是 `7,818,182,656` 字节；`sda_full` 解压后必须是 `128,035,676,160` 字节。
> 校验命令：Windows 下可用 `certutil -hashfile <file> SHA256`；Linux 下 `sha256sum -c ...`。

---

## 四、恢复场景速查

| 场景 | 用哪个备份 | 去哪看步骤 |
|---|---|---|
| **系统崩溃/换了一块新 SSD（或坏盘）**，板子还能进 U-Boot 或原厂 iStoreOS | `02_SATA系统盘_sda/sda_full_128035676160.img.zst` | 《02 灾难恢复》场景 3、4 |
| **eMMC 启动链被刷坏但 U-Boot 还在**（开机无反应/报错，串口能见 Realtek>） | `01/eMMC启动区与整盘/emmc_boot_64MiB.bin` 或三件套 | 《02 灾难恢复》场景 1 |
| **整块 eMMC 变砖/清空** | `01/emmc_full_7818182656.img.zst`（或先写 boot_64MiB + 恢复 SATA） | 《02 灾难恢复》场景 2 |
| **只有 fnOS rootfs 坏了**（能进 U-Boot/iStoreOS） | 从 `sda_full.img.zst` 中切出 sda1 段，或 `p2.img.gz` 重建 + 打补丁 | 《02 灾难恢复》场景 4、5 |
| **忘了密码 / SSH 连不上 / nginx 面板打不开** | 配置包 `fnos_configs` + 串口救援 | 《02 灾难恢复》场景 6 |
| **拿到另一台相同硬件，从原厂 iStoreOS 从零部署** | 整个 `部署方案\` + sda/emmc 镜像 | 《01 从零部署刷机步骤》 |
| **想恢复回原厂 iStoreOS** | `01/原始iStoreOS备份/istoreos_a02_full_20261216_184839.img.gz` | 原厂恢复手册（同目录）+ 整盘回写 |

---

## 五、重要说明与凭据（请妥善保管本目录）

- **初始化账号**：fnOS 管理员 `lang` / 密码 `<YOUR_FNOS_PASSWORD>`（uid 1000）；系统 `root` 临时密码 `<YOUR_ROOT_PASSWORD>`；SSH 公钥登录用的私钥是制作备份时电脑上的 `./for_vm/your_ssh_key`（**私钥未放进本备份**，但 root 密码可直接登录；配置包内含 authorized_keys，可自行替换）。
- **网络**：备份时板子 eth0 通过 DHCP 得到 `192.168.1.101`；若换网络环境 IP 会变，用串口或路由器查看。
- **不要点击 fnOS 的系统更新**：本机是 ARM 移植版，更新包面向 x86 官方硬件，可能覆盖 nginx 补丁/SSH/引导文件导致无法启动；如需禁止提醒可 `systemctl disable --now updatemgr` 并在 `/etc/hosts` 屏蔽 `apiv2-liveupdate.fnnas.com`、`hotfix-liveupdate.fnnas.com`。
- **已知硬件缺陷（本机）**：
  1. 物理内存 `0x88100000–0x8A100000` 32MiB 不可写 → 必须使用带 `ramhole@88000000` 的 DTB（本备份已含）；换到别的 ME-A02 若内存完好也建议保留此 DTB（仅少用 34MB 内存），除非重新测试。
  2. SATA 顺序缓冲读偶发返回 1 个 4KB 旧页（`O_DIRECT` 读正常；曾导致 `/usr/bin/git` btrfs csum 报错一次）——不影响日常使用但做完整性校验/备份时建议 `iflag=direct` 或 `O_DIRECT`；详见《02 灾难恢复》已知问题。
- **eMMC 原 iStoreOS**：p1–p4 分区数据未动（p1 原始 boot 数据、p2 squashfs、p3/p4 ext4 都在），但原 iStoreOS 的启动链原始区域（固件表/内核/DTB）已被 fnOS 三件套占据，所以 iStoreOS 不能直接启动；要回到原厂请用「原始iStoreOS备份」整盘回写。

---

## 六、上传到 NAS 后的完整性校验（必做）

本目录内附三个一键校验脚本，会逐字节核对 `SHA256SUMS.txt` 里全部 332 个文件，覆盖约 4.8GB 数据（约 1–3 分钟，取决于磁盘速度）：

| 脚本 | 适用环境 | 用法 |
|---|---|---|
| `verify_backup.sh` | Linux / 群晖 / 威联通 / 飞牛 NAS / WSL | 把整个目录上传到 NAS 后，`cd` 进目录执行 `sh verify_backup.sh` |
| `verify_backup.bat` | Windows | 双击运行（内部调用 `verify_backup.ps1`，已带 `ExecutionPolicy Bypass`）；看到「通过: 332 失败: 0」即可 |
| `verify_backup.ps1` | Windows PowerShell 5.1+ | 手动：`powershell -ExecutionPolicy Bypass -File verify_backup.ps1` |

- 判定标准：**必须 332/332 全部通过**才可用于灾难恢复；任何一项失败都要单独重新上传该文件再校验。
- 校验工具自身（`verify_backup.*`、`_暂停待办_*.txt`）以及 6 个 `.sha256` sidecar 不在清单内，属正常豁免；清单覆盖的是 332 个成品文件。
- 逐文件 sidecar 用法：Windows `certutil -hashfile <file> SHA256`，Linux `sha256sum <file>`，与 `.sha256` 文件内容比对即可。
- zstd 镜像解压：NAS/Windows 均建议用 7-Zip 26+ 或 `zstd -d`；解压后 `emmc_full` 应为 `7,818,182,656` 字节，`sda_full` 应为 `128,035,676,160` 字节。压缩时未写入原始大小（7-Zip 显示 `unknown-content-size`），这是正常的，不影响解压。
- 实测记录见根目录 `备份完整性验证报告.md`。
