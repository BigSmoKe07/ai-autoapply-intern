---
description: Apply to the jobs you name - resume, letter, form
argument-hint: <links, companies, or handshake>
---

Jobs: $ARGUMENTS

Read `private/memory.md`, `private/profile.md`, `private/answers.json`, `aa settings` and the files in `rules/` first.

1. `aa add '<link>' '<link>'`. When it asks for company and title, read the page and run `aa add --file private/tmp/found.json` with `[{"url", "company", "title", "location", "description"}]`. A company without a link: find the posting on its own careers page.
   Handshake forbids programs on its pages, so never open a link to it, in any browser. Ask for the employer's link behind Apply Externally, or for company and title, and find the posting on the company's own page. Just `handshake`: list company and title from Handshake's job mails of the last 7 days in the user's mail, let them choose, then find each one the same way.
2. Say what speaks against a job before you spend time on it: `visa` is "blocked", another season, `warnings`, `signs` of a job that may lead to no hire, an application that went out already. When their `status` is student or sponsor, `aa sponsor '<id>'` too, in one line. The user decides. On a no: `aa mark '<id>' dropped`, or a daily run may take it up again.
3. `aa pick '<id>' '<id>'` gives an `error` for each job it cannot take. `aa read '<id>'` where `has_description` is false.
4. For each job: steps 4 and 5 of `.claude/commands/daily.md`. When `aa show` lists people under `you_know`, offer a referral ask before they apply (step 7 there).
5. Say for each job what is ready and what waits for the user. Then, by their `submit` setting:
   - `me`: the form is open in its tab. They read it and press Submit, then run /send.
   - `ask`: `aa review '<id>'`. Show every answer and file. On a yes to that job: `aa approve '<id>' <code>`, then `aa submit '<id>'`.
   - `auto`: step 6 of `.claude/commands/daily.md`.
