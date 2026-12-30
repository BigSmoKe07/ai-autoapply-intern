---
description: Score a resume and make it better
argument-hint: "[file] [role, or a job link]"
---

Input: $ARGUMENTS

1. The file: the one given, else `private/tmp/my_resume.pdf`, else ask for it. `aa score '<file>'`, with `--role` when they name a kind of job (`aa score --help` lists them). For one job: `aa add '<link>'`, then `aa score '<file>' --posting '<id>'`.
2. Say the score and the three fixes that gain most. For each, show one of their own lines and how it could read. Where a number is missing write "how many?", never a number of your own.
3. Ask whether to rebuild it. Without a profile, make one as in steps 3 to 5 of `.claude/commands/setup.md`. Then ask for the facts the score misses, at most 8 short questions in one list.
4. Write `private/tmp/choice.json` by `rules/resume.md` and run `aa resume general --file private/tmp/choice.json`, or with the job's id after `aa pick '<id>'`. Work on `fix` until the score is 90 or more, or until the rest needs facts the user does not have. Say so then: a true 84 beats an invented 95.
5. Show before and after, the file as a link, and what still costs points.

The score is this tool's own. Other checkers count differently, so do not promise a number there.
