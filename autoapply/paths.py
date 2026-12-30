"""Where things live. Everything about the user stays under home(), which git ignores."""
import json
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parent
DATA = PACKAGE / "data"


def home() -> Path:
    """private/ in a checkout, ~/.autoapply when installed as a tool, AUTOAPPLY_HOME when that is set."""
    if os.environ.get("AUTOAPPLY_HOME"):
        return Path(os.environ["AUTOAPPLY_HOME"]).expanduser().resolve()
    return ROOT / "private" if (ROOT / "pyproject.toml").exists() else Path.home() / ".autoapply"


def private(*parts) -> Path:
    """A path under home(), with its folder made."""
    home().mkdir(mode=0o700, parents=True, exist_ok=True)
    p = home().joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def write(path, text):
    """Replace a file in one step, so a run that stops never leaves half of one."""
    tmp = Path(f"{path}.{os.getpid()}.part")  # the daily run may write the same file at the same time
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def save_json(path, data):
    write(path, json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def load_json(path, default=None):
    """The file's content, or default when it is not there. A broken file raises: silently starting over would lose answers."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    try:
        return json.loads(text)
    except ValueError as e:
        raise ValueError(f"{Path(path).name} is not valid JSON ({e}); fix or delete it") from None


def data(name):
    return load_json(DATA / name)
