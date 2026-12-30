import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from autoapply import schedule
from autoapply.__main__ import BY_HAND, NEEDS_USER, parser

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = set(parser()._subparsers._group_actions[0].choices)
DOCS = [*(ROOT / ".claude" / "commands").glob("*.md"), *(ROOT / "rules").glob("*.md"), ROOT / "AGENTS.md"]


@pytest.mark.parametrize("mode", ["me", "ask", "auto"])
def test_the_daily_run_can_send_nothing_but_an_application_in_auto_mode(mode):
    yes, no = schedule.allowed(mode)
    assert (f"Bash({schedule.RUN} submit:*)" in yes) == (mode == "auto") and (f"Bash({schedule.RUN} submit:*)" in no) == (mode != "auto")
    assert not re.search(r"send|reply|forward|draft_|create_draft|linkedin|autoapply (add|message|approve|key|schedule|setup)|autoapply:\*|Bash\(\*|Bash,|WebFetch|scrape", ",".join(yes), re.I)
    assert {f"Bash({schedule.RUN} {c}:*)" for c in NEEDS_USER} <= set(no) and "Read(private/browser/**)" in no and "mcp__claude_ai_Gmail__send_message" in no


def test_every_command_named_in_the_instructions_exists():
    for f in DOCS:
        text = f.read_text(encoding="utf-8")
        used = set(re.findall(r"\x60aa ([a-z]+)", text)) | set(re.findall(r"uv run autoapply ([a-z]+)", text))
        assert used <= COMMANDS, f"{f.name}: {used - COMMANDS}"
        for path in re.findall(r"\x60((?:rules|examples|docs|\.claude)/[\w./-]+\.\w+)\x60", text):
            assert (ROOT / path).exists(), f"{f.name} names {path}"


def test_every_command_of_the_daily_run_is_allowed():
    text = (ROOT / ".claude" / "commands" / "daily.md").read_text(encoding="utf-8") + (ROOT / "rules" / "forms.md").read_text(encoding="utf-8")
    assert set(re.findall(r"\x60aa ([a-z]+)", text)) - {"search", "submit"} <= set(schedule.COMMANDS) <= COMMANDS


def test_the_project_asks_before_a_yes_counts():
    import json
    rules = json.loads((ROOT / ".claude" / "settings.json").read_text())["permissions"]
    for c in ("approve", "message approve"):
        assert f"Bash({schedule.RUN} {c}:*)" in rules["ask"]
    assert "Edit(private/settings.json)" in rules["ask"] and "submit" in BY_HAND


def test_the_run_goes_on_and_marks_itself_as_unattended(home, monkeypatch):
    seen = []

    class Done:
        returncode = 1  # even when a step fails
    monkeypatch.setattr(schedule.subprocess, "run", lambda args, env, **k: seen.append((args, env.get("AUTOAPPLY_UNATTENDED"))) or Done)
    monkeypatch.setattr(schedule.shutil, "which", lambda name: f"/bin/{name}")
    assert schedule.run()["exit_codes"] == [1, 1, 1] and [flag for _, flag in seen] == ["1"] * 3
    [search, claude, page] = [args for args, _ in seen]
    assert search[3] == "search" and claude[1:3] == ["-p", "/daily scheduled"] and claude[claude.index("--permission-prompts") + 1] == "none" and page[3] == "today"


def test_schedulers(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    p = plistlib.loads(schedule.plist("/repo", "/bin/uv", 7, 5, "/bin"))
    assert p["ProgramArguments"] == ["/bin/uv", "run", "autoapply", "daily"] and p["StartCalendarInterval"] == {"Hour": 7, "Minute": 5}
    old = "0 1 * * * backup\n5 5 * * * x # ai-autoapply-intern\n"
    new = schedule.cron(old, "/my repo", "/bin/uv", 7, 5, "/bin")
    assert new.splitlines()[0] == "0 1 * * * backup" and new.count("ai-autoapply-intern") == 1 and new.splitlines()[1].startswith("5 7 * * * cd '/my repo' && ")
    assert " DISPLAY=:0 " in new and r"/50\% off" in schedule.cron("", "/50% off", "/bin/uv", 7, 5, "/bin")
    assert schedule.cron(new, "/my repo", "/bin/uv", None, 0, "") == "0 1 * * * backup\n"
    assert "-WorkingDirectory 'C:\\Jo''s'" in schedule.task(r"C:\Jo's", "uv.exe", 7, 5) and "-At '07:05'" in schedule.task("x", "uv.exe", 7, 5)
    for bad in ("8", "25:00", "08:75", "x"):
        with pytest.raises(ValueError, match="08:30"):
            schedule.set_(True, bad)


@pytest.mark.skipif(not os.environ.get("CI") or sys.platform == "darwin", reason="it changes the schedule of the computer it runs on")
def test_the_systems_scheduler_takes_the_run_and_gives_it_back(home, monkeypatch):
    def listed():
        if sys.platform == "win32":
            return not subprocess.run(["schtasks", "/Query", "/TN", schedule.NAME], capture_output=True).returncode
        return schedule.NAME in subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    monkeypatch.setattr(schedule, "NAME", "autoapply-test")
    for on in (True, False):
        schedule.set_(on, "08:30")
        assert listed() is on


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths")
def test_the_scheduler_finds_uv_and_claude(monkeypatch):
    monkeypatch.setattr(schedule.shutil, "which", lambda name: f"/opt/{name}/bin/{name}")
    assert schedule._path().startswith("/opt/uv/bin:/opt/claude/bin:/usr/bin")
