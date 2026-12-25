# Data protection

**This project contains no personal data.** An algorithm invented the company, its stores, its figures and its documents. Senders are functions, such as "Store manager". The roster has hours by store and day, not by employee. There is nothing in it that could be traced to a person.

The person who approved the demonstration appears in the report as "head of finance", without a name.

## What leaves the computer

When the agent works, the question, the results of its queries and the documents it opens go to the model provider. The model used here requires the provider to keep the data for 30 days ([Anthropic](https://support.claude.com/en/articles/15425695-covered-models), as of December 2026); an agreement without storage is not possible with it unless the provider allows it. For invented data this does not matter. For real data it is the first question to settle.

Everything else stays on the computer: the databases, the approvals, the log and the report. The program sends no usage statistics. The website is static: no cookies, no tracking, and the visitor's choice "approve" or "return" stays in the browser.

## With real data

A variance report is about stores and accounts, but personal data come in easily:

| Where | What can be in it | What to do |
|---|---|---|
| Roster | Names, hours, sick leave. Data on health have special protection (GDPR, Art. 9) | Load totals by store and month only. The agent needs hours, not people |
| Small stores | With three employees, the staff cost of a month can show what one of them earns | Set a minimum number of employees; below it, show only a larger group |
| Notes and letters | Names, phone numbers, remarks about colleagues or customers | Remove them before the agent sees the text, and check a sample |
| Returns and sales | Customer numbers, addresses of the webshop | Do not load them; pieces and amounts are enough |
| Approval log | Who decided what and when | Needed as proof; limit who can read it and how long it is kept |

The simplest protection is to leave out what the question does not need (GDPR, Art. 5(1)(c)). This project shows that totals by store, day and product are enough to find most causes.

## To settle before a start

1. A contract with the model provider about processing on behalf of the company (GDPR, Art. 28): what is stored, where, how long, and whether it is used for training.
2. Where the data are processed, and what applies if that is outside the EU (GDPR, Chapter V).
3. Whether a data protection impact assessment is needed (GDPR, Art. 35). The company decides this before the start and asks its data protection officer for advice.
4. The works council, where there is one. The report explains stores. Using it to judge the people who work there would be a different purpose, with stricter rules.
5. How long explanations, evidence and the log are kept.

This is a list from the view of a finance project, not legal advice.
