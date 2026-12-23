# Five parts of inside.sh. page: see page.sh. pihole: see pihole.sh. every: each app in the repository, and the ones that "pinest new" makes. apps: the real notes, from a list of our own, and newer versions. hostile: an app that tries to get out.
echo "=== Apps"
cp -r /release/apps www      # instead of GitHub
python3 -m http.server 9099 --bind 127.0.0.1 --directory www > /dev/null 2>&1 & server=$!
trap 'kill $server' EXIT
sed -i "s|^PLACE = .*|PLACE = \"$site\"|" /opt/pinest/pinest/store.py
for _ in {1..20}; do curl -s "$site" > /dev/null && break; sleep 0.3; done
if ! grep -qw memory /sys/fs/cgroup/cgroup.controllers; then echo "There are no memory limits here, so apps can't be tested."; exit 1; fi

at() { curl -s --max-time 20 --resolve "$1.$domain:80:127.0.0.1" "http://$1.$domain$2" "${@:3}"; }
until_at() { for _ in {1..60}; do at "$1" "$2" | grep -q "$3" && return; sleep 0.25; done; return 1; }
listed() { curl -s --resolve "$domain:80:127.0.0.1" "http://$domain/api/services" | python3 -c 'import json,sys; print({s["id"]: s["status"] for s in json.load(sys.stdin)["services"]}.get(sys.argv[1]))' "$1"; }
until_listed() { for _ in {1..30}; do is "$(listed "$1")" "$2" && return; sleep 0.5; done; return 1; }
until_answers() { for _ in {1..60}; do curl -s --max-time 5 -o /dev/null --unix-socket "/run/pinest-apps/$1.sock" http://app/ && return; sleep 0.25; done; return 1; }
install() { pinest install "$@" --yes --any-machine > out.txt 2>&1; }

if [ "$part" = page ]; then source /test/page.sh
elif [ "$part" = pihole ]; then source /test/pihole.sh
elif [ "$part" = every ]; then
try_app() {      # what to install, and its id. Installing already fails when it doesn't start
  if install "$1"; then echo "ok    $2: starts in its box"; else echo "FAIL  $2: starts in its box"; cat out.txt; failed=1; return; fi
  address="$(sed -n "/^\[apps.$2\]/,/^\[/s/^address = \"\(.*\)\".*/\1/p" /etc/pinest/pinest.toml)"
  code="$(at "$address" / -o /dev/null -w '%{http_code}')"
  ok "$2: its address answers ($code)" test "$code" -lt 500 -a "$code" -ge 200
  ok "$2: not on the home page" until_listed "$2" None
  ok "$2: starts again" systemctl restart "pinest-app-$2"
  ok "$2: and answers again" until_answers "$2"
}
gone() { pinest remove "$1" --yes --any-machine > /dev/null; }
for name in $(python3 -c 'import json; print(*[a["id"] for a in json.load(open("/release/apps/apps.json"))["apps"]])'); do try_app "$name" "$name"; gone "$name"; done
for folder in /release/made/*/; do
  [ -d "$folder" ] || { echo "FAIL  there's nothing in out/made"; failed=1; break; }
  name="$(basename "$folder")"
  try_app "$folder" "$name"
  ok "$name: saves something" is "$(at "$name" /api/items -H "Origin: http://$name.$domain" -d '{"text": "Milk"}' -o /dev/null -w '%{http_code}')" 201
  systemctl restart "pinest-app-$name"; until_answers "$name" || true
  ok "$name: still has it after a restart" until_at "$name" /api/items Milk
  ok "$name: nobody else's page may change it" is "$(at "$name" /api/items -H "Origin: http://elsewhere" -d '{"text": "Milk"}' -o /dev/null -w '%{http_code}')" 400
done
python3 - <<'PY'
import sys; sys.path.insert(0, "/opt/pinest")
from pathlib import Path
from pinest import apps, store
Path("plain-1.0.0.tar.gz").write_bytes(store.pack(apps.read_folder("/release/made/plain")))
PY
ok "a packed one can be installed too" install plain-1.0.0.tar.gz
works "with these apps"
elif [ "$part" = hostile ]; then
install notes || cat out.txt      # something to look for
cp -R /test/hostile . && ok "pinest check" pinest check hostile
install ./hostile || cat out.txt
echo "$ip" > /var/lib/pinest-apps/hostile/address
systemctl restart pinest-app-hostile
until_at hostile / "the internet"
at hostile / > tried.json
python3 - <<'PY' > tried.txt
import json
for name, worked in json.load(open("tried.json")).items():
    good = 0 < worked <= 64 if name == "threads" else worked is True if name.startswith("must work") else worked is False
    print("ok   " if good else "FAIL ", f"hostile app: {name}", "" if good else f"({worked})")
PY
cat tried.txt; ! grep -q FAIL tried.txt || failed=1
door() { curl -s --max-time 5 -o /dev/null --unix-socket /run/pinest-apps/hostile.sock http://app/; }
ok "root gets in by its door" door
ok "someone else doesn't" bash -c "! runuser -u nobody -- curl -s --max-time 5 --unix-socket /run/pinest-apps/hostile.sock http://app/"
ok "another app's user doesn't" bash -c "! runuser -u pinest-app-notes -- curl -s --max-time 5 --unix-socket /run/pinest-apps/hostile.sock http://app/"
ok "its port isn't open here" bash -c "! curl -s --max-time 3 http://127.0.0.1:8080/ && ! curl -s --max-time 3 http://$ip:8080/"
ok "its page may only use its own address" bash -c "curl -si --resolve hostile.$domain:80:127.0.0.1 http://hostile.$domain/ | grep -i '^content-security-policy' > csp.txt; [ \$(wc -l < csp.txt) = 1 ] && grep -q \"default-src 'self'\" csp.txt"
ok "nobody else reads its data" is "$(stat -c '%a %U' /var/lib/pinest-apps/hostile)" "700 pinest-app-hostile"

# It goes after the sign-in. What a browser itself refuses is assumed to have failed here, so this is what the Pi still refuses then.
printf 'only for this test' | DASHBOARD_CONFIG=/etc/pinest/dashboard DASHBOARD_GROUP=pinest python3 /opt/pinest/base/dashboard/server/passwords.py admin
ask() { curl -s --max-time 10 --resolve "$domain:80:127.0.0.1" -H 'Content-Type: application/json' "http://$domain/api/$1" "${@:2}"; }
code() { ask "$@" -o /dev/null -w '%{http_code}'; }
ok "signing in" is "$(code dashboard/sign-in -c jar -H "Origin: http://$domain" -d '{"password": "only for this test"}')" 200
real="$(awk '$6 == "pinest_session" {print $6 "=" $7}' jar)"
signed_in() { ask dashboard/session "$@" | grep -q true && ask apps "$@" | grep -q '"signedIn": true'; }
ok "it counts for the dashboard and the apps page" signed_in -b "$real"
curl -s -b jar --resolve "hostile.$domain:80:127.0.0.1" "http://hostile.$domain/" > /dev/null
ok "the app never gets it" bash -c "curl -s --resolve hostile.$domain:80:127.0.0.1 http://hostile.$domain/api/received > received.json; grep -q '\[' received.json && ! grep -q pinest_session received.json"
for from in "http://hostile.$domain" null "http://$domain.hostile.$domain" "http://$domain:8080" "https://$domain" ""; do
  for what in dashboard/sign-in dashboard/sign-out dashboard/password dashboard/restart dashboard/restart-pi dashboard/update dashboard/blocking apps/install apps/move apps/remove; do
    got="$(code $what -b "$real" -H "Origin:${from:+ $from}" -d '{"id": "hostile", "data": true, "password": "only for this test"}')"
    is "$got" 403 || { echo "FAIL  $what from '$from' is refused ($got)"; failed=1; }
  done
done
ok "nothing it asks for in your name is done" signed_in -b "$real"
python3 - "$real" <<'PY'
import sys
real, fake = sys.argv[1], "pinest_session=" + "x" * 43
open("fakes", "w").write("Cookie: " + "; ".join([fake] * 12 + ["=" + fake, "pinest_session=", 'pinest_session="', "a=b=c", real]))
PY
ok "still signed in next to cookies with the same name" signed_in -H @fakes
# About the most a browser keeps. curl can't send that much.
ok "and next to very large ones" python3 - "$domain" "$real" <<'PY'
import http.client, sys
for path in ("dashboard/session", "apps"):
    pi = http.client.HTTPConnection("127.0.0.1", 80, timeout=10)
    pi.request("GET", f"/api/{path}", headers={"Host": sys.argv[1], "Cookie": "; ".join([f"big{n}=" + "z" * 4000 for n in range(170)] + [sys.argv[2]])})
    answer = pi.getresponse()
    assert answer.status == 200 and b'"signedIn": true' in answer.read()
PY
ok "but none of them is a sign-in" bash -c "! grep -o '^Cookie.*xxx' fakes | curl -s --resolve $domain:80:127.0.0.1 -H @- http://$domain/api/dashboard/session | grep -q true"
for page in / /apps /dashboard /sign-in; do
  ok "no other page can show $page in its own" bash -c "curl -si --resolve $domain:80:127.0.0.1 http://$domain$page | grep -qi \"^content-security-policy: .*frame-ancestors 'none'\""
done
systemctl stop pinest-home      # something else in its place, which says what it gets
python3 - <<'PY' & listens=$!
import http.server
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(f"cookie {self.headers.get('Cookie')}".encode())
http.server.HTTPServer(("127.0.0.1", 9000), Handler).serve_forever()
PY
for _ in {1..20}; do ask services -b "$real" > home.txt; grep -q ^cookie home.txt && break; sleep 0.3; done
ok "the home page's program doesn't get it either" is "$(cat home.txt)" "cookie None"
kill $listens; systemctl start pinest-home
ok "signing out" is "$(code dashboard/sign-out -b "$real" -H "Origin: http://$domain" -d '{}')" 200
ok "ends it everywhere" bash -c "! curl -s --resolve $domain:80:127.0.0.1 -b '$real' http://$domain/api/apps | grep -q '\"signedIn\": true'"

at hostile /api/memory > /dev/null || true
ok "too much memory ends it" bash -c "for _ in {1..20}; do journalctl -u pinest-app-hostile | grep -q oom-kill && exit; sleep 0.25; done; exit 1"
ok "and it comes back" until_at hostile / "the internet"
at hostile /api/end > /dev/null || true
ok "after a crash too" until_at hostile / "the internet"
works "next to a hostile app"

pinest remove hostile --yes --any-machine > /dev/null
ok "removed, and its data is still there" test -e /var/lib/pinest-apps/hostile/a.db
systemctl list-units --all --no-legend --plain | grep -E '^pinest-(app|door)-hostile' > left.txt || true
ok "nothing of it runs" test ! -s left.txt
cat left.txt
sed -i 's/1.0.0/1.1.0/' hostile/app.toml
sed -i "s/^time.sleep(1.5).*/raise SystemExit('ruined')/" hostile/server/server.py
ok "a new one that doesn't start is taken out" bash -c "! pinest install ./hostile --yes --any-machine > out.txt 2>&1 && grep -q 'taken out again' out.txt && grep -q ruined out.txt"

else
ok "it's in the list" bash -c "pinest apps | grep -q 'sudo pinest install notes'"
ok "a reserved address is refused" bash -c "! pinest install notes --address dashboard --yes --any-machine > out.txt && grep -q 'ThePiNest uses that itself' out.txt"
install notes || cat out.txt
ok "notes: its page" bash -c "[ -n \"\$(curl -s --resolve notes.$domain:80:127.0.0.1 http://notes.$domain/ | grep '<h1>Notes')\" ]"
ok "notes: with the way back to ThePiNest" bash -c "curl -s --resolve notes.$domain:80:127.0.0.1 http://notes.$domain/ | grep -q '<head><script src=./.pinest/bar.js.>'"
ok "notes: on every address of its page" bash -c "curl -s --resolve notes.$domain:80:127.0.0.1 http://notes.$domain/some/page | grep -q '/.pinest/bar.js'"
ok "notes: which leads back to the apps page" bash -c "curl -s --resolve notes.$domain:80:127.0.0.1 http://notes.$domain/.pinest/bar.js | grep -q '\"http://$domain/apps\"'"
ok "notes: in its font" is "$(at notes /.pinest/font.woff2 -o /dev/null -w '%{http_code}')" 200
ok "notes: and nothing else is there" is "$(at notes /.pinest/apps.json -o /dev/null -w '%{http_code}')" 404
ok "notes: writing one" is "$(at notes /api/notes -H "Origin: http://notes.$domain" -d '{"text": "Milk"}' -o /dev/null -w '%{http_code}')" 201
ok "notes: reading it" until_at notes /api/notes Milk
ok "notes: not on the home page" until_listed notes None
on_dashboard() { curl -s --resolve "dashboard.$domain:80:127.0.0.1" "http://dashboard.$domain/api/status" | python3 -c 'import json,sys; print({s["id"]: s["state"] for s in json.load(sys.stdin)["services"]}.get("notes"))'; }
ok "notes: running on the dashboard" bash -c "$(declare -f on_dashboard); domain=$domain; for _ in {1..30}; do [ \"\$(on_dashboard)\" = running ] && exit; sleep 0.5; done; exit 1"
ok "notes: starts with the Pi" systemctl is-enabled pinest-app-notes.service pinest-door-notes.socket
ok "doctor is happy with it" bash -c "! pinest doctor --any-machine | grep -i 'PROBLEM.*notes'"
works "with an app"

before="$(at notes /api/notes)"
pinest address notes paper --any-machine > /dev/null
ok "at another address, with the same notes" is "$(at paper /api/notes)" "$before"
ok "gone from the first one" bash -c "! curl -s --resolve notes.$domain:80:127.0.0.1 http://notes.$domain/ | grep -q '<h1>Notes'"

mkdir -p notes/server notes/web && tar -xzf /release/apps/notes-*.tar.gz -C notes
sed -i 's/1.0.5/1.1.0/' notes/app.toml
ok "your own never replaces one from the repository" bash -c "! pinest install ./notes --yes --any-machine > out.txt && grep -q 'already have Notes' out.txt"
echo folder > /opt/pinest-apps/notes/from      # as if it always was
sed -i "s/^    prepare()/    prepare()\n    import sqlite3; db = sqlite3.connect(os.path.join(DATA, 'notes.db')); db.execute('DELETE FROM notes'); db.commit(); raise SystemExit('ruined')/" notes/server/server.py
ok "a newer one that ruins its data goes back" bash -c "! pinest install ./notes --yes --any-machine > out.txt 2>&1 && grep -q 'version before is back' out.txt"
ok "with the notes from before" is "$(at paper /api/notes)" "$before"
sed -i '/ruined/d' notes/server/server.py
install ./notes || cat out.txt
ok "a good one stays" bash -c "pinest apps | grep -q 'Notes 1.1.0'"
ok "with the same notes" is "$(at paper /api/notes)" "$before"
echo nonsense > /opt/pinest-apps/notes/app/app.toml
ok "a broken app doesn't stop apply" bash -c "pinest apply --any-machine > out.txt && grep -q 'Note: notes is in the settings' out.txt"
for page in / /api/services; do ok "home page $page still answers" page "$domain" $page; done
fi
