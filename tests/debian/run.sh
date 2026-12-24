#!/bin/bash
# Tests a release download in a clean Debian 13 with its own network: install, update, undo, uninstall.
#   sudo tests/debian/run.sh out/thepinest.tar.gz      on Debian or Ubuntu, with debootstrap and systemd-container
# It has thirteen parts, which run at the same time in a Debian of their own: update (in a terminal), interrupted (the internet, then an update), first (from the published
# 0.1.0, which can't go back by itself), second (from the published 0.2.0, whose pages had other addresses), third (from the published 0.3.0, which let browsers keep its pages), button (in the dashboard), apps, page (the apps page), pihole (updating it, and going back) and hostile, which also need out/apps from tools/package_apps.py,
# every, which installs each app there and in out/made, backup (one that comes back on another Pi) and restore (on a Pi in use, and cut off). To run one, add its name.
# On GitHub each one has a machine of its own, see checks.yml. A new part has to be added there too. "make" instead of the download only makes the clean Debian.
# CLEAN: where the clean Debian is kept for the next time. The test runs in a copy that's thrown away.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
clean="${CLEAN:-/var/tmp/pinest-debian}"

if [ ! -d "$clean" ]; then
  debootstrap --variant=minbase --include=systemd,systemd-sysv,dbus,python3,iproute2,curl,ca-certificates,bind9-dnsutils,cron,procps,sudo \
    trixie "$clean.new" http://deb.debian.org/debian > /dev/null
  mv "$clean.new" "$clean"
fi
[ "$1" != make ] || exit 0
archive="$(realpath "$1")"

if [ -z "${2:-}" ]; then
  logs="$(mktemp -d)"; trap 'rm -rf "$logs"' EXIT
  failed=0 parts="update interrupted first second third button apps page pihole hostile every backup restore"
  for part in $parts; do { CLEAN="$clean" bash "$0" "$archive" $part > "$logs/$part" 2>&1 || touch "$logs/failed"; } & done
  wait
  [ ! -e "$logs/failed" ] || failed=1
  for part in $parts; do cat "$logs/$part"; done
  exit $failed
fi
part="$2"
case "$part" in update) net=10.77.1 ;; interrupted) net=10.77.2 ;; first) net=10.77.3 ;; button) net=10.77.4 ;; apps) net=10.77.5 ;; hostile) net=10.77.6 ;; every) net=10.77.7 ;; page) net=10.77.8 ;; second) net=10.77.9 ;; third) net=10.77.10 ;; pihole) net=10.77.11 ;; backup) net=10.77.12 ;; restore) net=10.77.13 ;; *) echo "There's no part called $part."; exit 1 ;; esac
machine="pinest-$part" card="ve-${net##*.}-pinest"

systemctl stop "$machine" 2>/dev/null || true
systemd-run -q --unit="$machine" --collect systemd-nspawn -q --boot --ephemeral -D "$clean" -M "$machine" \
  --network-veth-extra=$card:eth0 --bind-ro="$here:/test" --bind-ro="$(dirname "$archive"):/release" --resolv-conf=off
trap 'systemctl stop "$machine"' EXIT
for _ in {1..60}; do ip link show $card >/dev/null 2>&1 && systemctl -M "$machine" is-active -q dbus 2>/dev/null && break; sleep 0.5; done
ip addr add $net.1/24 dev $card; ip link set $card up
sysctl -q net.ipv4.ip_forward=1
rule() { iptables -t "$1" -C "${@:2}" 2>/dev/null || iptables -t "$1" -I "${@:2}"; }
rule nat POSTROUTING -s $net.0/24 -j MASQUERADE
rule filter FORWARD -s $net.0/24 -j ACCEPT      # Docker, on GitHub's machines, drops these otherwise
rule filter FORWARD -d $net.0/24 -j ACCEPT

inside() { systemd-run -M "$machine" -q --pipe --wait --setenv=HOME=/root --setenv=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin "$@"; }
inside bash -c "ip addr add $net.2/24 dev eth0; ip link set eth0 up; ip route add default via $net.1; echo nameserver 8.8.8.8 > /etc/resolv.conf"
inside bash /test/inside.sh "/release/$(basename "$archive")" "$part" "$net"
