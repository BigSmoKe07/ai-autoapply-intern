"""Read and fill application forms. While filling, nothing can send one: see press() and _no_submit().
submit() is the one exception, and only apply.submit() calls it, after the user's own setting allows it."""
import os
import re
import unicodedata
from collections import Counter
from contextlib import contextmanager, suppress
from urllib.parse import urlparse

from playwright.sync_api import Error, TimeoutError

from autoapply import boards, filters

ALLOWED = {"next", "continue", "save and continue", "save & continue", "create account", "sign in", "add", "add another",
           "add experience", "add education", "add license", "add skill", "add another link", "cancel",  # Oracle: these open, save or drop one entry
           "create an account", "expand all sections", "save", "remove",  # SuccessFactors: Save keeps a draft, Remove drops one entry
           "upload", "attach", "select files", "accept all", "accept cookies", "accept all cookies", "reject all", "decline",
           "close", "apply manually", "sign in with email", "please sign in", "log in", "login"}
# only on a page that wants_account(), where no application can go out
ACCOUNT = {"sign up", "sign up now", "register", "register now", "new user", "create one now", "create a new account", "create new account", "create my account", "don't have an account yet"}
CONFIRM = {"verify", "verify code", "confirm", "confirm code"}  # only on a page with a box for an emailed code
OPENERS = {"apply", "apply now", "apply online", "apply for this job", "apply for this position", "apply to this job", "apply to position", "apply without an account", "i'm interested", "i’m interested"}
ATS_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com")
SF_HOSTS = ("successfactors.com", "successfactors.eu", "sapsf.com", "sapsf.eu", "ns2cloud.com")  # the last one is SuccessFactors for the US government's suppliers
# where Apply opens a form. Anywhere else it may send a stored profile at once, so there the user presses it
APPLY_OPENS = (*ATS_HOSTS, *SF_HOSTS, "smartrecruiters.com", "myworkdayjobs.com", "myworkdaysite.com", "oraclecloud.com", "avature.net", "icims.com", "workable.com", "jobvite.com", "bamboohr.com", "taleo.net", "rippling.com",
               "ultipro.com", "dayforcehcm.com", "brassring.com")
# there Apply opens a sign-in while nobody is signed in. What it does for somebody who is, was never seen, so then the user presses it
SIGNED_OUT = ("myjobs.adp.com",)
FILES = "input[type=file], .attachWrapper"  # the second one is SuccessFactors
PASSES = 3
# Workday shows picked items as options too; those are not choices
NOT = ":not(.select2-selection__choice):not(.select2-results__message):not(.loading-results):not(.select2-results__option--load-more):visible"  # "No results found", "Searching…"
OPTION = (f'[role=option]:not([data-automation-id="selectedItemList"] *){NOT}, '
          f".select2-container--open .select2-results__option[aria-selected]{NOT}, .dropdown-location:visible")  # the last one is Lever's place box


class Refused(Exception):
    """The click was not on the allowed list."""


# Tags each visible, labelled control with data-aa and returns it. Unlabelled, hidden and trap fields are left out.
READ = r"""() => {
  const inside = n => n.nodeType === 3 ? n.textContent : /^(STYLE|SCRIPT|SVG)$/i.test(n.tagName || '-') ? '' :  // through slots, see TEXT
    [...(n.shadowRoot || (n.tagName === 'SLOT' && n.assignedNodes().length ? {childNodes: n.assignedNodes()} : n)).childNodes].map(inside).join(' ');
  const T = e => {
    const t = ((e && (e.innerText || e.textContent)) || '').replace(/\s+/g, ' ').trim();
    return e && /^[*✱\s]*$/.test(t) ? inside(e).replace(/\s+/g, ' ').trim() : t;
  };
  const clean = s => s.replace(/\s*[*✱]\s*/g, ' ').replace(/\s*\((required|optional)\)\s*$/i, '').replace(/\s+/g, ' ').trim();
  const TRAP = /robots? only|if you('| a)re (a )?human|leave (this )?(field )?(blank|empty)|do not (fill|enter)/i;
  const shown = e => {
    if (!e || !e.getClientRects().length || e.closest('[aria-hidden=true]')) return false;
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility === 'visible' && +s.opacity > 0.05 && r.right > 0 && r.bottom + scrollY > 0;
  };
  const deep = (sel, root = document, out = []) => {  // SmartRecruiters keeps its fields inside web components
    for (const e of root.querySelectorAll('*')) { if (e.matches(sel)) out.push(e); if (e.shadowRoot) deep(sel, e.shadowRoot, out); }
    return out;
  };
  const up = e => e.parentElement || (e.getRootNode().host || null);
  const byId = (ids, e) => (ids || '').split(/\s+/).map(i => T(i && e.getRootNode().getElementById(i))).filter(Boolean).join(' ');
  const BOX = '.application-question, [class*=fieldEntry], [class*=question], [data-automation-id^=formField]';
  const tag = e => {  // a label that is not tied to the control: Lever, Ashby
    const box = e.closest(BOX);
    return box && (box.querySelector('.application-label') || box.querySelector('label, legend, [class*=label], [class*=title]'));
  };
  const near = e => T(tag(e));
  const own = e => T(e.labels && e.labels[0]) || byId(e.getAttribute('aria-labelledby'), e) || e.getAttribute('aria-label') || '';
  const must = e => {  // Ashby marks a required question only by the label's class
    const box = e.closest('[class*=fieldEntry]'), l = box && box.querySelector('label');
    return !!l && /(^|\s)_?required/i.test(l.className);
  };
  const upload = e => {  // the section an upload box sits in; null for "fill this form from your resume" boxes
    for (let x = up(e), i = 0; x && i < 9; x = up(x), i++) {
      const tag = x.tagName + ' ' + (x.getAttribute('class') || '');
      if (/easy-apply|apply-with-resume|autofill/i.test(tag)) return null;
      const m = (tag + ' ' + T(x).slice(0, 80)).match(/cover.?letter|r[eé]sum[eé]|\bcv\b/i);
      if (m) return /cover/i.test(m[0]) ? 'Cover Letter' : 'Resume';
    }
    return '';
  };
  const others = (x, mine) => deep('input:not([type=hidden]), textarea, select, button, [role=combobox], [role=radio]', x)
    .filter(c => !mine.includes(c) && (c.tagName !== 'BUTTON' || c.matches('[aria-haspopup=listbox]') || /^(yes|no)$/i.test(T(c))))
    .map(c => { while (c.getRootNode() !== x.getRootNode()) c = c.getRootNode().host; return c; });
  const above = (e, mine, part) => {  // a question whose title is not tied to it (Rippling, Breezy): all the text over it, small print too, up to the next question. part: in a box with more questions, what stands after the one before
    for (let x = up(e), i = 0; x && i < 12; x = up(x), i++) {
      if (x.shadowRoot && x.shadowRoot === e.getRootNode()) { e = x; continue; }  // out of a web component
      const more = others(x, mine), last = more.filter(c => (e.compareDocumentPosition(c) & 10) === 2).pop(), l = last && last.labels && last.labels[0];
      if (more.length && !part) return '';
      const r = document.createRange();
      if (last) r.setStartAfter(l && (l.contains(last) || last.compareDocumentPosition(l) & 4) ? l : last); else r.setStart(x, 0);
      r.setEndBefore(e);
      const t = inside(r.cloneContents()).replace(/\s+/g, ' ').trim();
      if (/\p{L}{2}/u.test(t)) return t;
      if (last) return '';
    }
    return '';
  };
  const asks = (e, mine, box, title, raw, names) => {  // what a choice asks. The label found in its box can be a neighbour's: then it is the text between the two. A choice nobody can name gets its options as its name
    const bare = s => clean(s || '').replace(/[\s\p{P}]+/gu, '').toLowerCase(), all = names.join(' / '), t = above(e, mine, names.length > 1), more = others(box, mine), l = tag(e);
    if (!raw || [names[0], all].map(bare).includes(bare(raw))) return t || all;
    if (!more.length || !title && l && !more.some(c => l.compareDocumentPosition(c) & 4 && c.compareDocumentPosition(e) & 4)) return raw;
    if (!t) return more.every(c => /^(radio|checkbox)$/.test(c.type)) ? raw : all;  // SMS and WhatsApp consent under one label
    return title && !bare(t).includes(bare(title)) ? title + ' ' + t : t;
  };
  const bland = s => /^(please )?(select|search|choose|pick|type)( (an?|one|your) (option|answer|value|item)| one| here)?\W*$/i.test(s);
  const star = s => /[*✱]/.test(s) || /\(required\)/i.test(s);
  const attached = e => {  // the file name a page shows once it has taken the upload and emptied the input
    if (e.files.length) return e.files[0].name;
    for (let x = up(e), i = 0; x && i < 5 && x.querySelectorAll('input[type=file]').length < 2; x = up(x), i++) {
      const m = T(x).match(/\w[\w().-]*\.(pdf|docx?)\b/i);
      if (m) return m[0];
    }
    return '';
  };
  deep('[data-aa]').forEach(e => e.removeAttribute('data-aa'));
  const out = [], groups = new Map(), seen = {};
  const push = (raw, kind, extra, req) => {
    let label = clean(raw), n = seen[label] = (seen[label] || 0) + 1;
    const q = {n: out.length, key: n > 1 ? label + ' (' + n + ')' : label, kind, options: [], required: !!req || star(raw), value: '', ...extra};
    out.push(q); return q;
  };
  for (const e of deep('input, textarea, select, button, [role=radio], .select2-selection[role=combobox], .attachWrapper, div[role=combobox][aria-haspopup=listbox]')) {
    const type = (e.type || '').toLowerCase(), tag = e.tagName;
    if (e.disabled || /captcha/i.test(e.name + e.id) || e.closest('[class*=autofill]')) continue;
    if (e.getAttribute('role') === 'radio' && tag !== 'INPUT') {
      const box = e.closest('[role=radiogroup], spl-radio-group');
      if (!box || !shown(e)) continue;
      let q = groups.get(box);
      const name = x => x.getAttribute('label') || x.getAttribute('aria-label') || T(x) || byId(x.getAttribute('aria-labelledby'), x);
      if (!q) {
        const raw = byId(box.getAttribute('aria-labelledby'), box) || box.getAttribute('aria-label') || T(box.querySelector('[slot=label-content]')) ||
                    asks(e, deep('input, [role=radio]', box), box.closest(BOX) || box, '', near(box), deep('[role=radio]', box).map(name));
        if (!raw || TRAP.test(raw)) continue;
        q = push(raw, 'buttons', {}, box.hasAttribute('required') || box.getAttribute('aria-required') === 'true'); groups.set(box, q);
      }
      e.dataset.aa = q.n + ':' + q.options.length;
      const o = name(e); q.options.push(o);
      if (e.getAttribute('aria-checked') === 'true') q.value = o;
      continue;
    }
    if (tag === 'DIV' && e.matches('[role=combobox]')) {  // a list drawn without form elements: Rippling, Material UI, which names it by its label and its own value
      const ids = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(i => i !== e.id).join(' '), t = T(e);
      const raw = byId(ids, e) || near(e) || above(e, [e]) || e.getAttribute('aria-label');
      if (!raw || TRAP.test(raw) || !shown(e) || e.getAttribute('aria-disabled') === 'true' || e.querySelector('input, select, textarea')) continue;
      e.dataset.aa = push(raw, 'listbox', {value: /^((please )?(select|choose)( (an?|one|your)\b.*)?)?\W*$/i.test(t) ? '' : t}, e.getAttribute('aria-required') === 'true').n;
      continue;
    }
    if (tag === 'DIV') {  // SuccessFactors: its file input exists only while the upload dialog is open
      const raw = T(e.querySelector('[id$=_ariaAttachLabel]')), name = e.querySelector('[id$=_attachDownloadLabel]');
      if (!raw || !shown(e)) continue;
      e.dataset.aa = push((/cover/i.test(raw) ? 'Cover Letter' : /r[eé]sum[eé]|\bcv\b/i.test(raw) ? 'Resume' : raw) + (/required/i.test(raw) ? ' *' : ''), 'file',
                          {value: name && name.getClientRects().length ? (T(name).match(/\S+\.(pdf|docx?)\b/i) || [''])[0] : ''}).n;
      continue;
    }
    if (tag === 'SPAN') {  // select2 (Avature): the real select is hidden, and its label repeats the choice in a hidden part
      const l = document.getElementById(e.getAttribute('aria-labelledby')), c = l && l.cloneNode(true);
      if (!c || !shown(e)) continue;
      c.querySelectorAll('[aria-hidden=true]').forEach(x => x.remove());
      const raw = e.contains(l) ? near(e) : T(c);  // Lever names the box by its own choice
      if (!raw || TRAP.test(raw)) continue;
      e.dataset.aa = push(raw, 'select2', {value: e.querySelector('.select2-selection__placeholder') ? '' : T(e)}, e.getAttribute('aria-required') === 'true').n;
      continue;
    }
    if (tag === 'BUTTON') {
      const t = T(e);
      if ((e.getAttribute('aria-haspopup') === 'listbox' || e.getAttribute('role') === 'combobox') && shown(e)) {
        const raw = near(e) || own(e);
        if (!raw || TRAP.test(raw)) continue;
        const q = push(raw, 'listbox', {value: /^select( one)?$/i.test(t) ? '' : t}, /required/i.test(e.getAttribute('aria-label') || ''));
        e.dataset.aa = q.n;
      } else if (/^(yes|no)$/i.test(t) && shown(e) && e.parentElement) {
        const pair = [...e.parentElement.querySelectorAll('button')];
        if (pair.length !== 2 || !/^yes,no$/i.test(pair.map(T).sort().reverse().join(','))) continue;
        let q = groups.get(e.parentElement);
        if (!q) { if (!near(e)) continue; q = push(asks(pair[0], pair, e.closest(BOX), '', near(e), pair.map(T)), 'buttons', {}, must(e)); groups.set(e.parentElement, q); }
        e.dataset.aa = q.n + ':' + q.options.length; q.options.push(t);
        if (e.getAttribute('aria-pressed') === 'true' || /active|selected/i.test(e.className)) q.value = t;
      }
      continue;
    }
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search', 'password'].includes(type)) continue;
    if (type === 'file') {
      if (e.matches('.fileUpload[id$=_file]')) continue;  // the dialog of .attachWrapper above
      const box = e.closest('[class*=field], [class*=upload], [role=group], li, fieldset') || e.parentElement;
      const raw = box && byId(box.getAttribute('aria-labelledby'), e) || own(e) || near(e) || T(box).slice(0, 60);
      let name = /cover/i.test(raw + e.id + e.name) ? 'Cover Letter' : /r[eé]sum[eé]|cv/i.test(raw + e.id + e.name) ? 'Resume' : '';
      if (!name) name = /additional|other/i.test(raw) ? raw : near(e) && !/choose|drop|upload/i.test(near(e)) ? raw : upload(e);
      if (name === null) continue;
      const q = push((name || raw || 'File') + (star(raw) || must(e) ? ' *' : ''), 'file', {value: attached(e)}, e.required);
      e.dataset.aa = q.n; continue;
    }
    if (type === 'radio' || type === 'checkbox') {
      const lab = e.labels && e.labels[0];
      if (!shown(e) && !shown(lab)) continue;
      let box = e.closest('fieldset, [role=radiogroup], .application-question, [class*=fieldEntry], [data-automation-id^=formField]') ||
                (type === 'radio' ? e.closest('[class*=question], li') : null);
      const peers = type === 'radio' && e.name ? deep('input[type=radio]').filter(x => x.name === e.name && x.form === e.form) : [e];
      const loose = peers.length > 1 && !(box && peers.every(x => box.contains(x)));  // Breezy: each choice is a list item of its own
      if (loose) for (box = up(e); box && !peers.every(x => box.contains(x)); box = up(box));
      const many = type === 'radio' && box && new Set([...box.querySelectorAll('input[type=radio]')].map(x => x.name)).size > 1;
      const same = many && [...box.querySelectorAll('input[type=radio]')].find(x => x.name === e.name);
      const group = same || box || peers[0];  // SMS and WhatsApp consent under one label are two questions
      let q = groups.get(group);
      if (!q) {
        const title = box && [T(box.querySelector('legend')), byId(box.getAttribute('aria-labelledby'), e)].find(clean);
        let raw = title || (box ? [near(e), ...(box.innerText || '').split('\n')].find(clean) : own(e));
        if (type === 'radio') raw = asks(lab && !(e.compareDocumentPosition(lab) & 4) ? lab : e, peers, box || e, title, loose ? '' : raw, peers.map(p => own(p) || p.value));
        if (!raw || TRAP.test(raw)) continue;
        q = push(raw, type, {}, must(e)); groups.set(group, q);
      }
      q.required = q.required || e.required || e.getAttribute('aria-required') === 'true';
      e.dataset.aa = q.n + ':' + q.options.length;
      const o = own(e) || e.value; q.options.push(o);
      if (e.checked) q.value = q.value ? q.value + '; ' + o : o;
      continue;
    }
    const day = e.id.match(/^(.*)-dateSection(Month|Day|Year)-input$/);
    const multi = e.closest('[data-automation-id="multiSelectContainer"]');
    const place = e.matches('.location-input') && document.getElementById('selected-location');  // Lever empties this box unless a place is picked from its list
    let raw = (day || multi || place) && near(e) || own(e) || near(e) ||  // Gender and Race on SmartRecruiters are named only by their hint
              (e.getAttribute('role') === 'combobox' && !/^(search|select|type|start|choose|pick)/i.test(e.placeholder) ? e.placeholder : '');
    if (raw ? bland(raw) : e.required || e.getAttribute('aria-required') === 'true') raw = above(e, [e]) || raw || (bland(e.placeholder || '') ? '' : e.placeholder || '');
    if (tag === 'SELECT' && !own(e) && raw && /^(month|year|day)\b/i.test(T(e.options[0]))) raw = clean(raw) + ' ' + T(e.options[0]).replace(/\W+$/, '') + (star(raw) ? ' *' : '');
    const combo = place || e.getAttribute('role') === 'combobox' || e.getAttribute('aria-autocomplete') === 'list';
    const control = combo && e.closest('[class*=control]'), one = control && control.querySelector('[class*=single-value], [class*=singleValue]');
    // Workday's real date inputs are a fraction of a pixel wide, under a drawn copy; React lists make theirs see-through once something is picked
    if (!raw || TRAP.test(raw) || !shown(day ? e.closest('[data-automation-id^=formField]') || e : e) && !shown(one)) continue;
    if (day) {
      let q = groups.get(day[1]);
      if (!q) { q = push(raw, 'date', {}, e.getAttribute('aria-required') === 'true'); groups.set(day[1], q); }
      e.dataset.aa = q.n + ':' + q.options.length; q.options.push(day[2]);
      if (e.value) q.value += (q.value ? '/' : '') + e.value;
      continue;
    }
    if (multi) {
      const picked = [...multi.querySelectorAll('[data-automation-id="selectedItem"]')].map(T).join('; ');
      e.dataset.aa = push(raw, 'prompt', {value: picked}, e.getAttribute('aria-required') === 'true').n;
      continue;
    }
    const kind = combo ? 'combobox' : tag === 'SELECT' ? 'select' : tag === 'TEXTAREA' ? 'textarea' : 'text';
    let value = place && !place.value ? '' : e.value;
    if (control && !value) value = T(one || control.querySelector('[class*=multi-value]'));
    if (kind === 'select') value = e.selectedIndex > 0 ? T(e.options[e.selectedIndex]) : '';
    const picker = kind === 'text' && /pick.*date|date.*pick|input-date|mm.dd.yyyy/i.test(e.placeholder + ' ' + e.className);
    const q = push(raw, kind, {value, options: type === 'date' ? ['YYYY-MM-DD'] : type === 'month' ? ['YYYY-MM'] : picker ? ['MM/DD/YYYY'] : kind === 'select' ? [...e.options].map(T).filter(o => o && !/^(select|choose|--)/i.test(o)) : []},
                   e.required || e.getAttribute('aria-required') === 'true' || must(e));
    e.dataset.aa = q.n;
  }
  return out;
}"""


def read(page, options=False):
    """Fields as [{n, key, kind, options, required, value}]. options=True also opens each list to read its choices; given some keys, only their lists."""
    fields = page.evaluate(READ)
    if options:
        with _no_submit(page):  # some lists open from a type=submit button
            for q in fields:
                if q["kind"] in ("combobox", "listbox", "prompt", "select2") and not q["value"] and (options is True or q["key"] in options):
                    try:
                        _el(page, q).click(timeout=3000)
                        page.wait_for_timeout(400)
                        q["options"] = visible_options(page)[:60]
                        page.keyboard.press("Escape")
                    except Exception:  # an unreadable list is shown to the AI without its choices
                        pass
    return fields


def _el(page, q, i=None):
    return page.locator(f'[data-aa="{q["n"]}"]' if i is None else f'[data-aa="{q["n"]}:{i}"]')


# An element's text. SmartRecruiters passes it in through slots, which innerText does not see; a tooltip there repeats it.
TEXT = r"""e => {
  const own = n => n.nodeType === 3 ? n.textContent : /^(STYLE|SCRIPT|SVG)$/i.test(n.tagName || '-') ? '' :
    [...(n.shadowRoot || (n.tagName === 'SLOT' && n.assignedNodes().length ? {childNodes: n.assignedNodes()} : n)).childNodes].map(own).join(' ');
  const t = (e.innerText || '').trim() || own(e).replace(/\s+/g, ' ').trim(), half = t.slice(0, (t.length - 1) / 2);
  return half && t === half + ' ' + half ? half : t;
}"""


def visible_options(page):
    return page.locator(OPTION).evaluate_all(f"els => els.map({TEXT})")


def _low(s):  # "Lakeside, Ohio" and "Lakeside, OH" are one place
    return re.sub(rf"(?<=, )(?:{'|'.join(filters.STATE)})\b", lambda m: filters.STATE[m[0]].lower(), s.strip().casefold())


def match(options, value):
    """Index of the option for value: exact, then starts with it, then holds it, then holds all its words."""
    low, v = [_low(o) for o in options], _low(value)
    if not v:
        return None
    if v in low:
        return low.index(v)
    whole = re.compile(rf"(?<!\w){re.escape(v)}(?!\w)")
    for test in (lambda o: o.startswith(v) and whole.search(o), whole.search):
        i = next((i for i, o in enumerate(low) if test(o)), None)
        if i is not None:
            return i
    words = re.findall(r"\w+", v)
    return next((i for i, o in enumerate(low) if words and all(w in re.findall(r"\w+", o) for w in words)), None)


def _tick(el, on=True):
    try:
        el.set_checked(on, timeout=2000)
    except Exception:  # custom-styled: the real input is covered, so click the input itself
        el.evaluate("e => e.click()")


def _answer(page, q, value, chose):
    """Put one answer in. Returns None, or the reason it did not go in. chose gets every pick that is not word for word."""
    kind = q["kind"]

    def note(option, wanted):
        if option.strip().casefold() != str(wanted).strip().casefold():
            chose[q["key"]] = option
    if kind in ("radio", "checkbox", "buttons"):
        if value is True and len(q["options"]) == 1:
            value = q["options"][0]
        want = []
        for v in value if isinstance(value, list) else [value]:
            i = match(q["options"], str(v))
            if i is None:
                return f"no option {v!r} in {q['options'][:12]}"
            note(q["options"][i], v)
            want.append(i)
        for i in range(len(q["options"])) if kind == "checkbox" else ():  # the answer is the whole choice, so a corrected one replaces it
            if i not in want and _el(page, q, i).is_checked():
                _tick(_el(page, q, i), False)
        for i in want:
            _el(page, q, i).click() if kind == "buttons" else _tick(_el(page, q, i))
        return None
    if kind == "prompt":
        for v in value if isinstance(value, list) else [value]:
            el = _el(page, q)
            before = picked(el) or []
            why = _prompt(page, el, str(v))
            if why:
                return why
            for new in picked(el) or []:
                if new not in before:
                    note(new, str(v).split(" > ")[-1])
        return None
    if not isinstance(value, str):
        return "the answer must be text"
    if kind == "date":  # "MM/YYYY" or "MM/DD/YYYY", in the order the boxes show
        parts = value.split("/")
        if len(parts) != len(q["options"]):
            return f"the date needs {'/'.join(q['options'])}"
        for i, part in enumerate(parts):
            _el(page, q, i).focus()  # these boxes ignore clicks and fill()
            page.keyboard.type(part)
        return None
    el = _el(page, q)
    if kind == "select":
        i = match(q["options"], value)
        if i is None:
            return f"no option {value!r} in {q['options'][:12]}"
        note(q["options"][i], value)
        el.select_option(label=q["options"][i])
    elif kind in ("listbox", "select2"):
        el.click()
        search = page.locator(".select2-container--open .select2-search__field:visible")
        words = value.split() if kind == "select2" and search.count() else []
        for n in range(len(words), 0, -1):  # it searches for the exact text: "University of X Y" does not find "University of X - Y"
            search.first.fill("")
            search.first.press_sequentially(" ".join(words[:n]), delay=30)
            for _ in range(4):  # the old list stays until the search is back
                page.wait_for_timeout(700)
                opts = visible_options(page)
                if match(opts, value) is not None:
                    break
            if match(opts, value) is not None:
                break
        for _ in range(0 if words else 8):  # a slow page opens its list late
            page.wait_for_timeout(700)
            opts = visible_options(page)
            if opts:
                break
            if el.get_attribute("aria-expanded") != "true":  # the click only shut a list that was open
                el.click()
        i = match(opts, value)
        if i is None:
            page.keyboard.press("Escape")
            return f"no option {value!r} in {opts[:12]}"
        note(opts[i], value)
        page.locator(OPTION).nth(i).click()
    elif kind == "combobox":
        el.click()
        page.wait_for_timeout(400)
        opts, i = visible_options(page), None
        if opts:
            i = match(opts, value)
        words = value.split()
        for n in range(len(words), 0, -1) if i is None else ():  # search lists may only match fewer words
            typed = " ".join(words[:n])
            el.fill(typed[:-1])
            el.press_sequentially(typed[-1])  # SuccessFactors filters its long lists on a key press only
            page.wait_for_timeout(1500)
            opts = visible_options(page)
            i = match(opts, value)
            if i is not None:
                break
        if i is None:
            if not opts:  # a list that shows nothing until typed in: one common letter each shows what there is
                for letter in "eaio":
                    el.fill(letter)
                    page.wait_for_timeout(1000)
                    opts += [o for o in visible_options(page) if o not in opts]
            el.fill("")
            page.keyboard.press("Escape")
            return f"no option {value!r} in {opts[:15]}"
        note(opts[i], value)
        page.locator(OPTION).nth(i).click()
    elif q["options"]:  # a calendar box drops anything but a full date
        if not re.fullmatch(re.sub("[YMD]", r"\\d", q["options"][0]), value):
            return f"the date needs {q['options'][0]}"
        el.fill(value)
        if el.evaluate("e => e.matches('.ui5-input-inner')"):  # SuccessFactors: Escape takes the date out again
            el.press("Tab")
        else:
            page.keyboard.press("Escape")
            el.evaluate("e => e.blur()")
    else:
        el.fill(value)
    return None


def exactly(options, value):
    """Index of the option that is value itself, or value with a note in brackets: C++ (Programming Language)."""
    return next((i for i, o in enumerate(options)
                 if value.strip().casefold() in (o.strip().casefold(), re.sub(r"\s*\([^)]*\)$", "", o.strip()).casefold())), None)


def picked(el):
    """What a Workday search box holds, or None when el is not in one."""
    return el.evaluate("""e => { const b = e.closest('[data-automation-id="multiSelectContainer"]');
        return b && [...b.querySelectorAll('[data-automation-id="selectedItem"]')].map(x => x.innerText.trim()); }""")


def _prompt(page, el, value, same=match):
    """Workday's search box. "A > B" picks A, then B in the list it opens. The only place Enter is pressed.
    A search with one hit is picked by the page itself; it is taken out again unless same() accepts it.
    Picking a heading chooses nothing, so the box is checked at the end."""
    before = picked(el) or []
    el.click()
    page.wait_for_timeout(1200)
    for part in value.split(" > "):
        i = same(visible_options(page), part)
        if i is None:
            el.fill(part)
            el.press("Enter")
            page.wait_for_timeout(2500)
            new = [x for x in picked(el) or [] if x not in before]
            if new:
                page.keyboard.press("Escape")
                if same(new, part) is not None:
                    return None
                page.locator('[data-automation-id="selectedItem"]', has_text=new[0]).locator('[data-automation-id="DELETE_charm"]').last.click()
                return f"no option {part!r}; the search only gave {new[0]!r}"
            i = same(visible_options(page), part)
        if i is None:
            seen = visible_options(page)[:12]
            el.fill("")
            page.keyboard.press("Escape")
            return f"no option {part!r} in {seen}"
        page.locator(OPTION).nth(i).click()
        page.wait_for_timeout(1500)
    under = visible_options(page)[:20]
    page.keyboard.press("Escape")
    if picked(el) == []:
        return f"{value!r} is a heading; answer {value + ' > <one of these>'!r}: {under}" if under else "the choice did not stick"
    return None


@contextmanager
def _no_submit(page):
    """While filling, the page itself drops any submit event, so a stray key or script cannot send the form."""
    page.evaluate("""() => { window.__aa = e => { e.preventDefault(); e.stopImmediatePropagation(); };
                             window.addEventListener('submit', window.__aa, true); }""")
    try:
        yield
    finally:
        try:
            page.evaluate("() => window.removeEventListener('submit', window.__aa, true)")
        except Exception:  # the click opened a new page, which never had the listener
            pass


def _plain(key):
    return re.sub(r" \(\d+\)$", "", key)


def _file(q, files):
    return files.get(_plain(q["key"]))


def _attach(page, box, path):
    card = page.locator("a#methodButton--file")  # Avature shows its Continue button only after this opened the file box
    if card.count() and card.is_visible() and not box.is_visible():
        with page.expect_file_chooser() as chooser:
            card.click()
        chooser.value.set_files(path)
    elif box.evaluate("e => e.matches('.attachWrapper')"):
        box.locator("[id$=_attachIcon]").click()
        page.locator("input.fileUpload[id$=_file]").last.set_input_files(path)
        page.wait_for_timeout(3000)
    else:
        box.set_input_files(path)


def _filled(q, files):
    """An upload counts only when it holds our file for that box: hints and the next box also show file names."""
    if q["kind"] != "file" or not files:
        return bool(q["value"])
    mine = _file(q, files)
    return q["value"] == os.path.basename(mine) if mine else bool(q["value"]) and q["value"] not in map(os.path.basename, files.values())


# Required controls read() cannot name, and required groups or boxes it cannot judge. Run after READ.
UNSEEN = r"""() => {
  const deep = (sel, root = document, out = []) => {
    for (const e of root.querySelectorAll('*')) { if (e.matches(sel)) out.push(e); if (e.shadowRoot) deep(sel, e.shadowRoot, out); }
    return out;
  };
  const shown = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
                       return e.getClientRects().length && r.width > 2 && r.height > 2 && s.visibility === 'visible' && +s.opacity > 0.05 && !e.closest('[aria-hidden=true]'); };
  const T = e => ((e && e.innerText) || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const name = e => T(e.labels && e.labels[0]) || e.getAttribute('aria-label') || e.placeholder || T(e.closest('fieldset, label')) || e.name || e.id || e.tagName;
  const must = e => e.required || e.getAttribute('aria-required') === 'true';
  const out = [];
  for (const e of deep('input, textarea, select')) {
    if (e.disabled || !must(e) || ['hidden', 'submit', 'button', 'image', 'reset', 'radio'].includes(e.type) || /captcha/i.test(e.name + e.id)) continue;
    if (e.type === 'checkbox') {  // each consent must be ticked; in a "choose any" group read() already wants one
      if (e.required && !e.checked && /agree|consent|acknowledg|certif|confirm|accept|have read/i.test(name(e)) && (shown(e) || (e.labels && e.labels[0] && shown(e.labels[0])))) out.push(name(e));
      continue;
    }
    if (!e.dataset.aa && !e.value && shown(e)) out.push(name(e));
  }
  for (const g of deep('[role=radiogroup], [role=group]')) {
    if (g.getAttribute('aria-required') === 'true' && shown(g) && g.querySelector('input[type=radio], input[type=checkbox], [role=radio], [role=checkbox]') && !g.querySelector('input:checked, [aria-checked=true], [aria-pressed=true]'))
      out.push(g.getAttribute('aria-label') || T(document.getElementById(g.getAttribute('aria-labelledby'))) || T(g));
  }
  return [...new Set(out)];
}"""


def missing(page, files=None):
    """Names of the required questions still open, including ones read() cannot fill."""
    out = [q["key"] for q in read(page) if q["required"] and not _filled(q, files or {})]
    return out + [n for n in page.evaluate(UNSEEN) if not any(n.startswith(k) or k.startswith(n.rstrip("* ")) for k in out)]


def fill(page, answers, files=None):
    """answers: {key: text, or a list for checkboxes}; files: {"Resume": path, "Cover Letter": path}.
    Reads the page again after each pass, because an answer can reveal new questions or be lost when the page redraws."""
    files = files or {}
    tries, failed, chose = {}, {}, {}

    def wanted(q):
        key = q["key"]
        if q["kind"] == "file":
            return _file(q, files) and not _filled(q, files) and key not in tries
        return key in answers and key not in failed and (key not in tries or (tries[key] < 2 and q["required"] and not q["value"]))
    with _no_submit(page):
        first, before = None, {q["key"]: q["value"] for q in page.evaluate(READ)}
        for _ in range(PASSES):
            fields = page.evaluate(READ)
            count = Counter(_plain(q["key"]) for q in fields)
            first = first or count
            for q in fields:  # "If yes, explain" shown for a second question renumbers the keys
                k = _plain(q["key"])
                if q["key"] in answers and first[k] and count[k] != first[k]:
                    failed.setdefault(q["key"], "another question with this label appeared; read the fields and answer them again")
            todo = [q for q in fields if wanted(q)]
            if not todo:
                break
            for q in todo:
                tries[q["key"]] = tries.get(q["key"], 0) + 1
                try:
                    if q["kind"] == "file":
                        _attach(page, _el(page, q), _file(q, files))
                        page.wait_for_timeout(2500)
                        why = None
                    else:
                        why = _answer(page, q, answers[q["key"]], chose)
                except Exception as e:
                    why = str(e).splitlines()[0]
                    if q["kind"] == "combobox":  # typed text with nothing picked would look like an answer
                        _el(page, q).evaluate("e => { e.value = ''; }")
                if why:
                    failed[q["key"]] = why
            page.wait_for_timeout(500)
        after = page.evaluate(READ)  # what the page shows, not what was tried
        left = [q for q in after if q["required"] and not _filled(q, files)]
        for q in after:  # Ashby sets the month itself once a year is picked
            if q["value"] and q["kind"] != "file" and q["key"] not in tries and q["value"] != before.get(q["key"]):
                chose[q["key"]] = q["value"] + " (set by the page)"
        for k in answers.keys() - {q["key"] for q in after}:  # never silent: what cannot be read back is missing from the review too
            failed.setdefault(k, "the page does not show this question" + (" any more" if k in tries else ""))
    empty = {q["key"] for q in left}
    return {"filled": sorted(k for k in tries if k not in failed and k not in empty), "failed": failed, "chose": chose,
            "missing": [{k: q[k] for k in ("key", "kind", "options")} for q in left]}


# "Apply" also sends some small forms: true when the button has questions in its own form, or the page's body has two or more
IN_FORM = r"""b => {
  const ask = root => [...root.querySelectorAll('input, select, textarea')].filter(e => e.getClientRects().length && !e.closest('header, footer, nav')
    && !['hidden', 'submit', 'button', 'image', 'reset', 'search'].includes(e.type)).length;
  return (b.form ? ask(b.form) > 0 : false) || ask(document) > 1;
}"""


def label_of(locator):
    text = locator.evaluate(f"e => ({TEXT})(e) || e.value || e.getAttribute('aria-label') || ''")
    return " ".join("".join(" " if unicodedata.category(c) == "Co" else c for c in text).split()).strip(" »›→").casefold()  # Co: icon font glyphs


def bare(label):
    return label.replace("’", "'").rstrip(" .?!")


def has_form(page):
    return any(q["kind"] in ("text", "textarea", "file") for q in page.evaluate(READ))


# Workday's pop-up sign-in calls its button Submit. True only in a box that asks for a password and for nothing but the account.
SIGN_IN = """e => { const f = e.closest('form, [role=dialog]');
  if (!f || !f.querySelector('input[type=password]')) return false;
  return [...f.querySelectorAll('input, textarea, select, [role=combobox], [role=radio], [contenteditable=true]')].every(i =>
    ['hidden', 'password', 'email'].includes(i.type) || ['email', 'beecatcher'].includes(i.dataset.automationId)); }"""


# SuccessFactors: its privacy statement and the yes in that box, only where the button makes an account and sends no application
PRIVACY = """e => !!document.querySelector('#fbclc_createAccountButton') && !document.querySelector('#fbqa_apply')
  && (e.id === 'dataPrivacyId' || /^(i )?(accept|acknowledge|agree|continue)$/i.test((e.innerText || '').trim()) && !!e.closest('[role=dialog]'))"""


# the same statement, not accepted yet: it is a link, so nothing marks it as required
UNREAD = "() => { const a = document.querySelector('#dataPrivacyId'), v = document.querySelector('#fbclc_dpcsId'); return !!a && !!v && a.getClientRects().length > 0 && !v.value; }"


# SuccessFactors job page: the link that opens the application, or the button and its menu entry. Its search boxes make has_form() say yes there
JOB_LINK = r"""e => { const apply = '[href^="/talentcommunity/apply/"]';
  return e.matches('a' + apply + ', button' + apply) || e.matches('a.applyOption') && !!document.querySelector('button' + apply); }"""


def _at(page, hosts):
    host = urlparse(page.url).hostname or ""
    return any(host == h or host.endswith(f".{h}") for h in hosts)


def opens_form(page):
    """Does Apply open a form or a sign-in here, and surely send nothing?"""
    return _at(page, APPLY_OPENS) or _at(page, SIGNED_OUT) and page.get_by_role("button", name=re.compile(r"^\s*(sign|log) ?in\s*$", re.I)).filter(visible=True).count() > 0


def wants_account(page):
    """A sign-in or sign-up page: it asks for a password. One that takes a file too is the application itself."""
    return page.locator("input[type=password]:visible").count() > 0 and not page.locator(FILES).count()


# Tags the box, or the row of one-letter boxes, for a code the site has mailed. Returns how many there are
CODE = r"""() => {
  const deep = (sel, root = document) => [...root.querySelectorAll('*')].flatMap(e => [...(e.matches(sel) ? [e] : []), ...(e.shadowRoot ? deep(sel, e.shadowRoot) : [])]);
  deep('[data-aa-code]').forEach(e => e.removeAttribute('data-aa-code'));
  const seen = deep('input').filter(e => ['text', 'tel', 'number', 'password'].includes(e.type) && e.getClientRects().length && !e.disabled && !e.readOnly);
  const said = e => [e.labels && e.labels[0] && e.labels[0].innerText, e.getAttribute('aria-label'), e.placeholder, e.name, e.id].join(' ');
  const row = seen.filter(e => e.maxLength === 1), one = seen.filter(e => e.autocomplete === 'one-time-code' || /(verif|secur|confirm|one.?time|access|activat)\w*.{0,8}code|passcode|\botp|enter.{0,12} code/i.test(said(e)) && !/zip|post|country|area|promo|referr|coupon|invit/i.test(said(e)));
  const hit = row.length > 3 && row.length < 9 ? row : one.length === 1 ? one : [];
  hit.forEach(e => e.setAttribute('data-aa-code', ''));
  return hit.length;
}"""


def press(page, locator):
    """The only way this project clicks a button or link while filling. A Submit button is never on the allowed list."""
    label = label_of(locator)
    if label in OPENERS and opens_form(page) and not has_form(page) and not locator.evaluate(IN_FORM):
        with _no_submit(page):
            locator.click()
            page.wait_for_timeout(500)
    elif (label in ALLOWED or label == "submit" and locator.evaluate(SIGN_IN) or locator.evaluate(PRIVACY) or label == "apply now" and locator.evaluate(JOB_LINK)
          or bare(label) in ACCOUNT and wants_account(page) or label in CONFIRM and page.evaluate(CODE)):
        try:
            locator.click(timeout=8000)
        except TimeoutError as e:  # some sites' styling covers their own button, so nothing was clicked: use the keyboard
            if "intercepts pointer events" not in str(e):
                raise
            locator.press("Enter")
    else:
        raise Refused(f"not an allowed button: {label!r}")


NOT_UP = re.compile(r"^(?!.*\bif\b).*(?:failed to upload|upload(?:ing)? (?:has )?failed|error uploading|could ?(?:n.t|not) (?:be )?upload).*$", re.I | re.M)  # "If your file failed to upload, write to us" is only advice


def trouble(page):
    """What the site says when something went wrong: in a box over the page, or anywhere that a file did not go up. A cookie box is none."""
    boxes = page.locator("dialog[open], [role=dialog], [role=alertdialog]").evaluate_all(  # its own size can be 0, with the content fixed over the page
        "els => els.filter(e => e.checkVisibility({visibilityProperty: true, opacityProperty: true})).map(e => e.innerText)")
    said = [t for t in boxes if re.search(r"cannot|can.t\b|could ?n.t|could not|unable|fail|error|try again|too large", t, re.I) and "cookie" not in t.lower()]
    said += NOT_UP.findall(page.evaluate("document.body ? document.body.innerText : ''"))
    return " ".join(said[0].split())[:200] if said else None


SUBMIT = ("submit application", "submit my application", "submit your application", "send application", "send my application", "submit", "send", "apply", "apply now")
# a widget the user must solve. The invisible kinds have a frame too, off the page or marked as such
CAPTCHA = r"""() => [...document.querySelectorAll('iframe')].some(f => { const r = f.getBoundingClientRect(), s = getComputedStyle(f);
  return /captcha|turnstile|arkose/i.test(f.src + ' ' + f.title) && !/invisible/i.test(f.src) && s.visibility === 'visible' && +s.opacity > 0 && r.width > 100 && r.height > 50 && r.right > 0 && r.bottom + scrollY > 0; })"""
ERRORS = """() => [...new Set([...document.querySelectorAll('[role=alert], [class*=error i]:not(input):not(select):not(textarea), [data-automation-id=errorMessage]')]
  .filter(e => e.getClientRects().length).map(e => e.innerText.trim()).filter(t => t && t.length < 200))].slice(0, 8)"""


def submit_button(page):
    """The one button that sends this application, or None when that is not clear."""
    found = [(b, label_of(b)) for b in page.get_by_role("button").all() if b.is_visible() and b.is_enabled()]
    for group in (SUBMIT[:5], SUBMIT[5:7], SUBMIT[7:]):
        hits = [b for b, label in found if label in group]
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None


def greyed(page):
    """The button that sends the form is there but cannot be pressed: the site still misses something, marked as required or not."""
    found = [b for b in page.get_by_role("button").all() if b.is_visible() and label_of(b) in SUBMIT]
    return bool(found) and not any(b.is_enabled() for b in found)


def submit(page, button):
    """Send the application. Only apply.submit() may call this."""
    try:
        button.click(timeout=8000)
    except TimeoutError as e:
        if "intercepts pointer events" not in str(e):
            raise
        button.press("Enter")


def _apply_url(url):
    url = url.split("#")[0].rstrip("/")
    if "jobs.lever.co/" in url and not url.endswith("/apply"):
        return url + "/apply"
    if "jobs.ashbyhq.com/" in url and not url.split("?")[0].endswith("/application"):
        return url.split("?")[0] + "/application"
    return url


def open_form(page, url):
    """Go to the application form behind a posting URL. Returns True when a form is showing."""
    page.goto(_apply_url(url), wait_until="domcontentloaded")
    _settle(page, [])
    for name in ("Accept all", "Accept All Cookies", "Accept cookies", "Reject all"):
        b = page.get_by_role("button", name=name, exact=True)
        if b.count() and b.first.is_visible():
            press(page, b.first)
            page.wait_for_timeout(500)
            break
    if not has_form(page) and not any(h in page.url for h in ATS_HOSTS):
        frame = next((f.url for f in page.frames if any(h in f.url for h in ATS_HOSTS)), None)
        if frame:  # the form is embedded: open it on its own, so it can be read
            page.goto(frame, wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
    pressed = []
    for _ in range(2):  # Dayforce asks "with or without an account" after Apply
        b = _opener(page, pressed)
        if b is None:
            break
        pressed.append(_role(b))
        href = b.evaluate("e => /^(#|javascript:|$)/.test(e.getAttribute('href') || '') ? '' : e.href")
        if b.evaluate(JOB_LINK):  # opened by its address it leads to the front page
            press(page, b)
        elif boards.HANDSHAKE.search(href):
            return False
        elif href.startswith("https://"):
            page.goto(href, wait_until="domcontentloaded")  # a click could open another tab
        elif opens_form(page):
            press(page, b)
        else:
            return False
        _settle(page, pressed)
    return has_form(page)


def _settle(page, pressed):
    """Give a slow page up to 13 seconds to show a form, a sign-in or a way to apply."""
    page.wait_for_timeout(4000)
    for _ in range(3):
        with suppress(Error):  # the next page is just coming in
            if has_form(page) or wants_account(page) or _opener(page, pressed):
                return
        page.wait_for_timeout(3000)


def _role(b):
    return b.evaluate("e => e.getAttribute('role') || e.tagName"), label_of(b)


def _opener(page, pressed):
    """The button or link that opens the application, when the page shows no form yet."""
    found = [b for role in ("menuitem", "button", "link") for b in page.get_by_role(role, name=re.compile(r"^\s*(apply\b|i['’]m interested)", re.I)).all()
             if b.is_visible() and label_of(b) in OPENERS and _role(b) not in pressed]
    sure = [b for b in found if b.evaluate(JOB_LINK)] or ([] if has_form(page) or wants_account(page) else found)
    return sure[0] if sure else None
