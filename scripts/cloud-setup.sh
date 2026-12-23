#!/bin/sh
# Makes a fresh cloud workspace able to run every check, in under a minute.
#
#   sh scripts/cloud-setup.sh       from the checkout; safe to run again
#
# A workspace is a new Linux machine with this repository cloned onto it and
# a Chromium already there. This adds the rest: the Python environment, both
# sets of Node packages, and a TeX. It is the setup script of the project's
# cloud environment, and a thread that finds no `.venv` runs it by hand.
# Not for a computer somebody uses: it links TeX into /usr/local/bin.
set -eu

cd "$(dirname "$0")/.."
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ] && [ "${1:-}" != "--anyway" ]; then
  echo "cloud-setup: this is for a cloud workspace; --anyway runs it regardless" >&2
  exit 1
fi

# CI's Python, the oldest one an install may have, where uv can find it.
python_packages() {
  [ -x .venv/bin/python ] || uv venv -q -p 3.10 .venv || python3 -m venv .venv
  if command -v uv >/dev/null; then
    uv pip install -q -p .venv/bin/python -r requirements-dev.txt
  else
    .venv/bin/pip install -q -r requirements-dev.txt
  fi
}

tex() {
  command -v synctex >/dev/null && command -v biber >/dev/null && return 0
  bin="$(sh scripts/test-tex.sh | tail -n 1)"
  [ -x "$bin/tlmgr" ] || return 1
  "$bin/tlmgr" option sys_bin /usr/local/bin >/dev/null
  "$bin/tlmgr" path add
}

# The specs look for a Chromium where Playwright itself would have put one.
browser() {
  mkdir -p "$HOME/.cache/ms-playwright"
  for build in /opt/pw-browsers/chromium-[0-9]*; do
    [ -d "$build" ] || continue
    ln -sfn "$build" "$HOME/.cache/ms-playwright/$(basename "$build")"
  done
}

# At once, since none needs another; each is waited for by name so that any
# one failing fails the whole.
python_packages & python=$!
npm ci --silent --prefix frontend & frontend=$!
npm ci --silent --prefix e2e & e2e=$!
tex & tex=$!
browser

failed=""
wait "$python" || failed="$failed python"
wait "$frontend" || failed="$failed frontend"
wait "$e2e" || failed="$failed e2e"
wait "$tex" || failed="$failed tex"
if [ -n "$failed" ]; then
  echo "cloud-setup: failed:$failed" >&2
  exit 1
fi
echo "cloud-setup: ready; scripts/check.sh runs the checks"
