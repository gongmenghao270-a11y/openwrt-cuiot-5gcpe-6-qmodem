#!/bin/sh
# STX1090 3-color signal LED controller: green (strong) / yellow (medium) / red (weak)

set_led() {
    local active="$1"
    for c in green yellow red; do
        if [ "$c" = "$active" ]; then
            echo 1 > "/sys/class/leds/${c}:signal/brightness" 2>/dev/null
        else
            echo 0 > "/sys/class/leds/${c}:signal/brightness" 2>/dev/null
        fi
    done
}

while true; do
    if ! ip link show usb0 2>/dev/null | grep -q "UP"; then
        set_led none
        sleep 10
        continue
    fi
    at_port="$(uci -q get qmodem.2_1.at_port || echo /dev/ttyUSB0)"
    if [ ! -c "$at_port" ]; then
        set_led none
        sleep 10
        continue
    fi
    out="$(tom_modem -d "$at_port" -o a -c "AT+GTCCINFO?" 2>/dev/null | tr -d '\r')"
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
            set_led green
        elif [ "$rsrp_dbm" -ge -100 ]; then
            set_led yellow
        else
            set_led red
        fi
    fi
    sleep 20
done
