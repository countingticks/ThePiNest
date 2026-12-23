# A part of inside.sh, after the beginning of apps.sh: Pi-hole on the apps page, and real updates of it: a good one, a broken one, and two that are cut off.
mkdir -p /etc/systemd/system/pinest-store-work.service.d
printf '[Service]\nExecStart=\nExecStart=/usr/local/bin/pinest apps --asked --any-machine\n' > /etc/systemd/system/pinest-store-work.service.d/test.conf
systemctl daemon-reload
pinest apply --any-machine > /dev/null      # apps.sh changed its program
printf 'only for this test' | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin
api() { curl -s --max-time 40 -b jar -c jar --resolve "$domain:80:127.0.0.1" -H "Origin: http://$domain" -H 'Content-Type: application/json' "http://$domain/api/$1" "${@:2}"; }
code() { api "$@" -o /dev/null -w '%{http_code}'; }
now() { api apps | python3 -c 'import json,sys; d = json.load(sys.stdin); print(eval(sys.argv[1], {}, d))' "$1" 2>/dev/null || true; }
until_now() {      # not longer than needed when it ended another way
  for _ in {1..400}; do [ "$(now "$1")" = "$2" ] && return; case "$(now "work[\"state\"]")" in done|failed|interrupted) [ "$(now "$1")" = "$2" ]; return ;; esac; sleep 0.3; done; return 1
}
newest() { git ls-remote --tags --refs "https://github.com/pi-hole/$1" | sed 's|.*/||' | grep -E '^v[0-9]+(\.[0-9]+)+$' | sort -V | tail -"$2" | head -1; }

# GitHub's API only answers 60 times an hour, and its machines share that. So the newest number comes from the tags here.
cat > /usr/local/bin/curl <<'SH'
#!/bin/bash
for a in "$@"; do if [[ $a =~ ^https://api.github.com/repos/pi-hole/([A-Za-z-]+)/releases/latest$ ]]; then
  echo "{\"tag_name\": \"$(cat "/usr/local/share/newest-${BASH_REMATCH[1]}")\"}"; exit; fi; done
exec /usr/bin/curl "$@"
SH
# And /root/ruin is what a bad version does.
cat > /usr/local/bin/timeout <<'SH'
#!/bin/bash
/usr/bin/timeout "$@"; code=$?
case "$*" in *"pihole -up") [ ! -e /root/ruin ] || bash /root/ruin ;; esac
exit $code
SH
chmod 755 /usr/local/bin/curl /usr/local/bin/timeout
for repo in pi-hole web FTL; do newest $repo 1 > /usr/local/share/newest-$repo; done
core=$(newest pi-hole 2) web=$(newest web 2) ftl=$(newest FTL 2)
echo "Before: $core, $web, $ftl. Newest: $(cd /usr/local/share; cat newest-pi-hole newest-web newest-FTL | paste -sd' ')"

older() {      # the whole Pi-hole of one release before
  local scripts="/etc/.pihole/advanced/Scripts"
  git -C /etc/.pihole reset -q --hard "$core" && git -C /var/www/html/admin reset -q --hard "$web" || return 1
  cp $scripts/*.sh $scripts/COL_TABLE "/etc/.pihole/automated install/uninstall.sh" /opt/pihole/; cp /etc/.pihole/pihole /usr/local/bin/pihole
  [ -e old-ftl ] || curl -fsSL --retry 5 -o old-ftl "https://github.com/pi-hole/FTL/releases/download/$ftl/$(file_name)" || return 1
  systemctl stop pihole-FTL; install -m 755 old-ftl /usr/bin/pihole-FTL; systemctl start pihole-FTL
  for _ in {1..60}; do [ "$(answer "$domain")" = "$ip" ] && break; sleep 0.5; done
  pihole updatechecker
}
file_name() { case "$(uname -m)" in aarch64) echo pihole-FTL-arm64 ;; *) echo pihole-FTL-amd64 ;; esac; }
unset -f install      # apps.sh has one of its own
what_is_it() { git -C /etc/.pihole rev-parse HEAD; git -C /var/www/html/admin rev-parse HEAD; sha256sum /usr/bin/pihole-FTL /usr/local/bin/pihole /opt/pihole/*.sh /etc/pihole/pihole.toml; stat -c '%U %a %n' /etc/pihole /etc/pihole/*.db /etc/pihole/pihole.toml; python3 -c 'import sqlite3; print(sqlite3.connect("/etc/pihole/gravity.db").execute("SELECT count(*) FROM gravity").fetchone())'; }
installed() { sed -n 's/^\(CORE\|WEB\|FTL\)_VERSION=//p' /etc/pihole/versions | paste -sd' '; }
lookups() { while :; do dig +short +time=1 +tries=1 "@$ip" "$domain" | grep -qx "$ip" && echo up || echo lost; sleep 0.2; done; }
nothing_left() { [ -z "$(ls -d /var/lib/pinest/pihole-before* /etc/systemd/system/pinest-pihole-back.service /etc/pihole.pinest-back /usr/bin/*.pinest-back 2>/dev/null)" ]; }
copied() { for _ in {1..300}; do [ -e /var/lib/pinest/pihole-before ] && return; sleep 0.05; done; return 1; }

ok "Pi-hole is the first of the installed apps" is "$(now '(installed[0]["id"], installed[0]["fixed"])')" "('pihole', True)"
ok "with its version" bash -c "[[ '$(now 'installed[0]["version"]')' == Core\ [0-9]*,\ web\ [0-9]*,\ FTL\ [0-9]* ]]"
ok "and not on the home page any more" is "$(listed pihole)" None
ok "the bar over it leads to the apps page" bash -c "curl -s --resolve pihole.$domain:80:127.0.0.1 http://pihole.$domain/.pinest/bar.js | grep -q '\"Apps\"'"
ok "signed out, nobody can update it" is "$(code apps/update -d '{"id": "pihole"}')" 401
ok "signing in" is "$(code dashboard/sign-in -d '{"password": "only for this test"}')" 200
ok "nobody can remove it" is "$(code apps/remove -d '{"id": "pihole", "data": true}')" 404
ok "or move it" is "$(code apps/move -d '{"id": "pihole", "address": "ads"}')" 404

echo "=== A good update"
ok "an older Pi-hole" older
before="$(what_is_it)" old="$(installed)"
ok "the page says there's a new one" until_now 'installed[0]["available"] is not None' True
ok "doctor too" bash -c "pinest doctor --any-machine | grep -q 'new version of Pi-hole'"
lookups > lookups.txt & asking=$!
ok "it starts" is "$(code apps/update -d '{"id": "pihole"}')" 202
ok "only one at a time" is "$(code apps/update -d '{"id": "pihole"}')" 409
ok "it ends well" until_now 'work["state"]' done || { now work; tail -30 /var/log/pinest.log; }
kill $asking; wait $asking 2>/dev/null || true
echo "DNS meanwhile: $(grep -c up lookups.txt) answers, $(grep -c lost lookups.txt || true) lost"
ok "DNS was hardly gone" test "$(grep -c lost lookups.txt || true)" -lt 15
ok "it's the newest" is "$(installed)" "$(cd /usr/local/share; cat newest-pi-hole newest-web newest-FTL | paste -sd' ')"
ok "and the page says so" is "$(now 'installed[0]["available"]')" None
ok "nothing is left" nothing_left
ok "nothing to do" nothing_to_do
works "with the new Pi-hole"

echo "=== A new version that doesn't work"
ok "an older Pi-hole" older
is "$(installed)" "$old" || echo "FAIL  it isn't the older one: $(installed)"
before="$(what_is_it)"
printf '%s\n' 'systemctl stop pihole-FTL' 'printf "#!/bin/sh\nexit 1\n" > /usr/bin/pihole-FTL' 'rm -f /etc/pihole/gravity.db' 'echo > /etc/pihole/pihole.toml' 'systemctl start pihole-FTL' > ruin
ok "it starts" is "$(code apps/update -d '{"id": "pihole"}')" 202
ok "it says it's going back" until_now 'work["step"]' "Going back to the version before"
ok "it fails" until_now 'work["state"]' failed
ok "and says that the one before works" bash -c "[[ '$(now 'work["error"].replace(chr(39), "")')' == *'is back and works as before'* ]]"
ok "everything is as before" is "$(what_is_it)" "$before"
ok "nothing is left" nothing_left
works "after going back"

echo "=== One that's killed halfway"
rm ruin; echo 'sleep 100' > ruin
code apps/update -d '{"id": "pihole"}' > /dev/null
ok "there's a copy first" copied
sleep 6
systemctl kill --signal=KILL pinest-store-work
ok "the one before comes back by itself" bash -c 'for _ in {1..120}; do [ -e /var/lib/pinest/pihole-before ] || exit 0; sleep 0.5; done; exit 1'
until_now 'work["state"]' interrupted || true
ok "the page says it was interrupted" is "$(now 'work["state"]')" interrupted
for _ in {1..60}; do systemctl is-active -q pinest-store-work || nothing_left && break; sleep 0.5; done
ok "everything is as before" is "$(what_is_it)" "$before"

echo "=== The power goes"
pinest update pihole --any-machine > out.txt 2>&1 & 
ok "there's a copy first" copied
sleep 6
ok "the Pi would put it back when it starts" systemctl is-enabled pinest-pihole-back
pkill -KILL -f 'pinest update pihole' || true; pkill -KILL -f 'pihole -up' || true; pkill -KILL -f /opt/pihole/update.sh || true
systemctl kill --signal=KILL pihole-FTL; sleep 1
ok "it's cut off" test -e /var/lib/pinest/pihole-before
ok "doctor says so" bash -c "pinest doctor --any-machine | grep -q 'was interrupted'"
ok "the Pi starts" systemctl start pinest-pihole-back
ok "everything is as before" is "$(what_is_it)" "$before"
ok "nothing is left" nothing_left
works "after the power was gone"
rm ruin
ok "and the command updates it" pinest update pihole --any-machine
ok "to the newest" is "$(installed)" "$(cd /usr/local/share; cat newest-pi-hole newest-web newest-FTL | paste -sd' ')"
works "after the command"
rm -r /etc/systemd/system/pinest-store-work.service.d /usr/local/bin/curl /usr/local/bin/timeout      # the test's own
