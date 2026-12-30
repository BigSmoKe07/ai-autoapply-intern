"""Hard skills by name, found in any text. Used for the keyword match, and to stop a resume naming a tool the profile never mentions."""
import re
from functools import lru_cache

from autoapply import paths


@lru_cache
def _patterns():
    """{skill: (group, pattern)}. In the file, "re:" marks a case-sensitive pattern and "!" a name that is also an everyday word."""
    out = {}
    for group, skills in paths.data("skills.json").items():
        for name, more in skills.items():
            plain = [a for a in ([] if "!" in more else [name]) + more if a != "!" and not a.startswith("re:")]
            parts = [a[3:] for a in more if a.startswith("re:")]
            if plain:
                parts.append(r"(?i:(?<![\w+#])(?:" + "|".join(map(re.escape, sorted(plain, key=len, reverse=True))) + r")(?![\w+#]))")
            out[name] = group, re.compile("|".join(parts))
    return out


@lru_cache(maxsize=256)  # a resume check asks for the same profile once a bullet
def find(text, practices=True):
    """The names of the skills in this text. practices=False leaves out broad ones such as "Debugging"."""
    return frozenset(name for name, (group, p) in _patterns().items() if (practices or group != "practices") and p.search(text))


def unknown(text, facts):
    """Tools named in the text that the facts never mention."""
    return sorted(find(text, practices=False) - find(facts, practices=False))
