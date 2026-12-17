# 02 · 灾难恢复与排错

> 📌 **公开仓库说明**：本文为移植过程的完整原始记录。文中提到的整盘镜像、rootfs 镜像（`p2.img.gz`）、配置/数据库备份等**二进制文件均未包含在本仓库**，账号/密码/IP 已脱敏为占位符（`<YOUR_*>`、`192.168.1.x`）。请按 [`kernel/build.sh`](../kernel/build.sh) 自行编译内核、合法获取 fnOS rootfs，并替换为你自己的凭据。

> 先看对照，再跳到对应场景。所有恢复都以本备份目录中的文件为准；操作前记下目标盘设备名，**写错盘会丢数据**。

## 0. 恢复场景对照表

| # | 现象 | 最可能原因 | 用哪个备份 | 跳到 |
|---|---|---|---|---|
| 1 | 通电无反应/串口停在 U-Boot/找不到 fnOS 启动项，但串口能看到 `Realtek>` 或启动阶段报错 | eMMC 启动三件套（固件表/DTB/内核）被刷坏或丢失 | `01/eMMC启动区与整盘/emmc_boot_64MiB.bin` 或 `部署方案/产物/当前工作三件套/` | 场景 1 |
| 2 | 板子彻底黑屏、串口无任何输出，疑似 bootloader/eMMC 整块损坏 | eMMC 引导区/0区被写坏、eMMC 损坏 | `01/eMMC启动区与整盘/emmc_full_7818182656.img.zst`（或 `emmc_boot_64MiB.bin`） | 场景 2 |
| 3 | 能进 U-Boot/原厂 iStoreOS，但启动 fnOS 时 btrfs 报 I/O/挂载失败、或换了新 SSD | SATA SSD 坏/被清空/换新盘 | `02_SATA系统盘_sda/sda_full_128035676160.img.zst` | 场景 3 |
| 4 | 内核能起来但 rootfs 损坏/误删文件/想回滚系统状态 | `/dev/sda1` btrfs 损坏或误改 | `sda_full` 中提取 sda1 段，或 `p2.img.gz` + 配置包/补丁 | 场景 4 |
| 5 | 系统能起，但「存储空间」不见了 / `/vol1` 未挂载 / 面板提示无存储空间 | sda2/md0/LVM 元数据丢失，或 `/vol1` 被删 | `sda_full` 整盘恢复，或按下文重建 sda2→md0→LVM→btrfs | 场景 5 |
| 6 | 忘记密码 / SSH 登不上 / Web 5666 打不开 | root 锁定、nginx 被还原、sshd 未启用 | 串口救援 + 配置包 + 补丁命令 | 场景 6 |
| 7 | 点了「系统更新」后异常 | 官方更新 x86 包覆盖 ARM 二进制/补丁 | 优先恢复 sda 整盘镜像回备份时状态 | 场景 3/4 + 第 8 节 |
| 8 | 运行中偶发文件读取错误（dmesg 出现 btrfs csum failed） | 本机 SATA 控制器顺序缓冲读偶发坏页（硬件/驱动层） | 用备份重写对应文件；重灾用整盘恢复 | 第 8 节 |

---

## 场景 1：eMMC 启动区损坏（U-Boot 还在）——最常见

### 1.1 确认能进 U-Boot（bootdelay=0 拦截办法）

- U-Boot 的 `bootdelay=0` 正常无法按键中断；实测方法：**复位/上电的同时，在串口持续高频发送 ESC (`\x1b`)**，直到出现 `Realtek>` 提示符（可能要按复位键/断电重上一次并一直发 ESC，持续 10s+ 即可进入）。
- 也可用 `python` 脚本（在备份 `工具脚本/fnos_port脚本/` 中有 `uboot_cmd.py`、`wait_reset_spam.py` 等参考写法；COM 口按实际改）。
- 进入后不要执行 `saveenv` 乱改环境；我们只做 tftp 读文件 + `rtkemmc write`。

### 1.2 U-Boot 重刷三件套（TFTP）

电脑起 TFTP 服务（根目录放 `当前工作三件套/` 三个文件；Windows 可用 tftpd64，Linux `atftpd`/`tftp_serve.py`），板子 U-Boot 里：

```
setenv ipaddr 192.168.1.250
setenv serverip 192.168.1.100
setenv netmask 255.255.255.0
ping 192.168.1.100

# 1) 固件表
tftp 0x20000000 fw_tbl_fnos_hole.bin
rtkemmc write 0x20000000 0x3100 0x200
rtkemmc read 0x20001000 0x3100 0x200
cmp.b 0x20000000 0x20001000 0x200

# 2) DTB
tftp 0x20000000 rtd1296-mea02-slim-clk2-hole-padded.dtb
rtkemmc write 0x20000000 0x3180 0xd000
rtkemmc read 0x20010000 0x3180 0xd000
cmp.b 0x20000000 0x20010000 0xd000

# 3) 内核（16,089,096B：15×1MiB + 尾 0x58008）
tftp 0x30000000 Image-6.6-fnos-toff.bin
rtkemmc write 0x30000000 0x59a8 0x100000
rtkemmc write 0x30100000 0x61a8 0x100000
rtkemmc write 0x30200000 0x69a8 0x100000
rtkemmc write 0x30300000 0x71a8 0x100000
rtkemmc write 0x30400000 0x79a8 0x100000
rtkemmc write 0x30500000 0x81a8 0x100000
rtkemmc write 0x30600000 0x89a8 0x100000
rtkemmc write 0x30700000 0x91a8 0x100000
rtkemmc write 0x30800000 0x99a8 0x100000
rtkemmc write 0x30900000 0xa1a8 0x100000
rtkemmc write 0x30a00000 0xa9a8 0x100000
rtkemmc write 0x30b00000 0xb1a8 0x100000
rtkemmc write 0x30c00000 0xb9a8 0x100000
rtkemmc write 0x30d00000 0xc1a8 0x100000
rtkemmc write 0x30e00000 0xc9a8 0x100000
rtkemmc write 0x30f00000 0xd1a8 0x58008

# 校验（若支持整段 read）：
rtkemmc read 0x40000000 0x59a8 0xf58008
cmp.b 0x30000000 0x40000000 0xf58008
reset
```
> 若 `cmp.b` 不支持大长度会报错，可跳过（用 Linux shell dd 路线校验更可靠）；`rtkemmc write` 第三参是**字节数**（十六进制），第二参是 **512B 块号**。
> 板子 RAM 在 U-Boot 阶段可用地址范围：`0x20000000`/`0x30000000`/`0x40000000` 均用于临时加载，不要写到 0x280000 以下。手动 `booti` 测试切记 `setenv initrd_high ffffffffffffffff`，否则 `lmb_alloc_base` 溢出会 `### ERROR ### Please RESET the board`。

### 1.3 若还能进原厂 iStoreOS shell

更简单：按《01》A-3 方式①用 `wget` + `dd` 写三件套并回读 sha256 校验，然后 `sync; reboot` 即可。

---

## 场景 2：eMMC 整盘变砖 / 清空 / 换 eMMC

需要 eMMC 编程器（或拆焊用 eMMC 读卡器），把备份镜像写回：

1. 解压 `01_eMMC启动区与整盘/emmc_full_7818182656.img.zst`（Windows 可用 7-Zip/zstd；Linux `zstd -dc ... > emmc_full.img`），得到 **7,818,182,656 字节** raw 镜像，sha256 校验压缩包 `2e0e61dc...efca6a`。
2. 用编程器工具写入整颗 eMMC（从偏移 0 开始，写满 7,818,182,656 字节）。
   - 若只救启动且保留原 iStoreOS：可只写 `emmc_boot_64MiB.bin` 到 eMMC 偏移 0（前 64MiB，含 bootcode/FSBL/BL31/LK/U-Boot/固件表/DTB/内核）；p1 起点 0x3B78000 之后原分区不动。
3. 仅想恢复**原厂 iStoreOS**：写 `01_原始iStoreOS备份/istoreos_a02_full_20261216_184839.img.gz` 解压后整盘写入（7.28GiB），按同目录 `恢复手册.md` 操作。
4. 刷回后确认 eMMC 容量/型号 `8GTF4R`、`7,818,182,656` 字节（部分编程器会自动处理坏块/保留区，建议用原芯片同型号）。

> eMMC 内容布局提醒：raw 引导区（0–0x3B78000，约 59.5MiB）含 fnOS 启动链；p1 起点 0x3B78000 之后是原厂 4 个 MBR 分区（p1 原始 boot 数据、p2 iStoreOS squashfs、p3/p4 ext4），本备份保留未动。

---

## 场景 3：SATA SSD 损坏 / 换新盘 / 整盘清空（推荐整盘镜像恢复）

### 3.1 拆盘写（最稳，不依赖板子）

在 Linux（VM/Ubuntu Live/WSL 直通）里：
```bash
sha256sum -c sda_full_128035676160.img.zst.sha256
lsblk -o NAME,SIZE,MODEL,SERIAL
zstd -dc sda_full_128035676160.img.zst | sudo dd of=/dev/sdX bs=4M conv=fsync status=progress
sync; sudo blockdev --rereadpt /dev/sdX || sudo partprobe /dev/sdX
sudo sfdisk -l /dev/sdX
```
- 目标盘容量必须 ≥ `128,035,676,160` 字节；写完后 sda1（64GiB，offset 1MiB）、sda2（55.2GiB）、GPT 全部恢复，装回板子开机即为备份时状态（账号、存储空间、补丁全在）。
- Windows 可先 `zstd.exe -d sda_full_128035676160.img.zst -o sda_full.img` 得到 119.2GiB raw（需足够临时空间），用 Rufus/Etcher DD 模式写入 USB-SATA 硬盘。

### 3.2 板子在位时网络写盘（原厂 iStoreOS 或救援环境）

```bash
# 电脑 Linux 端（发未压缩流，板子无需 zstd）：
zstd -dc sda_full_128035676160.img.zst | nc -l -p 9999
# 板子 shell 端：
umount /dev/sda* 2>/dev/null; sync
nc 192.168.1.100 9999 | dd of=/dev/sda bs=4M conv=fsync
sync
```
或者板子有 `zstd`+`wget` 时：`wget -O - http://192.168.1.100:8000/sda_full_128035676160.img.zst | zstd -dc | dd of=/dev/sda bs=4M conv=fsync`。

### 3.3 只写 sda1 的提取方法（其余分区保留）

解压流按偏移切出 sda1（64GiB）：
```bash
# 方法 A：Linux 直接写回 sda1（PC 端）
zstd -dc sda_full_128035676160.img.zst | dd bs=1M skip=1 count=65536 status=none | nc -l -p 9999
# 板子端：
nc 192.168.1.100 9999 | dd of=/dev/sda1 bs=1M conv=fsync
```
（sda1 起点字节偏移 = 2048×512 = 1,048,576 B（1 MiB），大小 64 GiB = 65,536 MiB。）

---

## 场景 4：只坏 fnOS rootfs（sda1）

按场景 3.3 用 sda_full 镜像恢复 sda1 即可（sda2 存储空间保留）；或者：
1. 按《01》路线 B 用 `p2.img.gz` 重写 sda1（新的 btrfs，原数据不保留），启动后 `btrfs filesystem resize 68719476736 /`。
2. 从 `03_配置与数据库/` 恢复关键配置：`tar xzf fnos_configs_20261217.tar.gz -C /`、导入 DB：`zcat trim_pg_dumpall.sql.gz | sudo -u postgres psql -f -`（全新系统可跳过 DB 导入，改用初始化向导；**不要**把旧 DB 导到不同管理员账号的新系统上，可能不一致）。
3. 按《01》B-4/B-5 重做 nginx 补丁与存储空间。

---

## 场景 5：存储空间（/vol1）丢失 / 重建

### 5.1 优先：整盘恢复 sda（场景 3）

### 5.2 仅重建 sda2 存储空间（rootfs/DB 完好时）
前提：sda 分区表仍有 sda2（或按 `sda_parttable.sfdisk` 恢复 sda2 条目）、DB `mount` 表有记录 `id=1, uuid=trim_553a3210_7dfb_40d7_b513_c60969a3d931-0`。

```bash
# 0) 确认设备与残留
lsblk -o NAME,SIZE,FSTYPE /dev/sda
# 若 sda2 不存在，先建 sda2（起始扇区 134219776，占满剩余）：
#   sfdisk /dev/sda < sda_parttable.sfdisk    # 会重建整张 GPT（仅当盘为空时用）
# 清理旧残留
umount /vol1 2>/dev/null
dmsetup remove trim_553a3210_7dfb_40d7_b513_c60969a3d931-0 2>/dev/null
vgchange -an trim_553a3210_7dfb_40d7_b513_c60969a3d931 2>/dev/null
vgremove -y trim_553a3210_7dfb_40d7_b513_c60969a3d931 2>/dev/null
mdadm --stop /dev/md0 2>/dev/null
wipefs -a /dev/sda2

# 1) 按 fnOS 原步骤重建（顺序/参数必须一致！）
mdadm --create /dev/md0 --metadata=1.2 --run --force --level=1 --raid-devices=1 --bitmap=lockless /dev/sda2
pvcreate /dev/md0
vgcreate trim_553a3210_7dfb_40d7_b513_c60969a3d931 /dev/md0
lvcreate -l +100%FREE -n 0 -y trim_553a3210_7dfb_40d7_b513_c60969a3d931
mkfs.btrfs -f /dev/mapper/trim_553a3210_7dfb_40d7_b513_c60969a3d931-0

# 2) 挂载点（同一 boot 内）
mkdir -p /vol1 && chmod 755 /vol1 && chown root:root /vol1
mount /dev/mapper/trim_553a3210_7dfb_40d7_b513_c60969a3d931-0 /vol1

# 3) 重启
sync; reboot
```
- **VG 名称**必须等于 DB 中 `mount.uuid` 的前半段（`trim_553a3210_7dfb_40d7_b513_c60969a3d931`，LV 名 `0`，dm 名即 `trim_...-0`），否则不会自动挂到 `/vol1`。
- 若你重建时用了别的 VG 名，可改 DB 匹配：
  ```bash
  sudo -u postgres psql -d trim -c "UPDATE mount SET uuid='<新VG名>-0' WHERE id=1;"
  ```
- 若 DB `mount` 表为空（比如整盘恢复的是原始 p2.img 无存储记录）：直接 `mkdir -p /vol1` 后到 Web 面板「创建存储空间」或跑 RPC 脚本重新创建（此时会生成新 UUID，DB 自动写入）。
- 重启后 fnOS 的 `triminit` 会自动创建 `/vol1/1000` 子卷及 `/fs/...` 挂载点。

---

## 场景 6：忘记密码 / SSH 连不上 / Web 5666 打不开

### 6.1 串口直接进（系统能启动时）
- 串口 115200 等到 `trim login:`；登录 root（密码 `<YOUR_ROOT_PASSWORD>`；若被改过/锁定：进救援模式，见 6.2）。
- SSH 登录失败/公钥不认：
  ```bash
  grep '^root:' /etc/shadow | cut -c1-30           # 若为 root:! 表示被锁
  echo 'root:<YOUR_ROOT_PASSWORD>' | chpasswd                # 解锁 + 重设
  mkdir -p /root/.ssh && chmod 700 /root/.ssh
  # 把 authorized_keys 写回（可从配置包提取：tar xzf fnos_configs_20261217.tar.gz -C / root/.ssh）
  ln -sf /lib/systemd/system/ssh.service /etc/systemd/system/multi-user.target.wants/ssh.service
  systemctl daemon-reload && systemctl start ssh
  ss -ltnp | grep ':22 '
  ```
- Web 5666 打不开：
  ```bash
  systemctl status trim_nginx --no-pager -l
  cat /usr/trim/nginx/logs/error.log | tail
  # 若报 socket() [::]:5666 failed (Address family not supported...) → nginx 补丁丢了，按《01》B-4 重新打补丁
  # 若 nginx 二进制被还原成原版：确认 /etc/systemd/system/trim_nginx.service.d/override.conf 还在，且 /usr/local/sbin/nginx-noipv6 存在（md5 71148df29006b7e06e7ef8657ed56c91）；重启 trim_nginx 即可（不要覆盖 /usr/trim/nginx/sbin/nginx）
  ```
- 管理员账号 `lang` 忘记密码：fnOS 首次初始化后密码存数据库/PAM；可先用 root SSH 进系统，通过 Web 面板「忘记密码」走绑定邮箱流程（本机无邮箱绑定），或重装/恢复 rootfs 镜像到备份状态（lang 密码即 `<YOUR_FNOS_PASSWORD>`）。

### 6.2 系统起不来 / root 被锁：救援 initramfs（U-Boot 手动 booti）

救援文件：`部署方案/产物/VM编译产物/fnos_art/rescue.uimg`（及其源 `rescue.cpio.gz`、`rescue_init.c`；`tftp_root_全部历史产物/` 也有一份）。
U-Boot 下：
```
setenv ipaddr 192.168.1.250
setenv serverip 192.168.1.100
setenv netmask 255.255.255.0
setenv initrd_high ffffffffffffffff        # 必须！否则 lmb_alloc_base 溢出 hang
tftp 0x2100000 rtd1296-mea02-slim-clk2-hole-padded.dtb
tftp 0x4000000 rescue.uimg                 # 必须是 legacy uImage 格式的救援 initramfs
tftp 0x30000000 Image-6.6-fnos-toff.bin
booti 0x30000000 0x4000000 0x2100000
```
进入救援 root shell 后（bash，已 chroot 到 sda1 rootfs）：
```bash
mount -t proc proc /proc; mount -t sysfs sysfs /sys; mount -t devtmpfs devtmpfs /dev
ip link set lo up; ip link set eth0 up
ip addr add 192.168.1.211/24 dev eth0     # 临时 IP
mkdir -p /root/.ssh /run/sshd
echo 'ssh-ed25519 AAAA...（你的公钥） your-device-id' >> /root/.ssh/authorized_keys
chmod 700 /root/.ssh; chmod 600 /root/.ssh/authorized_keys
echo 'root:<YOUR_ROOT_PASSWORD>' | chpasswd
/usr/sbin/sshd -p 2222 -o PermitRootLogin=yes -o PasswordAuthentication=no -o UsePAM=no -E /tmp/sshd.log
# 之后可从电脑：ssh -p 2222 root@192.168.1.211
```
> 救援 init 会挂载 btrfs rootfs 的 `subvol=/root` 并 chroot；修完后 `reboot` 正常启动。注意救援 shell 下 `ip` 配置非持久。

---

## 7. 单项修补速查（可能用到的命令）

| 项目 | 位置/命令 |
|---|---|
| nginx IPv4 补丁 | `/usr/local/sbin/nginx-noipv6`（md5 `71148df29006b7e06e7ef8657ed56c91`）；drop-in `/etc/systemd/system/trim_nginx.service.d/override.conf`；原版 `/usr/trim/nginx/sbin/nginx` 保持不动；`systemctl daemon-reload && systemctl restart trim_nginx` |
| SSH 启用 | `ln -sf /lib/systemd/system/ssh.service /etc/systemd/system/multi-user.target.wants/ssh.service` |
| root 解锁 | `echo 'root:<YOUR_ROOT_PASSWORD>' | chpasswd` |
| 存储挂载点 | `/vol1` 存在且 DB `mount` 有记录；重启由 `triminit` 管理 |
| 关键配置打包 | `tar xzf 03_配置与数据库/fnos_configs_20261217.tar.gz -C /`（含 /etc、/root/.ssh、/usr/trim/etc、nginx 补丁等） |
| 数据库导入 | `zcat 03_配置与数据库/trim_pg_dumpall.sql.gz | sudo -u postgres psql -f -`（覆盖同版本系统前先备份现库；**仅建议恢复到同源整盘或同版本重建后**） |

---

## 8. 已知问题与重要注意（必读）

### 8.1 物理内存坏区（已规避，不可去掉）
- 本机 RTD1296PB 的物理内存 `0x88100000–0x8A100000`（32MiB）不可写，必须使用带 `reserved-memory ramhole@88000000` 的 DTB（本备份 DTB 已含）。特征日志：
  - 正常：`OF: reserved mem: 0x88000000..0x8a1fffff (34816 KiB) nomap non-reusable ramhole@88000000`
  - 未保留时：各种内核崩溃（`_compound_head`、`follow_page_mask`、`__split_huge_pmd`、squashfs xz 解压失败、tmpfs SIGBUS、init 被杀重启）。
- 不要随意替换成无 ramhole 的 DTB；若修改 DTB，记得同步 `fw_tbl_fnos_hole.bin` 的 DTB 条目 size/sha256 与 checksum。
- `mem=3879M` 也是必要参数（配合保留区与减小 CMA/高地址范围），不要删除。

### 8.2 SATA 顺序缓冲读偶发 1 页旧数据（硬件/驱动层问题，当前未根治）
- 现象：对 `/dev/sda` 做**顺序缓冲读**（page cache）时，偶发某 1 个 4KB 页返回旧/错误内容；同一位置用 `O_DIRECT` 读取正确；eMMC 无此现象。曾在一次启动后导致内核对 `/usr/bin/git` 报 `BTRFS warning/error (device sda1): csum failed ...`（读到坏页触发 btrfs 校验失败），随后读取该文件返回 EIO/异常。
- 影响：全盘 `md5sum/sha256sum`（经 page cache）可能不稳定；日常使用基本无感，但**做备份/校验/重要文件复制**建议：
  - 读取用 `dd iflag=direct` / `O_DIRECT`（本备份制作时整盘镜像就是 `iflag=direct`）；
  - 若 `dmesg` 出现 `BTRFS ... csum failed`（一般伴随某 inode）：找出对应文件（`find / -inum <ino>`，注意 inode 是 subvol 内编号），从备份重拷该文件/从配置包恢复；严重时从 `sda_full` 恢复 sda1；偶尔重启也可清除 page cache 重新读。
  - 该问题不影响已写入数据的持久性（O_DIRECT/落盘内容校验一致），只影响个别缓冲读返回；不遇突发高 IO 基本稳定。
- 若你有能力折腾，后续可研究：SATA AHCI 驱动/DMA 对齐、关闭 readahead（`/sys/block/sda/queue/read_ahead_kb=0` 可减少触发但速度变慢，此前临时测试有效）、或内核参数 `libata.force=...` 等；目前保持默认 128。

### 8.3 切勿点击「系统更新」
- 官方更新面向 x86 硬件，ARM 移植版应用后可能：
  1) 覆盖 `/usr/trim` ARM 二进制导致服务全挂；
  2) 还原 nginx 补丁/自愈机制，面板 5666 无法监听（IPv6 不支持）；
  3) 重写 rootfs 配置/SSH/root 锁定；
  4) 最坏改引导文件直接变砖。
- 当前 `updatemgr.service` 仍在运行，可能弹提醒；建议执行（可选）：
  ```bash
  systemctl disable --now updatemgr
  grep -q 'apiv2-liveupdate.fnnas.com' /etc/hosts || cat >> /etc/hosts <<'EOF'
  127.0.0.1 apiv2-liveupdate.fnnas.com hotfix-liveupdate.fnnas.com event.fnnas.com
  EOF
  ```
- 若已误点更新：优先从 `02_SATA系统盘_sda/sda_full_128035676160.img.zst` 恢复 sda1（或整盘）；eMMC 引导没动通常还能开机；按《02》场景 3/4 操作。

### 8.4 启动/U-Boot 相关坑
- U-Boot `bootdelay=0` 无法按键停：复位/上电同时串口狂发 ESC 进入 `Realtek>`（本备份 `工具脚本/fnos_port脚本/` 有现成串口脚本可改 COM 号）。
- 手动 `booti` 不带或未设 `initrd_high` 会尝试重定位 initrd → `lmb_alloc_base(0xffffffffffffffff)` 失败 `### ERROR ### Please RESET the board ###`（需硬件复位）；设 `setenv initrd_high ffffffffffffffff` 可避免。
- U-Boot 网段需与 TFTP/HTTP 服务器同网段；默认本机示例 U-Boot 静态 `192.168.1.250/24`，server `192.168.1.100`。
- 不要覆盖 U-Boot 自身区域（eMMC 前 ~6MB）与 Golden 固件表（0x628000）；只刷 Normal 表 0x620000、DTB 0x630000、内核 0xB35000。
- 内核大小必须 ≤ `0xFFFFFF`（24-bit 固件表限制，16MiB-1）；当前 fnOS 内核 `0xF58008`（约 15.34MiB）符合；重编后若超限需裁剪。

### 8.5 fnOS 特有行为（与存储空间相关）
- 开机 `triminit` 会删除数据库中不存在的 `/volN` 目录（未在 DB 的 mount 记录会被清理）；所以**新建存储空间时 `/vol1` 必须存在且在同一次开机里完成**，成功后 DB 有记录重启安全。若发现 `/vol1` 在创建时不存在：先 `mkdir -p /vol1` 再重试。
- 系统盘剩余空间只能组成**一个独立的存储空间（Basic/Linear 单盘）**，不能和别的盘组 RAID 或扩容（fnOS 规则）。本机 sda2 即如此。
- 存储空间 1 的 UUID 必须与 DB `mount.uuid` 一致（`trim_553a3210_7dfb_40d7_b513_c60969a3d931-0`）；重建时用相同 VG/LV 名，或改 DB。
- 若首次启动时 Web 打不开是预期（IPv6 nginx 问题），按《01》B-4 打补丁；不要以为是内核/网络坏了。
- `trim_nginx` 自愈机制：`network_service` 的 `NgxMonitor` 会校验并还原 `/usr/trim/nginx/sbin/nginx`、重写 `nginx.conf`；不要直接改 `nginx.conf`/原版二进制，用 drop-in + `/usr/local/sbin/nginx-noipv6` 方式（已配置好）。

### 8.6 其他
- **时区**：系统为 Asia/Shanghai（CST）。
- **eMMC 原 iStoreOS**：p1–p4 分区数据还在，但原启动链裸区被 fnOS 三件套覆盖，iStoreOS 不可直接启动；要回原厂用 `01_原始iStoreOS备份` 整盘回写。
- **SSH 慢/卡**：本机曾出现 SSH 公钥认证阶段偶发等待很久（串口正常）；原因与 SATA 读异常/系统启动后短时 IO 有关，重试或串口处理即可；不影响已登录会话。
- **升级/重编后重新生成产物**：修改内核须同步固件表；修改 DTB 须同步固件表 DTB 条目；所有改动后的 eMMC 回读 sha256 必须与下表一致（当前工作版本）：

| 区域 | 回读命令（板子 Linux shell） | 期望 SHA256 |
|---|---|---|
| 固件表 | `dd if=/dev/mmcblk0 bs=512 skip=$((0x3100)) count=1 2>/dev/null \| sha256sum` | `6a8d7d58acc9d7360f1bd49fe9d1938f639148afa498e1d60d11fcaf03e56d28` |
| DTB | `dd if=/dev/mmcblk0 bs=512 skip=$((0x3180)) count=104 2>/dev/null \| sha256sum` | `d48cb69e480f0ceba3939abad993b42ae2553f69ee74dd90bb344951a4c25c1f` |
| 内核 | `dd if=/dev/mmcblk0 bs=4096 skip=2869 count=3929 2>/dev/null \| head -c 16089096 \| sha256sum` | `4d14edfb21cd20cadf82a54a476c6f6fea96535b70b8f1e7a7ed9271fca547ce` |

---

## 9. 常用诊断命令集合

```bash
# 系统/内核/启动
uname -a; uptime; dmesg | grep -Ei "ramhole|btrfs|sda|md0|panic|error" | tail -40
cat /proc/cmdline
findmnt -no SOURCE,FSTYPE,OPTIONS /

# 存储全貌
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,PARTTYPENAME,UUID
cat /proc/mdstat; mdadm --detail /dev/md0
pvs; vgs; lvs; cat /etc/lvm/backup/trim_*
btrfs filesystem show; btrfs filesystem usage /

# 服务/面板
systemctl --failed --no-pager
systemctl is-active trim_main trim_nginx ssh trim_init
journalctl -b -u trim_nginx --no-pager | tail -20
ss -ltn | grep -E ':5666|:5667|:80 |:443 |:22 '

# fnOS 数据库
cd /tmp && sudo -u postgres psql -d trim -c "select id,uuid,comment from mount;"
```
