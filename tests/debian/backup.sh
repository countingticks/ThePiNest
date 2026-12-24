# Two parts of inside.sh. backup: a backup of this installation comes back on a Pi with another address, where ThePiNest was never set up. restore: on one that's in use, and cut off.
save_password() { printf '%s' "$1" | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin pihole; }
pihole_takes() { curl -s -d "{\"password\": \"$1\"}" http://127.0.0.1:8081/api/auth | grep -q '"valid":true'; }
dashboard_takes() { curl -s --max-time 20 --resolve "$domain:80:127.0.0.1" -H "Origin: http://$domain" -H 'Content-Type: application/json' "http://$domain/api/dashboard/sign-in" -d "{\"password\": \"$1\"}" | grep -q true; }
from_pihole() { python3 -c 'import sqlite3, sys; print(sqlite3.connect("/etc/pihole/gravity.db").execute(sys.argv[1]).fetchall())' "$1"; }
numbers() { curl -s --resolve "$domain:80:127.0.0.1" "http://$domain/api/dashboard/status" | python3 -c 'import json,sys; print(json.load(sys.stdin)["pihole"]["state"])' 2>/dev/null; }
long_ago=$(($(date +%s) - 30 * 86400))
history() { python3 -c 'import sqlite3, sys; print(sqlite3.connect("/etc/pihole/pihole-FTL.db").execute("SELECT count(*) FROM queries WHERE domain = ?", (sys.argv[1],)).fetchone()[0])' "$1"; }
asked_then() {      # what Pi-hole itself says about that day
  sid="$(curl -s -d "{\"password\": \"$(cat /etc/pihole/cli_pw)\"}" http://127.0.0.1:8081/api/auth | python3 -c 'import json,sys; print(json.load(sys.stdin)["session"]["sid"])')"
  curl -s -H "X-FTL-SID: $sid" "http://127.0.0.1:8081/api/stats/database/summary?from=$((long_ago - 3600))&until=$((long_ago + 3600))" | python3 -c 'import json,sys; print(json.load(sys.stdin)["sum_queries"])'
}
add_history() {      # one lookup of a month ago
  systemctl stop pihole-FTL
  python3 - "$1" "$long_ago" <<'PY'
import sqlite3, sys
db = sqlite3.connect("/etc/pihole/pihole-FTL.db")
db.execute("INSERT OR IGNORE INTO domain_by_id (domain) VALUES (?)", (sys.argv[1],))
db.execute("INSERT OR IGNORE INTO client_by_id (ip, name) VALUES ('10.9.9.9', 'tablet')")
db.execute("INSERT INTO query_storage (timestamp, type, status, domain, client) SELECT ?, 1, 2, d.id, c.id FROM domain_by_id d, client_by_id c WHERE d.domain = ? AND c.ip = '10.9.9.9'", (int(sys.argv[2]), sys.argv[1]))
db.commit()
PY
  systemctl start pihole-FTL
  for _ in {1..60}; do [ "$(answer "$domain")" = "$ip" ] && break; sleep 0.5; done
}
until_numbers() { for _ in {1..60}; do [ "$(numbers)" = ok ] && return; sleep 0.5; done; numbers; return 1; }
theirs() {      # everything that came with the backup
  ok "$1: the password works in the dashboard" dashboard_takes "the first password"
  ok "$1: and for Pi-hole's page" pihole_takes "the first password"
  ok "$1: a name of its own is blocked" is "$(answer bad.example.org)" 0.0.0.0
  ok "$1: and one is allowed" is "$(from_pihole "SELECT domain FROM domainlist WHERE type = 0")" "[('good.example.org',)]"
  ok "$1: the group has its device" is "$(from_pihole "SELECT g.name, c.ip FROM client_by_group b JOIN client c ON c.id = b.client_id JOIN 'group' g ON g.id = b.group_id WHERE g.id > 0")" "[('Kids', '10.9.9.9')]"
  ok "$1: a setting of Pi-hole" is "$(pihole-FTL --config dns.cache.size)" 12345
  ok "$1: a name at home" is "$(answer printer.lan)" 10.9.9.8
  ok "$1: the link on the home page" bash -c "curl -s --resolve $domain:80:127.0.0.1 http://$domain/api/services | grep -q Printer"
  [ "$2" = "$ip" ] || ok "$1: only this address in Pi-hole" bash -c "! grep -v '^ *#' /etc/pihole/pihole.toml | grep -F '$2'"
  ok "$1: the dashboard gets Pi-hole's numbers" until_numbers
  ok "$1: a lookup of a month ago" is "$(history long-ago.example.org)" 1
  ok "$1: Pi-hole counts it" is "$(asked_then)" 1
  ok "$1: the history belongs to Pi-hole" is "$(stat -c '%U:%G %a' /etc/pihole/pihole-FTL.db)" "pihole:pihole 640"
  ok "$1: nothing is left" bash -c '! ls -d /var/lib/pinest/history.new /var/lib/pinest/backup-* /var/lib/pinest/restore.json /var/lib/pinest/pihole-before* /etc/systemd/system/pinest-pihole-back.service /etc/pihole.pinest-back 2>/dev/null | grep .'
}

echo "=== Backup"
save_password "the first password"
pihole allow good.example.org > /dev/null; pihole deny bad.example.org > /dev/null
python3 - <<'PY'
import sqlite3
db = sqlite3.connect("/etc/pihole/gravity.db")
db.executescript("""INSERT INTO "group" (name) VALUES ('Kids'); INSERT INTO client (ip) VALUES ('10.9.9.9');
  INSERT INTO client_by_group (client_id, group_id) SELECT c.id, g.id FROM client c, "group" g WHERE g.name = 'Kids';""")
PY
pihole-FTL --config dns.cache.size 12345 > /dev/null; pihole-FTL --config dns.hosts '["10.9.9.8 printer.lan"]' > /dev/null
printf '\n[[links]]\nname = "Printer"\nurl = "http://10.9.9.8"\n' >> /etc/pinest/pinest.toml
pinest apply --any-machine > /dev/null
add_history long-ago.example.org
pinest backup --any-machine > /dev/null; mkdir -p kept; mv pinest-backup-*.tar.gz kept/plain.tar.gz
runs="$(systemctl show -p MainPID --value pihole-FTL unbound caddy pinest-home)"
useradd -m someone; mkdir -p kept
ok "it's made" bash -c "cd /home/someone && SUDO_USER=someone SUDO_UID=$(id -u someone) SUDO_GID=$(id -g someone) pinest backup --history --any-machine > /root/out.txt"
cat out.txt
file="$(ls /home/someone/pinest-backup-*.tar.gz)"
ok "only its owner can read it" is "$(stat -c '%U %a' "$file")" "someone 600"
ok "nothing was restarted" is "$(systemctl show -p MainPID --value pihole-FTL unbound caddy pinest-home)" "$runs"
ok "no password in it that anyone can read" bash -c "tar -xOzf '$file' | grep -aq 'scrypt\\$' && ! tar -xOzf '$file' | grep -aqF \"\$(cat /etc/pinest/dashboard/pihole-password)\""
mv "$file" kept/it.tar.gz

old="$ip"
if [ "$part" = backup ]; then
echo "=== A new card, with another address"
ip="$net.3"
pinest uninstall --yes --any-machine > /dev/null
ok "nothing of it is there" bash -c "! ls -d /etc/pihole /etc/pinest /var/lib/pinest 2>/dev/null | grep ."
ip addr del "$old/24" dev eth0; ip addr add "$ip/24" dev eth0; ip route replace default via "$net.1"
./thepinest/install.sh < /dev/null
head -c 20000 kept/it.tar.gz > kept/half.tar.gz
ok "half of a file is refused" bash -c "! pinest restore kept/half.tar.gz --yes --any-machine && [ ! -e /etc/pinest/pinest.toml ]"
pinest restore kept/it.tar.gz --yes --any-machine > out.txt || echo "(doctor has something to say)"
cat out.txt
works "on the new card"
theirs "on the new card" "$old"

else
echo "=== A Pi in use"
save_password "another password"
pihole deny other.example.org > /dev/null; pihole allow --delmode good.example.org > /dev/null 2>&1 || true; pihole-FTL --config dns.cache.size 777 > /dev/null
add_history only-here.example.org
ok "it has other things now" pihole_takes "another password"
pinest restore kept/it.tar.gz --yes --any-machine > out.txt || true
grep "How it was" out.txt
theirs "in use" "$old"
ok "in use: what was added after the backup is gone" is "$(from_pihole "SELECT domain FROM domainlist WHERE domain LIKE 'other%'")" "[]"
ok "in use: also from the history" is "$(history only-here.example.org)" 0
before="$(ls pinest-backup-*.tar.gz)"
ok "in use: how it was before can come back" bash -c "pinest restore $before --yes --any-machine | grep -q Restored"
ok "in use: with its password" pihole_takes "another password"
ok "in use: and its setting" is "$(pihole-FTL --config dns.cache.size)" 777
ok "in use: and its names" is "$(answer other.example.org)" 0.0.0.0
ok "in use: and its history" is "$(history only-here.example.org)" 1
pinest restore kept/plain.tar.gz --yes --any-machine > /dev/null || true
ok "a backup without history leaves what's here" is "$(history only-here.example.org)" 1
pihole-FTL --config dns.cache.size 777 > /dev/null

echo "=== The power goes"
rm pinest-backup-*.tar.gz /var/log/pinest.log*      # so the loop below doesn't find the one before
pinest restore kept/it.tar.gz --yes --any-machine > out.txt 2>&1 &
for _ in {1..600}; do grep -q '\--teleporter /tmp' /var/log/pinest.log 2>/dev/null && break; sleep 0.02; done
pkill -KILL -f 'pinest restore' || true; pkill -KILL -x pihole || true; systemctl kill --signal=KILL pihole-FTL 2>/dev/null || true
wait || true
ok "it's cut off" test -e /var/lib/pinest/restore.json -a -e /var/lib/pinest/pihole-before
ok "doctor says so" bash -c "pinest doctor --any-machine | grep -q 'To finish it: sudo pinest restore /root/kept/it.tar.gz'"
ok "the Pi puts Pi-hole back when it starts" systemctl start pinest-pihole-back
ok "when the Pi starts, Pi-hole is as before" is "$(pihole-FTL --config dns.cache.size)" 777
ok "with its history" is "$(history only-here.example.org)" 1
ok "and answers" is "$(answer "$domain")" "$ip"
pinest restore kept/it.tar.gz --yes --any-machine > out.txt || true
ok "the same command finishes it" grep -q Restored out.txt
works "after the power was gone"
theirs "after the power was gone" "$old"
fi
