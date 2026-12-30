"""Passwords for careers sites in the user's own 1Password, through its command line tool `op` and a service account that opens one vault.

Nothing here prints, logs or raises with a secret in it, and what `op` itself says is never passed on."""
import json
import os
import shutil
import subprocess

TOKEN = "1password"  # the service account's token is saved in the system's password store under this name
VAULT = "AI AutoApply Intern"
RECIPE = "letters,digits,symbols,18"  # some sites take no more than 18


class Failed(RuntimeError):
    """1Password gave no answer. That never means there is no password."""


def _op(token, *args):
    exe = shutil.which("op")
    if not exe:
        raise Failed("1Password's command line tool is not installed: https://www.1password.dev/cli/get-started")
    env = {k: v for k, v in os.environ.items() if not k.startswith("OP_")}  # a Connect server named there would win over the token
    try:
        r = subprocess.run([exe, *args, "--vault", VAULT, "--format", "json"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, env={**env, "OP_SERVICE_ACCOUNT_TOKEN": token})
        if r.returncode == 0:
            return json.loads(r.stdout or "null")
    except (subprocess.TimeoutExpired, ValueError):  # both hold what op printed
        pass
    raise Failed(f"1Password did not answer (op {args[0]} {args[1]}). Check that you are online and that the token may read and write the vault {VAULT!r}")


def check(token):
    """Raises Failed, with what to do, when this token does not open the vault."""
    if not token.startswith("ops_"):
        raise Failed("this is not a service account token; those start with ops_")
    _op(token, "item", "list")


def password(token, site, url, username, make):
    """(the password of this site, True when it was made now), or (None, False) when there is none and make is off."""
    found = [i["id"] for i in _op(token, "item", "list") or [] if i["title"] == site]
    if len(found) > 1:
        raise Failed(f"1Password has {len(found)} items named {site!r}; keep the right one")
    if not found and not make:
        return None, False
    # 1Password makes the password, so it never shows among the arguments, which other programs can read
    id = found[0] if found else _op(token, "item", "create", "--category=login", f"--title={site}", f"--url={url}", f"--generate-password={RECIPE}", f"username={username}")["id"]
    secret = next((f.get("value") for f in _op(token, "item", "get", id, "--reveal")["fields"] if f["id"] == "password"), None)
    if not secret:
        raise Failed(f"the 1Password item {site!r} holds no password")
    return secret, not found
