# Design

For people who want to change the code or check what it may do. How to use it is in the [README](../README.md).

## The idea

An internship search is a lot of exact, dull work and a little judgement. The Python code does the exact part: read job boards, filter, fill form fields, draw the PDF, count points, hold limits. An AI agent (Claude Code) does the judgement: how well a job fits, which facts a resume shows, how a free-text answer reads. The code prints JSON, the agent reads it and writes small JSON files back. Every rule that protects the user sits in the code, because an instruction to an AI is a request, not a guarantee.

## One application

    search -> shortlist -> fit -> pick -> resume, cover -> form open, fill, next, done -> review -> submit -> message

| Status | Means |
|---|---|
| `new`, `dropped`, `closed` | found; not wanted; gone from the board |
| `picked`, `tailored` | chosen for today; the resume is built |
| `filled`, `needs_you` | the form waits in its tab, complete or with something open |
| `submitting`, `check_first` | Submit was pressed and nothing is confirmed yet; the user looks |
| `applied`, `expired` | sent; or its tab got too old |

## What it promises, and where that is held

| Promise | Code | Test |
|---|---|---|
| Nothing is submitted unless the user's setting allows it | `apply.submit` | `test_by_default_only_the_user_submits` |
| With "ask", exactly the answers and files that were reviewed go out | `apply.review`, `approve`: a code over all of them | `test_submit_needs_a_yes_to_exactly_these_answers`, `test_a_new_resume_takes_the_yes_back` |
| Submit is pressed at most once for a job | `submitted_at` is written before the click | `test_submit_is_pressed_once_and_an_unclear_end_is_the_users` |
| Filling can never submit by accident | `forms.press` has a list of allowed buttons, and Apply only on sites where it opens a form; submit events are dropped while filling | `test_press_refuses_on_a_form`, `test_apply_is_pressed_only_where_it_opens_a_form`, `test_submit_events_are_dropped_only_while_filling` |
| How far it may go is set by a person | `BY_HAND` settings change only on the setup page | `test_how_far_it_may_go_is_changed_only_on_the_setup_page` |
| The daily run cannot do what needs a yes | `NEEDS_USER`, checked in the command line and in Claude Code's own rules | `test_the_daily_run_cannot_do_what_needs_the_user` |
| No account is made without the user's yes, and only in job systems the tool knows | `accounts._may`, a `BY_HAND` setting | `test_without_a_yes_no_account_is_made`, `test_no_password_goes_to_a_site_that_is_not_a_known_job_system` |
| A password store that does not answer never leads to a second password, and a wrong password is tried once | `keys.password`, `onepassword.password`, `apply.open_` | `test_no_answer_never_means_no_password`, `test_a_password_that_does_not_fit_is_tried_once_then_asked_about` |
| A resume holds only facts of the profile | `tailor.problems`: numbers per entry, tools and names overall | `test_numbers_and_tools_must_come_from_their_own_entry`, `test_a_number_in_words_and_an_unknown_name_are_claims_too` |
| No message goes out unapproved, twice or to another address | `outreach.approve`, `claim`, `finish`, `add_contact` | `test_claim_once_and_only_when_approved`, `test_a_yes_is_for_one_address` |
| A legal question gets the user's own answer or none | `legal.py` answers only the wordings it is sure of | `test_a_legal_question_is_answered_only_in_plain_words` |
| The AI never answers a legal or voluntary question, a consent or a signature | `answers.protected`; `apply.fill` puts in what is saved, or nothing | `test_the_ai_cannot_answer_a_legal_question_the_user_left_open` |

What the code cannot check: whether "led" is true, and whether a free-text answer is good. The rules in `rules/` ask the agent to take these from the profile; the user reads them.

## Text from strangers

Postings, forms and mail are written by strangers and are read by an AI. `filters.sanitize` removes invisible characters and reports lines that talk to an AI. The unattended run has no tool that opens an address of the agent's choice, sends mail or changes a setting; adding a job by its link needs the user for that reason. What a posting that takes over the agent could still misuse are the answers in a form and the words of a web search, so read a form before it goes out.

## The setup page

A server on 127.0.0.1 with a random port and a random key in the link. It checks the host name and the key on every request, so another website in the same browser gets nothing. It ends with Finish or after an hour without use.

## Data

`private/` holds everything about the user and is ignored by git: `profile.md` (facts), `answers.json` and `settings.json` (setup page), `agent.db` (jobs, people, messages), `out/` (files per job), `browser/` (the browser profile with its sign-ins). Passwords and keys are in the system's password store, new site passwords in 1Password when its token is saved. `AUTOAPPLY_HOME` moves the folder.

## The score

`score.py` gives 100 points by fixed rules, offline and without an AI, so the same file always gets the same score and every lost point names its line. `data/keywords.json` holds, for each role, the share of live postings that name a skill; `scripts/build_keywords.py` counts it again.

| Part | Points |
|---|---|
| Bullets: numbers, verbs, results, five strengths, repeats, pronouns, passive, filler | 60 |
| Fit: keywords of the role or the posting, skills section | 15 |
| Form: length, bullets, sections, contact, dates, periods, file name | 25 |

## Known limits

- LinkedIn has no official way to send invites or messages. The calls in `linkedin.py` were recorded from its site and will break when it changes them.
- Accounts were made on a stand-in site only, and 1Password was a stand-in too. On real sites the sign-up pages were filled in, never sent.
- These sign-ups are left to the user: a Taleo site that shows an agreement first, BrassRing with its three security questions, and the privacy statement in a SuccessFactors form that makes the account when it is sent.
- The form reader knows the common systems. A new kind of field shows up in `missing`, and the job is left to the user.
- On Linux the daily run opens its window on the desktop where it was turned on. When that changes, turn it on again.
- Work permission filters read English postings and know the US rules only.
