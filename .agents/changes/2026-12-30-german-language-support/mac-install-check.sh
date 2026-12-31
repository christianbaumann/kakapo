#!/bin/bash
# The mac-install job of .github/workflows/ci.yml, run by hand on PR 1's commit.
# Usage: bash mac-install-check.sh <checkout of that commit>
set -euo pipefail

SHA=e66ae04f365dd72fe6f97e880c0642a73c401e02
cd "${1:?checkout folder}"
OUT="$(mktemp -d)"
RESULT="$OUT/result.txt"
STEP=prerequisites
STARTED=""

finish() {
  rc=$?
  if [ "$rc" = 0 ]; then echo "PASS $STEP" >>"$RESULT"; else echo "FAIL $STEP (exit $rc)" >>"$RESULT"; fi
  if [ -n "$STARTED" ]; then /bin/bash scripts/launch.sh stop || true; fi
  printf '\n===== RESULT (%s)\n' "$RESULT"
  cat "$RESULT"
}
trap finish EXIT
step() { echo "PASS $STEP" >>"$RESULT"; STEP="$1"; printf '\n===== %s\n' "$STEP"; }

unset KAKAPO_HOME KAKAPO_WORKSPACE KAKAPO_PORT KAKAPO_APPLET KAKAPO_SIGN_IDENTITY KAKAPO_NOTARY_PROFILE
export KAKAPO_MODELS=none KAKAPO_APP=none KAKAPO_NO_BROWSER=1 HF_HUB_OFFLINE=1

[ "$(git rev-parse HEAD)" = "$SHA" ] || { echo "Checkout is not at $SHA"; exit 1; }
[ "$(uname -sm)" = "Darwin arm64" ] || { echo "Needs an Apple silicon Mac"; exit 1; }
[ "$(node -p 'process.versions.node.split(".")[0]')" = 24 ] || { echo "Needs Node 24"; exit 1; }
command -v python3.13 >/dev/null || { echo "Needs python3.13"; exit 1; }
xcrun --sdk macosx --find swiftc >/dev/null || { echo "Needs Xcode"; exit 1; }
if lsof -nP -iTCP:8770 -sTCP:LISTEN; then echo "Port 8770 is in use"; exit 1; fi
{
  echo "commit $SHA"
  echo "macOS $(sw_vers -productVersion), $(xcodebuild -version | tr '\n' ' ')"
  echo "node $(node -v), $(python3.13 --version)"
} >>"$RESULT"

python3.13 -m venv "$OUT/tools"
"$OUT/tools/bin/pip" install -q uv==0.13.10
export PATH="$OUT/tools/bin:$PATH"

step "install without models or shortcuts"
/bin/bash scripts/install.sh
uv pip check --python .venv/bin/python

step "native disk image"
KAKAPO_UPDATE_PUBLIC_KEY="$(node -p "require('node:crypto').generateKeyPairSync('ed25519').publicKey.export({format:'der',type:'spki'}).subarray(-32).toString('base64')")"
export KAKAPO_UPDATE_PUBLIC_KEY
bash scripts/make_dmg.sh

step "Sparkle signatures of feed and disk image"
source scripts/mac/sparkle.sh
sparkle_sdk "$OUT/sparkle"
SPARKLE_BIN="$OUT/sparkle/bin" node --test tests/update_signing.test.mjs

step "editor starts, packaged UI answers"
unset KAKAPO_MODELS
STARTED=1
/bin/bash scripts/launch.sh start
curl -fsS --max-time 30 http://127.0.0.1:8770/api/info -o /dev/null
curl -fsS --max-time 30 http://127.0.0.1:8770/ -o "$OUT/editor.html"
grep -q 'AI Kakapo' "$OUT/editor.html"
test -f docs/media/last-train.vsproj
test -f docs/media/last-train-zh.vsproj

step "listening tests on Apple silicon"
uv pip install --python .venv/bin/python pytest==9.2.0
.venv/bin/python -m pytest -q tests/test_runtime_listening.py
