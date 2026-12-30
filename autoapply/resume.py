"""Draw the resume and the cover letter as PDF: one column, real text, standard headings, so parsers read it like people do."""
import re
from html import escape

from autoapply import window

SECTIONS = (("experience", "Experience", "org"), ("projects", "Projects", "name"), ("volunteering", "Volunteering", "org"))
STEPS = ((10.8, 1.34, 5), (10.4, 1.3, 4), (10, 1.28, 3), (9.6, 1.25, 2.5), (9.2, 1.22, 2))  # font size, line height, space around entries
# Arial on purpose: from Helvetica Neue some PDF readers get every bold word on its own line and "ﬁ" as one letter
STYLE = """@page{size:8.5in 11in;margin:.5in .55in}*{box-sizing:border-box}
body{margin:0;font:%spt/%s Arial,"Liberation Sans",sans-serif;font-variant-ligatures:none;color:#111}
a{color:inherit;text-decoration:none}h1{font-size:2em;line-height:1.1;margin:0 0 3px;text-align:center;letter-spacing:.01em}
.contact{text-align:center}.contact a{white-space:nowrap}h2{font-size:1.06em;margin:%spt 0 2px;padding-bottom:1px;border-bottom:.75pt solid #333;break-after:avoid}
.entry{margin-top:%spt;break-inside:avoid}.row{display:flex;justify-content:space-between;gap:1em}.row>:last-child{white-space:nowrap}
ul{list-style:none;margin:1px 0 0;padding:0}li{padding-left:1em;text-indent:-1em}li::before{content:"•";display:inline-block;width:1em;text-indent:0}
p{margin:0 0 .8em}.skills p{margin:0}"""


def _link(url, text):
    if not url:
        return escape(text)
    return f'<a href="{escape(url if url.startswith("http") else "https://" + url, quote=True)}">{escape(text)}</a>'


def _contact(items):
    out = []
    for c in items:
        plain = re.sub(r"^https?://(www\.)?", "", c).rstrip("/")
        out.append(f'<a href="mailto:{escape(c, quote=True)}">{escape(c)}</a>' if "@" in c else _link(c, plain) if re.match(r"[\w-]+(\.[\w-]+)+(/|$)", plain) else escape(c))
    return f'<div class=contact>{" | ".join(out)}</div>'


def _entry(name, url, right, sub, sub_right, bullets):
    second = f"<div class=row><i>{escape(sub)}</i><span>{escape(sub_right)}</span></div>" if sub or sub_right else ""
    items = "".join(f"<li>{escape(b)}</li>" for b in bullets)
    return f"<div class=entry><div class=row><b>{_link(url, name)}</b><span>{escape(right)}</span></div>{second}<ul>{items}</ul></div>"


def render(data, step=0):
    """data: {"name", "contact": [], "education": [], "skills": [{"label", "items"}], "experience", "projects", "volunteering", "awards"}"""
    size, line, gap = STEPS[step]
    body = "".join(_entry(x["school"], "", x["dates"], x["degree"] + (f", GPA {x['gpa']}" if x.get("gpa") else ""), x["place"], x.get("facts", [])) for x in data["education"])
    parts = [("Education", body), ("Skills", "<div class=skills>" + "".join(f"<p><b>{escape(s['label'])}:</b> {escape(s['items'])}</p>" for s in data["skills"]) + "</div>" if data["skills"] else "")]
    for kind, title, key in SECTIONS:
        parts.append((title, "".join(
            _entry(x[key], x.get("url"), x["dates"], x["stack"] if kind == "projects" else x["title"], "" if kind == "projects" else x["place"], x["bullets"]) for x in data.get(kind, []))))
    parts.append(("Awards", "".join(f"<div>{_link(a.get('url'), a['text'])}</div>" for a in data.get("awards", []))))
    return (f"<!doctype html><html lang=en><meta charset=utf-8><title>{escape(data['name'])}, resume</title><style>{STYLE % (size, line, gap + 3, gap)}</style>"
            f"<h1>{escape(data['name'])}</h1>{_contact(data['contact'])}" + "".join(f"<h2>{t}</h2>{b}" for t, b in parts if b) + "</html>")


def letter(name, contact, text):
    body = "".join(f"<p>{escape(p.strip())}</p>".replace("\n", "<br>") for p in re.split(r"\n\s*\n", text.strip()))
    return (f"<!doctype html><html lang=en><meta charset=utf-8><title>{escape(name)}, cover letter</title><style>{STYLE % (11, 1.45, 4, 4)}@page{{margin:.9in 1in}}</style>"
            f"<h1>{escape(name)}</h1>{_contact(contact)}<div style='height:1.6em'></div>{body}</html>")


def pages(path):
    from pypdf import PdfReader
    return len(PdfReader(path).pages)


def full(path):
    """How far down the first page the text reaches, in percent of the printed area."""
    from pypdf import PdfReader
    lows = []
    PdfReader(path).pages[0].extract_text(visitor_text=lambda text, cm, tm, font, size: text.strip() and lows.append(tm[5] * cm[3] + cm[5]))
    return round(100 * (756 - min(lows)) / 720) if lows else 0  # Letter is 792 points high, with 36 of margin


def _print(page, html, path):
    page.set_content(html)
    page.pdf(path=str(path), prefer_css_page_size=True, print_background=True, tagged=True)
    return pages(path)


def save(data, path):
    """Write the resume with the largest type that fits one page. Returns (pages, how full the page is in percent)."""
    with window.hidden() as page:
        for step in range(len(STEPS)):
            n = _print(page, render(data, step), path)
            if n == 1:
                break
    return n, full(path)


def save_letter(name, contact, text, path):
    with window.hidden() as page:
        return _print(page, letter(name, contact, text), path)
