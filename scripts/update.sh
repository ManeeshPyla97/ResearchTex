#!/bin/sh
# Update ResearchTex to the latest release, keeping everything you have made.
#
# Your projects are never inside this directory: the registry holds paths,
# and the files stay where you put them.  What this touches is the code, the
# Python environment and the built interface.
#
# POSIX sh, not bash, for the same reason as install.sh and
# fetch-interface.sh: Alpine has no bash, and this is run by the server on
# whatever the machine has.  The one thing bash gave this file was
# `pipefail`, which carried the update's exit status through the `tee` at
# the bottom; a status file does that job now, and survives the hand-over
# to the pulled script, which pipefail did too.  The test suite runs this
# under dash.
set -eu
# Resolved before the cd, because after it "$0" may no longer name this file.
# Needed so the script can hand over to its own updated self, below.
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

# If the Node on PATH is too old -- which it is on plenty of distributions --
# point NEXTTEX_NODE_BIN at a newer one rather than changing the system's.
#
# This is only the fallback now.  The interface is downloaded for the commit
# being landed on, so an update triggered from the page needs no Node at all;
# the service file no longer carries a Node directory in its PATH, and that
# is deliberate rather than an oversight.  What this covers is running the
# script by hand on a machine that cannot reach GitHub.
if [ -n "${NEXTTEX_NODE_BIN:-}" ] && [ -d "$NEXTTEX_NODE_BIN" ]; then
  PATH="$NEXTTEX_NODE_BIN:$PATH"
fi
export PATH

INSTANCE=""
RESTART=1
for argument in "$@"; do
  case "$argument" in
    --instance=*) INSTANCE="${argument#--instance=}" ;;
    --no-restart) RESTART=0 ;;
    --help|-h)
      echo "usage: update.sh [--instance=NAME] [--no-restart]"
      exit 0 ;;
    *) printf 'unknown option: %s\n' "$argument" >&2; exit 1 ;;
  esac
done
UNIT="nexttex${INSTANCE:+-$INSTANCE}"

say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
note() { printf '  %s\n' "$*"; }
# Whether the Node here can build the interface: 22.13 or newer, the floor
# `nexttex/install/survey.py` names, since Vite 8 and pdf.js 6 need it.
node_new_enough() {
  command -v node >/dev/null 2>&1 && node -e '
    const [a, b] = process.versions.node.split(".").map(Number);
    process.exit(a > 22 || (a === 22 && b >= 13) ? 0 : 1);' >/dev/null 2>&1
}

# An update is the operation most likely to leave a machine in a state its
# owner cannot explain, and it was the one operation that wrote nothing
# down.  The install has install.log and that is what makes an install
# diagnosable after the fact; this is the same file for the update, beside
# it.  Run from the page the output also goes to the job's in-memory log,
# which lives exactly as long as the tab watching it.
#
# Appended rather than replaced, because the interesting question is
# usually "what did the last three updates do".
UPDATE_LOG="${XDG_DATA_HOME:-$HOME/.local/share}/nexttex${INSTANCE:+-$INSTANCE}/update.log"

# One update at a time.  A manual update and a scheduled one ran together
# on the Windows laptop on 13 November 2026, ran it short of memory, and
# left the interface unfetched and the server hung at start; nothing here
# stopped this script doing the same.  The lock is a folder beside the
# log, made with `mkdir`, which either makes it or finds it there, holding
# the process id of the run that made it.  A folder whose process has
# gone is from a run that was killed, and is taken over.  The run that
# made it is the one that removes it, at its own exit: the hand-over to
# the pulled script below happens inside it, and is told the lock is
# already held through NEXTTEX_UPDATE_LOCK, the way NEXTTEX_UPDATE_LOGGED
# tells it the log is open.  `server/main.py` refuses the update button
# while the folder names a live process.
UPDATE_LOCK="$(dirname "$UPDATE_LOG")/update.lock"
OWN_LOCK=0
take_lock() {
  [ -n "${NEXTTEX_UPDATE_LOCK:-}" ] && return 0
  mkdir -p "$(dirname "$UPDATE_LOCK")" 2>/dev/null || return 0
  if ! mkdir "$UPDATE_LOCK" 2>/dev/null; then
    other="$(cat "$UPDATE_LOCK/pid" 2>/dev/null || true)"
    if [ -n "$other" ] && kill -0 "$other" 2>/dev/null; then
      line="another update is running (process $other); not starting a second"
      printf '\n=== %s  update.sh %s\n  %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*" "$line" \
        >> "$UPDATE_LOG" 2>/dev/null || true
      printf '%s\n' "$line" >&2
      exit 1
    fi
    # Left by a run that was killed: taken over.
    rm -rf "$UPDATE_LOCK"
    mkdir "$UPDATE_LOCK" 2>/dev/null || return 0
  fi
  printf '%s\n' "$$" > "$UPDATE_LOCK/pid"
  OWN_LOCK=1
  NEXTTEX_UPDATE_LOCK="$UPDATE_LOCK"
  export NEXTTEX_UPDATE_LOCK
  trap 'release_lock' EXIT
  trap 'release_lock; exit 130' INT
  trap 'release_lock; exit 143' TERM HUP
}
release_lock() {
  if [ "$OWN_LOCK" = 1 ]; then
    rm -rf "$UPDATE_LOCK"
    OWN_LOCK=0
  fi
}

# Everything below runs inside a function so bash parses the whole file
# before executing any of it.  Without that, `git pull` replaces this
# script while bash is part-way through reading it, and bash carries on
# at its old byte offset in the new file.
main() {
  # Which supervisor has the server, if either does: systemd's unit on
  # Linux, launchd's agent on macOS.  Only systemd was asked, so on a Mac
  # this script pulled, reinstalled and rebuilt, printed Done, and left
  # the old process serving, which is three of the four things its own
  # first line promises.  The install lane's macOS update leg is where
  # that showed.
  RUNNING=""
  LABEL="com.nexttex.server${INSTANCE:+-$INSTANCE}"
  if command -v systemctl >/dev/null 2>&1 && systemctl --user is-active --quiet "$UNIT" 2>/dev/null; then
    RUNNING=systemd
  elif command -v launchctl >/dev/null 2>&1 && launchctl list 2>/dev/null | awk '{print $NF}' | grep -qx "$LABEL"; then
    RUNNING=launchd
  fi

  say "Fetching"
  if [ -n "${NEXTTEX_UPDATE_RESUMED:-}" ]; then
    note "$NEXTTEX_UPDATE_RESUMED -> $(git rev-parse --short HEAD), already fetched"
  elif [ -d .git ]; then
    if [ -n "$(git status --porcelain)" ]; then
      note "you have local changes; stashing them"
      git stash push -u -m "nexttex update $(date '+%Y-%m-%dT%H:%M:%S%z')" >/dev/null
      note "restore them later with: git stash pop"
    fi
    # The interface for where this is going, asked for before anything
    # moves. A commit that changes the interface is served by the one CI
    # publishes for it, or by one built here with Node; with neither, this
    # used to pull anyway and leave the old interface in front of the new
    # server, which the footer only said afterwards (Q-013). The update
    # page already waited for it; this script, run by hand, did not.
    git fetch --quiet
    target=$(git rev-parse '@{upstream}' 2>/dev/null || true)
    if [ -n "$target" ] && ! git diff --quiet HEAD "$target" -- frontend/ 2>/dev/null \
       && ! scripts/fetch-interface.sh --check "$target" >/dev/null 2>&1 \
       && ! node_new_enough; then
      note "the interface for $(printf '%s' "$target" | cut -c1-7) has not been published yet, and there is no Node here to build one"
      note "nothing was changed; try again in a few minutes"
      exit 1
    fi
    before=$(git rev-parse --short HEAD)
    git pull --ff-only
    after=$(git rev-parse --short HEAD)
    if [ "$before" = "$after" ]; then
      note "already up to date at $after"
    else
      note "$before -> $after"
      git log --oneline "$before..$after" | sed 's/^/    /'
      # Hand over to the version just pulled, and let it do the rest.
      #
      # Parsing the whole file up front (see above) stops bash reading
      # garbage, but it also means the *old* script is what runs every
      # step after this one.  So an update that adds an install step is
      # exactly the update that skips it -- which is how a release that
      # added iroh landed on a machine without installing it, leaving
      # sharing switched off until the next unrelated update happened by.
      #
      # Guarded by the variable rather than by a flag, so it survives
      # however the caller invoked this, and so a re-exec loop is
      # impossible even if the pull somehow keeps moving.
      if [ -z "${NEXTTEX_UPDATE_RESUMED:-}" ]; then
        note "continuing with the updated script"
        NEXTTEX_UPDATE_RESUMED="$before" exec "$SELF" "$@"
      fi
    fi
  else
    note "not a git checkout; skipping"
  fi

  say "Dependencies"
  # uv if the install has one, pip otherwise -- an install made before uv
  # existed here keeps working without being reinstalled.
  if [ -x .uv/uv ]; then
    VIRTUAL_ENV="$PWD/.venv" .uv/uv pip install --quiet --upgrade -r requirements.txt
  elif command -v uv >/dev/null 2>&1; then
    VIRTUAL_ENV="$PWD/.venv" uv pip install --quiet --upgrade -r requirements.txt
  else
    .venv/bin/python -m pip install --quiet --upgrade pip >/dev/null
    .venv/bin/python -m pip install --quiet --upgrade -r requirements.txt
  fi
  # iroh is not in requirements.txt -- it publishes no source distribution,
  # so naming it there would fail the whole update on a platform it has no
  # wheel for. Tried on its own, and allowed to fail: an install that cannot
  # have it keeps everything except sharing a project. Held below 2, the
  # version ResearchTex is written against, as IROH in
  # nexttex/install/steps.py says; an install that took 2.0 is brought back.
  iroh_spec='iroh>=1.2,<2'
  if [ -x .uv/uv ]; then
    VIRTUAL_ENV="$PWD/.venv" .uv/uv pip install --quiet --upgrade "$iroh_spec" >/dev/null 2>&1 || true
  elif command -v uv >/dev/null 2>&1; then
    VIRTUAL_ENV="$PWD/.venv" uv pip install --quiet --upgrade "$iroh_spec" >/dev/null 2>&1 || true
  else
    .venv/bin/python -m pip install --quiet --upgrade "$iroh_spec" >/dev/null 2>&1 || true
  fi
  # resvg draws an SVG figure for a Word download. It has a source
  # distribution that needs Rust, so it is fetched as a wheel only, and a
  # platform without one keeps SVG figures as SVG.
  if [ -x .uv/uv ]; then
    VIRTUAL_ENV="$PWD/.venv" .uv/uv pip install --quiet --upgrade --only-binary :all: resvg-py >/dev/null 2>&1 || true
  elif command -v uv >/dev/null 2>&1; then
    VIRTUAL_ENV="$PWD/.venv" uv pip install --quiet --upgrade --only-binary :all: resvg-py >/dev/null 2>&1 || true
  else
    .venv/bin/python -m pip install --quiet --upgrade --only-binary=:all: resvg-py >/dev/null 2>&1 || true
  fi
  note "python packages up to date"

  # The interface belonging to the commit just landed on.  Downloaded
  # rather than built -- see scripts/fetch-interface.sh -- and swapped into
  # place rather than deleted and refilled, because the server is still
  # serving out of frontend/dist while this runs.
  #
  # The word "interface" has to survive in whatever this prints: the update
  # footer matches on it to name the step the user is watching.
  if scripts/fetch-interface.sh >/dev/null 2>&1; then
    note "interface downloaded"
  elif node_new_enough; then
    (cd frontend && npm ci --no-audit --no-fund --silent && npm run build >/dev/null)
    note "interface rebuilt here"
  else
    note "could not fetch the interface and there is no Node 22.13 or newer to build one; keeping the one in place"
  fi

  if [ -n "$RUNNING" ] && [ "$RESTART" = 1 ]; then
    say "Restarting"
    if [ "$RUNNING" = systemd ]; then
      systemctl --user restart "$UNIT"
    else
      # kickstart -k: stop it if it is running and start it again, by
      # label, which is the one call that does both on every macOS since
      # 10.10.  The plist has KeepAlive, so the exit alone would also have
      # brought it back, but that is a race with the address printed below.
      launchctl kickstart -k "gui/$(id -u)/$LABEL"
    fi
    note "running"
  elif [ "$RESTART" = 0 ]; then
    # The server is running this script and will restart itself: asking
    # systemd to restart it now would kill the process mid-update.
    note "not restarting; the caller will"
  fi

  say "Done"
  # The link with its token is for a person at a terminal.  Run from the
  # app's update button this output is update.log, and a token in a log
  # sits there in clear for the life of the log.
  if [ -t 1 ]; then
    .venv/bin/python server/run.py --print-url | sed 's/^/  /'
    echo
  fi
}

# Passed through, because the hand-over above re-execs with them: without
# this "$@" inside main is empty and a resumed update would silently lose
# --no-restart, letting systemd stop the server that is running the update.
# `tee -a` rather than a redirect, so the console still shows everything as
# it happens: an update watched from a terminal is the case this has to keep
# working, and the file is for afterwards.
#
# Wrapped once per update rather than once per exec.  `main` hands over to
# the script it just pulled by re-execing this same file, and without the
# guard the resumed run wraps itself in a second `tee` writing to the same
# path, so everything after the pull lands in the log twice.  Exported for
# that reason: it has to survive the exec, the way NEXTTEX_UPDATE_RESUMED
# does.
#
# The exit status crosses the pipe in a file.  A pipeline's status is its
# last command's, and `tee` succeeds however the update went, so without
# this a failed update exited zero to the server that ran it and to the
# person watching a terminal.  The path is exported too, because the
# resumed script is what actually finishes most updates, and it is the one
# that has to write the number.
#
# Recorded from an EXIT trap rather than from `main "$@" || code=$?`,
# because a function called on the left of `||` runs with `set -e`
# switched off inside it, and a failed `git pull` would then have been
# followed by every step after it.  The trap sees the status `set -e` is
# exiting with.
record() {  # record STATUS: where the wrapper will look for it
  if [ -n "${NEXTTEX_UPDATE_STATUS:-}" ]; then
    printf '%s' "$1" > "$NEXTTEX_UPDATE_STATUS" 2>/dev/null || true
  fi
}

take_lock "$@"

if [ -z "${NEXTTEX_UPDATE_LOGGED:-}" ] && mkdir -p "$(dirname "$UPDATE_LOG")" 2>/dev/null; then
  export NEXTTEX_UPDATE_LOGGED=1
  NEXTTEX_UPDATE_STATUS="$(mktemp 2>/dev/null || printf '%s' "${TMPDIR:-/tmp}/nexttex-update-status.$$")"
  export NEXTTEX_UPDATE_STATUS
  {
    printf '\n=== %s  update.sh %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*"
    trap 'record $?' EXIT
    main "$@"
    # Written here as well as from the trap.  macOS /bin/sh is bash 3.2,
    # and it does not run an EXIT trap set inside the subshell a pipeline
    # puts this group in, so an update that had nothing to pull left the
    # file empty and exited 1 with "Done" on the screen.  A file with
    # nothing in it still means failure below; success has to say so.
    record 0
  } 2>&1 | tee -a "$UPDATE_LOG"
  code="$(cat "$NEXTTEX_UPDATE_STATUS" 2>/dev/null || printf 1)"
  rm -f "$NEXTTEX_UPDATE_STATUS"
  exit "${code:-1}"
else
  trap 'code=$?; record $code; release_lock' EXIT
  main "$@"
  record 0
fi
