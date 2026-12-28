# Devpost fields (paste-ready)

## Project name
FollowUp: the outreach follow-up agent

## Elevator pitch
Reads a deal team's outreach mailbox, shows where every thread stands with an excerpt, sets next actions and due dates, and drafts follow-ups for human review. Nothing is sent automatically.

## About the project

### Inspiration
Growth lenders send a lot of first-touch outreach. Replies come back at different times: one founder asks for terms, another says "after our board meeting", a third is out of office, a fourth refers you to a colleague. Without a tracker nobody is sure whose move it is, teammates email the same company (sometimes via duplicate CRM records), CRM stages go stale, and deferred leads go cold. Claret Capital Partners' challenge brief asked for an agent that reads the outreach mailbox, works out where every conversation stands, and prepares the next follow-up.

### What it does
- **Status & structured extraction for every thread (250/250):** classifies all seven Claret statuses (`awaiting_reply`, `live`, `meeting_booked`, `not_now`, `referred`, `declined`, `bounced_ooo`) backed by an evidence excerpt (up to 200 characters from a cleaned message), plus structured `extracted` entities (`revisit_date`, `reactivation_signal`, `referred_contact` name/title/email, `return_date`, and `meeting` timestamps).
- **Editable timing rules & working-day scheduler:** default rules (7 working days nudge, max 3 touches, 2 working days reply SLA, 90-day park, 12-month suppress, England & Wales bank holidays) can be edited live in the dashboard, immediately recomputing due dates and action queues.
- **Signals & VC warm-intro router:** keeps a deferred lead's `not_now` status while changing its recommended action to `re_engage` when a later funding round or finance hire appears in `signals.json` (14 threads), and finds possible VC partner intro routes for 140 companies natively from `team.json` and merged CRM investors; the optional TuringDB graph script (added after the submission tag) picks routes for 125 stalled companies.
- **Team web app (`claret_dashboard.html`, live at `/claret`):** includes a pipeline map, an "Ask the agent" panel answering predefined questions over the snapshot, per-teammate mailboxes, and six tabs:
  1. **Actions due:** per-teammate profile switcher, editable timing rules, extracted entity chips, and an editable draft drawer (160 due across 250 threads on 13 December: 64 due on the day and 96 overdue).
  2. **Team pipeline:** interactive 10-owner x 7-status matrix with live search and CRM-vs-mailbox comparison.
  3. **Conflicts (19):** 19 companies contacted by multiple teammates, severity-ranked (`4` CRITICAL, `7` HIGH, `8` MEDIUM) with recommended single owner and duplicate-CRM detection (`3` domain duplicates merged).
  4. **Signals & intros:** reactivated leads + filterable VC intro paths with copyable ask messages.
  5. **Weekly digest:** auto-generated weekly team digest + response rates and CRM health stats.
  6. **CRM sync:** exportable JSON write-back diff proposed against synthetic CRM records (`84` stage lags, `154` stale dates, `62` owner mismatches, `11` unadded referred contacts, `3` duplicate merges) + proposed read-only Microsoft Graph / Outlook Drafts architecture.
- **Drafts & checking:** the Claret dashboard builds 188 template drafts (`182` tailored to each teammate's greeting, sign-off, and tone + `6` warm-intro templates; `--claude` is available as an optional CLI flag). The separate sample inbox runs up to six concurrent Claude drafting requests via a Python thread pool. In the Claret dashboard, the browser checker reported `0` flags across the 188 drafts, while the Python checker flagged `9` quoted day-of-month dates that each matched a dated message. Because zero browser flags do not guarantee factual accuracy, every card surfaces thread evidence for human review. Approve/Skip state persists in browser storage; nothing is sent automatically.

### How we built it
Python standard library for the core classifier, entity extractor, CRM reconciler, warm-intro ranker, and standalone dashboard generator (`claret_adapter.py` + `claret_dashboard_template.html`), paired with `followup.py`'s sample classifier, thread-pool Claude drafting, and Modal hosted demo (no custom GPU kernels). A JavaScript checker and working-day scheduler mirror the Python rules inside the single-file dashboard so editing timing rules or draft text updates locally in the browser. Twelve tests pass on the `submitted-12-15` submission tag (`60a2f6d`), and 19 tests (`12` in `test_followup.py` + `7` in `test_claret.py`) pass on the later demo code.

### Results
- Claret's `score.py` on `labels_dev.json` (40 threads): **40/40 status accuracy (100.0%, Macro F1 1.000)**, **40/40 default-rule due dates**, **40/40 default actions**, and **40/40 exact `extracted` field matches** on the later demo. Because the rules were tuned on these 40 examples and no judge labels were released for the remaining 210 synthetic threads, accuracy on the other 210 is unknown.
- A post-submission commit (`07ea327`) updated rules for edge phrasing (such as `"sits with ... copying"`, `"signed a debt facility with another lender"`, `"is good for me. Talk then!"`, `"parked ... until Q1"`) and separated out-of-office auto-replies from human replies so older OOOs do not trigger false referrals or reset the 3-touch counter; this changed six unlabelled predictions (five statuses and one due date) while keeping `40/40` on `labels_dev.json`.
- Status distribution across all 250 threads: `awaiting_reply` 105, `live` 45, `not_now` 28, `meeting_booked` 22, `bounced_ooo` 19, `declined` 18, `referred` 13.
- Claret's README describes an ~60% last-sender baseline (without code); a simple two-output last-sender check scored `19/40` on the 40 development labels.

### Challenges we ran into
Keeping templates truthful while matching 10 teammates' voices, separating OOO auto-replies from human replies so touch counts and referrals stay accurate, reconciling duplicate CRM companies that share a domain under different owners, ensuring overdue `live` replies don't blindly confirm call times that are already in the past, and verifying where simple name/number checks leave semantic gaps.

### Accomplishments that we're proud of
Every status cites a thread excerpt, every entity (`referred_contact`, `revisit_date`, `return_date`, `meeting`, `reactivation_signal`) is extracted cleanly, every teammate gets a personalised action queue with editable staged drafts, and the CRM sync tab exports exact proposed diffs against stale CRM records.

### What we learned
Deterministic rules + verifiable extraction + human-in-the-loop review is the right architecture for deal teams: every classification rule and due date can be inspected, and surfacing the exact evidence line beside each draft keeps a human responsible for claims and commitments before anything is sent.

### What's next for FollowUp
- Connect live read-only Microsoft Graph delta queries (`Mail.Read`) and Outlook Drafts API (`POST /users/{id}/messages`, `isDraft: true`) for a pilot team.
- Apply approved CRM write-back diffs to Claret's CRM API.
- Tune phrase rules and templates on a pilot team's real emails and draft edits.

### Limits
Status and extraction rules use English phrase patterns and can miss novel wording outside the tested patterns. The checker looks for unfamiliar numbers and mid-sentence capitalised names: in direct testing it flagged an unfamiliar `42%` rate, but accepted `£5.75m` changed to `$5.75m` or `£5.75bn`, a sentence-initial new first name, and an unsupported claim that a covenant had been signed. All runs use Claret's synthetic dataset (`claret-outreach`) and fictional sample threads; live Outlook draft creation and CRM write-back are proposed pilot integrations. The TuringDB graph, 188 sender-tone dashboard drafts, CRM sync diff, and `/agent` replay were added after the `submitted-12-15` submission tag.

## Built with
Python, HTML/CSS/JavaScript, Claude (Messages API / CLI), Modal, TuringDB, GitHub Actions

## Links
- Repo: https://github.com/yonghwa11701-hash/followup-agent
- The hosted pages below are now offline; the same pages are HTML files in this repository.
- Live sample: https://ai-work--followup-agent-web.us-east.modal.run
- Pitch deck: https://ai-work--followup-agent-web.us-east.modal.run/pitch
- Team dashboard: https://ai-work--followup-agent-web.us-east.modal.run/claret
- Agent replay: https://ai-work--followup-agent-web.us-east.modal.run/agent
- 3D graph: https://ai-work--followup-agent-web.us-east.modal.run/3d
