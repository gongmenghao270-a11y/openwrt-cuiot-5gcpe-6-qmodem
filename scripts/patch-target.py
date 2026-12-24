#!/usr/bin/env python3
"""
Patch ImmortalWrt 24.10 (ramips/mt7621) source tree for CUIoT-5GCPE-6 (STX1090).
Usage: python3 scripts/patch-target.py /path/to/immortalwrt
"""

import glob
import os
import re
import shutil
import sys

DEVICE_MK = """
define Device/cuiot_5gcpe-6
  $(Device/dsa-migration)
  $(Device/uimage-lzma-loader)
  BLOCKSIZE := 128k
  PAGESIZE := 2048
  SUBPAGESIZE := 2048
  KERNEL_SIZE := 5120k
  IMAGE_SIZE := 36864k
  UBINIZE_OPTS := -E 5
  DEVICE_VENDOR := CUIoT
  DEVICE_MODEL := 5GCPE-6
  DEVICE_PACKAGES := kmod-mt7603 kmod-mt7615e kmod-mt7663-firmware-ap kmod-usb3 \\
\tkmod-usb-serial-option kmod-usb-net-cdc-ncm kmod-usb-net-cdc-mbim \\
\tkmod-usb-net-qmi-wwan kmod-usb-net-cdc-ether kmod-usb-net-rndis
  IMAGES += factory-kernel.bin factory-ubi.bin
  IMAGE/factory-kernel.bin := append-kernel
  IMAGE/factory-ubi.bin := append-ubi
  IMAGE/sysupgrade.bin := sysupgrade-tar | append-metadata
endef
TARGET_DEVICES += cuiot_5gcpe-6
"""

KERNEL_OPTS = [
    "CONFIG_I2C_MT7621=y",
    "CONFIG_REGMAP_I2C=y",
    "CONFIG_PINCTRL_AW9523=y",
]


def patch_dts(repo_root: str, src_root: str) -> None:
    src = os.path.join(
        repo_root, "files", "target", "linux", "ramips", "dts", "mt7621_cuiot_5gcpe-6.dts"
    )
    dst = os.path.join(
        src_root, "target", "linux", "ramips", "dts", "mt7621_cuiot_5gcpe-6.dts"
    )
    shutil.copy2(src, dst)
    print(f"[OK] Copied DTS -> {dst}")


def patch_mk(src_root: str) -> None:
    mk_path = os.path.join(src_root, "target", "linux", "ramips", "image", "mt7621.mk")
    with open(mk_path, "r", encoding="utf-8") as f:
        text = f.read()
    if "define Device/cuiot_5gcpe-6" not in text:
        text = text.rstrip() + "\n" + DEVICE_MK
        with open(mk_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"[OK] Added Device/cuiot_5gcpe-6 to {mk_path}")
    else:
        print(f"[SKIP] Device/cuiot_5gcpe-6 already in {mk_path}")


def patch_network(src_root: str) -> None:
    net_path = os.path.join(
        src_root,
        "target",
        "linux",
        "ramips",
        "mt7621",
        "base-files",
        "etc",
        "board.d",
        "02_network",
    )
    with open(net_path, "r", encoding="utf-8") as f:
        text = f.read()
    if "cuiot,5gcpe-6" not in text:
        m = re.search(r'case\s+"?\$board"?\s+in\s*\n', text)
        if not m:
            raise RuntimeError(f"Could not find board case anchor in {net_path}")
        snippet = (
            '\tcuiot,5gcpe-6)\n'
            '\t\tucidef_set_interface_lan "lan1 lan2 lan3 lan4 wan"\n'
            '\t\t;;\n'
        )
        text = text[: m.end()] + snippet + text[m.end() :]
        with open(net_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"[OK] Patched {net_path}")
    else:
        print(f"[SKIP] cuiot,5gcpe-6 already in {net_path}")


def patch_platform(src_root: str) -> None:
    plat_path = os.path.join(
        src_root,
        "target",
        "linux",
        "ramips",
        "mt7621",
        "base-files",
        "lib",
        "upgrade",
        "platform.sh",
    )
    with open(plat_path, "r", encoding="utf-8") as f:
        text = f.read()
    if "cuiot,5gcpe-6" not in text:
        m = re.search(r"(\tampedwireless,ally-00x19k\|\\\n)", text)
        if not m:
            m = re.search(r"(\txiaomi,mi-router-3g\|\\\n)", text)
        if not m:
            raise RuntimeError(f"Could not find nand_do_upgrade anchor in {plat_path}")
        text = text[: m.start()] + "\tcuiot,5gcpe-6|\\\n" + text[m.start() :]
        with open(plat_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"[OK] Patched {plat_path}")
    else:
        print(f"[SKIP] cuiot,5gcpe-6 already in {plat_path}")


def patch_kernel_config(src_root: str) -> None:
    cfg_files = glob.glob(
        os.path.join(src_root, "target", "linux", "ramips", "mt7621", "config-*")
    )
    if not cfg_files:
        raise RuntimeError("No target/linux/ramips/mt7621/config-* file found")
    for cfg in cfg_files:
        with open(cfg, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        out = []
        seen = set()
        opt_map = {opt.split("=")[0]: opt for opt in KERNEL_OPTS}
        for line in lines:
            matched_key = None
            for k in opt_map:
                if line.startswith(f"{k}=") or line == f"# {k} is not set":
                    matched_key = k
                    break
            if matched_key:
                if matched_key not in seen:
                    out.append(opt_map[matched_key])
                    seen.add(matched_key)
            else:
                out.append(line)
        for k, opt in opt_map.items():
            if k not in seen:
                out.append(opt)
        with open(cfg, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out) + "\n")
        print(f"[OK] Enabled I2C & AW9523 in {cfg}")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 scripts/patch-target.py <immortalwrt_src_dir>")
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src_root = os.path.abspath(sys.argv[1])
    patch_dts(repo_root, src_root)
    patch_mk(src_root)
    patch_network(src_root)
    patch_platform(src_root)
    patch_kernel_config(src_root)


if __name__ == "__main__":
    main()
