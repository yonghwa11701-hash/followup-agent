# FollowUp

FollowUp turns a lending team’s outreach inbox into a daily list of who needs a reply, when to follow up, and why. It was submitted to the Algosoup FDE Hackathon for Claret Capital Partners’ outreach challenge.

**Live demo:** https://ai-work--followup-agent-web.us-east.modal.run (sample inbox, Claude drafts; paste your own fictional threads at the bottom).

**Pitch deck:** https://ai-work--followup-agent-web.us-east.modal.run/pitch (script and Q&A in [PITCH.md](PITCH.md)) · **Team view:** https://ai-work--followup-agent-web.us-east.modal.run/claret · **Step-by-step replay:** https://ai-work--followup-agent-web.us-east.modal.run/agent · **3D graph:** https://ai-work--followup-agent-web.us-east.modal.run/3d

## Why

Deal teams send a lot of first-touch outreach. Replies arrive at different times, some people ask to talk "after the board meeting", some go quiet, and a few ask a direct question that sits unanswered. Without a tracker, warm leads go cold because nobody remembered whose move it was. FollowUp answers two questions for every thread: where does this stand, and what should we send next?

## How it works

1. **Read the conversation.** The Claret adapter groups messages by Outlook conversation ID, strips quoted replies, and looks up the company in the CRM export.
2. **Decide what to do.** Ordered Python rules recognise replies, referrals, deferrals, meetings and out-of-office messages. Each dashboard row shows the status, a message excerpt, the next action and a due date. A return date, for example, schedules a reminder for the next working day.
3. **Prepare a draft.** The separate sample inbox can ask Claude to draft up to six replies concurrently using a Python thread pool. The default Claret dashboard uses templates with each sender’s greeting and sign-off. The Claret command also offers optional Claude drafting. This application uses no custom GPU kernels.
4. **Review.** The checker flags names, numbers, amounts (including a changed currency or scale) and claims such as “signed” or “approved” that never appear in the thread. It compares words, not meaning. An owner reads the evidence and decides whether to use the draft. The app stages the decision locally.

The sample inbox uses the following stages. The Claret adapter uses the organizer’s seven categories.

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
[No reply yet] Tom Becker (Lumen Health): Nudge: 12 working days since our last message.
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

The hosted sample showed four drafts labelled Claude across seven fictional conversations. Each card shows the stage, evidence, drafting engine and any checker flags. When Priya asks for typical terms and a sample covenant package, the suggested action is to reply to her question. The owner checks what they can promise before sending.

## Limits

- The sample threads are fictional. No real people, companies or terms.
- The stage rules are English regular expressions. They will miss phrasing they do not list (for example "ping me once the round closes") and do not handle other languages.
- The hackathon version of the checker accepted a change from £5.75m to $5.75m and an unsupported claim that a covenant had been signed. Both are now flagged and tested. It still can’t catch a claim whose key word is already in the thread (“once signed” becoming “signed”), or a promise worded in a way it doesn’t list.
- Input is a JSON file. There is no Gmail or Outlook connector yet.
- Approve and Skip mark the sample report in memory. The Claret dashboard stores approval decisions in the browser. Outlook draft creation and CRM write-back remain proposed integrations.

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
open claret_dashboard.html    # standalone interactive app: Actions due, Team pipeline, Conflicts, Signals & intros, Weekly digest, CRM sync (with editable timing rules)
open claret_3d.html           # who is talking to whom, in 3D (conflicts in red)
```

### Verified results

The organizer supplied synthetic data for 13 December 2026. The archive contains 627 messages in 250 conversations across ten mailboxes. All 250 conversation IDs appear in the tagged predictions. Claret released labels for 40 examples. The rules were tuned on those examples, so accuracy on the other 210 is unknown.

| Measure | Tagged submission | Later demo |
|---|---:|---:|
| Status, default action and due date, each on 40 labelled threads | 40/40 | 40/40 |
| Actions due or overdue | 163 | 160 |
| Of those, overdue | 103 | 96 |
| Companies contacted by multiple teammates | 19 | 19 |
| Deferred leads with a reason to re-engage | 13 | 14 |
| Drafts in the Claret dashboard | 0 | 188 |
| Tests passed locally | 12 | 19 |

Claret’s scorer reported macro F1 of 1.000. It scores status accuracy and reports due dates separately. A direct comparison also matched all 40 default actions in both versions and all 40 structured extraction objects in the later demo. A review commit changed five unlabelled statuses and one additional due date. [Tagged submission](https://github.com/yonghwa11701-hash/followup-agent/tree/submitted-12-15) · [Review commit](https://github.com/yonghwa11701-hash/followup-agent/commit/07ea327)

The later dashboard contains 182 sender-style templates and six introduction templates. Its browser checker reported zero flags across the 188 drafts. The hackathon version of the Python checker flagged nine quoted day-of-month numbers, each supported by a dated message; it now accepts these and flags none of the 188. Reviewers still need to check the meaning. The accompanying predictions include refreshed text for all 14 re-engagement drafts. [Prediction export](claret_predictions.json)

The dashboard includes editable timing rules, a weekly digest and proposed CRM corrections covering 84 stages, 154 dates, 62 owner mismatches, 11 referred contacts and three duplicate-company merges. These are proposed changes to synthetic records.

## Optional relationship graph in TuringDB

```bash
pip install turingdb      # Business Source License 1.1 (source-available, not OSI open source)
python3 claret_graph.py path/to/claret-outreach   # writes claret_graph_results.json
python3 claret_adapter.py path/to/claret-outreach/mailbox.json predictions.json
```

The TuringDB graph was added after submission. Its Cypher queries find 19 companies contacted by multiple teammates and possible introductions for 125 stalled companies. An introduction connects a teammate to a partner at one of the company’s investors. The dashboard’s broader introduction list has 140 entries. [Graph queries](claret_graph.py)

## License

This repository's code is licensed under the [MIT License](LICENSE).

- **Optional dependency:** `turingdb` (used only by the optional [claret_graph.py](claret_graph.py) script) is not bundled here and is licensed separately under Business Source License 1.1 (source-available, not OSI open source).
- **Challenge data:** Claret Capital Partners' synthetic dataset (`claret-outreach`) is not included in this repository and remains subject to the hackathon organizer's terms.
- **Use & review:** The sample threads in `sample_inbox.json` are fictional. The software is provided as-is; a human must review every draft against the source thread before sending.

