#!/usr/bin/env bash
# Package the plugin as dist/media-watch.plugin (a zip of .claude-plugin/ and skills/).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
rm -f dist/media-watch.plugin
python3 - <<'EOF'
import zipfile, pathlib
root = pathlib.Path(".")
with zipfile.ZipFile("dist/media-watch.plugin", "w", zipfile.ZIP_DEFLATED) as z:
    for top in (".claude-plugin", "skills"):
        for p in sorted((root / top).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                z.write(p, p.as_posix())
    z.write("README.md")
EOF
echo "dist/media-watch.plugin"
