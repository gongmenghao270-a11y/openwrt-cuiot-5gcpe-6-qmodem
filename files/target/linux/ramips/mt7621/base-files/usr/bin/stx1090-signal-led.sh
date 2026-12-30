#!/bin/sh
# STX1090 LED daemon:
# - green:wifi: solid ON when either 2.4G (phy0-ap0) or 5G (phy1-ap0) is UP, OFF when both are down
# - green/yellow/red:signal: auto-switch by live 5G/4G RSRP (>= -85 green, -100..-86 yellow, < -100 red)

set_signal_led() {
    local active="$1"
    for c in green yellow red; do
        if [ "$c" = "$active" ]; then
            echo 1 > "/sys/class/leds/${c}:signal/brightness" 2>/dev/null
        else
            echo 0 > "/sys/class/leds/${c}:signal/brightness" 2>/dev/null
        fi
    done
}

update_wifi_led() {
    local wifi_on=0
    for iface in phy0-ap0 phy1-ap0; do
        if [ -d "/sys/class/net/$iface" ] && grep -q "up" "/sys/class/net/$iface/operstate" 2>/dev/null; then
            wifi_on=1
            break
        fi
    done
    echo "$wifi_on" > /sys/class/leds/green:wifi/brightness 2>/dev/null
}

echo none > /sys/class/leds/green:wifi/trigger 2>/dev/null
for c in green yellow red; do
    echo none > "/sys/class/leds/${c}:signal/trigger" 2>/dev/null
done

tick=0
while true; do
    update_wifi_led

    if ! ip link show usb0 2>/dev/null | grep -q "UP"; then
        set_signal_led none
        tick=0
        sleep 3
        continue
    fi

    if [ "$tick" -le 0 ]; then
        at_port="$(uci -q show qmodem 2>/dev/null | sed -n "s/^qmodem\.[^.]*\.at_port='\([^']*\)'$/\1/p" | head -n 1)"
        [ -n "$at_port" ] || at_port="/dev/ttyUSB0"
        if [ -c "$at_port" ]; then
            out="$(tom_modem -u -d "$at_port" -o a -c "AT+GTCCINFO?" 2>/dev/null | tr -d '\r')"
            [ -n "$out" ] || out="$(tom_modem -d "$at_port" -o a -c "AT+GTCCINFO?" 2>/dev/null | tr -d '\r')"
            nr_line="$(echo "$out" | grep '^1,9,' | head -n 1)"
            lte_line="$(echo "$out" | grep '^1,4,' | head -n 1)"
            rsrp_dbm=""
            if [ -n "$nr_line" ]; then
                raw="$(echo "$nr_line" | awk -F',' '{print $12}' | tr -dc '0-9')"
                [ -n "$raw" ] && rsrp_dbm=$((raw - 156))
            elif [ -n "$lte_line" ]; then
                raw="$(echo "$lte_line" | awk -F',' '{print $11}' | tr -dc '0-9')"
                [ -n "$raw" ] && rsrp_dbm=$((raw - 140))
            fi
            if [ -n "$rsrp_dbm" ]; then
                if [ "$rsrp_dbm" -ge -85 ]; then
                    set_signal_led green
                elif [ "$rsrp_dbm" -ge -100 ]; then
                    set_signal_led yellow
                else
                    set_signal_led red
                fi
            fi
        else
            set_signal_led none
        fi
        tick=6
    fi

    tick=$((tick - 1))
    sleep 3
done
