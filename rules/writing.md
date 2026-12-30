# Letters and free-text answers

Always make a cover letter when the form has a place for one, even an optional one.

## Cover letter

- At most 150 words, three short paragraphs. The code refuses more.
- First: the role, and one thing about this team that is true and specific. Second: two facts from the profile that prove the fit, with their numbers. Third: one line on when the user can start.
- The code refuses a number or a tool that the profile does not hold, so leave out the employer's own tools and figures. The start date and the numbers in the job title are fine.
- No address block, no "To whom it may concern". "Hello <team> team," is fine.
- Save it as `private/tmp/cover.json`: `{"text": "..."}`.

## Free-text answers

- At most 80 words, unless the form asks for more. Answer the question in the first sentence.
- One true story beats three claims. The stories are in `private/answers.json` (`story_...`) and the profile.
- "Why us": something this company does, checked on its page, and what the user has done that is close to it.
- When the form asks whether AI helped with the application, answer truthfully or leave it for the user.

## Plain words

Read the text once more and take out:

- openers: "I am excited to apply", "I am writing to express", "I hope this finds you well"
- empty words: passionate, leverage, utilize, robust, seamless, cutting-edge, delve, foster, thrilled, honed, spearheaded
- "not just X but Y", three things in a row for rhythm, questions nobody asked
- em dashes; use a comma or a period
- any sentence that would fit another company or another person unchanged

Then check every fact against the profile.
