#!/bin/bash
# Puts ThePiNest in /opt/pinest and adds the pinest command. Run: sudo ./install.sh
# The first time it then starts "pinest setup", which asks before it changes anything.
# "pinest update" runs it with --update: only replaces the program, because the rest is up to that command.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dest=/opt/pinest
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
[ "$here" != "$dest" ] || { echo "Run it from the downloaded folder, not from $dest."; exit 1; }
update=no; [ "${1:-}" != --update ] || update=yes
if [ $update = no ] && [ -e /run/pinest.lock ] && ! flock -s -n /run/pinest.lock true; then
  echo "pinest is still at work here, and finishes by itself. To see how far it is: sudo tail -f /var/log/pinest.log"; exit 1
fi
for page in home dashboard; do
  [ -f "$here/base/$page/web/dist/index.html" ] || { echo "The $page page isn't built. Use a release download."; exit 1; }
done

# The new version is complete before it replaces the old one.
new="$dest.new"
rm -rf "$new" "$dest.old"
mkdir "$new"
tar -C "$here" --exclude=node_modules --exclude=__pycache__ --exclude=web/src -cf - \
  pinest base docs README.md LICENSE | tar -C "$new" --no-same-owner -xf -
chown -R root:root "$new"
chmod -R u=rwX,go=rX "$new"
sync -f "$new"
# In one step where the disk can do that, so there's always a complete version, even after a power cut.
if ! { [ -d "$dest" ] && mv --exchange -T "$new" "$dest" 2>/dev/null; }; then
  [ ! -e "$dest" ] || mv "$dest" "$dest.old"
  mv "$new" "$dest"
fi
rm -rf "$new" "$dest.old"

command=/usr/local/bin/pinest
cat > "$command.new" <<'CMD'
#!/bin/sh
PYTHONPATH=/opt/pinest PYTHONDONTWRITEBYTECODE=1 PYTHONSAFEPATH=1 exec /usr/bin/python3 -m pinest "$@"
CMD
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
