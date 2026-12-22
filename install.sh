#!/bin/bash
# Puts ThePiNest in /opt/pinest and adds the pinest command. Run: sudo ./install.sh
# The first time it then starts "pinest setup", which asks before it changes anything.
# "pinest update" runs it with --update: only replaces the program, because the rest is up to that command. The version before stays in
# /opt/pinest.old until the new one works, so that command can go back to it.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dest=/opt/pinest
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
[ "$here" != "$dest" ] || { echo "Run it from the downloaded folder, not from $dest."; exit 1; }
update=no; [ "${1:-}" != --update ] || update=yes
if [ $update = no ] && [ -e /run/pinest.lock ] && ! flock -s -n /run/pinest.lock true; then
  echo "pinest is still at work here, and finishes by itself. To see how far it is: sudo tail -f /var/log/pinest.log"; exit 1
fi
for page in home dashboard apps; do
  [ -f "$here/base/$page/web/dist/index.html" ] || { echo "The $page page isn't built. Use a release download."; exit 1; }
done

# The new version is complete before it replaces the old one.
new="$dest.new" old="$dest.old" command=/usr/local/bin/pinest
rm -rf "$new"
[ $update = yes ] || rm -rf "$old"
mkdir "$new"
tar -C "$here" --exclude=node_modules --exclude=__pycache__ --exclude=web/src -cf - \
  pinest base docs README.md LICENSE | tar -C "$new" --no-same-owner -xf -
cat > "$new/command" <<'CMD'      # each version has its own, for going back
#!/bin/sh
PYTHONPATH=/opt/pinest PYTHONDONTWRITEBYTECODE=1 PYTHONSAFEPATH=1 exec /usr/bin/python3 -m pinest "$@"
CMD
chown -R root:root "$new"
chmod -R u=rwX,go=rX "$new"
[ $update = no ] || [ ! -d "$dest" ] || [ -e "$dest/command" ] || {
  cp "$command" "$dest/command.new"; mv "$dest/command.new" "$dest/command"      # 0.1.0 has it only there
}
sync -f "$new"
# In one step where the disk can do that, so there's always a complete version, even after a power cut.
if ! { [ -d "$dest" ] && mv --exchange -T "$new" "$dest" 2>/dev/null; }; then
  [ ! -e "$dest" ] || mv "$dest" "$dest.before"
  mv "$new" "$dest"
  [ ! -e "$dest.before" ] || mv "$dest.before" "$new"
fi
# With one in $old already, the version that was just replaced never got to work.
[ $update = no ] || [ -e "$old" ] || [ ! -e "$new" ] || mv "$new" "$old"
rm -rf "$new"

cp "$dest/command" "$command.new"
chmod 755 "$command.new"
sync "$command.new"
mv "$command.new" "$command"
[ $update = no ] || exit 0

settings=/etc/pinest/pinest.toml
echo "The pinest command is ready."
if [ -e "$settings" ]; then
  echo "Next: sudo pinest apply"
elif [ -t 0 ]; then
  echo
  exec "$command" setup
else
  echo "Next: sudo pinest setup"
fi
