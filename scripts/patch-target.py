#!/usr/bin/env python3
"""
Patch ImmortalWrt 24.10 (ramips/mt7621) source tree for CUIoT-5GCPE-6 (STX1090).
Usage: python3 scripts/patch-target.py /path/to/immortalwrt
"""

import glob
import json
import os
import re
import shutil
import sys
from pathlib import Path

DEVICE_MK = """
define Device/cuiot_5gcpe-6
  $(Device/dsa-migration)
  KERNEL := $(KERNEL_DTB) | uImage lzma
  BLOCKSIZE := 128k
  PAGESIZE := 2048
  SUBPAGESIZE := 2048
  KERNEL_SIZE := 5120k
  IMAGE_SIZE := 36864k
  UBINIZE_OPTS := -E 5
  DEVICE_VENDOR := CUIoT
  DEVICE_MODEL := 5GCPE-6
  DEVICE_PACKAGES := kmod-mt7603 kmod-mt7615e kmod-mt7663-firmware-ap kmod-usb3 kmod-usb-serial-option kmod-usb-net-cdc-ncm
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
    if "define Device/cuiot_5gcpe-6" in text:
        beginning = text.index("define Device/cuiot_5gcpe-6")
        end = text.index("TARGET_DEVICES += cuiot_5gcpe-6", beginning) + len("TARGET_DEVICES += cuiot_5gcpe-6")
        text = text[:beginning] + DEVICE_MK.strip() + text[end:]
    else:
        text = text.rstrip() + "\n\n" + DEVICE_MK.lstrip()
    with open(mk_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"[OK] STX1090 device definition in {mk_path}")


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


def patch_leds(repo_root: str, src_root: str) -> None:
    leds_path = os.path.join(
        src_root,
        "target",
        "linux",
        "ramips",
        "mt7621",
        "base-files",
        "etc",
        "board.d",
        "01_leds",
    )
    with open(leds_path, "r", encoding="utf-8") as f:
        text = f.read()
    snippet = (
        'cuiot,5gcpe-6)\n'
        '\tucidef_set_led_netdev "net" "5G/4G Net" "green:net" "usb0" "link"\n'
        '\t;;\n'
    )
    if "cuiot,5gcpe-6)" in text:
        text = re.sub(r'cuiot,5gcpe-6\)\n(?:.*?\n)*?\t;;\n', snippet, text, count=1)
    else:
        m = re.search(r'case\s+"?\$board"?\s+in\s*\n', text)
        if not m:
            raise RuntimeError(f"Could not find board case anchor in {leds_path}")
        text = text[: m.end()] + snippet + text[m.end() :]
    with open(leds_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"[OK] Patched {leds_path}")

    for rel_file in (
        "target/linux/ramips/mt7621/base-files/usr/bin/stx1090-signal-led.sh",
        "target/linux/ramips/mt7621/base-files/etc/init.d/stx1090-signal-led",
        "target/linux/ramips/mt7621/base-files/etc/uci-defaults/99-stx1090-defaults",
    ):
        src_f = Path(repo_root) / "files" / rel_file
        dst_f = Path(src_root) / rel_file
        dst_f.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_f, dst_f)
        os.chmod(dst_f, 0o755)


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
    # The first ally-00x19k match writes an unrelated vendor boot variable.
    # Only join the generic NAND case. Remove our old misplaced case on reruns.
    line = "\tcuiot,5gcpe-6|" + chr(92) + "\n"
    text = text.replace(line, "")
    anchor = "\txiaomi,mi-router-3g|" + chr(92) + "\n"
    if text.count(anchor) != 1:
        raise RuntimeError("Expected exactly one generic NAND anchor")
    branch = text.split(anchor, 1)[1].split(";;", 1)[0]
    if 'nand_do_upgrade "$1"' not in branch or "fw_setenv" in branch:
        raise RuntimeError("Unexpected upgrade handler")
    with open(plat_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace(anchor, line + anchor))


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


def install_board_files(repo_root, src_root):
    rel = Path("target/linux/ramips")
    target = Path(src_root) / rel
    if not (target / "patches-6.6").is_dir() or not (target / "mt7621/config-6.6").is_file():
        raise RuntimeError("STX1090 patches require the 24.10 Linux 6.6 target")
    for name in ("patches-6.6/806-stx1090-aw9523-fm650.patch",
                 "files/drivers/pinctrl/stx1090-fm650.c"):
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(repo_root) / "files" / rel / name, dest)

    mt76_dir = Path(src_root) / "package/kernel/mt76"
    if mt76_dir.is_dir():
        mt76_patch = Path("package/kernel/mt76/patches/500-mt7615-disable-vht160-on-mt7663.patch")
        dest = Path(src_root) / mt76_patch
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(repo_root) / "files" / mt76_patch, dest)
        print(f"[OK] Installed {mt76_patch}")

    slot_pkg_src = Path(repo_root) / "files/package/utils/stx1090-slot"
    slot_pkg_dst = Path(src_root) / "package/utils/stx1090-slot"
    if slot_pkg_dst.exists():
        shutil.rmtree(slot_pkg_dst)
    slot_pkg_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(slot_pkg_src, slot_pkg_dst)
    print("[OK] Installed package/utils/stx1090-slot")


def patch_qmodem(src_root):
    # The carrier module reports its OEM name rather than FM650-CN.
    folder = Path(src_root) / "feeds/qmodem/application/qmodem/files/usr/share/qmodem"
    support = folder / "modem_support.json"
    rules = folder / "modem_port_rule.json"
    models = json.loads(support.read_text(encoding="utf8"))
    ports = json.loads(rules.read_text(encoding="utf8"))
    usb = models["modem_support"]["usb"]
    fm = usb["fm650-cn"]
    if (fm["platform"], fm["manufacturer"], fm["pdp_index"]) != ("unisoc", "fibocom", "1") or "ncm" not in fm["modes"]:
        raise RuntimeError("Review changed QModem FM650 profile")
    # Limit this alias to the mode tested on STX1090. Keep the upstream profile.
    alias = dict(fm, modes=["ncm"], id="2cb7:0a05")
    usb["cuiot-5gmz-6m"] = alias
    # The native option driver already exposes 1.2 as the first AT port.
    # include filters serial probes only, not the NCM control/data endpoints.
    ports["modem_port_rule"]["usb"]["2cb7:0a05"] = {
        "name": "cuiot-5gmz-6m", "mode": "ncm", "option_driver": 0, "include": ["1.2"]
    }
    for p, data in ((support, models), (rules, ports)):
        p.write_text(json.dumps(data, ensure_ascii=False, indent=4) + "\n", encoding="utf8")

    # Disable PCIe modem probing on STX1090 so Wi-Fi PCIe cards are not scanned.
    board_qmodem = Path(src_root) / "feeds/qmodem/application/qmodem/files/etc/board.d/03_qmodem"
    if board_qmodem.is_file():
        btext = board_qmodem.read_text(encoding="utf8")
        if "cuiot,5gcpe-6)" not in btext:
            anchor_case = 'case "$board" in\n'
            if anchor_case not in btext:
                raise RuntimeError(f"Unexpected case header in {board_qmodem}")
            b_snip = (
                "cuiot,5gcpe-6)\n"
                "\tucidef_set_qmodem_main enable_pcie_scan 0 try_preset_pcie 0\n"
                "\t;;\n"
            )
            board_qmodem.write_text(
                btext.replace(anchor_case, anchor_case + b_snip, 1),
                encoding="utf8",
                newline="\n",
            )

    # Default STX1090 cellular IPv6 to native RA/DHCPv6/NDP relay (ra_master=1) across redials.
    dial_sh = folder / "modem_dial.sh"
    if dial_sh.is_file():
        dtext = dial_sh.read_text(encoding="utf8")
        if "cuiot,5gcpe-6" not in dtext:
            anchor_ra = "    config_get ra_master $modem_config ra_master\n    config_get extend_prefix $modem_config extend_prefix\n"
            relay_default = (
                '    if [ -z "$ra_master" ] && [ -f /tmp/sysinfo/board_name ] && [ "$(cat /tmp/sysinfo/board_name)" = "cuiot,5gcpe-6" ]; then\n'
                "        ra_master=1\n"
                "        extend_prefix=0\n"
                "    fi\n"
            )
            anchor_dhcp6 = "            uci set dhcp.${interface6_name}.ndp='relay'\n"
            if anchor_ra not in dtext or anchor_dhcp6 not in dtext:
                raise RuntimeError(f"Unexpected ra_master section in {dial_sh}")
            dtext = dtext.replace(anchor_ra, anchor_ra + relay_default, 1)
            dtext = dtext.replace(
                anchor_dhcp6,
                anchor_dhcp6 + "            uci set dhcp.${interface6_name}.dhcpv6='relay'\n",
                1,
            )
            dial_sh.write_text(dtext, encoding="utf8", newline="\n")

    # Infer NR band from ARFCN and use stock comd =0 -> =2 5-param cell lock on unisoc FM650.
    fibocom = folder / "vendor/fibocom.sh"
    if fibocom.is_file():
        ftext = fibocom.read_text(encoding="utf8")
        if "fibocom_nr_arfcn_to_band" not in ftext:
            helper = (
                "fibocom_nr_arfcn_to_band()\n"
                "{\n"
                '    local a="$1"\n'
                '    fibocom_is_uint "$a" || return\n'
                '    if [ "$a" -ge 620000 ] && [ "$a" -le 653333 ]; then echo "78"\n'
                '    elif [ "$a" -ge 653334 ] && [ "$a" -le 680000 ]; then echo "77"\n'
                '    elif [ "$a" -ge 499200 ] && [ "$a" -le 537999 ]; then echo "41"\n'
                '    elif [ "$a" -ge 693334 ] && [ "$a" -le 733333 ]; then echo "79"\n'
                '    elif [ "$a" -ge 422000 ] && [ "$a" -le 434000 ]; then echo "1"\n'
                '    elif [ "$a" -ge 361000 ] && [ "$a" -le 376000 ]; then echo "3"\n'
                '    elif [ "$a" -ge 151600 ] && [ "$a" -le 160600 ]; then echo "28"\n'
                '    elif [ "$a" -ge 173800 ] && [ "$a" -le 178800 ]; then echo "5"\n'
                '    elif [ "$a" -ge 185000 ] && [ "$a" -le 192000 ]; then echo "8"\n'
                "    fi\n"
                "}\n\n"
            )
            anchor_fn = "get_neighborcell()\n"
            anchor_band = '                band=$(get_band "NR" "$band_num")\n'
            if anchor_fn not in ftext or anchor_band not in ftext:
                raise RuntimeError(f"Unexpected get_neighborcell format in {fibocom}")
            ftext = ftext.replace(anchor_fn, helper + anchor_fn, 1)
            ftext = ftext.replace(
                anchor_band,
                anchor_band + '                [ -z "$band" ] && band=$(fibocom_nr_arfcn_to_band "$arfcn")\n',
                1,
            )
        old_status = '        if [ "$lockcell_status" = "1" ]; then\n'
        new_status = '        if [ "$lockcell_status" = "1" ] || [ "$lockcell_status" = "2" ]; then\n'
        if new_status not in ftext:
            if old_status not in ftext:
                raise RuntimeError(f"Unexpected lockcell_status check in {fibocom}")
            ftext = ftext.replace(old_status, new_status, 1)
        if "AT+GTCELLLOCK=2,1,0,$arfcn,$pci" not in ftext:
            old_unlock = '        res1=$(cmd_gtcelllock_set "$at_port" "0")\n'
            new_unlock = '        res1=$(options="-t 10" cmd_gtcelllock_set "$at_port" "0")\n'
            if old_unlock not in ftext:
                raise RuntimeError(f"Unexpected unlock line in {fibocom}")
            ftext = ftext.replace(old_unlock, new_unlock, 1)

            old_block = (
                '        if [ -z "$pci" ] && [ -n "$arfcn" ]; then\n'
                '            lockpci_nr="AT+GTCELLLOCK=1,1,1,$arfcn"\n'
                '            lockpci_lte="AT+GTCELLLOCK=1,0,1,$arfcn"\n'
                '            \n'
                '        elif [ -n "$pci" ] && [ -n "$arfcn" ]; then\n'
                '            nr_band=$(fibocom_normalize_nr_band "$band")\n'
                '            [ -z "$scs" ] && scs="1"\n'
                '            lockpci_nr="AT+GTCELLLOCK=1,1,0,$arfcn,$pci,$scs,$nr_band"\n'
                '            lockpci_lte="AT+GTCELLLOCK=1,0,0,$arfcn,$pci"\n'
                '        fi\n'
            )
            new_block = (
                '        if [ "$platform" = "unisoc" ]; then\n'
                '            options="-t 10" cmd_gtcelllock_set "$at_port" "0" >/dev/null 2>&1\n'
                '            if [ -z "$pci" ] && [ -n "$arfcn" ]; then\n'
                '                lockpci_nr="AT+GTCELLLOCK=2,1,1,$arfcn"\n'
                '                lockpci_lte="AT+GTCELLLOCK=2,0,1,$arfcn"\n'
                '            elif [ -n "$pci" ] && [ -n "$arfcn" ]; then\n'
                '                lockpci_nr="AT+GTCELLLOCK=2,1,0,$arfcn,$pci"\n'
                '                lockpci_lte="AT+GTCELLLOCK=2,0,0,$arfcn,$pci" \n'.rstrip(" ")
                + '            fi\n'
                '        else\n'
                '            if [ -z "$pci" ] && [ -n "$arfcn" ]; then\n'
                '                lockpci_nr="AT+GTCELLLOCK=1,1,1,$arfcn"\n'
                '                lockpci_lte="AT+GTCELLLOCK=1,0,1,$arfcn"\n'
                '            elif [ -n "$pci" ] && [ -n "$arfcn" ]; then\n'
                '                nr_band=$(fibocom_normalize_nr_band "$band")\n'
                '                [ -z "$scs" ] && scs="1"\n'
                '                lockpci_nr="AT+GTCELLLOCK=1,1,0,$arfcn,$pci,$scs,$nr_band"\n'
                '                lockpci_lte="AT+GTCELLLOCK=1,0,0,$arfcn,$pci"\n'
                '            fi\n'
                '        fi\n'
            )
            old_exec = '        res=$(cmd_gtcelllock_set "$at_port" "${lockcell_boot_cmd#AT+GTCELLLOCK=}")\n'
            new_exec = (
                '        res=$(options="-t 10" cmd_gtcelllock_set "$at_port" "${lockcell_boot_cmd#AT+GTCELLLOCK=}")\n'
                '        if [ -z "$res" ] && [ "$platform" = "unisoc" ]; then\n'
                '            res=$(cmd_gtcelllock_query "$at_port")\n'
                '        fi\n'
            )
            if old_block not in ftext or old_exec not in ftext:
                raise RuntimeError(f"Unexpected lockcell_all format in {fibocom}")
            ftext = ftext.replace(old_block, new_block, 1)
            ftext = ftext.replace(old_exec, new_exec, 1)
        fibocom.write_text(ftext, encoding="utf8", newline="\n")

    # Auto-select 30KHZ SCS for TDD NR bands (41/77/78/79) on Copy.
    htm = Path(src_root) / "feeds/qmodem/luci/luci-app-qmodem/luasrc/view/qmodem/modem_debug.htm"
    if htm.is_file():
        htext = htm.read_text(encoding="utf8")
        if "replace(/^n/i" not in htext:
            anchor_copy = "\t\t\t\tthis.rat_input.selectedIndex = rat;\n"
            if anchor_copy not in htext:
                raise RuntimeError(f"Unexpected create_copy_btn_td format in {htm}")
            scs_js = (
                "\t\t\t\tif (rat == 1) {\n"
                '\t\t\t\t\tvar b = String(cell_info.band || "").replace(/^n/i, "");\n'
                '\t\t\t\t\tthis.scs_input.selectedIndex = (b == "41" || b == "77" || b == "78" || b == "79") ? 1 : 0;\n'
                "\t\t\t\t}\n"
            )
            htext = htext.replace(anchor_copy, anchor_copy + scs_js, 1)
        if "unlock_btn" not in htext:
            anchor_btn = "\t\t\tthis.setting_table.appendChild(scan_btn);\n\t\t\tthis.setting_table.appendChild(submit_btn);\n"
            if anchor_btn not in htext:
                raise RuntimeError(f"Unexpected NeighborCell buttons in {htm}")
            unlock_js = (
                '\t\t\tvar unlock_btn = this.createBTN("解锁",() => {\n'
                '\t\t\t\tthis.pci_input.value = "";\n'
                '\t\t\t\tthis.arfcn_input.value = "";\n'
                '\t\t\t\tthis.band_input.value = "";\n'
                '\t\t\t\tthis.set_config(JSON.stringify({\n'
                '\t\t\t\t\t"rat": this.rat_input.selectedIndex,\n'
                '\t\t\t\t\t"pci": "",\n'
                '\t\t\t\t\t"arfcn": "",\n'
                '\t\t\t\t\t"band": "",\n'
                '\t\t\t\t\t"scs": this.scs_input.selectedIndex\n'
                "\t\t\t\t}));\n"
                "\t\t\t});\n"
                "\t\t\tthis.setting_table.appendChild(scan_btn);\n"
                "\t\t\tthis.setting_table.appendChild(submit_btn);\n"
                "\t\t\tthis.setting_table.appendChild(unlock_btn);\n"
            )
            htext = htext.replace(anchor_btn, unlock_js, 1)
        if "setlockcell" not in htext:
            anchor_cb = "\t\tcb_get(){\n\t\t\tthis.render_neighborcell();\n\t\t\tthis.render_status();\n\t\t}\n"
            if anchor_cb not in htext:
                raise RuntimeError(f"Unexpected NeighborCell cb_get format in {htm}")
            cb_set_js = (
                "\n\t\tcb_set(data){\n"
                "\t\t\tvar r = (data && data.result) ? data.result : null;\n"
                '\t\t\tvar raw = (r && typeof r.setlockcell === "string") ? r.setlockcell.trim() : "";\n'
                "\t\t\tvar msg;\n"
                '\t\t\tif (raw.indexOf("ERROR") !== -1) {\n'
                '\t\t\t\tmsg = "操作失败：\\n" + raw;\n'
                "\t\t\t} else if (r && !r.arfcn && !r.pci) {\n"
                '\t\t\t\tmsg = "已解除基站/频点锁定（模组正在自动重搜最优小区）。" + (raw ? "\\n\\n" + raw : "");\n'
                "\t\t\t} else if (r && r.arfcn) {\n"
                '\t\t\t\tmsg = "锁基站指令已生效（ARFCN=" + r.arfcn + (r.pci ? ", PCI=" + r.pci : "") + "，模组正在驻留重拨）。" + (raw ? "\\n\\n" + raw : "");\n'
                "\t\t\t} else {\n"
                "\t\t\t\tmsg = raw || JSON.stringify(data || {});\n"
                "\t\t\t}\n"
                "\t\t\talert(msg);\n"
                "\t\t\tthis.get_config();\n"
                "\t\t}\n"
            )
            htext = htext.replace(anchor_cb, anchor_cb + cb_set_js, 1)
        htm.write_text(htext, encoding="utf8", newline="\n")

    # Fix luci-app-qmodem-sms "Loading..." storage dropdowns by returning sms_capabilities in getSMS().
    sms_lua = Path(src_root) / "feeds/qmodem/luci/luci-app-qmodem-sms/luasrc/controller/qmodem_sms.lua"
    if sms_lua.is_file():
        ltext = sms_lua.read_text(encoding="utf8")
        if "parse_sms_capabilities" not in ltext:
            anchor_reply_fn = "local function reply(value)\n\thttp.prepare_content(\"application/json\")\n\thttp.write_json(value)\nend\n"
            caps_fn = (
                "\nlocal function parse_sms_capabilities(modem_id)\n"
                '\tlocal st = backend_call("storage_get", { modem_id = modem_id })\n'
                '\tif not st or st.status ~= "success" or type(st.response) ~= "string" then\n'
                "\t\treturn nil\n"
                "\tend\n"
                "\tlocal m1, u1, t1, m2, u2, t2, m3, u3, t3 = st.response:match(\n"
                '\t\t\'%+CPMS:%s*"([^"]+)",(%d+),(%d+),"([^"]+)",(%d+),(%d+),"([^"]+)",(%d+),(%d+)\'\n'
                "\t)\n"
                "\tif not m1 then return nil end\n"
                "\tlocal caps = { mem1 = m1, mem2 = m2, mem3 = m3, ME = {}, SM = {} }\n"
                "\tlocal function fill(mem, used, total)\n"
                '\t\tif mem == "MT" then mem = "ME" end\n'
                "\t\tif caps[mem] then caps[mem].used = used; caps[mem].total = total end\n"
                "\tend\n"
                "\tfill(m1, u1, t1); fill(m2, u2, t2); fill(m3, u3, t3)\n"
                "\treturn caps\n"
                "end\n"
            )
            old_reply_call = "\treply({ msg = received, mode = result.mode, error = result.error })\n"
            new_reply_call = (
                "\treply({\n"
                "\t\tmsg = received,\n"
                "\t\tmode = result.mode,\n"
                "\t\terror = result.error,\n"
                "\t\tsms_capabilities = parse_sms_capabilities(modem_id)\n"
                "\t})\n"
            )
            if anchor_reply_fn not in ltext or old_reply_call not in ltext:
                raise RuntimeError(f"Unexpected qmodem_sms.lua format in {sms_lua}")
            ltext = ltext.replace(anchor_reply_fn, anchor_reply_fn + caps_fn, 1)
            ltext = ltext.replace(old_reply_call, new_reply_call, 1)
            sms_lua.write_text(ltext, encoding="utf8", newline="\n")

    # Auto-enable IMS (AT+CAVIMS=1) on STX1090 FM650 so 5G SA / 4G SMS-over-IMS works out of the box.
    qsettings = Path(src_root) / "feeds/qmodem/application/qmodem_settings/files/usr/sbin/qmodem-settings"
    if qsettings.is_file():
        qtext = qsettings.read_text(encoding="utf8")
        if "AT+CAVIMS" not in qtext:
            anchor_cpms = '\t[ -n "$degraded" ] || send_at "AT+CPMS=\\"$mem1\\",\\"$mem2\\",\\"$mem3\\"" >/dev/null || degraded=sms_storage_failed\n'
            ims_init = (
                '\tif [ "$model" = "cuiot-5gmz-6m" ]; then\n'
                "\t\tsend_at 'AT+CNMI=2,1,0,0,0' >/dev/null 2>&1 || true\n"
                "\t\tif send_at 'AT+CAVIMS?' 2>/dev/null | grep -q '+CAVIMS: 0'; then\n"
                "\t\t\tsend_at 'AT+CAVIMS=1' >/dev/null 2>&1 || true\n"
                "\t\t\tsend_at 'AT+CGSMS=2' >/dev/null 2>&1 || true\n"
                "\t\t\tsend_at 'AT+CFUN=0' >/dev/null 2>&1 && sleep 2 && send_at 'AT+CFUN=1' >/dev/null 2>&1 || true\n"
                "\t\tfi\n"
                "\tfi\n"
            )
            if anchor_cpms not in qtext:
                raise RuntimeError(f"Unexpected CPMS line in {qsettings}")
            qtext = qtext.replace(anchor_cpms, anchor_cpms + ims_init, 1)
            qsettings.write_text(qtext, encoding="utf8", newline="\n")

    print("[OK] STX1090 QModem AT profile, neighbor cell band/SCS, SMS/IMS, and port rule")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 scripts/patch-target.py <immortalwrt_src_dir>")
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src_root = os.path.abspath(sys.argv[1])
    install_board_files(repo_root, src_root)
    patch_qmodem(src_root)
    patch_dts(repo_root, src_root)
    patch_mk(src_root)
    patch_network(src_root)
    patch_leds(repo_root, src_root)
    patch_platform(src_root)
    patch_kernel_config(src_root)


if __name__ == "__main__":
    main()
