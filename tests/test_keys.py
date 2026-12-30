import pytest

from autoapply import keys


@pytest.fixture
def ring(home, monkeypatch):
    kept = {}

    class Ring:
        get_password = staticmethod(lambda service, name: kept.get(name))
        set_password = staticmethod(lambda service, name, value: kept.__setitem__(name, value))
        delete_password = staticmethod(lambda service, name: kept.pop(name))
    monkeypatch.setattr(keys, "_ring", lambda: Ring)
    return kept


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
