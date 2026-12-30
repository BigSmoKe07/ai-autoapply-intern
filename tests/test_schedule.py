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
    assert schedule.run()["exit_codes"] == [1, 1, 1, 1] and [flag for _, flag in seen] == ["1"] * 4
    [search, claude, page, watch] = [args for args, _ in seen]
    assert search[3] == "search" and claude[1:3] == ["-p", "/daily scheduled"] and claude[claude.index("--permission-prompts") + 1] == "none" and page[3] == "today" and watch[3:] == ["watch", "--remind"]


def test_schedulers(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    p = plistlib.loads(schedule.plist("/repo", "/bin/uv", [7], 5, "/bin"))
    assert p["ProgramArguments"] == ["/bin/uv", "run", "autoapply", "daily"] and p["StartCalendarInterval"] == [{"Hour": 7, "Minute": 5}]
    old = "0 1 * * * backup\n5 5 * * * x # ai-autoapply-intern\n"
    new = schedule.cron(old, "/my repo", "/bin/uv", [7], 5, "/bin")
    assert new.splitlines()[0] == "0 1 * * * backup" and new.count("ai-autoapply-intern") == 1 and new.splitlines()[1].startswith("5 7 * * * cd '/my repo' && ")
    assert " DISPLAY=:0 " in new and r"/50\% off" in schedule.cron("", "/50% off", "/bin/uv", [7], 5, "/bin")
    assert schedule.cron(new, "/my repo", "/bin/uv", [], 0, "") == "0 1 * * * backup\n"
    assert "-WorkingDirectory 'C:\\Jo''s'" in schedule.task(r"C:\Jo's", "uv.exe", [7], 5) and "-At '07:05'" in schedule.task("x", "uv.exe", [7], 5)
    both = schedule.cron(new, "/my repo", "/bin/uv", [8, 11], 0, "/bin", "watch")  # the watch is a line of its own
    assert both.count("run autoapply daily") == both.count("run autoapply watch") == 1 and "0 8,11 * * * cd" in both and schedule.cron(both, "/my repo", "/bin/uv", [], 0, "", "watch") == new
    w = plistlib.loads(schedule.plist("/repo", "/bin/uv", [8, 11], 0, "/bin", "watch"))
    assert w["Label"] != p["Label"] and w["ProgramArguments"][-1] == "watch" and [x["Hour"] for x in w["StartCalendarInterval"]] == [8, 11]
    assert "-At '08:00'), (New-" in schedule.task("x", "uv.exe", [8, 11], 0, "watch")
    for bad in ("8", "25:00", "08:75", "x"):
        with pytest.raises(ValueError, match="08:30"):
            schedule.set_(True, bad)
    with pytest.raises(ValueError, match="3 to 12"):
        schedule.set_(True, what="watch", every=1)


@pytest.mark.skipif(not os.environ.get("CI") or sys.platform == "darwin", reason="it changes the schedule of the computer it runs on")
def test_the_systems_scheduler_takes_the_run_and_gives_it_back(home, monkeypatch):
    def listed():
        if sys.platform == "win32":
            return not subprocess.run(["schtasks", "/Query", "/TN", schedule.name(what)], capture_output=True).returncode
        return f"# {schedule.name(what)}\n" in subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    monkeypatch.setattr(schedule, "NAME", "autoapply-test")
    for what in ("daily", "watch"):
        for on in (True, False):
            schedule.set_(on, "08:30", what)
            assert listed() is on


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX paths")
def test_the_scheduler_finds_uv_and_claude(monkeypatch):
    monkeypatch.setattr(schedule.shutil, "which", lambda name: f"/opt/{name}/bin/{name}")
    assert schedule._path().startswith("/opt/uv/bin:/opt/claude/bin:/usr/bin")
