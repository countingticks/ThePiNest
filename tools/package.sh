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
  ':!base/home/web/src' ':!base/dashboard/web/src' ':!base/apps/web/src' ':!docs/images' | tar -C "$stage" -xf -
for page in home dashboard apps; do
  dist="base/$page/web/dist"
  [ -f "$dist/index.html" ] && [ -f "$dist/licenses.md" ] || { echo "Build the $page page first: npm --prefix base/$page/web run build"; exit 1; }
  cp -R "$dist" "$stage/thepinest/$dist"
done

mkdir -p out
# The same content always gives the same file: sorted, with the date of the commit and nobody's name in it.
tar -C "$stage" --sort=name --mtime="@$(git log -1 --format=%ct)" --owner=0 --group=0 --numeric-owner --mode=u=rwX,go=rX \
  -cf - thepinest | gzip -9n > "out/$name"
(cd out && sha256sum "$name" | sed 's/ \*/  /' > "$name.sha256")
echo "out/$name, version $(sed -n 's/^VERSION = "\(.*\)".*/\1/p' "$stage/thepinest/pinest/__init__.py"), $(wc -c < "out/$name") bytes"
