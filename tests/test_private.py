"""Nothing about a real person belongs in this repository."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_only_invented_people_are_in_the_repo():
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout
    files = [Path(f) for f in listed.split("\0") if f and (ROOT / f).exists()]
    assert len(files) > 50 and not [f for f in files if "private" in f.parts or f.suffix in (".db", ".pdf", ".docx", ".log")]
    for f in files:
        if f.suffix == ".png":
            continue
        text = (ROOT / f).read_text(encoding="utf-8")
        assert all(re.search(r"\bexample(\.\w+)?$", domain) for domain in re.findall(r"[\w.+}-]@([\w-]+(?:\.[a-z]{2,})+)", text)), f"{f}: an email address that is not at example.edu, example.com or .example"
        assert not re.search(r"/Users/\w|/home/\w|[A-Z]:\\Users\\\w", text), f"{f}: a path with a user name"
