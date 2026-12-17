# 01 · 从零部署刷机步骤（相同硬件 → 当前 fnOS 状态）

> 📌 **公开仓库说明**：本文为移植过程的完整原始记录。文中提到的 `Image-6.6-fnos-toff.bin`、`p2.img.gz`、`sda_full_*.img.zst`、`emmc_*.bin` 等**二进制文件均未包含在本仓库**（版权与体积原因）。内核请按 [`kernel/build.sh`](../kernel/build.sh) 自行编译，fnOS rootfs 请自行合法获取。本仓库提供的是编译方法、DTS、补丁与操作步骤。文中账号/密码/IP 已脱敏为占位符（`<YOUR_*>`、`192.168.1.x`），请替换为你自己的值。
>
> 目标：一台同款 ETSME ME-A02（原厂 iStoreOS 或 eMMC 损坏的砖机）+ 一块 128GB SATA SSD，最终得到与备份源机完全一致的系统：
> fnOS 1.2.0302 / 内核 `6.6.54-gbe79582cba58-dirty #3` / 账号 `lang` / 存储空间 `/vol1`（55.2G）/ Web 5666 + SSH 可用 / 带内存坏区 `ramhole` 保护。
>
> **重要前提**：全程不要用官方系统更新；不要升级内核/DTB/固件表（除非按本方案重新生成并校验 checksum）。

---

## 0. 通用准备

### 0.1 串口与网络

- 用 USB-TTL 接板子调试串口：**115200 8N1**，无流控；Windows 记录 COM 口号（本机为 COM5）。
- 板子网口接与电脑同一交换机/路由器；本方案命令示例假设：
  - 电脑（部署主机，Windows/Linux）：`192.168.1.100`
  - 板子（iStoreOS/fnOS 运行时）：DHCP 或手动设为 `192.168.1.101`；U-Boot 下用 `192.168.1.250`
  - 如果你的网段不同，全文替换为实际 IP。
- 电脑上把本目录的 `产物/当前工作三件套/` 与 `02_SATA系统盘_sda/` 等文件放到一个 HTTP 根目录，例：
  ```bash
  # Linux/VM: 把需要的文件放同一目录
  cd /path/to/files   # 内含 Image-6.6-fnos-toff.bin、dtb、fw_tbl、p2.img.gz、sda_full_*.img.zst
  python3 -m http.server 8000
  ```
- 也可以直接拆下 SSD + 用 USB-SATA 接电脑写入（最直观）。

### 0.2 三种部署路线选择

| 路线 | 适用场景 | 耗时 | 说明 |
|---|---|---|---|
| **A：整盘克隆（推荐）** | 有原厂 eMMC（iStoreOS 可启动）或能进 U-Boot；SSD 可拆或可网络写 | 10–20 分钟 | 直接写 `sda_full_128035676160.img.zst` 新 SSD + 向 eMMC 写三件套 → 开机即完全一致 |
| **B：从原始镜像重建** | 想从头构建/自定义账号/研究补丁 | 30–60 分钟 | 写 `p2.img.gz` 到 sda1 + 三件套 → 首次启动 → 打 nginx/SSH 补丁 → 建存储空间 |
| **C：eMMC 变砖救援** | 板子完全黑屏/无 U-Boot | 视工具 | 用 eMMC 编程器写 `emmc_full_7818182656.img.zst` 或 `emmc_boot_64MiB.bin`，详见《02 灾难恢复》 |

---

## 路线 A：整盘克隆（最快，结果与源机 100% 一致）

### A-1. 准备目标板

1. 确保目标板是原厂状态（eMMC 有 iStoreOS 引导与系统）或至少 eMMC 引导区可用；若 eMMC 引导区已坏，先按路线 C/《02》恢复 eMMC 引导三件套。
2. 可选：把目标板 eMMC 的备份做好（原厂镜像见 `01_原始iStoreOS备份/`，可不做）。
3. **目标 SSD**：建议直接拆下（或使用新 SSD）接电脑写入；若不想拆盘，用 A-2b 网络写盘。

### A-2a. 在电脑（Linux/VM/WSL）写 SSD 整盘镜像（最简单）

```bash
# 1) 校验压缩包（可选但强烈建议）
sha256sum -c sda_full_128035676160.img.zst.sha256
zstd -t sda_full_128035676160.img.zst

# 2) 确认目标盘设备名（务必小心，写错会毁数据！）
lsblk -o NAME,SIZE,MODEL,SERIAL
# 假设目标 SSD 为 /dev/sdX（USB-SATA 转接）

# 3) 解压并整盘写入
zstd -dc sda_full_128035676160.img.zst | sudo dd of=/dev/sdX bs=4M conv=fsync status=progress

# 4) 写入后刷新分区表并验证
sudo blockdev --rereadpt /dev/sdX || sudo partprobe /dev/sdX
sudo sfdisk -l /dev/sdX
# 预期：Disk 128,035,676,160 字节；sda1 2048–134219775（64GiB）；sda2 134219776–250069646（55.2GiB）
```

Windows 下可：先用 `zstd.exe -d sda_full_128035676160.img.zst -o sda_full.img`（得到 119.2GiB 原始镜像，确保 E: 盘留 >120GB 临时空间），再用 **Rufus / balenaEtcher** 以 DD 模式写 USB-SATA 硬盘；或直接用 Linux Live/VM 执行上面命令更稳。

> 该镜像里已包含：64G btrfs 根文件系统（fnOS + 所有补丁 + 账号/数据库 + 存储空间记录）+ sda2 55.2G（md0/LVM/btrfs 存储空间 1）。写回后无需任何额外配置。

### A-2b. 不拆盘：在原厂 iStoreOS 里通过网络写 SSD

前提：目标板原厂 iStoreOS 能启动，串口/网络中能登录 root shell；PC 上 `nc` 可用且在同一网段。

```bash
# ---- 电脑端（Linux，发送解压后的原始字节流）----
zstd -dc sda_full_128035676160.img.zst | nc -l -p 9999
# 注：openbsd-netcat 为 `nc -l 9999`；老版本为 `nc -l -p 9999`；无 nc 可用 `ncat -l 9999 < <(...)`
# Windows 可用 Ncat： zstd.exe -dc img.zst | ncat -l 9999

# ---- 板子端（iStoreOS root shell，先停掉使用 sda 的进程/挂载）----
umount /dev/sda* 2>/dev/null
sync
nc 192.168.1.100 9999 | dd of=/dev/sda bs=4M conv=fsync
sync
```
> 如板子端有 `zstd`+`wget`（fnOS/部分 OpenWrt 有），也可：
> `wget -O - http://192.168.1.100:8000/sda_full_128035676160.img.zst | zstd -dc | dd of=/dev/sda bs=4M conv=fsync`

### A-3. 向 eMMC 写入 fnOS 启动三件套

两种方式任选：

#### 方式① 板子能进原厂 iStoreOS / 任意 Linux shell（推荐，已验证）

在板子串口 shell（或 SSH）执行：

```bash
# 把三件套下载到板子 /tmp（PC 上 HTTP 服务端口 8000）
wget -q http://192.168.1.100:8000/fw_tbl_fnos_hole.bin -O /tmp/fw.bin
wget -q http://192.168.1.100:8000/rtd1296-mea02-slim-clk2-hole-padded.dtb -O /tmp/dtb.bin
wget -q http://192.168.1.100:8000/Image-6.6-fnos-toff.bin -O /tmp/kernel.bin

# 1) 固件表 512B → eMMC 块 0x3100 (偏移 0x620000)
dd if=/tmp/fw.bin   of=/dev/mmcblk0 bs=512  seek=$((0x3100)) conv=notrunc,fsync
# 2) DTB 53248B（104 块）→ eMMC 块 0x3180 (偏移 0x630000)
dd if=/tmp/dtb.bin  of=/dev/mmcblk0 bs=512  seek=$((0x3180)) conv=notrunc,fsync
# 3) 内核 16,089,096B → eMMC 块 0x59A8 / 字节偏移 0xB35000（bs=4096 则 seek=2869）
dd if=/tmp/kernel.bin of=/dev/mmcblk0 bs=4096 seek=2869 conv=notrunc,fsync
sync

# 回读校验（必须与下表一致）
dd if=/dev/mmcblk0 bs=512 skip=$((0x3100)) count=1   2>/dev/null | sha256sum
#  → 6a8d7d58acc9d7360f1bd49fe9d1938f639148afa498e1d60d11fcaf03e56d28
dd if=/dev/mmcblk0 bs=512 skip=$((0x3180)) count=104 2>/dev/null | sha256sum
#  → d48cb69e480f0ceba3939abad993b42ae2553f69ee74dd90bb344951a4c25c1f
dd if=/dev/mmcblk0 bs=4096 skip=2869 count=3929 2>/dev/null | head -c 16089096 | sha256sum
#  → 4d14edfb21cd20cadf82a54a476c6f6fea96535b70b8f1e7a7ed9271fca547ce
```

> 注意：执行 `dd` 时不要动 eMMC 其他区域（尤其 0x0–0x61FFFF 的 bootcode/FSBL/BL31/LK/U-Boot，以及 p1 起点 0x3B78000 之后的 iStoreOS 分区）。不要抹 `hwsetting`（低区 blk 0x100 附近）。

#### 方式② U-Boot TFTP（iStoreOS 已不可用、但 U-Boot 可进入时）

1. 复位/上电同时，在串口持续发 ESC（或在复位后 0.3s 内反复发送 `\x1b`），直到出现 `Realtek>` 提示符。
   - 某些情况下串口 BREAK + `b` 也能复位触发；若进不去，先确认是原厂 U-Boot（不能刷坏）。
2. 设置网络与 TFTP（PC 当 TFTP 服务器，根目录放三件套）：
   ```
   setenv ipaddr 192.168.1.250
   setenv serverip 192.168.1.100
   setenv netmask 255.255.255.0
   ping 192.168.1.100
   ```
3. 写入：
   ```
   # 固件表
   tftp 0x20000000 fw_tbl_fnos_hole.bin
   rtkemmc write 0x20000000 0x3100 0x200
   rtkemmc read 0x20001000 0x3100 0x200
   cmp.b 0x20000000 0x20001000 0x200

   # DTB
   tftp 0x20000000 rtd1296-mea02-slim-clk2-hole-padded.dtb
   rtkemmc write 0x20000000 0x3180 0xd000
   rtkemmc read 0x20010000 0x3180 0xd000
   cmp.b 0x20000000 0x20010000 0xd000

   # 内核（16,089,096 字节，分 15×1MiB + 尾段 0x58008）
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
   ```
   > `rtkemmc write <内存地址> <块号> <字节长度>`（十六进制）。这是当年验证过的写法；写完可再 `tftp` 读取校验/或用 `rtkemmc read 0x40000000 0x59a8 0xf58008` + `cmp.b 0x30000000 0x40000000 0xf58008`（若单条 read 长度受限则分块）。
4. 注意：手动测试启动用 `setenv initrd_high ffffffffffffffff` 避免 `lmb_alloc_base` 溢出 hang；正常 `bootr` 重启不需要。

### A-4. 启动与验证

```bash
# 板子串口输入：
sync; reboot
```
串口（115200）应依次看到：
- `Linux version 6.6.54-gbe79582cba58-dirty #3 SMP PREEMPT ... aarch64`
- `OF: reserved mem: 0x88000000..0x8a1fffff (34816 KiB) nomap non-reusable ramhole@88000000`
- btrfs `rootfs` 挂载 `/` 成功；systemd 起来；`trim login:` 登录提示
- 网络：eth0 通过 DHCP 获得 IP（本机 `192.168.1.101`）

验证：
```bash
# 串口或 SSH
ssh root@192.168.1.101        # 密码 <YOUR_ROOT_PASSWORD>，或用制作机 your_ssh_key 密钥
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS /dev/sda   # sda1 64G / ; sda2 55.2G → md0 → LVM → /vol1
df -h / /vol1
systemctl is-active trim_nginx trim_main ssh      # 全部 active
curl -I http://192.168.1.101:5666/              # HTTP/1.1 200 OK
```
浏览器打开 `http://<板子IP>:5666`，用 `lang / <YOUR_FNOS_PASSWORD>` 登录，即可看到「存储空间 1」（约 54G 可用）。

---

## 路线 B：从原始镜像从零构建（不用整盘克隆）

> 适用：想用干净 rootfs 重建（不含源机数据库/旧日志），或研究补丁。
> 你需要：`p2.img.gz`（原始 fnOS 1.2.0302 rootfs）+ 当前工作三件套 + 下面补丁步骤。

### B-1. 分区并写 rootfs 到 sda1

目标板进入原厂 iStoreOS shell（或任意 Linux 维护环境），对 `/dev/sda` 操作：

```bash
# 方案 1：直接使用本备份的 GPT 表（适用于同尺寸 128GB SSD，建 64G sda1 + 55.2G sda2）
sfdisk /dev/sda < sda_parttable.sfdisk
partx -u /dev/sda || partprobe /dev/sda
# 方案 2：手工建（parted）
# parted -s /dev/sda mklabel gpt
# parted -s /dev/sda unit s mkpart primary 2048 134219775
# parted -s /dev/sda unit s mkpart primary 134219776 100%
# 注意命令可能因 parted 版本要求 end 用 100% 或 -1s，若报错用方案 1。

# 写 rootfs（PC 上 gzip -dc p2.img.gz | nc -l -p 9999，板子端：）
umount /dev/sda1 2>/dev/null
nc 192.168.1.100 9999 | dd of=/dev/sda1 bs=4M conv=fsync
sync
```
（或若板子有 gzip+wget：`wget -O - http://192.168.1.100:8000/p2.img.gz | gzip -dc | dd of=/dev/sda1 bs=4M conv=fsync`）

### B-2. 写 eMMC 三件套

同路线 A-3 方式①/②（三件套与校验值相同）。

### B-3. 首次启动并扩容

重启进入 fnOS（内核启动链与 A 相同）。首次启动时：
1. 串口看到 `trim login:` 后，先登录 `root`：此时 root 是锁定的（shadow 中 `root:!`）——用串口救援或等启动完后在控制台处理；更简单：**先不登录，浏览器打开 `http://<板子IP>:5666`**，首次会进入 fnOS 初始化向导，创建管理员（建议沿用 `lang` / `<YOUR_FNOS_PASSWORD>`；若用别的用户名密码，后续脚本相应修改）。如果 Web 打不开，是因为 nginx IPv6 补丁未打（见 B-4），先串口/控制台进系统处理。
   - 初始 rootfs 只有 6.99GiB btrfs（写在 64G 分区里），先在线扩容：
     ```bash
     btrfs filesystem resize 68719476736 /
     df -h /    # 应显示约 64G
     ```
2. 设置 root 密码/SSH：
   ```bash
   echo 'root:<YOUR_ROOT_PASSWORD>' | chpasswd
   mkdir -p /root/.ssh && chmod 700 /root/.ssh
   # 写入你的公钥（可用配置包 fnos_configs_20261217.tar.gz 里的 root/.ssh/authorized_keys，或自己 ssh-keygen）
   read -r -d '' KEY <<'EOF'
   ssh-ed25519 AAAA...（你的公钥） your-device-id
   EOF
   echo "$KEY" > /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys
   ln -sf /lib/systemd/system/ssh.service /etc/systemd/system/multi-user.target.wants/ssh.service
   systemctl daemon-reload && systemctl start ssh
   ```

### B-4. 修复 nginx IPv6 问题（必须）

内核无 IPv6，nginx 会因 `listen [::]:5666` 启动失败且自带两层自愈（详见《00》）：

```bash
python3 - <<'EOF'
p="/usr/trim/nginx/sbin/nginx"
d=bytearray(open(p,"rb").read())
i=0; n=0
while True:
    i=d.find(b"listen [::]:", i)
    if i<0: break
    d[i]=ord("#"); n+=1; i+=1
assert n==4, n
open("/usr/local/sbin/nginx-noipv6","wb").write(d)
import os; os.chmod("/usr/local/sbin/nginx-noipv6",0o755)
print("patched", n)
EOF
md5sum /usr/local/sbin/nginx-noipv6
# 期望：71148df29006b7e06e7ef8657ed56c91

mkdir -p /etc/systemd/system/trim_nginx.service.d
cat > /etc/systemd/system/trim_nginx.service.d/override.conf <<'EOF'
[Service]
ExecStartPre=
ExecStartPre=/usr/local/sbin/nginx-noipv6 -p /usr/trim/nginx -c /usr/trim/nginx/conf/nginx.conf -t
ExecStart=
ExecStart=/usr/local/sbin/nginx-noipv6 -p /usr/trim/nginx -c /usr/trim/nginx/conf/nginx.conf
EOF
systemctl daemon-reload
systemctl restart trim_nginx
systemctl is-active trim_nginx
ss -ltn | grep -E ':5666|:5667|:80 |:443 '
# 期望 nginx-noipv6 监听 0.0.0.0:5666/5667/80/443（原版 /usr/trim/nginx/sbin/nginx 保持不动）
```

### B-5. 创建存储空间 1（/vol1）

**关键坑**：fnOS 创建存储空间时要求挂载点目录 `/vol1` 已存在（否则报错 196616「mountpoint」）；而 `triminit` 开机时会删除数据库中不存在的 `/volN` 目录。所以必须在**同一次开机内**先建目录再创建，创建成功后 DB 记录存在，重启就不会被删。

```bash
mkdir -p /vol1 && chmod 755 /vol1 && chown root:root /vol1
```
然后：
- **方式 1（Web UI）**：打开 `http://<IP>:5666` → 系统设置 → 存储空间管理 → 创建存储空间 → 选择 `128GB SSD` 的「系统盘剩余空间」（55.2G）→ 文件系统 Btrfs → 模式 Basic → 按提示输入管理员密码格式化。成功即得存储空间 1。
- **方式 2（命令行 RPC 脚本，免点界面）**：把 `工具脚本/fnos_ws_rpc/`（或 `部署方案/工具脚本/fnos_port脚本/` 里对应的 `ws_full2.py`）放到一台 Linux/VM 上运行；脚本用 Web 管理员账号登录（`create_storage.py` 里记得先改用户名/密码/板子 IP）后自动调用 `stor.create`（参数 `level=1(Basic), fstype=btrfs, disks=["sda2"], password=管理员密码, comment=""`）。脚本依赖板子 `http://<板子IP>:5666`，不要在同一时刻用浏览器操作。

创建成功后验证：
```bash
mount | grep vol1
df -h /vol1
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS /dev/sda
```
应出现 `sda2 55.2G → md0 → trim_<随机uuid>-0 → /vol1`（btrfs，约 54G 可用）。

---

## 路线 B 附：如需重新编译内核 / 重新生成 DTB

- 内核重编（VM Ubuntu 22.04，4 核 8G 或以上）：解压 `源码与补丁/内核重编包/`，看其中 README，`bash build.sh`，产出 `Image-6.6-squashfs-xz-toff.bin`（注意：fnOS 当前使用的 #3 内核为 `Image-6.6-fnos-toff.bin`，hash 见上；重编后必须校验 `text_offset=0x280000` 且内核 < 16MiB-1！）。
- DTB 修改：`clk2_hole.dts` 用 `dtc -I dts -O dtb -p 1024` 编译得到小 dtb，再 padded 到 53248 字节（脚本见 `fnos_port`/工具）；必须包含 `ramhole@88000000`。修改后需同步更新 `fw_tbl_fnos_hole.bin` 的 DTB 条目 size/sha256/checksum（`mk_kernel_tbl.py` 或 `dtb_bootargs.py`）。
- 固件表生成：`mk_kernel_tbl.py <base_tbl> <new_kernel> <out_tbl>`（只更新 0x1B0 内核条目 size/sha+checksum，并断言 0xB0 DTB 条目不变）。

---

## 部署后验收清单（全部通过才算完成）

| 检查项 | 命令/方法 | 预期 |
|---|---|---|
| eMMC 固件表 | `dd if=/dev/mmcblk0 bs=512 skip=$((0x3100)) count=1 2>/dev/null \| sha256sum` | `6a8d7d58...56d28` |
| eMMC DTB | `... skip=$((0x3180)) count=104 ...` | `d48cb69e...25c1f` |
| eMMC 内核 | `... bs=4096 skip=2869 count=3929 \| head -c 16089096 \| sha256sum` | `4d14edfb...547ce` |
| 内核版本 | `uname -a` | `6.6.54-gbe79582cba58-dirty #3 SMP PREEMPT ... aarch64` |
| 内存保留 | `dmesg \| grep ramhole`；`grep -i 8a1fffff /proc/iomem` | `ramhole@88000000`；`88000000-8a1fffff : reserved` |
| 根分区 | `findmnt /`；`df -h /` | btrfs `rootfs` on `/dev/sda1`，64G，用约 2.4G |
| 存储空间 | `findmnt /vol1`；`df -h /vol1` | btrfs on `/dev/mapper/trim_...-0`，约 54G 可用 |
| 服务 | `systemctl is-active trim_nginx trim_main ssh` | 全部 `active` |
| Web 面板 | `curl -I http://<IP>:5666/` | `HTTP/1.1 200 OK`（nginx） |
| SSH | `ssh root@<IP>`（密码 `<YOUR_ROOT_PASSWORD>` 或公钥） | 登录成功 |
| 数据库 | `sudo -u postgres psql -d trim -tAc "select id,uuid from mount;"` | `1|trim_553a3210_7dfb_40d7_b513_c60969a3d931-0` |
| 账号 | Web 登录 `lang / <YOUR_FNOS_PASSWORD>` | 成功，可见存储空间 1 |

> 如果使用路线 B 且账号/存储空间 UUID 与上表不同：以你实际创建结果为准，其余项不受影响。
