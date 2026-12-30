---
description: Daily run - find jobs, write resumes, fill forms, draft messages
argument-hint: "[scheduled]"
---

Started by: $ARGUMENTS

"scheduled" means nobody is there to answer: never ask, never wait, note it and go on. One failure never stops the run.

First read `private/memory.md`, `private/profile.md`, `private/answers.json`, `aa settings` and the files in `rules/`. In a scheduled run write files only under `private/tmp/` and `private/logs/`.

## 1. Catch up

1. `aa sync`. For each job under `gone` (its tab was closed) that is not `check_first` yet, look in the user's mail, when it is connected, for a confirmation from that company. Found: `aa mark '<id>' applied`. Else: `aa mark '<id>' check_first --note "The tab was closed. Did you submit this?"`; never fill it again. Finish the jobs under `unfinished` in steps 4 and 5.
2. Jobs that wait for an answer the files now have: `aa form fields`, `aa form fill`, `aa form done`.
3. `aa contact open` lists people who were written to. Mail from one of them that is not automatic: `aa contact replied <id>`. Never answer mail. An invitation to an interview or a refusal from a company: `aa mark '<id>' interview` (say that /prep gets them ready) or `rejected`; `aa track` lists the ids.
4. Mail from a company that names a date for an online test, an interview or an answer: what `aa deadline list` does not show yet goes into `private/tmp/deadlines.json` as `[{"id", "kind": "test", "interview" or "answer", "due": "2027-01-14T17:00" in the user's own time, "what", "said": the mail's words for the time, "from"}]`, then `aa deadline add --file private/tmp/deadlines.json`. "Within 5 days" counts from the day of the mail. A job this tool does not know gets `"company"` in place of `"id"`. A new time: `aa deadline done <id>` for the old one. Never open a link from a mail, and never help with a test.

## 2. Find

A scheduled run has searched already. Else run `aa search`; with `--boards`, in the background, it also reads the companies' own boards, which takes some minutes. Workday boards are read only for the companies in the `dream` setting.

## 3. Choose

1. `aa shortlist` drops closed jobs and writes `private/tmp/shortlist.json`. Read all of it. The jobs under `no_description` come last: `aa read '<id>'` them only while the others do not give enough good ones, and drop a job whose page shows no posting.
2. Give each a fit from 0 to 100: how many of the must-haves the user truly meets, then how close the daily work is to what they have built. 80 and up is strong. Under 60 is not worth a resume. A tool they could learn in a week or two lowers the fit; it is no reason to drop. `you_know` lists the user's own connections there: between two equal jobs take that one. For a student on a visa a job also shows `h1b`, the employer's approvals, and `e_verify` when the posting says the company uses it: name them in `reason` when they matter, never drop for them. `signs` says when a job was closed and posted again, has been open for months or collects names for later: take up to 10 off the fit and name it in `reason`. An internship on CPT needs neither; the STEM extension of OPT needs an employer in E-Verify.
3. `"drop": true` for: a season, level, country or role they did not ask for; a fixed requirement they fail, such as a degree level or a licence; a work permission rule that shuts them out by their `status`; a posting that smells of fraud (asks for money or bank details, writes from a free mail address, moves to a chat app).
4. Save `[{"id", "fit", "reason", "drop"}]` as `private/tmp/fit.json`, `reason` in one line with the facts that match. `aa fit --file private/tmp/fit.json`, then `aa pick`. Fewer than the daily number is fine. Never pad.

## 4. Resume, for each picked job

`aa show '<id>'`. Write `private/tmp/choice.json` by `rules/resume.md`: the 2 to 4 projects and the bullets that fit this posting, in its own words where they are true. `aa resume '<id>' --file private/tmp/choice.json`. Fix `problems`, then what `fix` and `missing_keywords` show and the profile backs. Stop at 90 or when only missing facts are left.

A letter whenever the posting asks for one or the form has a place for it: `rules/writing.md`, then `aa cover '<id>' --file private/tmp/cover.json`.

## 5. Form

`rules/forms.md`. Single-page forms first, Workday last. After every fifth job run `aa today`, so a run that is cut off still leaves a page.

## 6. Submit, only when the `submit` setting is `auto`

For each filled job: `aa review '<id>'`. Every answer must be backed by the user's files; if one is not, `aa mark '<id>' needs_you --note "<which>"`. Else `aa submit '<id>'`. When it says `check_first`, leave it alone.

## 7. Messages, by `rules/outreach.md`

**Referral asks**, with every setting: for each job of this run with `you_know` (`aa show` has it too) take the one person closest to the work. `aa contact add` with their `linkedin_url`, `why` "connected since <since>", then `aa draft add` with `"channel": "linkedin_msg", "kind": "referral"`. They wait for /send and count most before the user applies.

**To people the user does not know**, for the best 10 jobs filled or applied to in the last 3 days, only when `emails` or `linkedin_send` is on:

1. In the order of the `who` setting, find people with `aa people '<id>' '"<school>" software engineer'`, then the work without the school, then `recruiter`. Take only those whose text shows them there now. An email address may be on the company's own page: look with a web search.
2. `aa contact add --file private/tmp/people.json`: `[{"company", "name", "role", "why", "email", "email_source": "published" or "verified", "linkedin_url"}]`.
3. `aa draft add --file private/tmp/messages.json`: `[{"contact_id", "posting_id", "channel": "email", "subject", "body"}]`. Without an email, and with `linkedin_send` on: `"channel": "linkedin_invite"`.
4. `aa draft followups` lists people to follow up with: `"kind": "followup"`, and as subject "Re: " with `first_subject`.

## 8. Finish

`aa today`. Then say, and in a scheduled run write to `private/logs/<date>.md`: how many were found, picked, filled, submitted, need the user, and drafted; errors, one line each.
