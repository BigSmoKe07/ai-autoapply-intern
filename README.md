# AI AutoApply Intern

Finds internships and co-ops, writes a one-page resume for each, fills the application forms and drafts short messages to people at the company. It runs on your computer in [Claude Code](https://claude.com/claude-code). You decide who presses Submit.

![The setup page, filled in from a resume](docs/setup.png)

## Start

You need git and Claude Code, which needs a paid Claude plan or an API key. On Linux you also need curl. In a terminal:

```bash
git clone https://github.com/BigSmoKe07/ai-autoapply-intern
cd ai-autoapply-intern
sh install.sh
claude
```

On Windows run `powershell -ExecutionPolicy Bypass -File install.ps1` instead of `sh install.sh`. When the installer says to open a new terminal, do that before you type `claude`.

Now you are in Claude Code. Say yes when it asks whether you trust this folder, then type `/setup`. It opens the page above, reads your resume, asks for what the resume leaves out, and builds a better one with its score.

| Then type | to |
|---|---|
| `/score` and a PDF, dragged into the window | get a score, the three fixes that gain most and, if you like, a rebuilt resume |
| `/apply <links>` | get a resume, a cover letter and a filled form for each job you name |
| `/daily` | find new jobs, pick the ones that fit you best and prepare those |
| `/send` | record what you submitted and send the messages you approve |
| `/prep <company>` | get ready for an interview from the resume, letter and answers you sent |

Commands that start with `uv run` go in a terminal, in this folder. Two of them repeat by themselves while the computer is awake:

- `uv run autoapply schedule on --at 08:30` runs `/daily` every morning.
- `uv run autoapply schedule on watch` looks for new jobs every 3 hours between 8 and 22. It shows a notification for a job that is close to your profile, and before a test or an interview.

## Score a resume

This part needs no AI and no setup, and the file stays on your computer. `uv run autoapply score resume.pdf` prints what to fix first. It reads PDF, text and Markdown. For [a weak example](examples/weak_resume.txt):

```text
22 / 100, start with the first fixes below

-13.5  traits: Show each of these in two bullets, by what you did: leadership (0 now), teamwork (1 now), communication (0 now), problem solving (0 now), initiative (0 now).
-12  numbers: 6 of 6 bullets have no number. Say how many, how much, how often or how fast.
      Responsible for helping customers with their questions
      Worked on the website of the shop with our team
      The stock list was updated by me every week.
      Helped build a todo app using cutting-edge technology
-10  verbs: Start each bullet with what you did, in the past tense: Built, Cut, Led. Weak starts are Helped, Worked on, Responsible for.
      Responsible for helping customers with their questions
      Worked on the website of the shop with our team
      The stock list was updated by me every week.
...
```

60 points are for the bullets, 15 for keywords and skills, 25 for the form of the page. The keywords of the 16 roles were counted in live postings in December 2026. The score is this tool's own; other checkers count differently.

A resume it builds holds only facts you gave. A number, a tool or a name that is not in your profile is refused. [This example](docs/resume.png) belongs to an invented student.

## What it tells you about a job

- **Who you know there.** Give it your LinkedIn connections once: on LinkedIn, Settings, Data privacy, Get a copy of your data, Connections. Then `uv run autoapply connections <the file>`. When you know somebody at a company, it drafts a short ask for a referral before you apply.
- **Signs of a job that leads nowhere.** The same job was closed and is up again, it has been open for 60 days or more, or it collects names for later.
- **Sponsorship**, when you are on a visa: how many H-1B approvals the employer had, from the public files of USCIS, and whether the posting names E-Verify. The newest files are from 2023.

## Who presses Submit

You choose on the setup page.

| Choice | What happens |
|---|---|
| I do (default) | The filled form waits in its tab. You read it and press Submit. |
| It does, after I approve | You see every answer. After your yes it sends exactly those. A changed answer needs a new yes. |
| It does, without asking | It sends applications you have not read, in your name, up to your daily limit. |

The forms wait in a browser window of the tool's own, so sign in to job sites there. Keep it open, because closing it loses the forms. After 7 days a form nobody submitted is closed, and the today page lists it.

A legal question that no saved answer settles stays open for you. A CAPTCHA is solved for you when a 2Captcha key is saved: `uv run autoapply key set twocaptcha`; without one it stays yours. The tool presses Submit at most once per job.

## After you applied

- **Tests and interviews.** With your mail connected, `/daily` finds their dates, and the today page shows them first.
- **Your corrections.** When you change an answer in a form it has filled, `/send` asks whether to use yours next time. Nothing is kept without your yes, and legal and personal answers change only on the setup page.
- **What works.** The today page compares which fit, timing, letter and project led to interviews, once there are 10 applications on each side. `uv run autoapply track` shows all the numbers.

## Accounts on job sites

Many employers want an account before they show the form. The setup page asks whether the tool may make them.

- **Yes**: it signs up with your email and a new password for each site, accepts the site's terms for the account, and signs in from then on. This works on Workday, SuccessFactors, UltiPro and some Taleo sites. ADP asks for your email first and then for more; that part is built but was never seen on a real site.
- **No**: you sign up. It signs in when you save the password: `uv run autoapply key set "<the name it gives>"`.

When a site mails a code or a link, Claude takes it from your mail if you connected that, else you do. A CAPTCHA is solved for you with a saved 2Captcha key, else it stays yours, and so does a question your answers do not settle.

Passwords go into your system's password store. To have them in 1Password instead:

1. Install its [command line tool](https://www.1password.dev/cli/get-started).
2. Make a vault named exactly `AI AutoApply Intern` and a [service account](https://www.1password.dev/service-accounts/get-started) that may read and write only that vault.
3. Run `uv run autoapply key set 1password` and paste the account's token.

## What it asks once

Applications ask the same things again and again, so the setup page asks 96 questions in 11 groups: contact, education, work permission, availability, background checks, voluntary questions, pay and consent boxes, your stories, what to look for, messages, and how far the tool may go. 16 are needed. What you skip is left for you on the form.

## Messages to people

| | Default | You can set |
|---|---|---|
| Email | at most 80 words | 30 to 150 |
| LinkedIn message | at most 300 characters | 100 to 600 |
| Follow-ups | 1, after 7 days | 0 to 2, after 5 to 30 days |
| A day | 10 emails, 10 on LinkedIn | up to 25 and 15 |

A message says who you are and why you write to this person, and asks one question. The formats are in [rules/outreach.md](rules/outreach.md). Nothing goes out before you said yes to its text, and a draft left for 7 days is dropped. Email goes through the mail account you connect to Claude. Without one you get the text to send yourself.

**LinkedIn messages are off until you turn them on.** LinkedIn has no official way to send them, so this uses the calls its own website makes. LinkedIn's terms forbid that, and it can restrict or close your account.

## Where the jobs come from

- the internship lists on GitHub by [Simplify](https://github.com/SimplifyJobs/Summer2027-Internships) and [vanshb03](https://github.com/vanshb03/Summer2027-Internships)
- the Greenhouse, Lever, Ashby and SmartRecruiters boards of the companies on those lists, and the Workday boards of the companies you want most
- web search by [Firecrawl](https://www.firecrawl.dev), which works without an account. A free key raises the limit: `uv run autoapply key set firecrawl`

## What leaves your computer

Your data is in `private/`, which git ignores. Passwords and keys are in your system's password store. This goes out:

- to Claude: your resume, your profile, your answers, the postings, the forms, the people you know at a job's company, and mail about your applications if you connect a mail account. Voluntary answers such as disability are among them if you give them.
- to employers: what is in their form. Some sites, Workday among them, save each page before you submit.
- to 1Password, if you use it: each site's name and address, and your email.
- to web search: role, season, place, company, and your school when it looks for alumni.
- to your mail service and LinkedIn: the messages you approve.

## What it does not do

- LinkedIn Easy Apply and Indeed.
- Open Handshake, which forbids programs on its pages. Give it the employer's link behind Apply Externally, or type `/apply handshake` and it takes the jobs from Handshake's mails to you.
- iCIMS, for now: its sites have been offline since 17 December 2026, [after a break-in](https://statuspage.icims.com/).
- Make an account or press Apply on a site it does not know. You do this and it fills the rest.
- Check work permission outside the US.
- Get everything right. Read what goes out in your name.

It was tried by hand on macOS only. The tests also run on Linux and Windows. Making accounts and 1Password were tried on stand-ins, not yet with a real employer or vault.

## Support

It is free. If it helped you find an internship, you can buy me a coffee.

[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/bigsmoke07)

## Change it

[docs/design.md](docs/design.md) says how it works and which code holds which promise. `uv run pytest` and `uv run ruff check` must pass. Never put a real person's data in a test or an issue.

MIT license. Not connected with Anthropic, LinkedIn, Resume Worded or any job site.
