"""The browser window the forms live in. It stays open between commands; each command attaches, works, and detaches."""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from autoapply import paths

BROWSERS = {  # Chromium only: the forms are read through its debugging port
    "darwin": ("Google Chrome", "Brave Browser", "Microsoft Edge", "Chromium"),
    "win32": (r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Microsoft\Edge\Application\msedge.exe", r"Chromium\Application\chrome.exe"),
    "linux": ("google-chrome", "google-chrome-stable", "brave-browser", "microsoft-edge", "chromium", "chromium-browser")}


def executable():
    """The browser to use: AUTOAPPLY_BROWSER, an installed one, or the copy Playwright downloaded."""
    if os.environ.get("AUTOAPPLY_BROWSER"):
        return os.environ["AUTOAPPLY_BROWSER"]
    if sys.platform == "darwin":
        found = [f"{root}/{name}.app/Contents/MacOS/{name}" for name in BROWSERS["darwin"] for root in ("/Applications", Path.home() / "Applications")]
    elif sys.platform == "win32":
        roots = [os.environ[k] for k in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if os.environ.get(k)]
        found = [os.path.join(root, name) for name in BROWSERS["win32"] for root in roots]
    else:
        found = [shutil.which(name) or "" for name in BROWSERS["linux"]]
    from playwright.sync_api import sync_playwright
    path = next((p for p in found if p and os.path.exists(p)), None)
    if path is None:
        with sync_playwright() as p:
            path = p.chromium.executable_path
    if not os.path.exists(path):
        raise RuntimeError("no Chrome, Brave, Edge or Chromium found; install one, or run: uv run playwright install chromium")
    return path


def _profile():
    return paths.private("browser", "DevToolsActivePort").parent


def _version():
    """What the running window says about itself, or None when it is not running."""
    try:  # the browser writes its port and address here; both must fit, or another program has the port now
        port, address = (_profile() / "DevToolsActivePort").read_text().split("\n")[:2]
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json/version", timeout=2) as r:
            v = json.load(r)
        return {**v, "port": int(port)} if v["webSocketDebuggerUrl"].endswith(address) else None
    except (OSError, ValueError, KeyError):
        return None


def user_agent():
    return _version()["User-Agent"]


def start():
    if _version():
        return
    exe, port_file = executable(), _profile() / "DevToolsActivePort"
    port_file.unlink(missing_ok=True)
    args = [f"--user-data-dir={port_file.parent}", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check", "about:blank"]
    if sys.platform == "darwin" and ".app/" in exe:  # -g: does not jump in front of what the user is doing
        subprocess.run(["open", "-gna", exe[:exe.index(".app/") + 4], "--args", *args], check=True)
    else:
        detach = {"creationflags": 0x00000008 | 0x00000200} if sys.platform == "win32" else {"start_new_session": True}
        subprocess.Popen([exe, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach)
    for _ in range(60):
        if _version():
            return
        time.sleep(0.5)
    raise RuntimeError(f"the browser window did not start ({Path(exe).name})")


@contextmanager
def attached():
    from playwright.sync_api import sync_playwright
    start()
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{_version()['port']}")
        yield browser.contexts[0]  # leaving the block detaches; the tabs stay


@contextmanager
def hidden():
    """A page in a separate, invisible browser: for making PDFs."""
    from playwright.sync_api import sync_playwright
    exe = executable()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe, headless=True)
        try:
            yield browser.new_page()
        finally:
            browser.close()


def tab_id(page):
    s = page.context.new_cdp_session(page)
    try:
        return s.send("Target.getTargetInfo")["targetInfo"]["targetId"]
    finally:
        s.detach()


def find(ctx, wanted):
    return next((p for p in ctx.pages if tab_id(p) == wanted), None) if wanted else None
