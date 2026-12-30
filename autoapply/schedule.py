"""The daily run: search, then Claude Code with /daily, then the today page. Installed with the system's own scheduler."""
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from autoapply import paths, settings

NAME = "ai-autoapply-intern"
ALONE = "AUTOAPPLY_UNATTENDED"  # set for everything the daily run starts; the command line then refuses what needs the user
RUN = "uv run autoapply"
COMMANDS = ("doctor", "sync", "settings", "profile", "score", "shortlist", "read", "fit", "pick", "show", "resume", "cover", "form", "review", "mark", "ask", "people", "contact", "draft", "track", "today")
MAIL = ("search_threads", "get_thread", "get_message")
PEOPLE = ("firecrawl_search", "people_company_search", "people_company_enrich")  # when the user has connected Firecrawl to Claude Code
MAIL_WRITES = ("send_message", "reply", "forward", "create_draft", "update_draft")


def allowed(mode):
    """(tools the unattended run may use, tools it may never use). It sends nothing, except applications in auto mode."""
    yes = [f"Bash({RUN} {c}:*)" for c in (*COMMANDS, "--help")] + ["Read(./**)", "Edit(private/tmp/**)", "Edit(private/logs/**)", "WebSearch"] + [f"mcp__claude_ai_Gmail__{t}" for t in MAIL] + [f"mcp__{s}__{t}" for s in ("firecrawl", "plugin_firecrawl_firecrawl") for t in PEOPLE]  # added by hand, or as the plugin
    no = [f"Bash({RUN} {c}:*)" for c in ("add", "approve", "message", "linkedin", "key", "schedule", "setup", "daily", "export")] + ["Read(private/browser/**)", "WebFetch"] + [f"mcp__claude_ai_Gmail__{t}" for t in MAIL_WRITES]
    (yes if mode == "auto" else no).append(f"Bash({RUN} submit:*)")
    return yes, no


def run():
    """One daily run. The search comes first because it can outlast one of Claude's commands; the page is written even when Claude stops early."""
    claude, repo = shutil.which("claude"), paths.ROOT
    log = paths.private("logs", "daily.log")
    yes, no = allowed(settings.load()["submit"])
    steps = [["uv", "run", "autoapply", "search", "--boards"]]
    if claude:
        steps.append([claude, "-p", "/daily scheduled", "--permission-mode", "manual", "--permission-prompts", "none", "--allowedTools", ",".join(yes), "--disallowedTools", ",".join(no)])
    steps.append(["uv", "run", "autoapply", "today"])
    codes = []
    with open(log, "a", encoding="utf-8") as f:
        for s in steps:
            f.write(f"\n--- {' '.join(s[:4])}\n")
            f.flush()
            codes.append(subprocess.run(s, cwd=repo, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env={**os.environ, ALONE: "1"}).returncode)
    return {"exit_codes": codes, "log": str(log), **({} if claude else {"note": "Claude Code was not found, so only the search ran"})}


def _path():
    """Schedulers start with a bare PATH: keep the folders uv and claude are in."""
    found = [str(Path(p).parent) for p in (shutil.which("uv"), shutil.which("claude")) if p]
    return os.pathsep.join(dict.fromkeys([*found, *(["/usr/bin", "/bin", "/usr/sbin", "/usr/local/bin", "/opt/homebrew/bin"] if sys.platform != "win32" else os.environ["PATH"].split(os.pathsep))]))


def plist(repo, uv, hour, minute, path):
    log = f"{repo}/private/logs/launchd.log"
    return plistlib.dumps({"Label": NAME, "ProgramArguments": [uv, "run", "autoapply", "daily"], "WorkingDirectory": str(repo), "StartCalendarInterval": {"Hour": hour, "Minute": minute},
                           "StandardOutPath": log, "StandardErrorPath": log, "EnvironmentVariables": {"PATH": path}})  # a missed run starts at the next wake


def cron(old, repo, uv, hour, minute, path):
    """The user's crontab with our one line replaced. hour None takes it out. Cron knows neither the screen nor the password store, so the line names them."""
    desktop = "".join(f" {k}={shlex.quote(os.environ[k])}" for k in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if os.environ.get(k))
    lines = [x for x in old.splitlines() if not x.endswith(f"# {NAME}")]
    if hour is not None:
        line = f"{minute} {hour} * * * cd {shlex.quote(str(repo))} && PATH={shlex.quote(path)}{desktop} {shlex.quote(uv)} run autoapply daily >/dev/null 2>&1 # {NAME}"
        lines.append(line.replace("%", r"\%"))  # to cron a bare % ends the line
    return "\n".join(lines) + "\n" if lines else ""


def task(repo, uv, hour, minute):
    """PowerShell that registers the run on Windows: also on battery, and later in the day when the computer was off."""
    q = lambda s: "'" + str(s).replace("'", "''") + "'"
    return (f"$ErrorActionPreference='Stop'; Register-ScheduledTask -Force -TaskName {q(NAME)}"
            f" -Action (New-ScheduledTaskAction -Execute {q(uv)} -Argument 'run autoapply daily' -WorkingDirectory {q(repo)})"
            f" -Trigger (New-ScheduledTaskTrigger -Daily -At '{hour:02d}:{minute:02d}')"
            " -Settings (New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable) | Out-Null")


def _call(*args, **k):
    r = subprocess.run(args, capture_output=True, text=True, **k)
    if r.returncode:
        raise RuntimeError(f"{args[0]} did not work: {(r.stderr or r.stdout).strip().splitlines()[-1:] or r.returncode}")
    return r.stdout


def set_(on, at="08:30"):
    hour, _, minute = at.partition(":")
    if not (hour.isdigit() and minute.isdigit() and int(hour) < 24 and int(minute) < 60):
        raise ValueError("the time looks like 08:30")
    hour, minute, uv, repo = int(hour), int(minute), shutil.which("uv"), paths.ROOT
    if on and not uv:
        raise RuntimeError("uv was not found")
    paths.private("logs", "x")
    if sys.platform == "darwin":
        target, domain = Path.home() / f"Library/LaunchAgents/{NAME}.plist", f"gui/{os.getuid()}"
        subprocess.run(["launchctl", "bootout", f"{domain}/{NAME}"], capture_output=True)  # not loaded yet is fine
        target.unlink(missing_ok=True)
        if on:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(plist(repo, uv, hour, minute, _path()))
            _call("launchctl", "bootstrap", domain, str(target))
    elif sys.platform == "win32":
        if on:
            _call("powershell", "-NoProfile", "-Command", task(repo, uv, hour, minute))
        else:
            subprocess.run(["schtasks", "/Delete", "/F", "/TN", NAME], capture_output=True)
    else:
        old = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
        _call("crontab", "-", input=cron(old, repo, uv, hour if on else None, minute, _path()))
    return {"daily_run": f"every day at {hour:02d}:{minute:02d}, when this computer is on" if on else "off"}
