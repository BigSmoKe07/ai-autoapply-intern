"""Secrets, kept in the system's own store: Keychain on macOS, Credential Manager on Windows, Secret Service on Linux.

Nothing here prints, logs or raises with a secret in it."""
import secrets
import string
import sys

from autoapply import onepassword

SERVICE = "ai-autoapply-intern"
CHUNK = 1000  # Windows holds at most 2,560 bytes in one entry, two for each letter
SYMBOLS = "!@#%*-_+="


class NoStore(RuntimeError):
    pass


def _ring():
    import keyring
    from keyring.backends import fail
    if isinstance(keyring.get_keyring(), fail.Keyring):
        raise NoStore("this system has no password store; on Linux install and unlock gnome-keyring or KWallet")
    return keyring


def _read(name):
    ring = _ring()
    first = ring.get_password(SERVICE, name)
    if first is None or not first.startswith("parts:"):
        return first
    return "".join(ring.get_password(SERVICE, f"{name}#{i}") or "" for i in range(int(first[6:])))


def get(name):
    """The secret, or None when it is not saved or there is no store."""
    try:
        return _read(name)
    except Exception as e:  # keyring's own errors differ by system; the text could quote the entry
        print(f"password store: {type(e).__name__}", file=sys.stderr)
        return None


def save(name, value):
    ring = _ring()
    parts = [value[i:i + CHUNK] for i in range(0, len(value), CHUNK)]
    if len(parts) > 1:
        for i, part in enumerate(parts):
            ring.set_password(SERVICE, f"{name}#{i}", part)
        ring.set_password(SERVICE, name, f"parts:{len(parts)}")
    else:
        ring.set_password(SERVICE, name, value)
    if get(name) != value:
        raise NoStore(f"{name} was not saved")
    _index(name)


def delete(name):
    ring = _ring()
    first = ring.get_password(SERVICE, name) or ""
    for entry in [name, *(f"{name}#{i}" for i in range(int(first[6:]) if first.startswith("parts:") else 0))]:
        try:
            ring.delete_password(SERVICE, entry)
        except Exception:  # already gone
            continue
    _index(name, drop=True)


def _index(name, drop=False):
    """Remember which names exist: the stores cannot be listed the same way everywhere. Names only."""
    from autoapply import paths
    path = paths.private("keys.json")
    names = set(paths.load_json(path, [])) - {name} | (set() if drop else {name})
    paths.save_json(path, sorted(names))


def names():
    from autoapply import paths
    return paths.load_json(paths.home() / "keys.json") or []


def _new():
    """18 characters, all that some sites take, with every kind they ask for."""
    while True:
        p = "".join(secrets.choice(string.ascii_letters + string.digits + SYMBOLS) for _ in range(18))
        if any(c.islower() for c in p) and any(c.isupper() for c in p) and any(c.isdigit() for c in p) and any(c in SYMBOLS for c in p):
            return p


def password(site, url="", username="", make=True):
    """(password for a careers site, True when it was made now), or (None, False) when there is none and make is off.
    New ones go to 1Password when its token is saved. Saved and read back before anyone uses it."""
    try:
        kept, token = _read(site), _read(onepassword.TOKEN)
    except NoStore:
        raise
    except Exception as e:  # never taken for "no password": a new one would replace the real one
        raise NoStore(f"the password store could not be read: {type(e).__name__}") from None
    if kept:
        return kept, False
    if token:
        return onepassword.password(token, site, url, username, make)
    if not make:
        return None, False
    secret = _new()
    save(site, secret)
    return secret, True
