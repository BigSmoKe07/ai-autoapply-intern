---
description: First-time setup - your answers, your profile, your resume and its score
---

The user is here. Talk plainly, ask a little at a time, show results early. The rules in AGENTS.md hold.

1. **Check.** `aa doctor`. No browser: `uv run playwright install chromium`. For the rest say in one line what the user has to do. "Setup page" and "Profile" are the next steps.
2. **Setup page.** Run `aa setup` as a background command. Tell the user that a page has opened in their browser: drop your resume there as a PDF (from Word or Google Docs, export one first), answer what you like, press Finish setup. When no page opened, give them the link the command prints. Never fill in that page yourself. When the command ends it returns `still_open` and `resume_text`.
3. **Profile.** Write `private/profile.md` in the format of `examples/profile.md` (the top of `autoapply/profile.py` lists every field), from the resume text and the stories in `private/answers.json`. Copy every fact exactly, one per line, under the job or project it belongs to, numbers included. An unclear line is a question for the user, not a guess. No resume: ask for school, jobs and projects, one at a time. When a profile exists already, add to it and never drop a fact.
4. **Missing facts.** Read the profile against `rules/resume.md`: an entry without a number or a result, a strength with fewer than two facts. Ask at most 8 short questions in one list, each about one entry ("RideBoard: how many people used it?"). "I don't know" is a fine answer. Add what they say to the profile, each number with what it counts: "helped about 30 students", not "30 students".
5. `aa profile` until `problems` is empty.
6. **Resume.** Write `private/tmp/choice.json` by `rules/resume.md`, then `aa resume general --file private/tmp/choice.json`. Fix `problems`, then what `fix` says where the profile has the facts. Show the score of the resume they uploaded (`private/tmp/resume.json`), the new score, and the file as a link.
7. **People they know.** Offer it: someone at the company can refer them. In LinkedIn: Settings, Data privacy, Get a copy of your data, Connections. The file comes by mail in some minutes, then `aa connections '<path>'`. It stays on this computer.
8. **Accounts**, only when `aa settings` shows `accounts` on. Say that the passwords go into this computer's password store, and that 1Password works too: "Accounts on job sites" in README.md has the three steps.
9. **LinkedIn**, only when `aa settings` shows `linkedin_send` on. Say that LinkedIn's terms forbid this and that it can restrict or close the account, and ask whether they still want it. Yes: `aa linkedin login`. No: they turn it off on the setup page.
10. **Daily run.** Offer it: every morning it finds jobs, writes the resumes and fills the forms, and it uses their Claude plan. It sends no message. Say what their `submit` setting means: `me`, they press Submit in the tab; `ask`, the tool presses it after their yes to that job in `/send`; `auto`, the tool presses it without asking. Yes: `aa schedule on --at 08:30`, with the time they want.
11. **Alerts.** Offer them too: every few hours in the day the tool looks for new jobs without AI and shows one notification when some are close to their profile, or when a test or an interview is near. Yes: `aa schedule on watch --every 3`.

End with what they can do now: `/daily` for a first run, or `/apply <link>` for one job.
