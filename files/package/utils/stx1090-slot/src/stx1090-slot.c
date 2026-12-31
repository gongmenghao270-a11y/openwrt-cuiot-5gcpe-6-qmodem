// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * CUIoT 5GCPE-6 (STX1090) A/B dual-slot zone boot manager.
 *
 * Stock U-Boot 1.1.4 zone header at mtd5 (0x00400000, 1 MiB, PEB 128 KiB):
 *   0x00..0x03: Adler-32 (init=0) over bytes [0x04..0x0A10), little-endian
 *   0x04..0x07: Magic 0x5A4D5348 ("HSMZ" in little-endian)
 *   0x08..0x0B: runstatus (0=permanent, 1=armed trial, 2=active trial)
 *   0x0C..0x0F: Img (0=Slot A ImmortalWrt, 1=Slot B Stock firmware)
 *   0x10..0x10F: Slot A version string
 *   0x110..0x20F: Slot B version string
 */

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#define ZONE_TOTAL_SIZE  (1024 * 1024)
#define ZONE_ERASE_SIZE  (128 * 1024)
#define ZONE_STRUCT_LEN  0x0A10
#define ZONE_MAGIC       0x5A4D5348U
#define UIMAGE_MAGIC     0x27051956U

struct mtd_expect {
	int idx;
	uint32_t size;
	uint32_t erasesize;
	const char *name;
};

static const struct mtd_expect EXPECTED_MTD[] = {
	{  5, 0x00100000U, 0x00020000U, "zone"    },
	{  7, 0x00500000U, 0x00020000U, "kernel"  },
	{  8, 0x00500000U, 0x00020000U, "kernel1" },
	{  9, 0x02400000U, 0x00020000U, "ubi"     },
	{ 10, 0x02400000U, 0x00020000U, "ubi1"    },
};

static const char *root_prefix(void)
{
#ifdef STX1090_ALLOW_TEST_ROOT
	const char *env = getenv("STX1090_TEST_ROOT");
	if (env && *env)
		return env;
#endif
	return "";
}

static const char *mtd_bin_path(void)
{
#ifdef STX1090_ALLOW_TEST_ROOT
	const char *env = getenv("STX1090_MTD_BIN");
	if (env && *env)
		return env;
#endif
	return "/sbin/mtd";
}

static void build_path(char *out, size_t cap, const char *rel)
{
	snprintf(out, cap, "%s%s", root_prefix(), rel);
}

static uint32_t read_le32(const uint8_t *p)
{
	return (uint32_t)p[0] |
	       ((uint32_t)p[1] << 8) |
	       ((uint32_t)p[2] << 16) |
	       ((uint32_t)p[3] << 24);
}

static void write_le32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v & 0xFFU);
	p[1] = (uint8_t)((v >> 8) & 0xFFU);
	p[2] = (uint8_t)((v >> 16) & 0xFFU);
	p[3] = (uint8_t)((v >> 24) & 0xFFU);
}

static uint32_t read_be32(const uint8_t *p)
{
	return ((uint32_t)p[0] << 24) |
	       ((uint32_t)p[1] << 16) |
	       ((uint32_t)p[2] << 8) |
	       (uint32_t)p[3];
}

static uint32_t adler32_init0(const uint8_t *buf, size_t len)
{
	uint32_t s1 = 0;
	uint32_t s2 = 0;
	size_t i;

	for (i = 0; i < len; i++) {
		s1 = (s1 + buf[i]) % 65521U;
		s2 = (s2 + s1) % 65521U;
	}
	return (s2 << 16) | s1;
}

static uint32_t crc32_raw(const uint8_t *buf, size_t len)
{
	uint32_t crc = 0xFFFFFFFFU;
	size_t i;
	int b;

	for (i = 0; i < len; i++) {
		crc ^= buf[i];
		for (b = 0; b < 8; b++) {
			if (crc & 1U)
				crc = (crc >> 1) ^ 0xEDB88320U;
			else
				crc >>= 1;
		}
	}
	return crc;
}

static void json_print_escaped(const char *s)
{
	const unsigned char *p = (const unsigned char *)s;

	putchar('"');
	while (p && *p) {
		unsigned char c = *p++;
		if (c == '"' || c == '\\') {
			putchar('\\');
			putchar((int)c);
		} else if (c == '\n') {
			fputs("\\n", stdout);
		} else if (c == '\r') {
			fputs("\\r", stdout);
		} else if (c == '\t') {
			fputs("\\t", stdout);
		} else if (c >= 0x20 && c < 0x7F) {
			putchar((int)c);
		} else if (c >= 0x80) {
			putchar((int)c);
		}
	}
	putchar('"');
}

static int fail_json(const char *msg)
{
	fputs("{\"ok\":false,\"error\":", stdout);
	json_print_escaped(msg);
	fputs("}\n", stdout);
	return 1;
}

static int read_small_text(const char *rel, char *buf, size_t cap)
{
	char path[512];
	FILE *fp;
	size_t n;

	build_path(path, sizeof(path), rel);
	fp = fopen(path, "r");
	if (!fp)
		return -1;
	n = fread(buf, 1, cap - 1, fp);
	fclose(fp);
	buf[n] = '\0';
	while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r' || buf[n - 1] == ' '))
		buf[--n] = '\0';
	return 0;
}

static int read_exact_file(const char *rel, uint8_t *buf, size_t len)
{
	char path[512];
	int fd;
	size_t off = 0;

	build_path(path, sizeof(path), rel);
	fd = open(path, O_RDONLY);
	if (fd < 0)
		return -1;
	while (off < len) {
		ssize_t r = read(fd, buf + off, len - off);
		if (r < 0) {
			if (errno == EINTR)
				continue;
			close(fd);
			return -1;
		}
		if (r == 0) {
			close(fd);
			return -1;
		}
		off += (size_t)r;
	}
	close(fd);
	return 0;
}

static int path_exists(const char *rel)
{
	char path[512];
	struct stat st;

	build_path(path, sizeof(path), rel);
	return stat(path, &st) == 0;
}

static int verify_board_and_mtd(char *err, size_t err_cap)
{
	char text[4096];
	size_t i;

	if (read_small_text("/tmp/sysinfo/board_name", text, sizeof(text)) != 0 ||
	    strcmp(text, "cuiot,5gcpe-6") != 0) {
		snprintf(err, err_cap, "机型不匹配（仅支持 cuiot,5gcpe-6 / STX1090）");
		return -1;
	}

	if (read_small_text("/sys/class/ubi/ubi0/mtd_num", text, sizeof(text)) != 0 ||
	    strcmp(text, "9") != 0) {
		snprintf(err, err_cap, "当前根文件系统未挂载于 A 槽 ubi (mtd9)");
		return -1;
	}

	if (read_small_text("/proc/mtd", text, sizeof(text)) != 0) {
		snprintf(err, err_cap, "无法读取 /proc/mtd");
		return -1;
	}

	for (i = 0; i < sizeof(EXPECTED_MTD) / sizeof(EXPECTED_MTD[0]); i++) {
		char needle[128];
		snprintf(needle, sizeof(needle), "mtd%d: %08x %08x \"%s\"",
			 EXPECTED_MTD[i].idx, EXPECTED_MTD[i].size,
			 EXPECTED_MTD[i].erasesize, EXPECTED_MTD[i].name);
		if (!strstr(text, needle)) {
			snprintf(err, err_cap, "MTD 分区布局异常，未匹配：%s", needle);
			return -1;
		}
	}

	if (read_small_text("/sys/class/mtd/mtd5/writesize", text, sizeof(text)) != 0 ||
	    strcmp(text, "2048") != 0) {
		snprintf(err, err_cap, "zone (mtd5) writesize 异常");
		return -1;
	}
	if (read_small_text("/sys/class/mtd/mtd5/bad_blocks", text, sizeof(text)) != 0 ||
	    strcmp(text, "0") != 0) {
		snprintf(err, err_cap, "zone (mtd5) 检测到坏块，已拒绝写入");
		return -1;
	}
	if (read_small_text("/sys/class/mtd/mtd5/ecc_failures", text, sizeof(text)) != 0 ||
	    strcmp(text, "0") != 0) {
		snprintf(err, err_cap, "zone (mtd5) 检测到 ECC 错误，已拒绝写入");
		return -1;
	}
	return 0;
}

static int check_slot_b_ready(char *detail, size_t cap)
{
	uint8_t khdr[64];
	uint8_t uhdr[64];
	uint8_t kcopy[64];
	uint32_t kmagic, hcrc, ksize, calc_hcrc;
	uint32_t ucrc, calc_ucrc;

	if (read_exact_file("/dev/mtd8ro", khdr, sizeof(khdr)) != 0) {
		snprintf(detail, cap, "无法读取原厂 B 槽内核 kernel1 (mtd8)");
		return 0;
	}
	kmagic = read_be32(khdr);
	hcrc = read_be32(khdr + 4);
	ksize = read_be32(khdr + 12);
	memcpy(kcopy, khdr, sizeof(kcopy));
	memset(kcopy + 4, 0, 4);
	calc_hcrc = crc32_raw(kcopy, sizeof(kcopy)) ^ 0xFFFFFFFFU;
	if (kmagic != UIMAGE_MAGIC || calc_hcrc != hcrc || ksize == 0 || ksize > (5 * 1024 * 1024 - 64)) {
		snprintf(detail, cap, "原厂 B 槽 kernel1 (mtd8) uImage 头或 CRC 校验失败");
		return 0;
	}

	if (read_exact_file("/dev/mtd10ro", uhdr, sizeof(uhdr)) != 0) {
		snprintf(detail, cap, "无法读取原厂 B 槽系统 ubi1 (mtd10)");
		return 0;
	}
	ucrc = read_be32(uhdr + 60);
	calc_ucrc = crc32_raw(uhdr, 60);
	if (memcmp(uhdr, "UBI#", 4) != 0 || uhdr[4] != 1 || ucrc != calc_ucrc) {
		snprintf(detail, cap, "原厂 B 槽 ubi1 (mtd10) UBI 头或 CRC 校验失败");
		return 0;
	}

	snprintf(detail, cap, "kernel1 (mtd8) 与 ubi1 (mtd10) 只读保底镜像校验完好");
	return 1;
}

static int check_slot_a_health(char *detail, size_t cap)
{
	char mounts[8192];
	char lan_state[64];
	int overlay_ok = 0, aw_ok = 0, lan_ok = 0, wifi_ok = 0;

	if (read_small_text("/proc/mounts", mounts, sizeof(mounts)) == 0 &&
	    strstr(mounts, " /overlay ubifs rw") != NULL)
		overlay_ok = 1;
	if (path_exists("/sys/bus/i2c/devices/0-005b/driver"))
		aw_ok = 1;
	if (read_small_text("/sys/class/net/br-lan/operstate", lan_state, sizeof(lan_state)) == 0 &&
	    strcmp(lan_state, "up") == 0)
		lan_ok = 1;
	if (path_exists("/sys/class/ieee80211/phy0") && path_exists("/sys/class/ieee80211/phy1"))
		wifi_ok = 1;

	if (overlay_ok && aw_ok && lan_ok && wifi_ok) {
		snprintf(detail, cap, "可写层 / LAN 网桥 / 双频无线 / AW9523B 均正常");
		return 1;
	}

	snprintf(detail, cap, "未通过项：%s%s%s%s",
		 overlay_ok ? "" : "[overlay] ",
		 lan_ok ? "" : "[br-lan] ",
		 wifi_ok ? "" : "[双频Wi-Fi] ",
		 aw_ok ? "" : "[AW9523B]");
	return 0;
}

static void extract_ascii_label(const uint8_t *src, size_t max_len, char *dst, size_t dst_cap)
{
	size_t i = 0;

	while (i < max_len && i + 1 < dst_cap && src[i] != 0) {
		dst[i] = (src[i] >= 0x20 && src[i] < 0x7F) ? (char)src[i] : '?';
		i++;
	}
	dst[i] = '\0';
}

static void describe_mode(uint32_t img, uint32_t rs, const char **mode, const char **text)
{
	if (img == 0 && rs == 0) {
		*mode = "permanent_a";
		*text = "A 槽已固化（永久启动 ImmortalWrt）";
	} else if (img == 0 && rs == 2) {
		*mode = "trial_a";
		*text = "A 槽试启动中（未固化，下次重启将自动回退至原厂 B 槽）";
	} else if (img == 0 && rs == 1) {
		*mode = "guard_a";
		*text = "已开启升级防砖保护（下次重启试跑 A 槽，异常断电重启可自动回原厂 B 槽）";
	} else if (img == 1 && rs == 0) {
		*mode = "pending_b";
		*text = "已切换启动目标为原厂 B 槽（等待重启生效）";
	} else {
		*mode = "other";
		*text = "特殊启动标记状态，请核对 Img 与 runstatus";
	}
}

static int run_mtd_write_zone(const char *tmp_file, char *err, size_t err_cap)
{
	pid_t pid;
	int status = 0;
	const char *bin = mtd_bin_path();

	pid = fork();
	if (pid < 0) {
		snprintf(err, err_cap, "fork 失败：%s", strerror(errno));
		return -1;
	}
	if (pid == 0) {
		char *const argv[] = { (char *)bin, "write", (char *)tmp_file, "zone", NULL };
		int devnull = open("/dev/null", O_RDWR);
		if (devnull >= 0) {
			dup2(devnull, STDOUT_FILENO);
			dup2(devnull, STDERR_FILENO);
			if (devnull > 2)
				close(devnull);
		}
		execv(bin, argv);
		_exit(127);
	}
	if (waitpid(pid, &status, 0) < 0 || !WIFEXITED(status) || WEXITSTATUS(status) != 0) {
		snprintf(err, err_cap, "mtd write zone 执行失败 (status=%d)",
			 WIFEXITED(status) ? WEXITSTATUS(status) : -1);
		return -1;
	}
	sync();
	return 0;
}

int main(int argc, char **argv)
{
	const char *cmd;
	char err[256];
	char lock_path[512];
	int lock_fd = -1;
	uint8_t *zone = NULL;
	uint8_t *verify_buf = NULL;
	uint32_t stored_crc, calc_crc, magic, runstatus, img;
	char slot_b_detail[160];
	char health_detail[160];
	char ver0[260], ver1[260];
	int slot_b_ok, health_ok;
	const char *mode_key, *mode_text;
	const char *action_msg = NULL;
	size_t i;

	if (argc != 2)
		return fail_json("用法: stx1090-slot <status|commit-a|guard-a|switch-b>");

	cmd = argv[1];
	if (strcmp(cmd, "status") != 0 &&
	    strcmp(cmd, "commit-a") != 0 &&
	    strcmp(cmd, "guard-a") != 0 &&
	    strcmp(cmd, "switch-b") != 0)
		return fail_json("未知子命令，仅支持 status / commit-a / guard-a / switch-b");

	build_path(lock_path, sizeof(lock_path), "/tmp/stx1090-slot.lock");
	lock_fd = open(lock_path, O_CREAT | O_RDWR, 0600);
	if (lock_fd < 0 || flock(lock_fd, LOCK_EX | LOCK_NB) != 0) {
		if (lock_fd >= 0)
			close(lock_fd);
		return fail_json("另一个槽位操作正在执行，请稍后再试");
	}

	if (verify_board_and_mtd(err, sizeof(err)) != 0) {
		close(lock_fd);
		return fail_json(err);
	}

	zone = malloc(ZONE_TOTAL_SIZE);
	if (!zone) {
		close(lock_fd);
		return fail_json("内存分配失败");
	}

	if (read_exact_file("/dev/mtd5ro", zone, ZONE_TOTAL_SIZE) != 0) {
		free(zone);
		close(lock_fd);
		return fail_json("读取 /dev/mtd5ro (zone) 失败");
	}

	stored_crc = read_le32(zone);
	magic = read_le32(zone + 4);
	runstatus = read_le32(zone + 8);
	img = read_le32(zone + 12);
	calc_crc = adler32_init0(zone + 4, ZONE_STRUCT_LEN - 4);

	if (magic != ZONE_MAGIC) {
		free(zone);
		close(lock_fd);
		return fail_json("zone 分区魔数异常（非 HSMZ），已拒绝操作");
	}
	if (stored_crc != calc_crc) {
		free(zone);
		close(lock_fd);
		return fail_json("zone 分区 Adler-32 校验和不匹配，已拒绝操作");
	}
	for (i = ZONE_ERASE_SIZE; i < ZONE_TOTAL_SIZE; i++) {
		if (zone[i] != 0xFFU) {
			free(zone);
			close(lock_fd);
			return fail_json("zone 分区尾部块包含非 0xFF 数据，为保安全拒绝覆盖");
		}
	}

	slot_b_ok = check_slot_b_ready(slot_b_detail, sizeof(slot_b_detail));
	health_ok = check_slot_a_health(health_detail, sizeof(health_detail));

	if (strcmp(cmd, "status") != 0) {
		uint32_t target_img = 0;
		uint32_t target_rs = 0;
		char tmp_tpl[512];
		int tmp_fd;
		size_t written = 0;

		if (strcmp(cmd, "commit-a") == 0) {
			if (!health_ok) {
				free(zone);
				close(lock_fd);
				snprintf(err, sizeof(err), "当前系统健康自检未通过，禁止固化：%s", health_detail);
				return fail_json(err);
			}
			target_img = 0;
			target_rs = 0;
			action_msg = "A 槽已固化为永久启动（已完成闪存回读校验）。";
		} else if (strcmp(cmd, "guard-a") == 0) {
			if (!slot_b_ok) {
				free(zone);
				close(lock_fd);
				snprintf(err, sizeof(err), "原厂 B 槽校验未通过，无法开启回退保护：%s", slot_b_detail);
				return fail_json(err);
			}
			target_img = 0;
			target_rs = 1;
			action_msg = "已开启单次试启动防砖保护（现在可安全进行 sysupgrade 系统升级）。";
		} else if (strcmp(cmd, "switch-b") == 0) {
			if (!slot_b_ok) {
				free(zone);
				close(lock_fd);
				snprintf(err, sizeof(err), "原厂 B 槽保底镜像校验未通过，禁止切回 B 槽：%s", slot_b_detail);
				return fail_json(err);
			}
			target_img = 1;
			target_rs = 0;
			action_msg = "启动目标已切换为原厂 B 槽并完成回读校验，重启后即可进入原厂系统。";
		}

		write_le32(zone + 4, ZONE_MAGIC);
		write_le32(zone + 8, target_rs);
		write_le32(zone + 12, target_img);
		calc_crc = adler32_init0(zone + 4, ZONE_STRUCT_LEN - 4);
		write_le32(zone, calc_crc);

		build_path(tmp_tpl, sizeof(tmp_tpl), "/tmp/stx1090-zone.XXXXXX");
		tmp_fd = mkstemp(tmp_tpl);
		if (tmp_fd < 0) {
			free(zone);
			close(lock_fd);
			return fail_json("无法在 /tmp 创建临时镜像文件");
		}
		while (written < ZONE_ERASE_SIZE) {
			ssize_t w = write(tmp_fd, zone + written, ZONE_ERASE_SIZE - written);
			if (w <= 0) {
				close(tmp_fd);
				unlink(tmp_tpl);
				free(zone);
				close(lock_fd);
				return fail_json("写入 /tmp 临时镜像文件失败");
			}
			written += (size_t)w;
		}
		fsync(tmp_fd);
		close(tmp_fd);

		if (run_mtd_write_zone(tmp_tpl, err, sizeof(err)) != 0) {
			unlink(tmp_tpl);
			free(zone);
			close(lock_fd);
			return fail_json(err);
		}
		unlink(tmp_tpl);

		verify_buf = malloc(ZONE_TOTAL_SIZE);
		if (!verify_buf || read_exact_file("/dev/mtd5ro", verify_buf, ZONE_TOTAL_SIZE) != 0 ||
		    memcmp(verify_buf, zone, ZONE_TOTAL_SIZE) != 0) {
			free(verify_buf);
			free(zone);
			close(lock_fd);
			return fail_json("严重警告：zone 写后回读不一致！请勿断电重启，立即通过 SSH 恢复备份");
		}
		free(verify_buf);

		stored_crc = calc_crc;
		runstatus = target_rs;
		img = target_img;
	}

	extract_ascii_label(zone + 0x10, 256, ver0, sizeof(ver0));
	extract_ascii_label(zone + 0x110, 256, ver1, sizeof(ver1));
	describe_mode(img, runstatus, &mode_key, &mode_text);

	fputs("{\"ok\":true,\"running_slot\":\"A\",\"zone_mtd\":\"mtd5\"", stdout);
	printf(",\"img\":%u,\"runstatus\":%u,\"crc\":\"0x%08X\"", img, runstatus, stored_crc);
	fputs(",\"mode\":", stdout);
	json_print_escaped(mode_key);
	fputs(",\"mode_text\":", stdout);
	json_print_escaped(mode_text);
	printf(",\"slot_b_ready\":%s,\"slot_b_detail\":", slot_b_ok ? "true" : "false");
	json_print_escaped(slot_b_detail);
	printf(",\"health_ok\":%s,\"health_detail\":", health_ok ? "true" : "false");
	json_print_escaped(health_detail);
	fputs(",\"ver0\":", stdout);
	json_print_escaped(ver0);
	fputs(",\"ver1\":", stdout);
	json_print_escaped(ver1);
	if (action_msg) {
		fputs(",\"message\":", stdout);
		json_print_escaped(action_msg);
	}
	fputs("}\n", stdout);

	free(zone);
	close(lock_fd);
	return 0;
}
