/*
 * fnOS initramfs /init for ETSME ME-A02 (rtd1296, 6.6.54)
 *
 * Bootr hardcodes cmdline root=/dev/mmcblk0p2 rootfstype=squashfs init=/etc/init,
 * so we ignore cmdline entirely: this tiny /init finds the btrfs rootfs
 * (subvol=root), moves /dev /proc /sys, chroot()s into it and execs /sbin/init.
 *
 * Freestanding, raw aarch64 syscalls, no libc. ~ few KB.
 */
typedef unsigned long u64;
typedef long s64;

#define SYS_mount        40
#define SYS_chdir        49
#define SYS_chroot       51
#define SYS_write        64
#define SYS_nanosleep    101
#define SYS_execve       221
#define SYS_exit         93

#define MS_MOVE          8192

static inline long syscall5(long n, long a, long b, long c, long d, long e)
{
	register long x0 asm("x0") = a;
	register long x1 asm("x1") = b;
	register long x2 asm("x2") = c;
	register long x3 asm("x3") = d;
	register long x4 asm("x4") = e;
	register long x8 asm("x8") = n;
	asm volatile("svc #0"
		     : "+r"(x0)
		     : "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x8)
		     : "memory", "x5", "x6", "x7");
	return x0;
}

static unsigned long slen(const char *s)
{
	unsigned long n = 0;
	while (s[n])
		n++;
	return n;
}

static void msg(const char *s)
{
	syscall5(SYS_write, 1, (long)s, (long)slen(s), 0, 0);
}

static void msgdev(const char *pre, const char *dev, const char *post)
{
	msg(pre);
	msg(dev);
	msg(post);
}

void *memcpy(void *d, const void *s, unsigned long n)
{
	char *dd = d;
	const char *ss = s;
	while (n--)
		*dd++ = *ss++;
	return d;
}

void *memset(void *d, int c, unsigned long n)
{
	char *dd = d;
	while (n--)
		*dd++ = (char)c;
	return d;
}

static long mount1(const char *src, const char *tgt, const char *fst, long flags, const char *data)
{
	return syscall5(SYS_mount, (long)src, (long)tgt, (long)fst, flags, (long)data);
}

struct ts {
	long sec;
	long nsec;
};

static void sleep_ms(long ms)
{
	struct ts t;
	t.sec = ms / 1000;
	t.nsec = (ms % 1000) * 1000000;
	syscall5(SYS_nanosleep, (long)&t, 0, 0, 0, 0);
}

void _start(void)
{
	static const char *const devs[] = {
		"/dev/sda1",
		"/dev/mmcblk0p3",
		0
	};
	const char *rootdev = 0;
	int i, attempt;

	msg("\nfnos-init: starting\n");

	mount1("devtmpfs", "/dev", "devtmpfs", 0, "mode=755");
	mount1("proc", "/proc", "proc", 0, "");
	mount1("sysfs", "/sys", "sysfs", 0, "");

	for (attempt = 0; attempt < 150 && !rootdev; attempt++) {
		for (i = 0; devs[i]; i++) {
			if (mount1(devs[i], "/newroot", "btrfs", 0, "subvol=root") == 0) {
				rootdev = devs[i];
				break;
			}
		}
		if (!rootdev)
			sleep_ms(100);
	}

	if (!rootdev) {
		msg("fnos-init: ERROR: no btrfs rootfs found on sda1/mmcblk0p3\n");
		msg("fnos-init: trying fallback: exec /bin/sh\n");
		syscall5(SYS_chdir, (long)"/", 0, 0, 0, 0);
		for (;;)
			sleep_ms(1000);
	}

	msgdev("fnos-init: mounted btrfs rootfs from ", rootdev, " (subvol=root)\n");

	if (mount1("/dev", "/newroot/dev", 0, MS_MOVE, 0) != 0)
		mount1("devtmpfs", "/newroot/dev", "devtmpfs", 0, "mode=755");
	if (mount1("/proc", "/newroot/proc", 0, MS_MOVE, 0) != 0)
		mount1("proc", "/newroot/proc", "proc", 0, "");
	if (mount1("/sys", "/newroot/sys", 0, MS_MOVE, 0) != 0)
		mount1("sysfs", "/newroot/sys", "sysfs", 0, "");

	if (syscall5(SYS_chroot, (long)"/newroot", 0, 0, 0, 0) != 0) {
		msg("fnos-init: ERROR: chroot failed\n");
	} else {
		static char *const argv[] = { "/sbin/init", 0 };
		static char *const envp[] = {
			"HOME=/",
			"TERM=linux",
			"PATH=/sbin:/usr/sbin:/bin:/usr/bin",
			0
		};
		msg("fnos-init: chroot ok, exec /sbin/init\n");
		syscall5(SYS_chdir, (long)"/", 0, 0, 0, 0);
		syscall5(SYS_execve, (long)"/sbin/init", (long)argv, (long)envp, 0, 0);
		msg("fnos-init: ERROR: exec /sbin/init failed\n");
	}

	for (;;)
		sleep_ms(1000);
}
