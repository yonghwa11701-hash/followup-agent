# Devpost fields (paste-ready)

## Project name
FollowUp: the outreach follow-up agent

## Elevator pitch
Reads a deal team's outreach mailbox, says where every thread stands with the line that proves it, sets the next action and due date, and drafts the follow-up in the sender's voice. Nothing is sent.

## About the project

### Inspiration
Growth lenders send a lot of first-touch outreach. Replies come back at different times: one founder asks for terms, another says "after our Series B", a third is out of office, a fourth refers you to their CFO. Without a tracker nobody is sure whose move it is, two teammates email the same company (sometimes via duplicate CRM records), CRM stages go stale, and warm leads go cold. Claret's brief asked for an agent that reads the outreach mailbox, works out where every conversation stands, and drafts the next follow-up.

### What it does
- **Status & structured extraction for every thread (250/250):** classifies all seven Claret statuses (`awaiting_reply`, `live`, `meeting_booked`, `not_now`, `referred`, `declined`, `bounced_ooo`) backed by the exact quoted evidence line, plus structured `extracted` entities (`revisit_date`, `reactivation_signal`, `referred_contact` name/title/email, `return_date`, and `meeting` timestamps).
- **Editable timing rules & working-day scheduler:** default rules (7 working days nudge, max 3 touches, 2 working days reply SLA, 90-day park, 12-month suppress, England & Wales bank holidays) can be edited live in the dashboard, immediately recomputing due dates and action queues.
- **Signals & VC warm-intro router:** automatically flips `not_now` leads to `re_engage` when a later funding round or finance hire lands in `signals.json` (14 threads), and finds a warm-intro route (a teammate who knows a partner at one of the company's investors) for 140 companies from `team.json` and the CRM; the optional TuringDB graph picks the best route for 125 stalled companies.
- **Team web app (`claret_dashboard.html`, live at `/claret`):** a pipeline map of every thread, an "Ask the agent" panel, each teammate's mailbox, and six tabs:
  1. **Actions due:** per-teammate profile switcher, editable timing rules, extracted entity chips, and one-click editable draft drawer.
  2. **Team pipeline:** interactive 10-owner × 7-status matrix with live search and CRM-vs-mailbox comparison.
  3. **Conflicts (19):** severity-ranked (`4` CRITICAL, `7` HIGH, `8` MEDIUM) with recommended single owner and duplicate-CRM detection (`3` domain duplicates merged).
  4. **Signals & intros:** reactivated leads + filterable VC intro paths with one-click copyable asks.
  5. **Weekly digest:** auto-generated team digest + response rates and CRM health stats.
  6. **CRM sync:** exportable JSON write-back diff (`84` stage lags, `154` stale dates, `62` owner mismatches, `11` unadded referred contacts, `3` duplicate merges) + read-only Microsoft Graph / Outlook Drafts architecture.
- **Sender-tone drafts + live fact-checker:** 188 drafts tailored to each teammate's learned greeting, sign-off, tone, and thread context (no generic placeholders, and never accepting past proposed call slots), with every name and number checked against the thread, the news feed and the team's own signatures before a person sees it. Re-engage drafts quote the prospect's own earlier words rather than paraphrasing them. Approve/Skip state persists locally; nothing is auto-sent.

### How we built it
Python standard library for the core classifier, entity extractor, CRM reconciler, warm-intro ranker, and standalone dashboard generator (`claret_adapter.py` + `claret_dashboard_template.html`), paired with `followup.py`'s fact-checker and Modal hosted demo. A native JavaScript fact-checker and working-day scheduler mirror the Python rules inside the single-file dashboard so editing timing rules or draft text updates instantly in the browser. 19 unit tests (`12` in `test_followup.py` + `7` in `test_claret.py`) verify stages, OOO touch isolation, extractions, CRM deduplication, and fact-checking.

### Results
- Claret's `score.py` on `labels_dev.json` (40 threads): **40/40 status accuracy (100.0%, Macro F1 1.000)**, **40/40 default-rule due dates**, and **40/40 exact `extracted` field matches**. Because the rules were tuned on these 40 threads, the 210 held-out threads remain the real test.
- Audited all 210 held-out threads to catch generalisation gaps (for example `"sits with ... copying"`, `"signed a debt facility with another lender"`, `"is good for me. Talk then!"`, `"parked ... until Q1"`, and preventing OOO auto-replies from triggering false referrals or resetting the 3-touch counter) while holding `40/40` on `labels_dev.json`.
- Status distribution across all 250 threads: `awaiting_reply` 105, `live` 45, `not_now` 28, `meeting_booked` 22, `bounced_ooo` 19, `declined` 18, `referred` 13.
- A baseline checking only who sent last scores about 60% (Claret README).

### Challenges we ran into
Keeping drafts truthful while matching 10 teammates' voices, separating OOO auto-replies from human replies so touch counts and referrals stay accurate, reconciling duplicate CRM companies that share a domain under different owners, and ensuring overdue `live` replies don't blindly confirm call times that are already in the past.

### Accomplishments that we're proud of
Every status cites its exact proof line, every entity (`referred_contact`, `revisit_date`, `return_date`, `meeting`, `reactivation_signal`) is extracted cleanly, every teammate gets a personalised action queue with sender-tone drafts and live fact-checking, and the CRM write-back diff surfaces exact stale fields ready for API sync.

### What we learned
Deterministic rules + verifiable extraction + human-in-the-loop editable drafts is the right architecture for deal teams: the team can inspect every rule, tweak the cadence, and edit any draft knowing a fact-checker is watching numbers and names.

### What's next for FollowUp
- Connect live read-only Microsoft Graph delta queries (`Mail.Read`) and Outlook Drafts API (`POST /users/{id}/messages`, `isDraft: true`).
- Apply approved CRM write-back diffs directly to Claret's CRM API.
- Add feedback-driven phrase learning from edits teammates make to staged drafts.

### Limits
Status and extraction rules use English phrase patterns and can miss novel wording outside the tested patterns. The fact-checker catches unsupported numbers and mid-sentence capitalised names rather than semantic mischaracterisations, so human approval remains essential. All runs use Claret's synthetic dataset (`claret-outreach`) and fictional sample threads rather than live production mailboxes.

## Built with
Python, HTML/CSS/JavaScript, Claude (Messages API / CLI), Modal, TuringDB, GitHub Actions

## Links
- Repo: https://github.com/yonghwa11701-hash/followup-agent
- Live demo: https://ai-work--followup-agent-web.us-east.modal.run
- Pitch deck: https://ai-work--followup-agent-web.us-east.modal.run/pitch
- Agent replay, step by step: https://ai-work--followup-agent-web.us-east.modal.run/agent
- Team view: https://ai-work--followup-agent-web.us-east.modal.run/claret · 3D: /3d
