#!/bin/bash
# Makes the release download from the last commit and the built pages: out/thepinest.tar.gz, and its checksum next to it.
# First build the pages, see docs/development.md. Works on Linux and in Git Bash.
set -euo pipefail

cd "$(dirname "$0")/.."
name=thepinest.tar.gz
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

# From git, so it has no local files in it, and the line endings and permissions are right everywhere.
git archive --prefix=thepinest/ HEAD -- install.sh pinest base docs README.md LICENSE \
  ':!base/web/src' ':!docs/images' | tar -C "$stage" -xf -
dist=base/web/dist
[ -f "$dist/index.html" ] && [ -f "$dist/licenses.md" ] || { echo "Build the pages first: npm --prefix base/web run build"; exit 1; }
cp -R "$dist" "$stage/thepinest/$dist"

mkdir -p out
# The same content always gives the same file: sorted, with the date of the commit and nobody's name in it.
# With changes that aren't committed it's the date of now: Caddy tells browsers by date and size whether a page is new, so they would keep the one from before.
date="$(git log -1 --format=%ct)"
[ -z "$(git status --porcelain)" ] || date="$(date +%s)"
tar -C "$stage" --sort=name --mtime="@$date" --owner=0 --group=0 --numeric-owner --mode=u=rwX,go=rX \
  -cf - thepinest | gzip -9n > "out/$name"
(cd out && sha256sum "$name" | sed 's/ \*/  /' > "$name.sha256")
echo "out/$name, version $(sed -n 's/^VERSION = "\(.*\)".*/\1/p' "$stage/thepinest/pinest/__init__.py"), $(wc -c < "out/$name") bytes"
