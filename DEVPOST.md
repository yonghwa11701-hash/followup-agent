# Devpost fields (paste-ready)

## Project name
FollowUp

## Elevator pitch
Reads a deal team's outreach threads, says where each one stands with the line that proves it, and drafts the next follow-up. A checker flags invented names or numbers. Nothing is sent.

## About the project

### Inspiration
Deal teams at growth lenders send a lot of first-touch outreach. Replies come back at different times: one founder asks for terms, another says "after our board meeting", a third goes quiet. Without a tracker, nobody is sure whose move it is, and warm leads go cold. The client challenge asked for an agent that reads outreach email, works out where every conversation stands, and drafts the next follow-up.

### What it does
FollowUp reads a set of email threads and puts each one in a stage: we owe a reply, no reply yet, referred, bounced/out of office, warm (they asked to resume later), meeting booked, waiting, cold, or declined. Each stage shows the exact line from the thread that triggered it. For threads that need action, Claude drafts a short follow-up using only facts in the thread. A checker then flags any number or name in the draft that does not appear in the thread. The result is a report with Approve and Skip on each draft. Nothing is sent automatically.

### How we built it
Python, standard library only. Stages come from plain rules (regular expressions plus day counts), so they are fast, testable and explainable, and every stage carries a quoted evidence line. Drafts come from Claude via the Claude Code CLI in headless mode, run in parallel, with a template fallback when the model is unavailable. The fact checker compares numbers and capitalised words in the draft against the thread. Five tests cover the stages (including Referred, Bounced/OOO and the working-day rule), the evidence quotes, the checker and which threads get drafts. The demo uses six fictional threads.

### Challenges we ran into
Keeping the model from inventing terms. A follow-up to a lender's prospect is exactly where a made-up rate or covenant does damage, so we kept the model out of the stage decision, told it to say "we will send" rather than invent, and added a checker that flags anything not in the thread. Deciding the order of rules also mattered: a decline or a booked meeting has to win over "no reply in 18 days".

### Accomplishments that we're proud of
Every stage can be traced to a quoted line, and every draft is checked before a person sees it. It runs end to end with one command, with or without the model.

### What we learned
Rules for the decision and a model for the wording is a good split for client work: the team can audit the first and edit the second.

### What's next for FollowUp
- Read-only Outlook and Gmail connector, so threads come straight from the inbox.
- CRM sync: write the stage and next action back to the deal record.
- Let the team add their own phrases, and learn stage rules from past threads.
- Push approved drafts into the email client as drafts, never sent automatically.

### Limits
Built and tested on our own fictional threads, not yet on Claret's mailbox.json, so there is no score.py accuracy yet. Now covered: Referred and Bounced/OOO statuses and Claret's 7-working-day follow-up rule. Not yet covered: drafts in each sender's tone, and the team pipeline and conflicts views. These are the next steps. Stage rules are English regular expressions and will miss phrasing they do not list. The checker catches invented names and numbers, not every invented claim, so a person approves each draft. No email connector yet.

## Built with
Python, Claude
