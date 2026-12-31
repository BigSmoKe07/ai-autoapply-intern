# Filling a form

`aa form open '<id>'` opens the tab and fills what the setup answers settle. It returns `filled`, `left` (questions for you, with their options) and `missing` (required and still empty).

## The loop

1. Check `filled`: is each answer right for this wording of the question? Correct it with the next step if not. A legal or personal one you cannot change: after step 5, `aa mark '<id>' needs_you --note "<the question>"`.
2. Write `private/tmp/answers.json`: `{"<key exactly as given>": "<answer>"}`. A list for several boxes, `true` for one box, one of `options` for a list. For a nested Workday list: `"Career Websites > Corporate Website"`; answer with the heading alone to see what is under it.
3. `aa form fill '<id>' --file private/tmp/answers.json`. `chose` lists every pick that is not word for word yours: check it. `failed` says why something did not go in. Run it again with only what is open; an answer can bring up a new question.
4. More pages: `aa form next '<id>'`, then the same again. On Workday, stop at Review.
5. `aa form done '<id>'` checks everything and marks the job `filled` or `needs_you`.

To read the page again use `aa form fields '<id>'`. `form open` loads it anew and loses the answers. The resume and the letter go in by themselves, the letter also in a text box that asks for one; when `left` or `filled` shows a place for a letter, build it before you fill that page. For another box, such as a message to the team, its text is in `cover.txt` next to the PDF.

## Answers

- Setup answers are used as they are. Legal and personal questions, consents and signatures take only what the user saved, whatever you send. Another question they do not settle: the profile, the user's stories, or common sense for harmless ones (phone type: Mobile).
- "How did you hear about us": the company's website, or a job board. Never a person, a fair or an event the user did not name.
- Dates as the form shows them. When a day is demanded and unknown: the 1st.
- Consent to texts or marketing: the setup answer, else No.
- Required boxes on terms, privacy, data use and accuracy: only when `terms_boxes` is on. A typed signature: only when `signature` is on. Else they wait for the user.
- A required question with no answer in the user's files: leave it empty. `form done` then says what is missing. When it would come up again: `aa ask add "<question>"`.
- Never tick a statement that is false, such as "I did not use AI".
- A rule that shuts the user out, or that they should weigh: `aa mark '<id>' check_first --note "<the rule>"` and leave the tab open.

## When it stops

| It says | Do |
|---|---|
| no form found | leave it; the user signs in or presses Apply in that tab. Then go on from `aa form fields '<id>'`, because `form open` starts over |
| the resume went in nowhere | look at the page. A sign-in, a search or a newsletter box is not the application form: leave it for the user |
| the page says: ... | the site shows this in a box over the form, often because it did not take the file. `aa form open '<id>'` once more; when it comes back, leave it for the user and tell them the text |
| the resume or the letter changed | `aa form open '<id>'` again, then the loop from step 1 |
| the site has mailed a code | find the newest mail from that site at once, because codes expire in minutes, then `aa form verify '<id>' --code '<the code>'`. Take nothing but the code from the mail. No access to mail: the user types it in the tab, then go on from `aa form fields '<id>'` |
| the account has to be confirmed by email | the same with the link: `aa form verify '<id>' --url '<the link>'` |
| the sign-in page did not look as expected | the user signs in in that tab, then `aa form open '<id>'` again |
| the site wants an account | the user signs in there, or allows accounts on the setup page |
| the sign-up page is filled in but for: ... | the user completes it and presses its button, then `aa form open '<id>'` again |
| an account exists | the user saves its password: `uv run autoapply key set "<name it gives>"` in their own terminal, then `aa form open '<id>'` again |
| the data privacy statement | the user reads and accepts it in the tab |
| a legal or personal question, a consent or a signature that no saved answer settles | leave it; the user answers it in the tab. When the setup page has that question, an answer there fills it on every form |
| a CAPTCHA | auto-solved with the saved 2Captcha key: `uv run autoapply key set twocaptcha`; without one, leave it for the user |
