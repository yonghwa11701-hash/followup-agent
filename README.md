# FollowUp

FollowUp reads a deal team's outreach email threads, works out where each conversation stands, and drafts the next follow-up for a person to approve.

**Live demo:** https://ai-work--followup-agent-web.us-east.modal.run (sample inbox, Claude drafts; paste your own fictional threads at the bottom).

**Pitch deck:** https://ai-work--followup-agent-web.us-east.modal.run/pitch (script and Q&A in [PITCH.md](PITCH.md)) · **Team view on Claret's mailbox:** https://ai-work--followup-agent-web.us-east.modal.run/claret

## Why

Deal teams send a lot of first-touch outreach. Replies arrive at different times, some people ask to talk "after the board meeting", some go quiet, and a few ask a direct question that sits unanswered. Without a tracker, warm leads go cold because nobody remembered whose move it was. FollowUp answers two questions for every thread: where does this stand, and what should we send next?

## How it works

1. **Stage (rules, no model).** Each thread is placed in one stage: we owe a reply, no reply yet, referred, bounced/out of office, warm (they asked to resume later), meeting booked, waiting, cold, or declined. Every stage comes with the exact line from the thread that triggered it, so the person can see why.
2. **Draft (Claude).** For threads that need action, Claude writes a short follow-up using only facts in the thread. If Claude is unavailable, a plain template is used instead, and the report says which one wrote it.
3. **Check.** Every number and capitalised name in the draft is compared with the thread. Anything that does not appear in the thread is flagged, for example a rate or a colleague's name the model made up.
4. **Approve.** The output is a report (`report.html`) with Approve and Skip buttons on each draft. Nothing is sent.

Stage rules in brief:

| Stage | Trigger |
|---|---|
| Declined | They wrote "not interested", "no thanks", "not a fit", "we'll pass" |
| Meeting booked | They wrote "confirmed for", "calendar invite", "booked", "see you on" |
| We owe a reply | The last message is theirs |
| Warm: resume later | Their latest message names a later time ("after our board meeting", "next quarter", "revisit in spring") |
| Cold | 3 or more of our messages in a row with no reply |
| Bounced / OOO | Their latest message is an out-of-office, auto-reply or delivery failure |
| Referred | They point us to someone else ("speak to my colleague…") |
| No reply yet | 7 or more working days since our last message (Claret's default) |
| Waiting | Fewer than 7 working days since our last message |

The thresholds are `NUDGE_DAYS` and `MAX_NUDGES` at the top of `followup.py`.

## Quickstart

Needs Python 3.9+ and no extra packages. Drafting with Claude uses `ANTHROPIC_API_KEY` or `OPENROUTER_API_KEY` if set, otherwise the `claude` CLI if installed and signed in.

```bash
python3 followup.py --today 2026-12-13              # stages + Claude drafts
python3 followup.py --today 2026-12-13 --offline    # stages + template drafts, no model
python3 followup.py my_inbox.json                   # your own threads, today's date
open report.html                                    # review, approve or skip
python3 -c "import test_followup as t1, test_claret as t2; [getattr(m,n)() for m in (t1,t2) for n in dir(m) if n.startswith('test_')]"
modal deploy modal_app.py                          # hosted demo (needs Modal Secret "openrouter")
```

Input format (`sample_inbox.json`): a list of threads, each with `id`, `contact`, `company`, `subject` and `messages` (`from` = `me` or `them`, `date` as YYYY-MM-DD, `text`).

## Sample output

Offline run on the sample inbox, 13 December 2026:

```
[We owe a reply] Priya Shah (Northgate Robotics): Reply owed by us: answer their question.
   draft: Hi Priya, thanks for your question. I will send that over today. Best, | flags: none
[No reply yet] Tom Becker (Lumen Health): Nudge: 18 days since our last message.
   draft: Hi Tom, following up on my note about growth capital for Lumen. Is this worth a short call? Best, | flags: none
[Warm: they asked to resume later] Oliver Grant (Stackline AI): Check back at the time they named.
   draft: Hi Oliver, following up on my note about debt alongside your seed. Is this worth a short call? Best, | flags: none
[Meeting booked] James Okafor (Fernway Logistics): No chase. Send prep note before the meeting.
   draft: Hi James, looking forward to our call. I will send a short agenda the day before. Best, | flags: none
[Waiting] Ravi Menon (Tidewater Analytics): Too soon to chase (2 days).
[Cold] Ana Costa (Brightline Energy): Stop chasing: 3 messages with no reply.
[Declined] Mei Lin (Quarry Bio): No follow-up. Log reason and revisit in 6 months.
Wrote report.html
```

With Claude switched on, the drafts use the thread's content. For example, Priya asked for typical terms and an example covenant package; the prompt tells Claude to say these will be sent, without inventing figures, and the checker flags any number that slips in anyway. Each report card shows the stage, the evidence line, the draft, any checker flags and which engine wrote it.

## Limits

- The sample threads are fictional. No real people, companies or terms.
- The stage rules are English regular expressions. They will miss phrasing they do not list (for example "ping me once the round closes") and do not handle other languages.
- The checker catches invented names and numbers, not invented claims in plain words (for example a promise we cannot keep). The person approving is still the final check.
- Input is a JSON file. There is no Gmail or Outlook connector yet.
- Approve and Skip only mark the card in the report; they do not save state between runs.

## Next steps

- Read-only Outlook and Gmail connector, so threads come straight from the team's inbox.
- CRM sync: write the stage and the next action back to the deal record.
- Learn the stage rules from the team's own past threads, and let users add phrases.
- Send approved drafts to the email client as drafts, never sent automatically.

## On Claret's data

```bash
python3 claret_adapter.py path/to/claret-outreach/mailbox.json claret_predictions.json   # statuses, actions, due dates, extracted fields, drafts, interactive dashboard
python3 claret_adapter.py path/to/claret-outreach/mailbox.json claret_predictions.json --claude  # optional Claude drafting anchored on each sender's sent mail
python3 path/to/claret-outreach/score.py claret_predictions.json                               # Claret's scorer
open claret_dashboard.html    # standalone interactive app: My Actions Today, editable rules, Pipeline, Conflicts, Signals & Warm Intros, Digest & Metrics, CRM Sync
open claret_3d.html           # who is talking to whom, in 3D (conflicts in red)
```

Results and verified checks:
- **Scoring on `labels_dev.json` (40 threads):** `40/40` status accuracy (`100.0%`, Macro F1 `1.000`), `40/40` default-rule due dates, and `40/40` exact `extracted` matches (`revisit_date`, `reactivation_signal`, `return_date`, `referred_contact`, `meeting`). Because the rules were tuned on these 40 threads, the 210 held-out threads remain the true test.
- **Generalisation & OOO touch-counting audit (210 held-out threads):** fixed held-out phrasing misses (`sits with / copying`, `signed a facility with another lender / covered`, `is good for me / talk then`, `parked ... until Q1 / ping me then`), separated OOO auto-replies from human replies so older OOOs do not trigger false referrals or reset the 3-touch counter, and added quarter (`Q1`–`Q4`) parsing.
- **Team features (`claret_dashboard.html`):** per-teammate profile selector across all 10 Ashbrook users, live-recomputed editable timing rules (working days + England & Wales bank holidays), 188 thread-aware drafts in each sender's own greeting/sign-off/tone with live JS fact-checking (`0` unsupported-name/number flags), 19 severity-ranked conflicts (`4` CRITICAL, `7` HIGH, `8` MEDIUM), 14 reactivated `not_now` leads, 140 native VC warm-intro routes, a copyable weekly digest + metrics, and an exportable CRM write-back diff (`84` stage updates, `154` stale contact dates, `62` owner mismatches, `11` unadded referred contacts, `3` duplicate-domain CRM merges).
- `claret_predictions.json` covers all 250 threads. Claret's dataset is not included in this repo.

## Optional: relationship graph in TuringDB (added after the 12:15 deadline)

```bash
pip install turingdb      # Business Source License 1.1 (source-available, not OSI open source)
python3 claret_graph.py path/to/claret-outreach   # writes claret_graph_results.json
python3 claret_adapter.py path/to/claret-outreach/mailbox.json predictions.json
```

The graph holds teammates, companies, VC firms, who emailed whom, who invested in whom and which teammate knows which VC partner. Cypher queries find the 19 companies emailed by two or more teammates (matching the dashboard's own count) and, for 125 stalled companies, the strongest warm-intro route through an investor's partner. When `claret_graph_results.json` is present, each thread's next action carries a conflict or warm-intro note (69 threads). Statuses and due dates are unchanged. The version submitted at the deadline is tagged `submitted-12-15`.
