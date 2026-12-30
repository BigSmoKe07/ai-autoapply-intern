import sys
from types import SimpleNamespace

from autoapply import __main__ as cli
from autoapply import keys, onepassword


def test_a_long_secret_is_kept_in_parts_and_comes_back_whole(ring):
    secret = "abc" * 1500  # a LinkedIn session is longer than one Windows entry
    keys.save("linkedin", secret)
    assert keys.get("linkedin") == secret and max(map(len, ring.values())) <= keys.CHUNK and keys.names() == ["linkedin"]
    keys.delete("linkedin")
    assert ring == {} and keys.get("linkedin") is None and keys.names() == []


def test_a_site_password_is_made_once_and_is_strong(ring, home):
    first, new = keys.password("Workday - acme")
    assert new and keys.password("Workday - acme") == (first, False) and keys.password("Workday - other")[0] != first
    assert len(first) == 18 and any(c.isupper() for c in first) and any(c.islower() for c in first) and any(c.isdigit() for c in first) and any(c in keys.SYMBOLS for c in first)
    assert first not in "".join(f.read_text(encoding="utf-8") for f in home.rglob("*.json"))  # only names are written to disk


def test_no_error_or_log_shows_a_secret(home, monkeypatch, capsys):
    def broken():
        raise RuntimeError("could not open s3cr3t")
    monkeypatch.setattr(keys, "_ring", broken)
    assert keys.get("x") is None and "s3cr3t" not in capsys.readouterr().err


def test_saving_a_password_ends_the_question_about_it(ring, conn, monkeypatch, capsys):
    for site in ("SuccessFactors - Acme", "SuccessFactors - Acme2"):
        conn.execute("INSERT INTO questions (text, asked) VALUES (?, '2026-12-24')", (f'Acme: you already have an account there. Save its password with: uv run autoapply key set "{site}"',))
    conn.commit()
    checked, screen = [], SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(cli.sys, "stdin", screen)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(cli.getpass, "getpass", lambda ask: "ops_invented")
    monkeypatch.setattr(onepassword, "check", checked.append)
    cli.main(["key", "set", "SuccessFactors - Acme"])
    assert [q[0].split('"')[1] for q in conn.execute("SELECT text FROM questions")] == ["SuccessFactors - Acme2"] and checked == []
    cli.main(["key", "set", "1password"])
    assert checked == ["ops_invented"] and "ops_invented" not in capsys.readouterr().out
