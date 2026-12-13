# Devpost fields (paste-ready)

## Project name
FollowUp: the outreach follow-up agent

## Elevator pitch
Reads a deal team's outreach mailbox, says where every thread stands with the line that proves it, sets the next action and due date, and drafts the follow-up. Nothing is sent.

## About the project

### Inspiration
Growth lenders send a lot of first-touch outreach. Replies come back at different times: one founder asks for terms, another says "after our Series B", a third is out of office, a fourth refers you to their CFO. Without a tracker nobody is sure whose move it is, two teammates email the same company, and warm leads go cold. Claret's brief asked for an agent that reads the outreach mailbox, works out where every conversation stands, and drafts the next follow-up.

### What it does
- **Status for every thread**, using Claret's seven statuses (awaiting reply, live, meeting booked, not now, referred, declined, bounced/out of office), each with the exact line from the thread that decided it.
- **Next action and due date** from Claret's default rules: working days, England and Wales bank holidays, out-of-office return dates, revisit months ("around February"), and re-engaging a "not now" company when a later funding round or finance hire appears in the signals feed.
- **Team view:** pipeline by owner, actions due today, and the 19 companies emailed by more than one teammate.
- **Drafts:** on Claret's mailbox, 175 drafts in each sender's own greeting and sign-off, built only from facts in the thread (a re-engage draft cites the funding or hiring news that triggered it). In the general agent and the live demo, Claude writes the drafts and a checker flags any number or name not in the thread. A person approves or skips each draft. Nothing is sent automatically.
- **Needs a human:** 12 threads with ambiguous replies that no rule covers are flagged for a person rather than guessed.
- **Optional relationship graph (TuringDB):** for 125 stalled companies, the strongest warm-intro route through a teammate who knows one of the company's investors.

### How we built it
Python, standard library only for the core. Statuses come from plain, ordered rules (bounce and out of office first, then decline, referral, booked, not now, then who spoke last), so every decision is fast, testable and explainable. Claret's Microsoft Graph messages are grouped by conversationId, HTML is stripped and quoted replies are cut before classifying. Drafts come from Claude, in parallel, with a template fallback when the model is unavailable. The hosted demo runs on Modal. 12 tests run on every push with GitHub Actions.

### Results
- Claret's `score.py` on the 40 development labels: **40/40 status accuracy**, 40/40 due dates. The rules were tuned on these 40, so this is not an unbiased score.
- To check for over-fitting we read the 210 unlabelled threads by hand and found 6 replies the rules misread (for example "is good for me, talk then" and "we've parked financing until Q1"). We fixed those rules and re-checked that the 40 dev labels still score 40/40. This is a manual review, not a score: the held-out score is the judges' number.
- Status counts over all 250 threads: awaiting reply 105, live 45, not now 28, meeting booked 22, bounced/out of office 19, declined 18, referred 13.
- A rule that only checks who sent the last message scores about 60% (Claret's README).

### Challenges we ran into
Keeping the model away from the facts. A follow-up to a lender's prospect is where a made-up rate or covenant does damage, so the model never decides the status, it is told to say "we will send" rather than invent, and the checker flags anything not in the thread. Rule order also matters: a bounce, a decline or a booked meeting has to win over "no reply in 18 days".

### Accomplishments that we're proud of
Every status traces to a quoted line, every due date to a stated rule, and every draft is checked before a person sees it. One command runs the whole mailbox.

### What we learned
Rules for the decision and a model for the wording is a good split for client work: the team can audit the first and edit the second. A perfect score on the labels you tuned on means little until you read the threads you did not.

### What's next for FollowUp
- Read-only Microsoft Graph connector, so threads come straight from the team's Outlook.
- Write status and next action back to the CRM, which the brief notes is stale.
- Drafts in each sender's own tone, learned from their sent mail.
- Push approved drafts into Outlook as drafts, never sent automatically.

### Limits
Status rules are English phrase patterns and will miss phrasing they do not list. The checker catches invented names and numbers, not every invented claim, so a person approves each draft. Data is Claret's synthetic mailbox; no live inbox yet.

## Built with
Python, Claude, Modal, TuringDB, GitHub Actions

## Links
- Repo: https://github.com/yonghwa11701-hash/followup-agent
- Live demo: https://ai-work--followup-agent-web.us-east.modal.run
