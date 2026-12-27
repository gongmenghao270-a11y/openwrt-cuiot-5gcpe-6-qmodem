# CUIoT-5GCPE-6 (雁飞 5G CPE / STX1090) ImmortalWrt 24.10 + QModem

面向 **雁飞 5G CPE（CUIoT-5GCPE-6 / STX1090）** 的 ImmortalWrt 24.10 + QModem 在线编译适配仓库，保留原厂 U-Boot 1.1.4，A 槽用于 ImmortalWrt，B 槽保留原厂系统。分区编号随系统变化，见下表。

## 硬件规格摘要
- **SoC / RAM / Flash**：MT7621A / 128 MB RAM / 128 MB NAND（A/B 双槽）
- **无线**：`pcie0` MT7603E（2.4G）+ `pcie1` MT7663E（5G）
- **5G 模组**：Fibocom FM650（USB 3.0，`2cb7:0a05` NCM 模式，使用 AW9523B 的 P0_4、P0_7、P1_5 和 P1_6）
- **I2C 扩展**：AW9523B（`i2c-0`, `0x5b`）驱动指示灯与模组控制引脚
- **网口**：双 GMAC，`port@4` 为 WAN/LAN（`gmac1`），LAN2 在 `port@0..3`（`gmac0`）

## 2026-12-27 适配状态

实机 A 槽已通过手动上电与临时 NCM 拨号验证。以下改动已进入源码，仍待完整构建和冷启动测试。现有独立板级驱动管理上电，QModem 管理 AT 和拨号。没有增加自动切槽、定时重启或自动写 zone 的程序。

- 按 MT7621 默认方式使用原生 LZMA。保留 PCIe2 默认探测，由控制器处理空插槽。第二块无线校准数据从 Factory 偏移 0x8000 读取 0x4da8 字节。
- 本机没有定义 AW9523B 的外接 reset-gpios。Linux 6.6 平台补丁允许本机通过软复位探测，I²C GPIO 回调允许睡眠。
- 模组控制逻辑只匹配 cuiot,stx1090-fm650。专用驱动先独占四根线，再置 P1_5 与 P1_6 高、P0_7 高、P0_4 低，约 2 秒后 P0_7 转低。保留 P0 推挽配置。不要在驱动绑定后直接抢占 I²C 或整字节写输出寄存器。
- 实机 USB ID 为 2cb7:0a05，AT+CGMM 返回 CUIoT-5GMZ-6M。使用 QModem 的 Fibocom / Unisoc 配置、NCM、PDP 1。只用接口 1.2 探测 AT，当前系统对应 ttyUSB0。原厂插卡的测试返回 SIM READY 和中国联通，IPv4 DHCP、DNS、ICMP 和 HTTP 均成功。
- 目前 lan3 已实测可管理。保留诊断期间的全端口 LAN 桥，包括名称为 wan 的端口。接入不受信任的有线网络前须先规划 WAN 隔离。
- 电源灯 P0_3 为待确认配置。仍需验证冷启动枚举、LED、QModem 拨号、客户端 NAT、IPv6 和实际回滚。当前试机版的 wget 在一次 HTTP 重定向中发生段错误，新版本需回归测试。

## 构建和检查

GitHub Actions 工作流只接受手动触发。使用 openwrt-24.10 分支，工作流将准备 feeds、应用适配、执行 make defconfig 并检查关键包、编译、核对镜像和软件清单。使用本地上游目录时，先按照工作流安装 feeds，然后从本仓库运行：

```sh
python3 scripts/patch-target.py /path/to/immortalwrt
cp configs/cuiot_5gcpe-6.config /path/to/immortalwrt/.config
make -C /path/to/immortalwrt defconfig
python3 scripts/check-production.py config /path/to/immortalwrt/.config
# 完整编译后执行
python3 scripts/check-production.py images /path/to/immortalwrt/bin/targets/ramips/mt7621
```

QModem 固定为 cf4185da37e4b4c55d91508b359baaccb0ed8a86。其余上游仍可能变化。适配脚本需要一棵独立构建树，并直接修改其中的 ramips 和 QModem feed。保留完整编译日志、最终 .config、软件 manifest 和 SHA-256 清单。

## A/B 布局

| 内容 | 物理起点 | 大小 | 原厂编号 | 本次 ImmortalWrt 编号 |
|---|---|---|---|---|
| zone | 0x400000 | 1 MiB | mtd6 | mtd5 |
| A 内核 | 0xa00000 | 5 MiB | mtd8 | mtd7 |
| B 内核 | 0xf00000 | 5 MiB | mtd9 | mtd8 |
| A UBI | 0x1400000 | 36 MiB | mtd10 | mtd9 |
| B UBI | 0x3800000 | 36 MiB | mtd11 | mtd10 |

实际操作前复核 /proc/mtd、卷名、运行槽和物理偏移。不得在 ImmortalWrt 中沿用原厂分区编号。当前试启动标记 runstatus=2、Img=0 的正常后续路径是回到 B 槽。真实回滚仍待确认。factory-kernel、factory-ubi 和 sysupgrade 用途不同，不能混用。本仓库不会自动烧录固件。
