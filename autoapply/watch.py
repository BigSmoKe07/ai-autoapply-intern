"""Between the daily runs, without AI: look for new jobs, and tell the user about strong ones and close deadlines in one desktop notification."""
import os
import subprocess
import sys
from datetime import datetime
from html import escape

from autoapply import deadlines, jobs, skills
from autoapply.db import row

LOOK = 60  # new jobs whose own page is read in one round
SHARED, SHARE = 3, 0.4  # a strong match: this many of the tools a posting names, and this part of them, are in the profile
SHOWN = 3
# the text comes in as variables: a job title must never become part of a script
TOAST = "; ".join((
    "$ErrorActionPreference='Stop'",
    "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]",
    "$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)",
    "$t=$x.GetElementsByTagName('text')",
    "[void]$t.Item(0).AppendChild($x.CreateTextNode($env:AA_TITLE))",
    "[void]$t.Item(1).AppendChild($x.CreateTextNode($env:AA_TEXT))",
    "$n=New-Object Windows.UI.Notifications.ToastNotification $x",
    r"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show($n)"))


def notify(title, text):
    """Show one notification. Returns None, or why it did not work."""
    env = dict(os.environ)
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", "on run a", "-e", "display notification (item 2 of a) with title (item 1 of a)", "-e", "end run", "--", title, text]
    elif sys.platform == "win32":
        cmd, env = ["powershell", "-NoProfile", "-Command", TOAST], {**env, "AA_TITLE": title, "AA_TEXT": text}
    else:
        cmd = ["notify-send", "--", title, escape(text, quote=False)]  # some desktops read tags in it
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"{cmd[0]}: {type(e).__name__}"
    return f"{cmd[0]}: {(r.stderr or r.stdout).strip()[:200] or r.returncode}" if r.returncode else None


def strong(r, mine, st):
    """Why a job is worth a notification, or None. A posting the tool cannot read counts only at a company the user wants most."""
    if jobs._named(r["company"], st["dream"]):
        return "one of the companies you want most"
    named = skills.find(r["description"] or "", practices=False)
    have = sorted(named & mine)
    return f"you have {len(have)} of the {len(named)} tools it names: {', '.join(have)}" if len(have) >= max(SHARED, SHARE * len(named)) else None


def look(conn, st, now=None):
    """Read the jobs that came in since the last round, each once. Returns the strong ones."""
    seen = {r["id"] for r in conn.execute("SELECT id FROM alerts")}
    rows = [r for r in jobs.shortlist(conn, st, 10_000, now) if r["id"] not in seen][:LOOK]
    mine, at, out = jobs._mine(), datetime.now().isoformat(timespec="minutes"), []
    for r in jobs.refresh(conn, rows, st):
        r = row(conn, r["id"])  # with the text and the link the company's board gave
        why = strong(r, mine, st)
        conn.execute("INSERT OR IGNORE INTO alerts (id, why, at) VALUES (?,?,?)", (r["id"], why, at))
        if why:
            out.append({k: r[k] for k in ("id", "company", "title", "url")} | {"why": why})
    conn.commit()
    return out


def run(conn, st, search=True, now=None):
    """One round. Reads the public lists and the boards of the companies the user wants most; costs no credits and no AI."""
    now = now or datetime.now()
    found = {}
    if search:
        found = jobs.search(conn, st, use_web=False)
    new = look(conn, st) if search else []
    due = deadlines.remind(conn, now)
    lines = [text for *_, text in due] + [" ".join(f"{r['company']}: {r['title']}".split())[:90] for r in new[:SHOWN]] + [f"and {len(new) - SHOWN} more"] * (len(new) > SHOWN)
    why = notify(" and ".join(["Due soon"] * bool(due) + [f"{len(new)} new job{'s' * (len(new) != 1)} for you"] * bool(new)), "\n".join(lines)) if lines else None
    if due and why is None:  # else it tries again next time; new jobs are on the today page either way
        deadlines.told(conn, due)
    return {"searched": found, "strong": new, "due": [text for *_, text in due], **({"note": f"no notification: {why}"} if why else {})}
