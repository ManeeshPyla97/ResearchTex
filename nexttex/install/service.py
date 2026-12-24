"""Starting ResearchTex when you log in, on each of the three platforms.

The unit and the plist are built as strings by functions that take
everything they depend on as arguments, so a test on Linux can assert the
exact launchd plist a Mac would get.  The previous arrangement wrote these
files out of a shell heredoc *before* asking whether they were wanted, so
answering no still left a unit file behind; here nothing is written until
the plan says so.

Windows keeps its own file, `scripts/register-task.ps1`, because
`Register-ScheduledTask` and the `WScript.Shell` COM object are not things
that can be ported to Python without reimplementing them.  Policy lives
here, the incantation lives there.

Nothing in this module imports anything outside the standard library.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

# What the service needs on PATH.  Written out in full on purpose: under
# `systemd --user` the inherited PATH is minimal, a TeX Live in the user's
# home is invisible, and the agent spawns `claude`, which has to find the
# credentials the browser sign-in wrote -- which is also why HOME is set.
TEX_PATH = {
    "linux": [
        "{home}/.local/bin",
        "{home}/.TinyTeX/bin/x86_64-linux",
        "{home}/.TinyTeX/bin/aarch64-linux",
        "{home}/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ],
    "macos": [
        "{home}/.local/bin",
        "{home}/Library/TinyTeX/bin/universal-darwin",
        "{home}/Library/TinyTeX/bin/x86_64-darwin",
        "/Library/TeX/texbin",
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ],
}


def service_path(platform: str, home: Path, extra=()) -> str:
    """The PATH a service starts with: the fixed list, then `extra`.

    `extra` is where the installer's survey found the tools the server
    runs.  launchd and systemd start a service with none of the login
    shell's PATH, so a pandoc in `~/anaconda3/bin` was "Found" by the
    survey and missing at every start of the server (a Mac, 26 October
    2026).  The found directories go after the fixed ones rather than
    before, because a directory like Anaconda's carries its own python,
    perl and curl, and nothing the fixed list finds should be shadowed.
    """
    parts = [part.format(home=str(home)) for part in TEX_PATH.get(platform, [])]
    for directory in extra:
        if directory and str(directory) not in parts:
            parts.append(str(directory))
    return ":".join(parts)


def unit_name(instance: str) -> str:
    return f"nexttex-{instance}" if instance else "nexttex"


def plist_label(instance: str) -> str:
    return f"com.nexttex.server-{instance}" if instance else "com.nexttex.server"


def systemd_unit(root: Path, home: Path, state: Path, instance: str,
                 tools=()) -> str:
    return f"""[Unit]
Description=ResearchTex
After=network-online.target

[Service]
Type=simple
WorkingDirectory={root}
Environment=HOME={home}
Environment=PYTHONUNBUFFERED=1
Environment=NEXTTEX_INSTANCE={instance}
Environment=PATH={service_path("linux", home, tools)}
ExecStart={root}/.venv/bin/python {root}/server/run.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
"""


def launchd_plist(root: Path, home: Path, state: Path, instance: str,
                  tools=()) -> str:
    label = plist_label(instance)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{label}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{root}/.venv/bin/python</string>
    <string>{root}/server/run.py</string>
  </array>
  <key>WorkingDirectory</key><string>{root}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key><string>{home}</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
    <key>NEXTTEX_INSTANCE</key><string>{instance}</string>
    <key>PATH</key><string>{service_path("macos", home, tools)}</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key>
  <dict><key>SuccessfulExit</key><false/></dict>
  <key>StandardOutPath</key><string>{state}/server.log</string>
  <key>StandardErrorPath</key><string>{state}/server.log</string>
</dict>
</plist>
"""


def launchd_loaded(label: str) -> bool:
    """Whether launchd has an agent by this label, from `launchctl list`.

    Asked before unloading, because `launchctl unload` of an agent that
    is not loaded prints "Unload failed: 5: Input/output error" and a
    suggestion to try again as root, and a first install used to show
    exactly that, in the step called "Loading it", to somebody who had
    done nothing wrong.  The label is the last column of `list`, and it
    is matched whole: `com.nexttex.server` is a prefix of every named
    instance's label.
    """
    try:
        done = subprocess.run(["launchctl", "list"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.split()[-1:] == [label] for line in done.stdout.splitlines())


def unit_path(home: Path, instance: str, config_home: str = "") -> Path:
    base = Path(config_home) if config_home else home / ".config"
    return base / "systemd" / "user" / f"{unit_name(instance)}.service"


def plist_path(home: Path, instance: str) -> Path:
    return home / "Library" / "LaunchAgents" / f"{plist_label(instance)}.plist"


def register_task_argv(root: Path, instance: str) -> list:
    """What the Windows helper is called with.

    A scheduled task first, because it is the tidier of the two: it survives
    a missing console and can be listed and stopped by name.  But registering
    one in the root task folder wants elevation, and this installer is
    deliberately not run as administrator, so on an ordinary account it fails
    with "Access is denied" -- which is exactly what the first real Windows
    install hit, at the very last step, after everything else had gone right.
    The helper falls back to a Startup shortcut, which is how a per-user
    program has always been started at login on Windows.
    """
    return [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(root / "scripts" / "register-task.ps1"),
        "-Root",
        str(root),
        "-Name",
        unit_name(instance),
        "-Instance",
        instance,
    ]


def lingering(user: str) -> bool | None:
    """Whether systemd starts this user's services at boot, with nobody
    logged in; None where there is no `loginctl` to ask."""
    try:
        done = subprocess.run(["loginctl", "show-user", user, "--property=Linger"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip() == "Linger=yes"


def start_at_boot(user: str) -> str:
    """Ask systemd to start this user's services at boot, which is what an
    always-on host needs on Linux: the user unit is `WantedBy` the user's
    own manager, and lingering starts that manager with the machine.

    Returns a sentence for the writer: done, already so, or the command to
    run where this user may not change it."""
    already = lingering(user)
    if already is None:
        return ""
    if already:
        return "This machine already starts ResearchTex when it boots."
    try:
        done = subprocess.run(["loginctl", "enable-linger", user],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        done = None
    if done is not None and done.returncode == 0 and lingering(user):
        return "This machine now starts ResearchTex when it boots, with nobody logged in."
    return (f"To start ResearchTex when this machine boots, with nobody logged in, "
            f"run: sudo loginctl enable-linger {user}")

