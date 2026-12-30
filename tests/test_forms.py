from pathlib import Path

import pytest

from autoapply import forms

PAGES = (Path(__file__).parent / "pages").as_uri()
SITE = "https://careers.acme.test"


@pytest.fixture
def form(browser):
    page = browser.new_page()
    page.goto(f"{PAGES}/form.html")
    yield page
    page.close()


def test_read_skips_hidden_unlabelled_and_trap_fields(form):
    got = {q["key"]: q for q in forms.read(form)}
    assert set(got) == {"First Name", "Country", "Need a visa?", "Hispanic or Latino?", "Seasons", "I have read the terms",
                        "Work in person?", "School", "Resume", "Why us?"}
    assert got["First Name"]["required"] and not got["Seasons"]["required"] and got["I have read the terms"]["required"]
    assert got["Need a visa?"]["options"] == ["Yes", "No"] and got["Resume"]["kind"] == "file"


def test_fill_answers_revealed_questions_and_reports_missing(form, tmp_path):
    pdf = tmp_path / "r.pdf"
    pdf.write_text("x")
    got = forms.fill(form, {"First Name": "Jordan", "Country": "United States", "Need a visa?": "No", "Hispanic or Latino?": "No",
                            "Race": "White", "Seasons": ["Summer 2027"], "I have read the terms": True, "Work in person?": "Yes",
                            "School": "State University of Lakeside North", "Hidden": "x", "Website": "x"}, {"Resume": str(pdf)})
    assert got["failed"] == dict.fromkeys(("Hidden", "Website"), "the page does not show this question")
    assert set(got["filled"]) == {"First Name", "Country", "Need a visa?", "Hispanic or Latino?", "Race", "Seasons",
                                  "I have read the terms", "Work in person?", "School", "Resume"}
    assert [m["key"] for m in got["missing"]] == ["Why us?"]
    assert got["chose"] == {"School": "State University of Lakeside - North"}
    vals = {q["key"]: q["value"] for q in forms.read(form)}
    assert vals["Race"] == "White" and vals["School"].startswith("State University") and vals["Seasons"] == "Summer 2027"
    assert form.evaluate("[nolabel.value, hid.value, off.value, trap.value]") == ["", "", "", ""]


def test_a_picked_list_answer_can_be_read_and_changed(form):
    """React lists make their box see-through once something is picked. Greenhouse asks the legal questions in them."""
    for name in ("Univ of A", "State University of Lakeside - North"):
        assert forms.fill(form, {"School": name})["failed"] == {}
        assert {q["key"]: q["value"] for q in forms.read(form)}["School"] == name


def test_an_answer_that_cannot_be_read_back_is_reported(browser):
    page = browser.new_page()
    page.set_content("<label>Team <input oninput='this.parentElement.remove()'></label>")
    got = forms.fill(page, {"Team": "Robots"})
    assert got["filled"] == [] and got["failed"] == {"Team": "the page does not show this question any more"}


LEVER = """<li class=application-question><label><div class=application-label>Current location<span>✱</span></div>
    <input class=location-input id=place required><input type=hidden id=selected-location>
    <div id=drop style="display:none"><p id=none>No location found</p><div id=found></div></div></label></li>
  <li class=application-question><div class=application-label>College you attend:<span>✱</span></div>
    <span class=select2-selection role=combobox aria-labelledby=u tabindex=0 onclick="list.hidden=false"><span id=u><span class=select2-selection__placeholder>Select a university</span></span></span>
    <div id=list class=select2-container--open hidden><p class=select2-results__option aria-selected=false>Lakeside University</p></div></li>
  <label>Email <input></label>
  <script>
    const box = document.getElementById('place'), picked = document.getElementById('selected-location');
    box.oninput = () => { drop.style.display = 'block'; };
    box.onkeydown = () => setTimeout(() => { found.innerHTML = /^lakeside, o/i.test(box.value) ? '<div class=dropdown-location>Lakeside, OH, USA</div>' : ''; none.hidden = !!found.innerHTML; }, 100);
    box.onblur = () => { if (drop.style.display !== 'none') { drop.style.display = 'none'; found.innerHTML = box.value = picked.value = ''; } };
    found.onmousedown = e => { drop.style.display = 'none'; box.value = e.target.textContent; picked.value = '{}'; found.innerHTML = ''; };
    list.onclick = e => { u.textContent = e.target.textContent; list.hidden = true; };
  </script>"""


def test_lever_place_and_college(browser):
    page = browser.new_page()
    page.set_content(LEVER)
    assert [(q["key"], q["kind"], q["required"]) for q in forms.read(page)] == [("Current location", "combobox", True), ("College you attend:", "select2", True), ("Email", "text", False)]
    page.fill("#place", "Lakeside, Ohio")  # typed, but not picked: Lever empties it when the user moves on
    assert "Current location" in forms.missing(page)
    got = forms.fill(page, {"Current location": "Lakeside, Ohio", "College you attend:": "Lakeside University", "Email": "x"})
    assert got["failed"] == {} and got["missing"] == [] and got["chose"] == {"Current location": "Lakeside, OH, USA"}
    assert [q["value"] for q in forms.read(page)] == ["Lakeside, OH, USA", "Lakeside University", "x"]
    assert "Current location" in forms.fill(page, {"Current location": "Nowhere"})["failed"] and forms.missing(page) == ["Current location"]


def test_wrong_option_is_reported_not_guessed(form):
    got = forms.fill(form, {"Country": "France", "School": "MIT"})
    assert set(got["failed"]) == {"Country", "School"}


@pytest.mark.parametrize("el", ["#sub", "#blank", "#ap"])
def test_press_refuses_on_a_form(form, el):
    with pytest.raises(forms.Refused):
        forms.press(form, form.locator(el))
    assert form.evaluate("window.sent || 0") == 0


def test_press_allows_add_another(form):
    forms.press(form, form.locator("#add"))


def test_submit_events_are_dropped_only_while_filling(form):
    with forms._no_submit(form):
        form.evaluate("f.requestSubmit(sub)")
        assert form.evaluate("window.sent || 0") == 0
    form.evaluate("terms = document.getElementById('t'); terms.required = false; f.requestSubmit(sub)")
    assert form.evaluate("window.sent") == 1


def test_posting_page_opens_the_form_but_never_submits(page):
    page.route(f"{SITE}/**", lambda r: r.fulfill(path=Path(__file__).parent / "pages" / r.request.url.rsplit("/", 1)[1]))
    page.goto(f"{SITE}/posting.html")
    for el in ("#sub", "#fin", "#blank"):
        with pytest.raises(forms.Refused):
            forms.press(page, page.locator(el))
    forms.press(page, page.locator("#next"))
    assert forms.open_form(page, f"{SITE}/posting.html") is True
    assert page.url.endswith("form.html")


@pytest.mark.parametrize("site, pressed", [("https://acme.icims.com", True), ("https://ats.rippling.com", True), (SITE, False), ("https://icims.com.evil.test", False)])
def test_apply_is_pressed_only_where_it_opens_a_form(page, site, pressed):
    """Elsewhere one press may send a stored profile."""
    page.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<h1>Intern</h1><button onclick=\"document.body.innerHTML='<label>Name<input></label>'\">Apply now</button>"))
    assert forms.open_form(page, f"{site}/jobs/1") is pressed and page.locator("button").count() == (not pressed)
    if not pressed:
        with pytest.raises(forms.Refused):
            forms.press(page, page.locator("button"))


@pytest.mark.parametrize("says, found", [("Sam_Resume.pdf failed to upload", True), ("We couldn’t upload your file.", True), ("If your file failed to upload, write to us.", False), ("Files over 5 MB cannot be uploaded.", False)])
def test_a_file_that_did_not_go_up_is_noticed(page, says, found):
    page.set_content(f"<form><input type=file></form><div style='position:fixed'><p>{says}</p></div><p>Thank you</p>")
    assert forms.trouble(page) == (says if found else None)


def test_match_prefers_whole_words():
    assert forms.match(["Male", "Female"], "male") == 0
    assert forms.match(["Female", "Male (he)"], "Male") == 1
    assert forms.match(["No", "None of these"], "No") == 0
    assert forms.match(["Not applicable"], "No") is None
    assert forms.match(["State University of Lakeside - North"], "State University of Lakeside North") == 0


@pytest.mark.parametrize("options, value, want", [
    (["Portland, ME, US", "Portland, OR, US"], "Portland, OR", 1), (["Lakeside, Florida, United States", "Lakeside, Ohio, United States"], "Lakeside, OH", 1),
    (["Lakeside, FL, US", "Lakeside, OH, US"], "Lakeside, Ohio", 1), (["Charleston, SC, US", "Charleston, WV, US"], "Charleston, West Virginia", 1),
    (["Springfield, IL, US", "Springfield, OR, US"], "Springfield, IN", None), (["Springfield, Vermont, United States", "Springfield, Illinois, United States"], "Springfield, MO", None),
    (["Lakeside"], "Lakeside, OH", None)])
def test_a_town_in_another_state_is_no_match(options, value, want):
    assert forms.match(options, value) == want


def test_web_components_and_class_only_required_marks(browser, tmp_path):
    page = browser.new_page()
    page.goto(f"{PAGES}/shadow.html")
    assert [(q["key"], q["kind"], q["required"]) for q in forms.read(page)] == [
        ("First name", "text", True), ("Resume", "file", False), ("Can you relocate?", "buttons", True)]
    pdf = tmp_path / "r.pdf"
    pdf.write_text("x")
    got = forms.fill(page, {"First name": "Jordan", "Can you relocate?": "Yes"}, {"Resume": str(pdf)})
    assert got == {"filled": ["Can you relocate?", "First name", "Resume"], "failed": {}, "chose": {}, "missing": []}
    assert page.evaluate("[n.shadowRoot.getElementById('f').value, d1.shadowRoot.getElementById('u').files.length]") == ["Jordan", 0]


def test_lost_answers_are_retried_and_files_are_attached_once(browser, tmp_path):
    page = browser.new_page()
    page.set_content("""<label for=a>Name *</label><input id=a>
      <fieldset><legend>Disability *</legend><label><input type=checkbox id=no>No</label></fieldset>
      <div><label for=r>Resume</label><input type=file id=r onchange="ups=(window.ups||0)+1;out.textContent=this.files[0].name;this.value=''"><p id=out></p></div>
      <script>let n=0;no.onchange=()=>{if(!n++)setTimeout(()=>no.checked=false,50)}</script>""")
    pdf = tmp_path / "Jordan_Resume.pdf"
    pdf.write_text("x")
    for _ in range(2):
        got = forms.fill(page, {"Name": "G", "Disability": ["No"]}, {"Resume": str(pdf)})
        assert got["missing"] == [] and "Disability" in got["filled"]
    assert page.evaluate("[no.checked, window.ups]") == [True, 1]


@pytest.mark.parametrize("html", [
    "<form><input placeholder='Your name'><button>Apply</button></form>",
    "<form><select><option>CA</select><button>Apply now</button></form>",
    "<input placeholder=Name><input type=checkbox><button onclick='sent=1'>Apply</button>"])
def test_apply_button_of_a_form_is_never_pressed(browser, html):
    page = browser.new_page()
    page.set_content(html + "<script>sent=0;addEventListener('submit',e=>{sent=1;e.preventDefault()})</script>")
    with pytest.raises(forms.Refused):
        forms.press(page, page.get_by_role("button").first)
    assert page.evaluate("sent") == 0


@pytest.mark.parametrize("html, name", [
    ("<input required placeholder='Your city'>", "Your city"),
    ("<label>Password<input type=password required></label>", "Password"),
    ("<div role=radiogroup aria-required=true><label><input type=radio name=v>No</label></div>", "No"),
    ("<div role=radiogroup aria-required=true aria-label='Need a visa?'><div role=radio aria-checked=false>No</div></div>", "Need a visa?"),
    ("<fieldset><legend>Terms</legend><label><input type=checkbox required checked>I agree to A</label><label><input type=checkbox required>I agree to B</label></fieldset>", "I agree to B"),
    ("<div><label for=c>Cover letter *</label><input type=file id=c><p>Upload (.pdf, .docx)</p></div>", "Cover Letter"),
    ("<div><label for=c>Total 0 file selected Résumé *</label><input type=file id=c></div>", "Resume"),
    ("<div><label for=c>Cover letter *</label><input type=file id=c><p>Jordan_Resume.pdf</p></div>", "Cover Letter")])
def test_missing_names_required_questions_the_filler_cannot_answer(browser, html, name):
    page = browser.new_page()
    page.set_content("<label>Name<input value=G></label>" + html)
    assert forms.missing(page, {"Resume": "/x/Jordan_Resume.pdf"}) == [name]


def test_lists_and_choices_drawn_without_form_elements_are_filled(page):
    page.set_content("""<span id=l>Gender</span><div role=combobox aria-haspopup=listbox aria-labelledby="l c" id=c onclick="o.hidden=false"><p>Select an option</p></div>
      <ul id=o role=listbox hidden><li role=option onclick="c.innerText=innerText;o.hidden=true">Male</li><li role=option onclick="c.innerText=innerText;o.hidden=true">Choose not to disclose</li></ul>
      <section><p>Are you authorized to work?</p><i>Not with an F-1 visa.</i><div><div role=radiogroup><div role=radio onclick="setAttribute('aria-checked','true')">Yes</div><div role=radio onclick="setAttribute('aria-checked','true')">No</div></div></div></section>""")
    ask = "Are you authorized to work? Not with an F-1 visa."  # never just "Yes": then nobody sees that it is a legal question
    assert [(q["key"], q["kind"], q["value"]) for q in forms.read(page)] == [("Gender", "listbox", ""), (ask, "buttons", "")]
    forms.fill(page, {"Gender": "Choose not to disclose", ask: "No"})
    assert [q["value"] for q in forms.read(page)] == ["Choose not to disclose", "No"]


def test_a_question_is_named_by_the_text_above_it_when_nothing_else_does(page):
    choices = lambda name: "".join(f"<li><label><input type=radio name={name} required><span>{x}</span></label></li>" for x in ("Yes", "No"))
    page.set_content(f"""<form><ul class=questions><li class=question><h3>Will you need a visa?<span>*</span></h3><ul>{choices("a")}</ul></li><li class=question><h3>Can you come to the office?</h3><ul>{choices("b")}</ul></li></ul>
      <div><p>Why us?</p><p>Two lines are enough.</p><div><textarea required></textarea>0/300</div></div>
      <h3>Full Name</h3><input required placeholder="Full Name"><input tabindex=-1>
      <div><p>Your term</p><input role=combobox aria-label="Select..."></div><div><p>Leave me</p><input></div></form>""")
    assert [(q["key"], q["options"], q["required"]) for q in forms.read(page)] == [
        ("Will you need a visa?", ["Yes", "No"], True), ("Can you come to the office?", ["Yes", "No"], True), ("Why us? Two lines are enough.", [], True), ("Full Name", [], True), ("Your term", [], False)]
    forms.fill(page, {"Will you need a visa?": "No", "Why us? Two lines are enough.": "Robots."})
    assert [q["value"] for q in forms.read(page)] == ["No", "", "Robots.", "", ""]


def test_choices_inside_a_web_component_do_not_stop_the_reading(page):
    page.set_content("""<label>Name<input></label><p>Will you need a visa?</p><x-ask></x-ask><script>customElements.define('x-ask', class extends HTMLElement { connectedCallback() {
      this.attachShadow({mode: 'open'}).innerHTML = '<label><input type=radio name=v>Yes</label><label><input type=radio name=v>No</label>'; } })</script>""")
    assert [q["key"] for q in forms.read(page)] == ["Name", "Will you need a visa?"]


def test_a_corrected_checkbox_answer_replaces_the_old_one(browser):
    page = browser.new_page()
    page.set_content("<fieldset><legend>Race</legend><label><input type=checkbox checked>Not Latino</label><label><input type=checkbox>Latino (any country)</label></fieldset>")
    forms.fill(page, {"Race": ["Latino (any country)"]})
    assert forms.read(page)[0]["value"] == "Latino (any country)"


def test_a_revealed_question_never_gets_another_questions_answer(browser):
    page = browser.new_page()
    page.set_content("""<label for=a>Q1</label><select id=a onchange="x.hidden=false"><option>Select<option>Yes</select>
      <div id=x hidden><label>If yes, explain *<input id=one></label></div>
      <label>If yes, explain *<input id=two></label>""")
    got = forms.fill(page, {"Q1": "Yes", "If yes, explain": "about Q2"})
    assert page.evaluate("[one.value, two.value]") == ["", "about Q2"]
    assert "read the fields" in got["failed"]["If yes, explain"] and [m["key"] for m in got["missing"]] == ["If yes, explain"]


def test_options_inside_web_components_have_text(browser):
    page = browser.new_page()
    page.set_content("""<x-item>Lakeside, OH, US</x-item><script>customElements.define('x-item', class extends HTMLElement {
      constructor(){super();this.attachShadow({mode:'open'}).innerHTML='<div role=option><x-text><slot></slot></x-text></div>'}})</script>""")
    assert forms.visible_options(page) == ["Lakeside, OH, US"]


def test_missing_ignores_greenhouse_helpers(browser):
    page = browser.new_page()
    page.set_content("""<div role=group aria-required=true aria-label=Resume><p>Jordan.pdf</p></div><input required aria-label=Country style="opacity:0">
      <fieldset><legend>Office *</legend><label><input type=checkbox required checked>Austin</label><label><input type=checkbox required>Remote</label></fieldset>""")
    assert forms.missing(page) == []


def test_what_the_page_sets_by_itself_is_reported(browser):
    page = browser.new_page()
    page.set_content("""<div class=fieldEntry><label>School dates *</label>
      <select id=m><option>Month...<option>September<option>December</select><select id=y onchange="m.value='December'"><option>Year...<option>2026</select></div>""")
    assert [q["key"] for q in forms.read(page)] == ["School dates Month", "School dates Year"]
    assert forms.fill(page, {"School dates Year": "2026"})["chose"] == {"School dates Month": "December (set by the page)"}


def test_calendar_boxes_want_a_full_date_and_two_radio_sets_are_two_questions(browser):
    page = browser.new_page()
    page.set_content("""<label>Graduation<input placeholder="Pick date..."></label><div class=fieldEntry><label>Phone</label>
      <label><input type=radio name=sms>Yes SMS</label><label><input type=radio name=wa>Yes WhatsApp</label></div>""")
    assert "MM/DD/YYYY" in forms.fill(page, {"Graduation": "05/2029"})["failed"]["Graduation"]
    assert [q["key"] for q in forms.read(page)] == ["Graduation", "Phone", "Phone (2)"]


def test_the_browsers_own_date_boxes_say_how_they_want_it(browser):
    page = browser.new_page()
    page.set_content("<label>Start <input type=date></label><label>Graduation <input type=month></label>")
    assert [q["options"] for q in forms.read(page)] == [["YYYY-MM-DD"], ["YYYY-MM"]]
    got = forms.fill(page, {"Start": "05/17/2027", "Graduation": "2028-05"})
    assert got["failed"] == {"Start": "the date needs YYYY-MM-DD"} and got["filled"] == ["Graduation"]
    assert forms.fill(page, {"Start": "2027-05-17"})["filled"] == ["Start"] and page.input_value("[type=date]") == "2027-05-17"


def test_next_button_inside_a_web_component_is_seen(browser):
    page = browser.new_page()
    page.set_content("""<x-b>Next</x-b><script>customElements.define('x-b', class extends HTMLElement {
      constructor(){super();this.attachShadow({mode:'open'}).innerHTML='<button><x-t><slot></slot></x-t></button>'}})</script>""")
    assert forms.label_of(page.get_by_role("button").first) == "next"


def test_smartrecruiters_questions_labelled_through_slots(browser):
    page = browser.new_page()
    page.set_content("""<x-text><span slot=l>Hours a week?</span></x-text>
      <spl-radio-group required><span slot=label-content>Allowed to work?</span>
        <b role=radio label=Yes aria-checked=false onclick="this.ariaChecked=true">Yes</b><b role=radio label=No aria-checked=false>No</b></spl-radio-group>
      <script>customElements.define('x-text', class extends HTMLElement {constructor(){super();
        this.attachShadow({mode:'open'}).innerHTML='<label for=i><i><slot name=l></slot></i><u> *</u></label><input id=i>'}})</script>""")
    assert [(q["key"], q["kind"], q["required"]) for q in forms.read(page)] == [("Hours a week?", "text", True), ("Allowed to work?", "buttons", True)]
    assert forms.fill(page, {"Allowed to work?": "Yes"})["filled"] == ["Allowed to work?"]


def test_submit_is_pressed_only_to_sign_in(browser):
    page = browser.new_page()
    page.set_content("""<div id=review><button id=final onclick="hit('final')">Submit</button></div>
      <div role=dialog><form onsubmit="return false"><input type=text data-automation-id=email><input type=password>
        <div role=button aria-label=Submit id=login style="height:9px" onclick="hit('login')"></div></form></div>
      <form onsubmit="return false"><input type=text name=first_name><input type=password><button id=join onclick="hit('join')">Submit</button></form>
      <form onsubmit="return false"><input type=password><input type=file><button id=cv onclick="hit('cv')">Submit</button></form>
      <script>window.hits = []; window.hit = x => hits.push(x)</script>""")
    forms.press(page, page.locator("#login"))
    for other in ("#final", "#join", "#cv"):
        with pytest.raises(forms.Refused):
            forms.press(page, page.locator(other))
    assert page.evaluate("hits") == ["login"]


def test_avature_lists_consent_and_resume_step(browser, tmp_path):
    page = browser.new_page()
    page.set_content("""<label id=c-label>Country<i aria-hidden=true> *</i><i aria-hidden=true>Select an option</i></label>
      <span class=select2-selection role=combobox aria-labelledby=c-label aria-required=true tabindex=0 onclick="list.hidden=false"><span class=select2-selection__placeholder>Select an option</span></span>
      <div id=list class=select2-container--open hidden><input class=select2-search__field>
        <li class=select2-results__option role=treeitem aria-selected=false>United Kingdom</li>
        <li class=select2-results__option role=treeitem aria-selected=false onclick="document.querySelector('.select2-selection').textContent=this.textContent; list.hidden=true">United States</li></div>
      <div role=radiogroup aria-labelledby=none><input type=hidden><div><input type=radio name=a id=a required><label for=a>I agree</label></div></div>
      <a id=methodButton--file onclick="resumeFile.click()">From Device</a>
      <fieldset id=up style="display:none"><label for=resumeFile>From Device *</label><input id=resumeFile type=file name=resumeFile onchange="up.style.display=''"><button>Continue</button></fieldset>
      <section>CV / Resume<p><label for=more>Additional document</label><input id=more type=file></p></section>""")
    pdf = tmp_path / "r.pdf"
    pdf.write_text("x")
    got = forms.fill(page, {"Country": "United States", "I agree": True}, {"Resume": str(pdf)})
    assert got["failed"] == {} and got["missing"] == [] and set(got["filled"]) == {"Country", "I agree", "Resume"}
    assert {q["key"]: q["value"] for q in forms.read(page)}["Country"] == "United States"
    assert page.get_by_role("button", name="Continue").is_visible()
    assert page.evaluate("more.files.length") == 0  # not a second copy of the resume


def test_successfactors_upload_dialog(browser, tmp_path):
    page = browser.new_page()
    page.set_content("""<div class=attachWrapper><span id=8:_ariaAttachLabel>Upload a Resume  Required</span>
        <div id=8:_attachDownloadLabel aria-hidden=true style="display:none"></div><span id=8:_attachIcon onclick="d.hidden=false">+</span></div>
      <div class=attachWrapper><span id=9:_ariaAttachLabel>Attach a Cover Letter</span><span id=9:_attachIcon>+</span></div>
      <div id=d hidden>Resume<input type=file class=fileUpload id=81:_file></div>
      <script>document.getElementById('81:_file').onchange = e => { const n = document.getElementById('8:_attachDownloadLabel');
        n.textContent = e.target.files[0].name + ' just now'; n.style.display = ''; }</script>""")
    pdf = tmp_path / "r.pdf"
    pdf.write_text("x")
    assert forms.missing(page) == ["Resume"]
    got = forms.fill(page, {}, {"Resume": str(pdf)})
    assert got["filled"] == ["Resume"] and got["missing"] == [] and forms.missing(page, {"Resume": str(pdf)}) == []


def test_successfactors_buttons(browser):
    page = browser.new_page()
    box = "<div role=dialog><button id=ok onclick=\"document.title='ok'\">Acknowledge</button></div>"
    page.set_content(box)
    with pytest.raises(forms.Refused):  # no account is being made here
        forms.press(page, page.locator("#ok"))
    page.set_content("<button id=fbclc_createAccountButton>Create Account</button><button id=fbqa_apply>Apply</button>" + box)
    with pytest.raises(forms.Refused):  # this page also sends the application
        forms.press(page, page.locator("#ok"))
    page.set_content("<button id=fbclc_createAccountButton>Create Account</button>" + box)
    forms.press(page, page.locator("#ok"))
    assert page.title() == "ok"
    page.set_content("<input aria-label=Search><input aria-label=Place><a id=job href='/talentcommunity/apply/12/?x'>Apply now »</a><a id=no href='/other'>Apply now »</a>"
                     "<div role=button id=rm><span>&#xe123;</span>Remove</div><script>onclick = e => { e.preventDefault(); document.title = e.target.id; }</script>")
    with pytest.raises(forms.Refused):
        forms.press(page, page.locator("#no"))
    for id in ("job", "rm"):
        forms.press(page, page.locator(f"#{id}"))
    assert page.title() == "rm"


def test_covered_button_gets_the_keyboard(browser):
    page = browser.new_page()
    page.set_content("""<div style="position:relative;width:200px"><button onclick="document.title += 'x'">Create Account</button>
        <span style="position:absolute;inset:0"></span></div>""")
    forms.press(page, page.locator("button"))
    assert page.title() == "x"


def test_successfactors_date_list_and_radio(browser):
    page = browser.new_page()
    page.set_content("""<label>Start <input class=ui5-input-inner id=d placeholder=MM/DD/YYYY></label>
      <label>Country <input role=combobox id=c></label><div id=l></div>
      <div role=radiogroup aria-label=Hybrid><span role=radio aria-checked=false aria-labelledby=y>&nbsp;</span><label id=y>Yes</label>
        <span role=radio aria-checked=false aria-labelledby=n>&nbsp;</span><label id=n>No</label></div>
      <script>
        d.onkeydown = e => { if (e.key === 'Escape') d.value = ''; };
        c.onkeyup = () => { l.innerHTML = c.value === 'United States' ? '<div role=option>United States</div>' : ''; };
        l.onclick = () => { c.value = 'United States'; l.innerHTML = ''; };
        document.querySelectorAll('[role=radio]').forEach(r => r.onclick = () => r.setAttribute('aria-checked', 'true'));
      </script>""")
    got = forms.fill(page, {"Start": "08/31/2025", "Country": "United States", "Hybrid": "Yes"})
    assert got["failed"] == {}
    assert {q["key"]: q["value"] for q in forms.read(page)} == {"Start": "08/31/2025", "Country": "United States", "Hybrid": "Yes"}


@pytest.mark.parametrize("html, pressed", [
    ("<label>Name<input></label><button>Save</button><button id=x>Submit application</button>", "x"),
    ("<button type=button>Apply</button><form><input type=file><button id=x>Submit</button></form>", "x"),  # the button at the top opens the form, the one below sends it
    ("<button hidden>Submit</button><button id=x>Submit</button>", "x"),
    ("<button>Submit</button><button>Submit</button>", None),  # two: not clear which one
    ("<button disabled>Submit</button>", None),
    ("<button>Submit a referral</button><button>Next</button>", None)])
def test_the_submit_button_is_the_only_one_that_can_be_meant(page, html, pressed):
    page.set_content(html)
    b = forms.submit_button(page)
    assert (b and b.get_attribute("id")) == pressed


@pytest.mark.parametrize("frame, there", [
    ('<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor" width=304 height=78></iframe>', True),
    ('<iframe title="hCaptcha widget" src="https://newassets.test/hcaptcha.html" width=300 height=76></iframe>', True),
    ('<iframe title="reCAPTCHA" src="https://www.google.test/recaptcha/api2/anchor?size=invisible" width=256 height=60></iframe>', False),
    ('<div style="position:absolute;top:-10000px"><iframe title="recaptcha challenge" src="https://www.google.test/recaptcha/bframe" width=400 height=580></iframe></div>', False),
    ('<iframe title="Video" src="https://video.test/embed" width=300 height=200></iframe>', False)])
def test_only_a_captcha_the_user_can_see_stops_the_run(page, frame, there):
    page.set_content(frame)
    assert page.evaluate(forms.CAPTCHA) is there


def test_nothing_but_apply_can_press_submit():
    """The rule the whole tool rests on: one place in the code sends an application."""
    calls = [f"{f.name}: {line.strip()}" for f in Path(forms.__file__).parent.glob("*.py") for line in f.read_text(encoding="utf-8").splitlines() if "forms.submit(" in line]
    assert calls == ["apply.py: forms.submit(page, button)"]
    assert not {label for label in forms.SUBMIT if label not in ("apply", "apply now")} & forms.ALLOWED


OPENS = "document.body.innerHTML='<label>Name<input></label>'"


@pytest.mark.parametrize("html", [
    f'<a href="/talentcommunity/apply/1/?locale=en_US" onclick="event.preventDefault();{OPENS}">Apply now »</a>',
    f"""<a href="#" role=button onclick="document.title='menu'">Apply now</a><a role=button href="/talentcommunity/apply/1/" onclick="event.preventDefault();{OPENS}">Apply now</a>""",
    f"""<button href="/talentcommunity/apply/1/" onclick="m.hidden=false">Apply now</button><div role=menu id=m hidden><a role=menuitem class=applyOption href="#" onclick="{OPENS}">Apply Now</a></div>"""])
def test_a_job_page_with_a_search_box_is_not_the_form(page, html):
    page.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body="<h1>Intern</h1><label>Search by Keyword <input></label>" + html))
    assert forms.open_form(page, "https://jobs.acme.example/job/1") is True and [q["key"] for q in forms.read(page)] == ["Name"] and page.title() == ""


def test_the_way_without_an_account_is_taken(page):
    page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=f"""<div id=a><button onclick="a.innerHTML='<button>Sign in</button>'+b.innerHTML">Apply</button></div>
      <template id=b><button onclick="{OPENS}">Apply without an Account</button></template>"""))
    assert forms.open_form(page, "https://jobs.dayforcehcm.com/en-US/acme/jobs/1") is True


def test_words_that_make_an_account_or_confirm_a_code_are_pressed_only_there(page):
    register, verify = '<button onclick="document.title+=1">Register</button>', '<button onclick="document.title+=2">Verify</button>'
    for html, ok in (('<label>Password<input type=password></label>', "1"), ('<label>Password<input type=password></label><input type=file>', ""), ('<label>Name<input></label>', ""),
                     ('<label>Verification code<input></label>', "2"), ('<label>Zip code<input></label>', ""), ('<label>Promo access code<input></label>', "")):
        page.set_content(html + register + verify)
        for b in page.get_by_role("button").all():
            try:
                forms.press(page, b)
            except forms.Refused:
                continue
        assert page.title() == ok, html


WORK, VISA = "Are you authorized to work in the United States?", "Do you need a visa?"
A, B = ("".join(f"<label><input type=radio name={name}>{x}</label>" for x in ("Yes", "No")) for name in "ab")
PAIR = "<div><button type=button>Yes</button><button type=button>No</button></div>"
DRAWN = "<div role=radiogroup><span role=radio>Yes</span><span role=radio>No</span></div>"


@pytest.mark.parametrize("body, keys", [
    (f"<p>{WORK}</p><fieldset>{A}</fieldset>", [WORK]),
    (f"<p>{WORK}</p><fieldset>{A.replace('</label>', '</label><br>')}</fieldset>", [WORK]),
    (f"<p>First name</p><input aria-label='First name'><p>{WORK}</p>{A}<p>Resume</p><input type=file aria-label=Resume>", [WORK]),
    (f"<p>First name</p><input aria-label='First name'><p>{WORK}</p><fieldset>{A}</fieldset><p>Resume</p><input type=file aria-label=Resume>", [WORK]),
    (f"<div class=questions><label for=m>Email</label><input id=m><p>May we email you?</p>{A}<p>{WORK}</p>{B}</div>", ["May we email you?", WORK]),
    (f"<fieldset><legend>Work *</legend><p>{WORK}</p>{A}<p>{VISA}</p>{B}</fieldset>", [f"Work {WORK}", f"Work {VISA}"]),
    (f"<div class=questions><p class=title>{WORK}</p>{PAIR}<p class=title>{VISA}</p>{PAIR}</div>", [WORK, VISA]),
    (f"<div class=questions><p class=title>{WORK}</p>{DRAWN}<p class=title>{VISA}</p>{DRAWN}</div>", [WORK, VISA]),
    (f"<label>Notice period<input></label>{A}", ["Yes / No"]),
    (f"<div class=questions><label for=m>Email</label><input id=m>{DRAWN}</div>", ["Yes / No"])])
def test_a_choice_is_named_by_its_own_question_or_by_nothing(page, body, keys):
    """Under a neighbour's name a legal question would get the neighbour's answer."""
    page.set_content(f"<form>{body}</form>")
    assert [q["key"] for q in forms.read(page) if q["kind"] in ("radio", "buttons")] == keys
