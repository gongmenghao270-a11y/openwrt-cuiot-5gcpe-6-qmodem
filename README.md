# CUIoT-5GCPE-6 (雁飞 5G CPE / STX1090) ImmortalWrt 24.10 + QModem

面向 **雁飞 5G CPE（CUIoT-5GCPE-6 / STX1090）** 的 ImmortalWrt 24.10 + QModem 在线编译适配仓库，保留原厂 U-Boot 1.1.4，采用**先刷空闲 A 槽（`mtd8` + `mtd10`）+ `testing` 自动回滚切槽**的安全方案。

## 硬件规格摘要
- **SoC / RAM / Flash**：MT7621A / 128 MB RAM / 128 MB NAND（A/B 双槽）
- **无线**：`pcie0` MT7603E（2.4G）+ `pcie1` MT7663E（5G）
- **5G 模组**：Fibocom FM650（USB 3.0，`2cb7:0a05` NCM 模式，AW9523B `p0_4`/`p1_5`/`p0_7` 控制供电复位）
- **I2C 扩展**：AW9523B（`i2c-0`, `0x5b`）驱动指示灯与模组控制引脚
- **网口**：双 GMAC，`port@4` 为 WAN/LAN（`gmac1`），LAN2 在 `port@0..3`（`gmac0`）

## 一、提交到 GitHub 并在线编译

1. 在 GitHub 新建一个空仓库（例如 `cuiot-5gcpe-6-immortalwrt`）。
2. 在本目录（`F:\shuaji\雁飞\immortalwrt-adapt`）打开 PowerShell，执行：
   ```powershell
   git init -b main
   git add .
   git commit -m "feat: add CUIoT-5GCPE-6 ImmortalWrt 24.10 + QModem adaptation"
   git remote add origin https://github.com/<你的用户名>/<仓库名>.git
   git push -u origin main
   ```
3. 打开仓库页面的 **Actions** -> 选择 **Build ImmortalWrt 24.10 + QModem (CUIoT-5GCPE-6)** -> 点击 **Run workflow**。
4. 编译完成后在页面底部 **Artifacts** 下载 `immortalwrt-24.10-cuiot-5gcpe-6-qmodem`，解压获得：
   - `*-cuiot_5gcpe-6-squashfs-factory-kernel.bin`（必须 `< 5 MiB`）
   - `*-cuiot_5gcpe-6-squashfs-factory-ubi.bin`（必须 `< 36 MiB`）
   - `*-cuiot_5gcpe-6-squashfs-sysupgrade.bin`（供后续 ImmortalWrt 网页升级使用）

## 二、安全刷入空闲 A 槽（不碰原厂 B 槽）

在原厂系统（运行在 B 槽）SSH 中执行：

```sh
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

# 1. 刷入 A 槽内核 (mtd8 / kernel0)
mtd erase kernel0
mtd write /tmp/immortalwrt-*-cuiot_5gcpe-6-squashfs-factory-kernel.bin kernel0
rm -f /tmp/immortalwrt-*-cuiot_5gcpe-6-squashfs-factory-kernel.bin

# 2. 刷入 A 槽 UBI 根文件系统 (mtd10 / ubi0)
mtd erase ubi0
mtd write /tmp/immortalwrt-*-cuiot_5gcpe-6-squashfs-factory-ubi.bin ubi0
sync

# 3. 以 testing 模式切槽重启（启动失败断电重启会自动回滚回原厂 B 槽）
fw_verify zone zone testing
fw_verify zone zone info
reboot
```

## 三、首次启动后微调检查
1. 重启后将网线插至 **LAN2 口**，浏览器访问 `http://192.168.1.1`。
2. 确认 LAN2 物理端口编号：执行 `dmesg | grep "Link is Up"`，确认后可精简 DTS 中未接线的空 `port@*`。
3. 确认电源灯引脚：若电源灯未亮，可在 `/sys/class/gpio` 或 `i2c-tools` 中测试 AW9523B 的 `p0_3(3)` / `p1_0(8)` / `p1_1(9)` / `p1_3(11)`。
4. 确认网口、WiFi、FM650 5G 拨号均正常后，再将 `mtd6 (zone)` 固化为 `Img=0, runstatus=running`。
