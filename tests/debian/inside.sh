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
# Until 0.2.0 they had addresses of their own.
dashboard_answers() { if [ -d /opt/pinest/base/web ]; then page "$domain" /api/dashboard/status; else page "dashboard.$domain" /api/status; fi; }
apps_answer() { page "$domain" /api/apps && page "$domain" /apps/notes; }
leads_to() { [ "$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' --max-time 10 --resolve "$1:80:127.0.0.1" "http://$1$2")" = "302 http://$domain$3" ]; }
old_addresses() {
  ok "$1: the old addresses lead to the new ones" eval 'leads_to "dashboard.$domain" / /dashboard && leads_to "dashboard.$domain" /admin/login /sign-in &&
    leads_to "dashboard.$domain" /admin/update /update && leads_to "dashboard.$domain" /admin/logs/pihole /dashboard/logs/pihole && leads_to "apps.$domain" / /apps'
  ok "$1: an open page of 0.2.0 still gets its answer" page "dashboard.$domain" /api/status
}
version() { is "$(pinest --version)" "pinest $1"; }
nothing_to_do() { pinest apply --check --any-machine | grep -q "Nothing to change"; }
updating() { python3 -c 'import json; print(json.load(open("/var/lib/pinest/added.json")).get("updating"))'; }

halfway() { for _ in {1..300}; do version "$1" && pgrep -f 'pinest update --finish' > /dev/null && return; sleep 0.1; done; }
gone_back() {
  ok "it's version $1 again" version "$1"
  ok "that's finished" is "$(updating)" False
  ok "the other one is gone" bash -c "! ls -d /opt/pinest.*"
  works "back at $1"
}

works() {
  ok "$1: $domain leads to the Pi"  is "$(answer $domain)" "$ip"
  ok "$1: internet names work"      test -n "$(answer debian.org)"
  ok "$1: an ad name is blocked"    is "$(answer ad.doubleclick.net)" 0.0.0.0
  ok "$1: home page"                page "$domain" /
  if [ -e /opt/pinest/base/web/dist/gone.js ]; then      # not in 0.3.0 and before
    ok "$1: browsers ask for the newest page" bash -c "curl -sI --resolve $domain:80:127.0.0.1 http://$domain/ | grep -qi '^cache-control: no-cache'"
    ok "$1: a page from before an update loads itself again" bash -c "curl -s --resolve $domain:80:127.0.0.1 http://$domain/assets/index-gone.js | grep -q location.reload"
  fi
  if [ -e /opt/pinest/base/web/dist/gone.js ]; then
    ok "$1: its fonts and programs are kept" bash -c "curl -sI --resolve $domain:80:127.0.0.1 http://$domain/assets/geist-latin-wght-normal.woff2 | grep -qi '^cache-control: max-age=31536000'"
    ok "$1: but not the answer for one that's gone" bash -c "curl -sI --resolve $domain:80:127.0.0.1 http://$domain/assets/index-gone.js | grep -qi '^cache-control: no-cache'"
  fi
  ok "$1: its licenses"             page "$domain" /licenses.md
  ok "$1: home page list"           page "$domain" /api/services
  ok "$1: dashboard"                dashboard_answers
  [ ! -d /opt/pinest/base/apps ] || ok "$1: apps page"  apps_answer
  [ ! -d /opt/pinest/base/web ] || old_addresses "$1"
  ok "$1: Pi-hole page"             page "pihole.$domain" /admin/login
  if [ -e /opt/pinest/base/web/bar-part.js ]; then      # not in 0.3.1 and before
    script=/admin/scripts/js/utils.js at="pihole.$domain:80:127.0.0.1"
    # The first one is about Pi-hole itself: a new version that doesn't load this script any more has no bar.
    ok "$1: Pi-hole's page loads the script that brings the bar" bash -c "curl -s --resolve $at http://pihole.$domain/admin/login | grep -q '$script'"
    ok "$1: which brings the bar"   bash -c "curl -s --resolve $at 'http://pihole.$domain$script?v=1' | grep -q /.pinest/bar.js"
    ok "$1: and Pi-hole's own, unchanged" bash -c "curl -s --resolve $at 'http://pihole.$domain$script?v=1&pinest=1' | cmp - /var/www/html$script"
    ok "$1: the bar is there"       page "pihole.$domain" /.pinest/bar.js
    ok "$1: Pi-hole's rules for its pages are its own" bash -c "diff <(curl -sI --resolve $at http://pihole.$domain/admin/login | grep -i ^content-sec) <(curl -sI http://127.0.0.1:8081/admin/login | grep -i ^content-sec)"
  fi
  ok "$1: nothing left to do"       nothing_to_do
}

echo "=== Install ($part)"
(cd "$(dirname "$archive")" && sha256sum -c "$(basename "$archive").sha256")
tar -xzf "$archive"
this="$(sed -n 's/^VERSION = "\(.*\)".*/\1/p' thepinest/pinest/__init__.py)"
case "$part" in first) published=0.1.0 ;; second) published=0.2.0 ;; third) published=0.3.0 ;; *) published= ;; esac
if [ -n "$published" ]; then
  rm -r thepinest
  curl -fsSL --retry 5 --retry-all-errors -o published.tar.gz "https://github.com/countingticks/ThePiNest/releases/download/v$published/thepinest.tar.gz"
  tar -xzf published.tar.gz
fi
real="$(sed -n 's/^VERSION = "\(.*\)".*/\1/p' thepinest/pinest/__init__.py)"
./thepinest/install.sh < /dev/null
mkdir -p /etc/pinest
printf '[network]\nip = "%s"\ninterface = "eth0"\nrouter = "%s"\ndomain = "%s"\n' "$ip" "$net.1" "$domain" > /etc/pinest/pinest.toml
pinest apply --any-machine || pinest apply --any-machine      # 0.1.0 sometimes asks Pi-hole for its lists too early
ok "it's version $real" version "$real"
works installed

if [ "$part" = apps ] || [ "$part" = page ] || [ "$part" = pihole ] || [ "$part" = hostile ] || [ "$part" = every ]; then source /test/apps.sh
elif [ "$part" = backup ] || [ "$part" = restore ]; then source /test/backup.sh; else
echo "=== Update"
# Releases of our own, from a web server here instead of GitHub.
from_here() { sed -i "s|^NEWEST = .*|NEWEST = \"$site/newest\"|; s|^DOWNLOAD = .*|DOWNLOAD = \"$site\"|" "$1/pinest/update.py"
  [ ! -e "$1/base/dashboard/server/updates.py" ] || sed -i "s|^NEWEST = .*|NEWEST = \"$site/newest\"|" "$1/base/dashboard/server/updates.py"; }
make_release() {      # NUMBER, what to add to the program that finishes the update, and whether the home page is broken
  rm -rf next; mkdir -p next "www/v$1"; tar -C next -xzf "$archive"
  from_here next/thepinest
  sed -i "s/^VERSION = .*/VERSION = \"$1\"/" next/thepinest/pinest/__init__.py
  echo "# $1" >> next/thepinest/base/home/server/server.py
  [ -z "${2:-}" ] || sed -i "s/^def finish(.*/&\n    $2/" next/thepinest/pinest/update.py
  [ -z "${3:-}" ] || sed -i '1a raise SystemExit("broken")' next/thepinest/base/home/server/server.py
  tar -C next -czf "www/v$1/thepinest.tar.gz" thepinest
  (cd "www/v$1" && sha256sum thepinest.tar.gz > thepinest.tar.gz.sha256)
  echo "{\"tag_name\": \"v$1\"}" > www/newest
}
from_here /opt/pinest
mkdir -p www
python3 -m http.server 9099 --bind 127.0.0.1 --directory www > /dev/null 2>&1 & server=$!
trap 'kill $server' EXIT
for _ in {1..20}; do curl -s "$site" > /dev/null && break; sleep 0.3; done

[ ! -e /opt/pinest/base/dashboard/server/updates.py ] || pinest apply --any-machine > /dev/null      # its program is another one now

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
ok "the version before is gone" bash -c "! ls -d /opt/pinest.*"
ok "a second time there's nothing to do" bash -c "pinest update --any-machine | grep -q 'You have the newest release'"
works updated

make_release 99.1.0 "" broken
ok "one that doesn't work goes back" bash -c "! pinest update --any-machine > out.txt && grep -q \"99.1.0 didn't work here, so 99.0.0 is back and works as before\" out.txt"
gone_back 99.0.0

elif [ "$part" = first ]; then
new="${this%.*}.99"      # this version, and then one that comes after it
make_release "$new" "" broken
ok "one that doesn't work goes back to 0.1.0" bash -c "! pinest update --any-machine > out.txt && grep -q \"$new didn't work here, so 0.1.0 is back\" out.txt"
cat out.txt
gone_back 0.1.0
make_release "$this"
ok "0.1.0 becomes $this" bash -c "pinest update --any-machine | grep -q '^Updated. This is $this'"
ok "it's the new version" version "$this"
ok "it's finished" is "$(updating)" False
ok "the version before is gone" bash -c "! ls -d /opt/pinest.*"
ok "the update unit came with it" test -e /etc/systemd/system/pinest-update.service
works updated

elif [ "$part" = second ]; then      # its pages had addresses of their own, and a sign-in of their own
printf 'only for this test' | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin
at_old() { curl -s --max-time 20 --resolve "dashboard.$domain:80:127.0.0.1" -H "Origin: http://dashboard.$domain" -H 'Content-Type: application/json' "http://dashboard.$domain/api/$1" "${@:2}"; }
at_new() { curl -s --max-time 20 --resolve "$domain:80:127.0.0.1" -H "Origin: http://$domain" -H 'Content-Type: application/json' "http://$domain/api/$1" "${@:2}"; }
password='{"password": "only for this test"}'
ok "signing in to $real" bash -c "$(declare -f at_old); domain=$domain; at_old sign-in -c old.jar -d '$password' | grep -q true"
in_old() { at_old status -b old.jar | grep -q '"signedIn": true'; }
ok "signed in" in_old
make_release 99.0.0 "" broken
ok "one that doesn't work goes back to $real" bash -c "! pinest update --any-machine > out.txt && grep -q \"99.0.0 didn't work here, so $real is back and works as before\" out.txt"
gone_back "$real"
ok "still signed in there" in_old
ok "and signing in again works" bash -c "$(declare -f at_old); domain=$domain; at_old sign-in -d '$password' | grep -q true"
make_release 99.0.1
ok "$real becomes 99.0.1" bash -c "pinest update --any-machine | grep -q 'Updated'"
ok "it's the new version" version 99.0.1
ok "it's finished" is "$(updating)" False
works updated
ok "the password stayed" bash -c "$(declare -f at_new); domain=$domain; at_new dashboard/sign-in -c new.jar -d '$password' | grep -q true"
ok "and it counts for the apps page too" bash -c "$(declare -f at_new); domain=$domain; at_new apps -b new.jar | grep -q '\"signedIn\": true'"

elif [ "$part" = third ]; then      # browsers may still show its pages after the update
printf 'only for this test' | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin
at() { curl -s --max-time 20 -b jar -c jar --resolve "$domain:80:127.0.0.1" -H "Origin: http://$domain" -H 'Content-Type: application/json' "http://$domain$1" "${@:2}"; }
signed_in() { at /api/dashboard/status | grep -q '"signedIn": true' && at /api/apps | grep -q '"signedIn": true'; }
program="$(at / | grep -o '/assets/index-[^"]*\.js')"
ok "its page has a program" test -n "$program"
at /api/dashboard/sign-in -d '{"password": "only for this test"}' > /dev/null
ok "signed in to $real" signed_in
make_release 99.0.0 "" broken
ok "one that doesn't work goes back to $real" bash -c "! pinest update --any-machine > out.txt && grep -q \"99.0.0 didn't work here, so $real is back and works as before\" out.txt"
gone_back "$real"
ok "still signed in there" signed_in
make_release "$this"
ok "$real becomes $this" bash -c "pinest update --any-machine | grep -q '^Updated. This is $this'"
ok "it's the new version" version "$this"
ok "it's finished" is "$(updating)" False
works updated
ok "still signed in" signed_in
ok "a page of $real that's still kept loads itself again" bash -c "$(declare -f at); domain=$domain; at $program | grep -q location.reload"

elif [ "$part" = button ]; then
# systemd itself can't say --any-machine.
mkdir -p /etc/systemd/system/pinest-update.service.d
printf '[Service]\nExecStart=\nExecStart=/usr/local/bin/pinest update --any-machine\n' > /etc/systemd/system/pinest-update.service.d/test.conf
systemctl daemon-reload
printf 'only for this test' | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin
api() { curl -s --max-time 20 -b jar -c jar --resolve "$domain:80:127.0.0.1" -H "Origin: http://$domain" -H 'Content-Type: application/json' "http://$domain/api/dashboard/$1" "${@:2}"; }
now() { api status | python3 -c 'import json,sys; print(json.load(sys.stdin)["update"].get(sys.argv[1]))' "$1" 2>/dev/null || true; }
until_now() { for _ in {1..400}; do [ "$(now "$1")" = "$2" ] && return; sleep 0.3; done; return 1; }
ask_again() {      # the dashboard asks only once a day
  systemctl stop pinest-dashboard
  python3 - <<'PY'
import json
path = "/var/lib/pinest-dashboard/state.json"
state = json.load(open(path)); state["release"] = {}
json.dump(state, open(path, "w"))
PY
  systemctl start pinest-dashboard
}
press() { is "$(api update -d "${1:-{\}}" -o /dev/null -w '%{http_code}')" 202; }
make_release 99.0.0
ask_again
ok "everyone hears about the new version" until_now available 99.0.0
ok "signed out, it can't be started" is "$(api update -d '{}' -o /dev/null -w '%{http_code}')" 401
ok "signed in" is "$(api sign-in -d '{"password": "only for this test"}' -o /dev/null -w '%{http_code}')" 200
as_dashboard() { runuser -u pinest -- systemctl --no-ask-password "$@"; }
ok "its user may not stop or restart the update" bash -c "! runuser -u pinest -- systemctl --no-ask-password restart pinest-update && ! runuser -u pinest -- systemctl --no-ask-password stop pinest-update"
ok "or start anything else" bash -c "! runuser -u pinest -- systemctl --no-ask-password start cron && ! runuser -u pinest -- systemctl --no-ask-password start pinest-home"

lookups() { while :; do dig +short +time=1 +tries=1 "@$ip" "$domain" | grep -qx "$ip" || echo lost; sleep 0.2; done; }
lookups > lost.txt & watching=$!
ok "the button starts it" press '{"version": "0.0.1", "options": ["--nothing"]}'
ok "only one at a time" is "$(api update -d '{}' -o /dev/null -w '%{http_code}')" 409
for _ in {1..100}; do flock -s -n /run/pinest.lock true || break; sleep 0.05; done
ok "a terminal is told to wait" bash -c "! pinest update --any-machine > out.txt && grep -q 'still at work' out.txt"
ok "it ends well, and the dashboard says so" until_now state done
ok "still signed in, with the right version" is "$(now version)" 99.0.0
ok "the names at home never went away" test ! -s lost.txt
works "updated by the button"

make_release 99.1.0 "" broken
ask_again
ok "the next one shows up" until_now available 99.1.0
ok "the button starts it" press
ok "it fails" until_now state failed
ok "and says that it went back" is "$(now back)" True
gone_back 99.0.0
ok "the names at home never went away" test ! -s lost.txt
kill $watching

make_release 99.2.0 "time.sleep(20)"
ask_again
until_now available 99.2.0
ok "the button starts it" press
halfway 99.2.0
systemctl stop pinest-update
ok "stopped by systemd, as when the Pi restarts" until_now state interrupted
ok "the same button goes on" press
halfway 99.2.0
systemctl kill -s KILL pinest-update
ok "killed halfway" until_now state interrupted
sed -i '/time.sleep(20)/d' /opt/pinest/pinest/update.py
systemctl restart pinest-dashboard
ok "still known after a restart" until_now state interrupted
ok "the same button finishes it" press
ok "it ends well" until_now state done
ok "it's finished" is "$(updating)" False
works "after that"
rm -r /etc/systemd/system/pinest-update.service.d

else      # the way to the internet is interrupted, and then an update that's killed halfway
warns() { for _ in {1..100}; do [ "$(curl -s --max-time 10 --resolve "$domain:80:127.0.0.1" "http://$domain/api/dashboard/status" |
  python3 -c 'import json,sys; print(*[a["id"] for a in json.load(sys.stdin)["alerts"] if a["id"] in ("internet", "encryptedDns", "lookups")])')" = "$1" ] && return; sleep 1; done; return 1; }
runs() { for unit in unbound pihole-FTL; do [ "$(systemctl show -p MainPID --value $unit)" != 0 ] && systemctl show -p MainPID --value $unit; done; }
before="$(runs)"
ok "the dashboard has nothing to say about lookups" warns ""
ip rule add dport 853 prio 10 prohibit
systemctl restart pinest-dashboard      # it looks right away then, instead of within a minute
ok "it notices that encrypted DNS is blocked" warns encryptedDns
ip rule add dport 443 prio 11 prohibit
ok "and that there's no internet at all" warns internet
ip rule del prio 10; ip rule del prio 11
ok "the warning goes away by itself" warns ""
ok "nothing was restarted because of it" is "$(runs)" "$before"
make_release 99.0.1 "time.sleep(20)"
pinest update --any-machine > out.txt 2>&1 & update=$!
halfway 99.0.1
pkill -9 -f 'pinest update' || true
wait $update || true
ok "the new version is in, but not finished" bash -c "[ '$(updating)' != False ] && [ -e /opt/pinest.old ]"
sed -i '/time.sleep(20)/d' /opt/pinest/pinest/update.py
ok "the same command finishes it" bash -c "pinest update --any-machine | grep -q '^Updated. This is 99.0.1'"
ok "it's finished" is "$(updating)" False
works "after that"
fi

fi

echo "=== Undo and uninstall"
pinest undo --yes --any-machine > /dev/null
ok "internet names still work" test -n "$(answer debian.org)"
pinest uninstall --yes --any-machine > /dev/null
ok "nothing of it runs" bash -c "! ps -eo args | grep -E '^(/usr/s?bin/(pihole-FTL|caddy|unbound)|/usr/bin/python3 /opt/pinest)'"
ok "nothing of it is left" bash -c '! ls -d /opt/pinest* /etc/pinest /var/lib/pinest* /usr/local/bin/pinest* /opt/pinest-apps /etc/systemd/system/pinest* /etc/pihole 2>/dev/null | grep .'
ok "no user of it is left" bash -c '! getent passwd | grep pinest && ! getent group | grep pinest'

[ $failed = 0 ] && echo "ALL GOOD" || { echo "SOMETHING FAILED"; tail -40 /var/log/pinest.log 2>/dev/null || true; exit 1; }
