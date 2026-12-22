#!/bin/bash
# What run.sh does inside the clean Debian. It changes the whole system, so it refuses to run anywhere else.
set -euo pipefail
grep -qz '^container=systemd-nspawn' /proc/1/environ || { echo "Start it with run.sh."; exit 1; }
archive="$1" part="$2" net="$3"
ip="$net.2" domain=nest.example.com site=http://127.0.0.1:9099 failed=0
cd /root

ok() { if "${@:2}" >/dev/null 2>&1; then echo "ok    $1"; else echo "FAIL  $1"; failed=1; fi; }
is() { [ "$1" = "$2" ]; }
answer() { dig +short +time=3 +tries=2 "@$ip" "$1"; }
page() { [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$1:80:127.0.0.1" "http://$1$2")" = 200 ]; }
version() { is "$(pinest --version)" "pinest $1"; }
nothing_to_do() { pinest apply --check --any-machine | grep -q "Nothing to change"; }
updating() { python3 -c 'import json; print(json.load(open("/var/lib/pinest/added.json")).get("updating"))'; }

works() {
  ok "$1: $domain leads to the Pi"  is "$(answer $domain)" "$ip"
  ok "$1: internet names work"      test -n "$(answer debian.org)"
  ok "$1: an ad name is blocked"    is "$(answer ad.doubleclick.net)" 0.0.0.0
  ok "$1: home page"                page "$domain" /
  ok "$1: its licenses"             page "$domain" /licenses.md
  ok "$1: home page list"           page "$domain" /api/services
  ok "$1: dashboard"                page "dashboard.$domain" /api/status
  ok "$1: Pi-hole page"             page "pihole.$domain" /admin/login
  ok "$1: nothing left to do"       nothing_to_do
}

echo "=== Install ($part)"
(cd "$(dirname "$archive")" && sha256sum -c "$(basename "$archive").sha256")
tar -xzf "$archive"
real="$(sed -n 's/^VERSION = "\(.*\)".*/\1/p' thepinest/pinest/__init__.py)"
./thepinest/install.sh < /dev/null
mkdir -p /etc/pinest
printf '[network]\nip = "%s"\ninterface = "eth0"\nrouter = "%s"\ndomain = "%s"\n' "$ip" "$net.1" "$domain" > /etc/pinest/pinest.toml
pinest apply --any-machine
ok "it's version $real" version "$real"
works installed

echo "=== Update"
# Releases of our own, from a web server here instead of GitHub.
from_here() { sed -i "s|^NEWEST = .*|NEWEST = \"$site/newest\"|; s|^DOWNLOAD = .*|DOWNLOAD = \"$site\"|" "$1/pinest/update.py"; }
make_release() {      # NUMBER, and what to add to the program that finishes the update
  rm -rf next; mkdir -p next "www/v$1"; tar -C next -xzf "$archive"
  from_here next/thepinest
  sed -i "s/^VERSION = .*/VERSION = \"$1\"/" next/thepinest/pinest/__init__.py
  echo "# $1" >> next/thepinest/base/home/server/server.py
  [ -z "${2:-}" ] || sed -i "s/^def finish(.*/&\n    $2/" next/thepinest/pinest/update.py
  tar -C next -czf "www/v$1/thepinest.tar.gz" thepinest
  (cd "www/v$1" && sha256sum thepinest.tar.gz > thepinest.tar.gz.sha256)
  echo "{\"tag_name\": \"v$1\"}" > www/newest
}
from_here /opt/pinest
mkdir -p www
python3 -m http.server 9099 --bind 127.0.0.1 --directory www > /dev/null 2>&1 & server=$!
trap 'kill $server' EXIT
for _ in {1..20}; do curl -s "$site" > /dev/null && break; sleep 0.3; done

if [ "$part" = update ]; then
make_release 99.0.0
ok "doctor says there's a new version" bash -c "pinest doctor --any-machine | grep -q 'new version of ThePiNest: 99.0.0'"
mv www/v99.0.0/thepinest.tar.gz whole
head -c 100000 whole > www/v99.0.0/thepinest.tar.gz
ok "a damaged download is refused" bash -c "! pinest update --any-machine > out.txt && grep -q 'Nothing was changed.*checksum' out.txt"
rm www/v99.0.0/thepinest.tar.gz
ok "and so is a missing one" bash -c "! pinest update --any-machine > out.txt && grep -q 'Nothing was changed.*404' out.txt"
ok "it's still version $real" version "$real"
works "still there"
mv whole www/v99.0.0/thepinest.tar.gz

before="$(systemctl show -p MainPID --value pinest-home)"
script -qec 'stty rows 40 cols 100; TERM=xterm-256color LANG=C.UTF-8 pinest update --any-machine' out.txt < /dev/null > /dev/null || tail -20 out.txt
ok "it updates, and shows how far it is" bash -c "grep -q '100%' out.txt && grep -q 'Updated' out.txt"
ok "it's the new version" version 99.0.0
ok "what changed was restarted" bash -c "[ $before != \$(systemctl show -p MainPID --value pinest-home) ]"
ok "it's finished" is "$(updating)" False
ok "a second time there's nothing to do" bash -c "pinest update --any-machine | grep -q 'You have the newest release'"
works updated

else      # killed halfway
make_release 99.0.1 "time.sleep(20)"
pinest update --any-machine > out.txt 2>&1 & update=$!
for _ in {1..200}; do version 99.0.1 && pgrep -f 'pinest update --finish' > /dev/null && break; sleep 0.1; done
pkill -9 -f 'pinest update' || true
wait $update || true
ok "the new version is in, but not finished" is "$(updating)" True
sed -i '/time.sleep(20)/d' /opt/pinest/pinest/update.py
ok "the same command finishes it" bash -c "pinest update --any-machine | grep -q '^Updated. This is 99.0.1'"
ok "it's finished" is "$(updating)" False
works "after that"
fi

echo "=== Undo and uninstall"
pinest undo --yes --any-machine > /dev/null
ok "internet names still work" test -n "$(answer debian.org)"
pinest uninstall --yes --any-machine > /dev/null
ok "nothing of it runs" bash -c "! ps -eo args | grep -E '^(/usr/s?bin/(pihole-FTL|caddy|unbound)|/usr/bin/python3 /opt/pinest)'"
ok "nothing of it is left" bash -c '! ls -d /opt/pinest* /etc/pinest /var/lib/pinest* /usr/local/bin/pinest* /etc/systemd/system/pinest* /etc/pihole 2>/dev/null | grep .'

[ $failed = 0 ] && echo "ALL GOOD" || { echo "SOMETHING FAILED"; tail -40 /var/log/pinest.log 2>/dev/null || true; exit 1; }
