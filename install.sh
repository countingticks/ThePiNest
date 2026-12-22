#!/bin/bash
# Puts ThePiNest in /opt/pinest and adds the pinest command. Run: sudo ./install.sh
# The first time it then starts "pinest setup", which asks before it changes anything.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dest=/opt/pinest
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }
[ "$here" != "$dest" ] || { echo "Run it from the downloaded folder, not from $dest."; exit 1; }
if [ -e /run/pinest.lock ] && ! flock -s -n /run/pinest.lock true; then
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
[ ! -e "$dest" ] || mv "$dest" "$dest.old"
mv "$new" "$dest"
rm -rf "$dest.old"

cat > /usr/local/bin/pinest <<'CMD'
#!/bin/sh
PYTHONPATH=/opt/pinest PYTHONDONTWRITEBYTECODE=1 PYTHONSAFEPATH=1 exec /usr/bin/python3 -m pinest "$@"
CMD
chmod 755 /usr/local/bin/pinest

settings=/etc/pinest/pinest.toml
echo "The pinest command is ready."
if [ -e "$settings" ]; then
  echo "Next: sudo pinest apply"
elif [ -t 0 ]; then
  echo
  exec /usr/local/bin/pinest setup
else
  echo "Next: sudo pinest setup"
fi
