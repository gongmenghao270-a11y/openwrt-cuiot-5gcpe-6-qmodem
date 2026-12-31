#!/usr/bin/env python3
"""Fail the release job if a diagnostic build is accidentally selected."""
import argparse
import struct
import zlib
from pathlib import Path

PACKAGES = {
    "luci-app-qmodem", "luci-app-qmodem-sms", "qmodem", "luci-app-passwall",
    "luci-theme-argon", "luci-app-argon-config", "luci-theme-bootstrap", "stx1090-slot",
    "kmod-usb-net-cdc-ncm", "kmod-usb-serial-option", "kmod-mt7603", "kmod-mt7615e",
    "kmod-mt7663-firmware-ap", "dropbear", "ubi-utils",
}


def require(test, reason):
    if not test:
        raise SystemExit(reason)


def config(path):
    entries = set(path.read_text(encoding="utf-8").splitlines())
    expected = {f"CONFIG_PACKAGE_{pkg}=y" for pkg in PACKAGES}
    expected.add("CONFIG_TARGET_ramips_mt7621_DEVICE_cuiot_5gcpe-6=y")
    require(expected <= entries, f"Missing after make defconfig: {sorted(expected - entries)}")


def image_file(folder, suffix):
    found = list(folder.glob("*-cuiot_5gcpe-6" + suffix))
    require(len(found) == 1, f"Expected one image matching {suffix}: {found}")
    return found[0]


def images(folder):
    k = image_file(folder, "-squashfs-factory-kernel.bin").read_bytes()
    u = image_file(folder, "-squashfs-factory-ubi.bin").read_bytes()
    require(64 < len(k) < 5 * 1024**2, "Invalid kernel size")
    require(0 < len(u) < 36 * 1024**2 and len(u) % 131072 == 0, "Invalid A UBI size")
    magic, hcrc, _, length, load, entry, dcrc = struct.unpack_from(">7I", k)
    require(magic == 0x27051956 and k[28:32] == bytes([5, 5, 2, 3]), "Expected MIPS Linux uImage, native LZMA")
    require(load == entry == 0x80001000, "Unexpected boot addresses")
    require(length == len(k)-64 and dcrc == zlib.crc32(k[64:]), "Invalid payload length/CRC")
    require(hcrc == zlib.crc32(k[:4]+bytes(4)+k[8:64]), "Invalid header CRC")
    for n in range(0, len(u), 131072):
        require(u[n:n+4] == b"UBI#" and struct.unpack_from(">II", u, n+16) == (2048, 4096),
                f"Invalid UBI geometry at {n:#x}")
    manifest = image_file(folder, ".manifest").read_text(encoding="utf-8")
    installed = {line.split()[0] for line in manifest.splitlines() if line.strip()}
    require(PACKAGES <= installed, f"Missing from image: {sorted(PACKAGES - installed)}")
    print(f"Kernel {len(k)} bytes, UBI {len(u)} bytes, required packages present")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["config", "images"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    (config if args.stage == "config" else images)(args.path)
