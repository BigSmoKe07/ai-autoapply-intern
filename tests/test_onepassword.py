"""1Password through a stand-in for its command line tool, which writes down every call. Nothing here reaches a real vault."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from autoapply import keys, onepassword

TOKEN, SECRET, SITE = "ops_invented", "s3cr3t-Aa1!", "careers.acme.example"


@pytest.fixture
def op(monkeypatch):
    fake = SimpleNamespace(items=[], calls=[], breaks=None)

    def run(args, env, **kw):
        fake.calls.append(args[1:])
        fake.env = env
        if fake.breaks == "slow":
            raise subprocess.TimeoutExpired(args, 60, output=SECRET)
        if fake.breaks:
            return SimpleNamespace(returncode=1 if fake.breaks == "refused" else 0, stdout=SECRET, stderr=f"{TOKEN} {SECRET}")
        if args[2] == "create":
            fake.items.append({"id": f"id{len(fake.items)}", "title": next(a[8:] for a in args if a.startswith("--title="))})
        out = {"list": fake.items, "create": fake.items and fake.items[-1], "get": {"fields": [{"id": "username", "value": "x"}, {"id": "password", "value": SECRET}]}}
        return SimpleNamespace(returncode=0, stdout=json.dumps(out[args[2]]), stderr="")
    monkeypatch.setattr(onepassword.shutil, "which", lambda name: "/bin/op")
    monkeypatch.setattr(onepassword.subprocess, "run", run)
    monkeypatch.setenv("OP_CONNECT_HOST", "http://other.example")  # would win over the token
    return fake


def ask(make=True):
    return onepassword.password(TOKEN, SITE, f"https://{SITE}", "jordan.rivera@example.edu", make)


def test_1password_makes_the_password_once_and_no_command_shows_a_secret(op):
    assert ask(make=False) == (None, False) and ask() == (SECRET, True) and ask() == (SECRET, False)
    assert [c[1] for c in op.calls] == ["list", "list", "create", "get", "list", "get"]
    create = op.calls[2]
    assert "--generate-password=letters,digits,symbols,18" in create and "username=jordan.rivera@example.edu" in create
    assert all(c[-4:] == ["--vault", onepassword.VAULT, "--format", "json"] for c in op.calls)
    assert SECRET not in str(op.calls) and TOKEN not in str(op.calls)
    assert {k: v for k, v in op.env.items() if k.startswith("OP_")} == {"OP_SERVICE_ACCOUNT_TOKEN": TOKEN}


@pytest.mark.parametrize("breaks", ["refused", "slow", "not json"])
def test_no_answer_never_means_no_password(op, breaks):
    """A second password for the same site would lock the user out of the first."""
    op.breaks = breaks
    with pytest.raises(onepassword.Failed) as e:
        ask()
    assert [c[1] for c in op.calls] == ["list"] and SECRET not in str(e.value) and TOKEN not in str(e.value) and onepassword.VAULT in str(e.value)


def test_two_items_of_one_name_are_left_to_the_user(op):
    op.items += [{"id": "a", "title": SITE}, {"id": "b", "title": SITE}]
    with pytest.raises(onepassword.Failed, match="2 items named"):
        ask()
    assert len(op.calls) == 1


def test_a_token_is_tried_before_it_is_saved(op, monkeypatch):
    with pytest.raises(onepassword.Failed, match="start with ops_"):
        onepassword.check("my master password")
    assert op.calls == []  # what the user typed by mistake goes nowhere
    onepassword.check(TOKEN)
    monkeypatch.setattr(onepassword.shutil, "which", lambda name: None)
    with pytest.raises(onepassword.Failed, match="not installed"):
        onepassword.check(TOKEN)


def test_which_store_holds_a_password(op, ring):
    keys.password("made.before.example")
    ring[onepassword.TOKEN] = TOKEN
    assert keys.password("made.before.example")[1] is False and op.calls == []  # this computer's own store comes first
    assert keys.password(SITE) == (SECRET, True) and SITE not in ring


def test_a_store_that_cannot_be_read_gets_no_second_password(home, monkeypatch):
    wrote = []

    def locked(service, name):
        raise OSError(f"locked: {SECRET}")
    monkeypatch.setattr(keys, "_ring", lambda: SimpleNamespace(get_password=locked, set_password=lambda *a: wrote.append(a)))
    with pytest.raises(keys.NoStore) as e:
        keys.password(SITE)
    assert wrote == [] and SECRET not in str(e.value)
