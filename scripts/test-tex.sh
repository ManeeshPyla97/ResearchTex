#!/bin/sh
# The TeX the browser tier builds with, on a Linux machine that has none.
#
#   sh scripts/test-tex.sh [DIR]    DIR defaults to $HOME, giving ~/.TinyTeX
#
# For the `browser` workflow and for a fresh cloud workspace, which both
# start with no TeX. It is not how a writer gets one: `scripts/install.sh`
# is. The last line it prints is the directory to put on PATH.
#
# TinyTeX's small bundle and then the packages the specs' documents load.
# `synctex` is the one that is easy to miss: without it every build works
# and every jump between the page and the source quietly does not.  latexdiff
# is left out on purpose: the specs that want it bring a stand-in, and the
# others count the menu a machine without it shows.
set -eu

parent="${1:-$HOME}"
bin="$parent/.TinyTeX/bin/x86_64-linux"
bundle="https://github.com/rstudio/tinytex-releases/releases/download/daily/TinyTeX-1-linux-x86_64.tar.xz"
packages="synctex chktex texcount biber biblatex logreq csquotes siunitx
  lipsum cleveref todonotes standalone enumitem
  collection-latexrecommended collection-fontsrecommended"
# A named mirror first, because mirror.ctan.org redirects to a different host
# each time and a cloud workspace allows hosts by name.
mirrors="https://ctan.math.illinois.edu/systems/texlive/tlnet
  https://mirror.ctan.org/systems/texlive/tlnet"

# What a finished run installed, so that a copy restored from a cache is
# used as it is, with nothing asked of the network.
done="$parent/.TinyTeX/nexttex-packages"
if [ -f "$done" ] && [ "$(cat "$done")" = "$packages" ]; then
  echo "$bin"
  exit 0
fi

if [ ! -x "$bin/pdflatex" ]; then
  mkdir -p "$parent"
  curl -fsSL --retry 3 --max-time 300 "$bundle" | tar -xJf - -C "$parent"
fi

PATH="$bin:$PATH"
export PATH
# A mirror can accept the connection and then send nothing, which held one
# runner for twelve minutes, so each is given three and the next one asked.
installed=""
for mirror in $mirrors; do
  tlmgr option repository "$mirror" >/dev/null
  # shellcheck disable=SC2086
  if timeout 180 tlmgr install $packages >&2; then
    installed=yes
    break
  fi
  echo "test-tex: $mirror did not finish" >&2
done
[ -n "$installed" ] || exit 1

for tool in pdflatex latexmk synctex biber chktex; do
  command -v "$tool" >/dev/null || { echo "test-tex: no $tool after installing" >&2; exit 1; }
done
printf "%s\n" "$packages" > "$done"
echo "$bin"
