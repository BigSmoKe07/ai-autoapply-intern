# Resume rules

These took one real student resume from 80 to 93 on Resume Worded in December 2026. `aa score` checks most of them with its own scale.

## What raised the score

| From | To | What changed |
|---|---|---|
| 80 | 81 | Each strength shown once. Too little: 22 bullets and 607 words cost more than they gave |
| 81 | 87 | Two bullets for each of the five strengths, a number in every bullet, past tense, about 550 words, work above projects |
| 87 | 90 | Growth: promoted from one role to the next, things started without being asked, the cause and then the fix |
| 90 | 92 | Something presented to an audience. Back to 20 bullets |
| 92 | 93 | A clean file name and the one keyword of the role that was missing |

## The page

- One page, one column, standard headings, no photo, table, icon or full address.
- Order: education, skills, experience, projects, volunteering, awards. The code sets it, and sorts every section newest first.
- 12 to 20 bullets, 400 to 650 words, at most 6 bullets for one job. Most relevant bullet first.
- No summary. A student needs the room.
- One date style: "Sep 2025 – Present", "Expected May 2029". A period after every bullet or after none.
- GPA only from 3.5 up. The code leaves out a lower one.
- File name First_Last_Resume.pdf. The code sets it.

## Each bullet

- What was done, how, and what changed, with its number: how many, how much, how often, how fast. Before and after beats a percentage alone.
- Starts with a strong verb in the past tense, also for work that goes on. Use a verb at most twice on the page.
- Not: Helped, Assisted, Worked on, Responsible for, Participated in.
- One or two lines, 8 to 34 words. Join a fact that is too short with another one of the same entry. Never pad it, and never split one to have more: fewer bullets are right when the facts run out.
- No I, my, we, our or their. No passive: "Cut load time", not "Load time was cut".
- No filler: successfully, various, passionate, results-driven, cutting-edge. No mixed US and UK spelling.

## The five strengths, two bullets each

Show them by what was done. Never name them.

| Strength | What shows it |
|---|---|
| Leadership | mentored or trained people, led a shift, owned something alone, was promoted |
| Teamwork | the size of the team, what was shared, whose work it unblocked |
| Communication | a guide others use, reviews, a talk and the size of its audience, answers to customers |
| Problem solving | the cause, then the fix, then the result |
| Initiative | what was started without being asked, and who uses it now |

## Honesty

- A bullet uses only the facts of its own entry in the profile. The code checks every number, tool and name, so write them as the profile does. It cannot check roles: write "led" or "alone" only when the profile says so.
- Use the posting's own word for a skill when the profile shows it. Leave out a skill the user does not have, also when the score asks for it.
- A missing number is a question for the user, never a guess.
- Last, read each bullet against its entry, word by word, also one you take from an earlier resume. A place, a reason, an audience or a topic that is not there goes out: "60 students used it" does not make "60 students on campus", and "presented it to the class" does not make "covering the search and the map".
- A number stays with what it counts. "Held office hours for a course of 30" does not make "graded homework for 30 students".

## The file you write

`private/tmp/choice.json`, like `examples/choice.json`:

    {"skills": [{"label": "Languages", "items": "Python, SQL"}],
     "experience": [{"org": "name from the profile", "bullets": ["..."]}],
     "projects": [{"name": "name from the profile", "bullets": ["..."]}],
     "volunteering": [{"org": "...", "bullets": ["..."]}],
     "awards": ["exact text from the profile"]}

Names are copied from the profile. Titles, dates, places and links are added by the code. Skills are grouped, hard skills only, the posting's first ones first.
