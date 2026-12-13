# FollowUp: 3-minute pitch script

Deck: https://ai-work--followup-agent-web.us-east.modal.run/pitch (arrow keys or click; `f` for full screen).
Live demo: `/` (sample inbox, Claude drafts) and `/claret` (team view on Claret's mailbox).

| Slide | Time | Say |
|---|---|---|
| 1 FollowUp | 0:00–0:15 | "FollowUp reads a deal team's outreach mailbox and tells you, for every thread, where it stands, what to do next and by when, with a draft ready. A person approves. Nothing is sent." |
| 2 The problem | 0:15–0:35 | "Claret's lender has 10 mailboxes and 250 outreach threads. Replies, out-of-office notes, referrals and 'maybe next year' come in at different times, and the CRM is stale. The question every Monday is: whose move is it?" |
| 3 160 | 0:35–0:50 | "On Claret's data today, 160 actions are due or overdue, 96 of them overdue. FollowUp lists every one by person, with the line that set it." |
| 4 How it works | 0:50–1:20 | "Three steps. Rules decide the status, in a fixed order, and quote the line that decided it. Claret's own rules set the next action and the date: working days, bank holidays, out-of-office return dates. Then a short draft in the sender's own voice, checked so it only uses facts from the thread and the news feed." |
| 5 One thread | 1:20–1:50 | "Oskar said 'well funded for now, maybe next year'. A week later, on 6 December, the news feed shows a €63m Series C. FollowUp moves him from 'not now' to 're-engage today', drafts a note citing the round and quoting his own words back to him, and suggests a warm intro: Hannah knows a partner at one of Braeon's investors." |
| 6 Team view | 1:50–2:10 | "Across the team: 19 companies emailed by two people at once, 125 warm-intro routes from a relationship graph, 188 drafts ready, and 14 'not now' leads to re-engage today because they raised or hired." |
| 7 Results | 2:10–2:35 | "On Claret's 40 labelled threads, 40 out of 40 statuses and due dates with their own scorer. The rules were tuned on those 40, so we read the other 210 by hand, fixed 6 misreads, and kept 40 out of 40. The held-out score is yours to run." |
| 8 Trust | 2:35–2:45 | "Evidence on every status, a checker on every draft, and a person approves every send." |
| 9 First week | 2:45–2:55 | "In a first week with Claret: read-only Outlook connection, write back to the CRM, tune the phrases on your own mail." |
| 10 Close | 2:55–3:00 | "FollowUp: where every thread stands, and what's next." |

If there is time for a live demo, open `/claret`: the pipeline map, then "Ask the agent", then a teammate's mailbox; `/agent` replays the agent step by step on real threads.

## Likely questions (short, true answers)

- **Is 40/40 over-fitted?** Possibly on wording: the rules were tuned on those 40. That is why we read all 210 unlabelled threads by hand and fixed what they missed. Your held-out labels are the real test.
- **Why rules and not an LLM classifier?** Every status has to be explainable to the deal team and stable from run to run. Rules give a quoted reason and are cheap to run on every mailbox every morning. An LLM is a sensible fallback for replies the rules cannot place.
- **Does it work on real Outlook?** It reads Microsoft Graph message format, which is what Outlook's API returns, but it has only run on Claret's synthetic export. No live mailbox yet.
- **Other languages?** No. The phrase rules are English only.
- **Will the drafts invent terms?** The Claret drafts are assembled from the thread and the news feed, with no model. In the general agent, Claude writes them and a checker flags any name or number not in the thread. A checker cannot catch every invented promise, so a person approves each one.
- **How is this different from CRM sequencing tools?** Sequencers send a fixed cadence. FollowUp reads what the person actually said (deferred to February, referred to the CFO, out until 7 January) and changes the next step to match. We have not benchmarked against a specific product.
- **What would you need from Claret?** Read-only mailbox access for a pilot team, the CRM export, and a week of their phrasing to tune on.
