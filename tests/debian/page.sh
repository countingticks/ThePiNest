# A part of inside.sh, after the beginning of apps.sh: the apps page does the real thing, and someone who broke into its program gets nowhere.
# systemd itself can't say --any-machine.
mkdir -p /etc/systemd/system/pinest-store-work.service.d
printf '[Service]\nExecStart=\nExecStart=/usr/local/bin/pinest apps --asked --any-machine\n' > /etc/systemd/system/pinest-store-work.service.d/test.conf
systemctl daemon-reload
systemctl restart pinest-store
printf 'only for this test' | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin
api() { curl -s --max-time 40 -b jar -c jar --resolve "$domain:80:127.0.0.1" -H "Origin: http://${origin:-}$domain" -H 'Content-Type: application/json' "http://$domain/api/$1" "${@:2}"; }
code() { api "$@" -o /dev/null -w '%{http_code}'; }
now() { api apps | python3 -c 'import json,sys; d = json.load(sys.stdin); print(eval(sys.argv[1], {}, d))' "$1" 2>/dev/null || true; }
until_now() { for _ in {1..300}; do [ "$(now "$1")" = "$2" ] && return; sleep 0.3; done; echo "$1: $(now "$1"), $(now work)"; return 1; }
ends() { until_now 'work["state"]' "$1"; }
settings() { sha256sum /etc/pinest/pinest.toml; ls /opt/pinest-apps /var/lib/pinest-apps 2>/dev/null || true; }

ok "its page" page "$domain" /apps
ok "it's on the home page" until_listed apps up
ok "it shows the list" until_now '[a["id"] for a in listed]' "['notes']"
ok "signed out, nothing can be installed" is "$(code apps/install -d '{"id": "notes", "address": "notes"}')" 401
ok "a wrong password" is "$(code dashboard/sign-in -d '{"password": "wrong"}')" 401
ok "the dashboard's password" is "$(code dashboard/sign-in -d '{"password": "only for this test"}')" 200
ok "signed in" is "$(now signedIn)" True
ok "and on the dashboard with the same cookie" bash -c "curl -s -b jar --resolve $domain:80:127.0.0.1 http://$domain/api/dashboard/session | grep -q true"
ok "the cookie is only for this exact address" bash -c "grep -q '^#HttpOnly_$domain.FALSE./.FALSE.0.pinest_session' jar"
ok "another page at home can't use that" is "$(origin=notes. code apps/install -d '{"id": "notes", "address": "notes"}')" 403
ok "an address of ThePiNest's own is refused" is "$(code apps/install -d '{"id": "notes", "address": "dashboard"}')" 400

ok "installing starts" is "$(code apps/install -d '{"id": "notes", "address": "paper"}')" 202
ok "only one at a time" is "$(code apps/install -d '{"id": "notes", "address": "paper"}')" 409
ok "it ends well" ends done
ok "it's in the list" is "$(now '[(a["id"], a["address"], a["own"]) for a in installed[1:]]')" "[('notes', 'paper', False)]"
ok "and it answers" bash -c "curl -s --resolve paper.$domain:80:127.0.0.1 http://paper.$domain/ | grep -q '<h1>Notes'"
ok "writing something" is "$(at paper /api/notes -H "Origin: http://paper.$domain" -d '{"text": "Milk"}' -o /dev/null -w '%{http_code}')" 201
works "with an app from the page"

mkdir -p newer && tar -xzf www/notes-*.tar.gz -C newer && sed -i 's/1.0.5/1.1.0/' newer/app.toml
python3 - <<'PY'
import json, sys; sys.path.insert(0, "/opt/pinest")
from pathlib import Path
from pinest import apps, store
about, data = store.entry(apps.read_folder("newer"))
Path("www", about["file"]).write_bytes(data)
Path("www/apps.json").write_text(json.dumps({**json.loads(Path("www/apps.json").read_text()), "apps": [about]}))
PY
systemctl restart pinest-store
ok "a newer version shows up, still signed in" until_now 'installed[1]["available"]' 1.1.0
ok "the update starts" is "$(code apps/install -d '{"id": "notes", "address": "paper"}')" 202
ok "it ends well" ends done
ok "it's the new one" is "$(now 'installed[1]["version"]')" 1.1.0
ok "moving starts" is "$(code apps/move -d '{"id": "notes", "address": "notes"}')" 202
ok "it ends well" ends done
ok "at the new address, with what was written" until_at notes /api/notes Milk

echo "=== Someone broke into the page's program"
as_store() { runuser -u pinest-store -- "$@"; }
start() { as_store systemctl --no-ask-password start pinest-store-work; }
ok "it may start its own unit" bash -c "echo '{}' | runuser -u pinest-store -- tee /var/lib/pinest-store/request.json; ! runuser -u pinest-store -- systemctl --no-ask-password start pinest-store-work 2>&1 | grep -i 'denied\|authentication'"
for what in "restart pinest-store-work" "stop pinest-store-work" "start pinest-update" "start pinest-home" "restart pinest-app-notes" "stop caddy" "start cron" reboot daemon-reload; do
  ok "but not: $what" bash -c "! runuser -u pinest-store -- systemctl --no-ask-password $what"
done
for file in /etc/pinest/dashboard/password /var/lib/pinest/state.json /var/lib/pinest-dashboard/state.json /var/lib/pinest-apps/notes /root/jar; do
  ok "it can't read $file" bash -c "! runuser -u pinest-store -- ls $file/ && ! runuser -u pinest-store -- cat $file"
done
ok "or write to the settings or the programs" bash -c "! runuser -u pinest-store -- test -w /etc/pinest/pinest.toml && ! runuser -u pinest-store -- test -w /etc/pinest/generated/apps.json && ! runuser -u pinest-store -- test -w /opt/pinest/pinest/asked.py && ! runuser -u pinest-store -- test -w /var/lib/pinest"
before="$(settings)" ask=0123456789abcdef0123456789abcdef
echo "top secret" > /root/secret; chmod 600 /root/secret
refused() {
  start > /dev/null 2>&1 || true
  ok "changes nothing: $1" is "$(settings)" "$before"
  systemctl reset-failed pinest-store-work 2>/dev/null || true
}
for request in "" "[]" "{\"ask\": \"$ask\", \"do\": \"apply\", \"id\": \"notes\"}" "{\"ask\": \"$ask\", \"do\": \"install\", \"id\": \"../../root\", \"address\": \"x\"}" \
  "{\"ask\": \"$ask\", \"do\": \"install\", \"id\": \"evil\", \"address\": \"evil\"}" "{\"ask\": \"$ask\", \"do\": \"move\", \"id\": \"notes\", \"address\": \"dashboard\"}" \
  "{\"ask\": \"$ask\", \"do\": \"move\", \"id\": \"notes\", \"address\": \"a\\\"\\n[dns]\\nencrypted = false\"}" \
  "{\"ask\": \"$ask\", \"do\": \"install\", \"id\": \"notes\", \"address\": \"notes\", \"from\": \"/var/lib/pinest-store/evil\"}"; do
  printf '%s' "$request" | as_store tee /var/lib/pinest-store/request.json > /dev/null
  refused "$request"
done
ok "they were read, and refused" bash -c "[ \$(journalctl -u pinest-store-work | grep -c \"isn't possible\") -ge 5 ] && grep -q '\"state\": \"failed\"' /var/lib/pinest/app-work.json"
as_store ln -sf /root/secret /var/lib/pinest-store/request.json
refused "a link to a secret"
ok "and the secret isn't in the log or the answer" bash -c "! journalctl -u pinest-store-work -u pinest-store | grep -q 'top secret' && ! grep -rq 'top secret' /var/log/pinest.log /var/lib/pinest/app-work.json"
as_store rm /var/lib/pinest-store/request.json
as_store mkfifo /var/lib/pinest-store/request.json
refused "a pipe that never says anything"
as_store rm /var/lib/pinest-store/request.json

echo "=== Interrupted, and removed"
ok "moving starts" is "$(code apps/move -d '{"id": "notes", "address": "paper"}')" 202
for _ in {1..200}; do is "$(now 'bool(work["step"]) and work["id"]')" notes && break; sleep 0.05; done
systemctl kill -s KILL pinest-store-work
ok "killed halfway, and the page says so" ends interrupted
ok "the same again" is "$(code apps/move -d '{"id": "notes", "address": "paper"}')" 202
ok "finishes it" ends done
ok "removing starts" is "$(code apps/remove -d '{"id": "notes", "data": false}')" 202
ok "it ends well" ends done
ok "what was written is still there" test -e /var/lib/pinest-apps/notes
ok "the app isn't" bash -c "! test -e /opt/pinest-apps/notes"
ok "signed out" is "$(code dashboard/sign-out -d '{}')" 200
ok "the apps page knows that too" is "$(code apps/remove -d '{"id": "notes", "data": true}')" 401
rm -r /etc/systemd/system/pinest-store-work.service.d; systemctl daemon-reload
works "after all that"
