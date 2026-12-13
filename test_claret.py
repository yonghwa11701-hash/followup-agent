import json
import tempfile
from datetime import date
from pathlib import Path

import claret_adapter as ca


def _msg(sender, dt, text, subj="Intro: Acme", meeting_type=None, start_dt=None):
    m = {
        "conversationId": "T1",
        "subject": subj,
        "sentDateTime": f"{dt}T10:00:00Z",
        "from": {"emailAddress": {"address": sender, "name": sender.split("@")[0]}},
        "toRecipients": [{"emailAddress": {"address": "alex@acme.io"}}],
        "ccRecipients": [],
        "body": {"contentType": "text", "content": text},
    }
    if meeting_type:
        m["meetingMessageType"] = meeting_type
    if start_dt:
        m["startDateTime"] = {"dateTime": start_dt, "timeZone": "UTC"}
    return m


def _mailbox(owner_name, owner_email, messages, cid="T1"):
    for m in messages:
        m["conversationId"] = cid
    return {
        "mailboxes": [{
            "user_id": "U01",
            "displayName": owner_name,
            "userPrincipalName": owner_email,
            "mailFolders": [],
            "value": messages,
        }]
    }


def test_heldout_status_patterns():
    cases = [
        ("Financing sits with our COO, Amara Moreau. Copying them here: amoreau@tessarabioworks.co.", "referred"),
        ("Appreciate the outreach, but we signed a debt facility with another lender last month, so we're covered.", "declined"),
        ("Wednesday 9 December at 14:30 is good for me. Talk then!", "meeting_booked"),
        ("Thanks, but we've parked all financing conversations until Q1. Please ping me then.", "not_now"),
        ("Thanks, I've grabbed a slot through your booking link for Monday 7 December at 14:00. Speak then.", "meeting_booked"),
        ("How about Monday 30 November at 16:00? If not, Friday 4 December at 16:30 is fine too.", "live"),
    ]
    for txt, expected in cases:
        mb = _mailbox("Eleanor Whitcombe", "eleanor@ashbrookgc.com", [
            _msg("eleanor@ashbrookgc.com", "2026-12-01", "Hi Alex, open to a chat?"),
            _msg("alex@acme.io", "2026-12-05", txt),
        ])
        t = ca.threads(mb)[0]
        st, _ = ca.claret_status(t)
        assert st == expected, f"Expected {expected} for {txt!r}, got {st}"


def test_ooo_does_not_trigger_referred_or_reset_touches():
    mb = _mailbox("Tom Harrington", "tom@ashbrookgc.com", [
        _msg("tom@ashbrookgc.com", "2026-11-06", "Hey Ben, intro from Sanne."),
        _msg("tom@ashbrookgc.com", "2026-11-16", "Hi Ben, bumping this up."),
        _msg("ben@jaspon.co", "2026-11-16", "Hi, I'm currently on annual leave and will be back on 19 November. For urgent matters please contact Sanne Varga at s.varga@jaspon.co."),
        _msg("tom@ashbrookgc.com", "2026-11-23", "Hi Ben, last ping from me, I promise."),
    ])
    t = ca.threads(mb)[0]
    st, ev = ca.claret_status(t)
    assert st == "awaiting_reply"
    act, due = ca.next_action(st, t, ev)
    assert act == "close_or_try_other_contact"
    assert due == ca.TODAY


def test_find_date_formats_and_next_year_fallback():
    ref = date(2026, 11, 6)
    assert ca.find_date("return on 13/01/2027", ref) == date(2027, 1, 13)
    assert ca.find_date("until Wednesday 30 December", ref) == date(2026, 12, 30)
    assert ca.find_date("revisit in May", ref) == date(2027, 5, 1)
    assert ca.find_date("parked until Q1", ref) == date(2027, 1, 1)
    assert ca.find_date("try again in Q2", ref) == date(2027, 4, 1)
    assert ca.find_date("Maybe next year.", ref) is None


def test_extract_all_five_referral_syntaxes_and_meetings():
    refs = [
        ("Please speak to Yara Castillo (Head of Finance), yara.castillo@wylissystems.io. Best, Eva", "Yara Castillo", "Head of Finance", "yara.castillo@wylissystems.io"),
        ("Thanks James. Aisha Marchetti, our Finance Director, handles all debt conversations. You can reach them at aisha.marchetti@valeartreasury.eu. Best, Elif", "Aisha Marchetti", "Finance Director", "aisha.marchetti@valeartreasury.eu"),
        ("Hi, I've moved roles internally. Tobias Mensah (Finance Director) now covers this: tobias.mensah@sylvexmarket.eu. Sara", "Tobias Mensah", "Finance Director", "tobias.mensah@sylvexmarket.eu"),
        ("Appreciate it. Best to talk to Ben Rossi, who joined recently as Head of Finance. Their email is ben.rossi@jaspon.co. Thanks, Sanne", "Ben Rossi", "Head of Finance", "ben.rossi@jaspon.co"),
        ("Thanks for the note. Financing sits with our COO, Amara Moreau. Copying them here: amoreau@tessarabioworks.co. Hanna", "Amara Moreau", "COO", "amoreau@tessarabioworks.co"),
    ]
    for txt, ename, etitle, eemail in refs:
        got = ca.extract_referred_contact(txt)
        assert got == {"name": ename, "title": etitle, "email": eemail}, f"Got {got} for {txt}"

    mb = _mailbox("Tom Harrington", "tom@ashbrookgc.com", [
        _msg("tom@ashbrookgc.com", "2026-12-03", "Would Wednesday 9 December at 14:30 work?"),
        _msg("emeka@fjorum.com", "2026-12-05", "Wednesday 9 December at 14:30 is good for me. Talk then!"),
    ])
    t = ca.threads(mb)[0]
    st, ev = ca.claret_status(t)
    assert ca.extract_fields(st, t, ev) == {"meeting": "2026-12-09T14:30"}


def test_crm_merge_conflicts_warm_intros_and_sync_diff():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "team.json").write_text(json.dumps({
            "users": [
                {"user_id": "U01", "name": "Eleanor Whitcombe", "email": "eleanor@ashbrookgc.com", "title": "Partner", "office": "London", "sectors": ["fintech"], "signature": "Eleanor Whitcombe", "knows_vc_partners": []},
                {"user_id": "U02", "name": "Marcus Adeyemi", "email": "marcus@ashbrookgc.com", "title": "Partner", "office": "London", "sectors": ["healthtech"], "signature": "Marcus Adeyemi", "knows_vc_partners": [{"vc_id": "V01", "partner_name": "Harriet Nielsen", "strength": "strong"}]},
            ],
            "vc_firms": [{"vc_id": "V01", "name": "Northbeam Ventures", "domain": "northbeam.vc"}],
        }))
        (d / "crm_export.json").write_text(json.dumps({
            "companies": [
                {"company_id": "C1", "name": "Acme", "domain": "acme.io", "owner_id": "U02", "crm_stage": "Contacted", "last_contact_date": "2026-11-01", "investor_ids": ["V01"], "contacts": [{"name": "Alex", "email": "alex@acme.io"}]},
                {"company_id": "C2", "name": "Acme Ltd", "domain": "acme.io", "owner_id": "U01", "crm_stage": "Prospect", "last_contact_date": None, "investor_ids": [], "contacts": []},
            ]
        }))
        (d / "signals.json").write_text(json.dumps({"signals": [
            {"signal_id": "S1", "date": "2026-12-05", "type": "funding_round", "company_name": "Acme Ltd", "company_domain": "", "headline": "Acme raises €10m Series B"},
        ]}))
        mb = {
            "mailboxes": [
                {
                    "user_id": "U01", "displayName": "Eleanor Whitcombe", "userPrincipalName": "eleanor@ashbrookgc.com", "mailFolders": [],
                    "value": [
                        {**_msg("eleanor@ashbrookgc.com", "2026-11-10", "Dear Alex, intro."), "conversationId": "T_A"},
                        {**_msg("alex@acme.io", "2026-11-12", "Not a priority right now. Let's reconnect once we've closed our next round."), "conversationId": "T_A"},
                    ],
                },
                {
                    "user_id": "U02", "displayName": "Marcus Adeyemi", "userPrincipalName": "marcus@ashbrookgc.com", "mailFolders": [],
                    "value": [
                        {**_msg("marcus@ashbrookgc.com", "2026-12-01", "Hi Alex, quick note."), "conversationId": "T_B"},
                        {**_msg("alex@acme.io", "2026-12-02", "Thanks, but we're not interested. Please remove me."), "conversationId": "T_B"},
                    ],
                },
            ]
        }
        ca.load_context(d)
        assert len(ca.COMPANY_DUPLICATES) == 1
        ts = ca.threads(mb)
        preds = ca.predict(mb)
        assert preds["T_A"]["action"] == "re_engage"
        assert preds["T_A"]["extracted"]["reactivation_signal"] == "S1"
        assert "Warm intro: ask Marcus Adeyemi" in " ".join(preds["T_A"]["notes"])
        confs = ca.conflict_details(ts, preds)
        assert len(confs) == 1 and confs[0]["severity"] == "CRITICAL" and confs[0]["duplicate_crm"] is True
        sync = ca.build_crm_sync_payload(ts, preds)
        assert len(sync["duplicate_merges"]) == 1
        assert len(sync["stage_updates"]) >= 1
        assert len(sync["date_updates"]) >= 1


def test_tone_drafts_past_slots_and_fact_checker():
    mb = _mailbox("Eleanor Whitcombe", "eleanor@ashbrookgc.com", [
        _msg("eleanor@ashbrookgc.com", "2026-11-25", "Dear Diego, open to a call? Kind regards, Eleanor Eleanor Whitcombe"),
        _msg("diego@lyro.com", "2026-11-25", "Sounds interesting. How about Monday 30 November at 16:00?"),
    ])
    ca.SIGNALS[:] = []
    ca.COMPANY_BY_DOMAIN.clear()
    ca.TEAM_BY_NAME.clear()
    ca.TEAM_BY_ID.clear()
    preds = ca.predict(mb)
    dr = preds["T1"]["draft"]
    assert dr.startswith("Dear ")
    assert "Monday 30 November" not in dr  # past slot should not be blindly accepted as upcoming
    assert preds["T1"]["draft_meta"]["flags"] == []

    t = ca.threads(mb)[0]
    bad_flags = ca._check_draft_text("Dear Diego, our rate is 9.5% and Sarah will join.", t)
    assert any("9.5%" in f for f in bad_flags)
    assert any("Sarah" in f for f in bad_flags)


def test_editable_rules_and_dashboard_render_escaping():
    mb = _mailbox("Hannah Wu", "hannah@ashbrookgc.com", [
        _msg("hannah@ashbrookgc.com", "2026-12-01", "Hi Alex, quick note.", subj="<script>alert(1)</script> Intro"),
        _msg("hannah@ashbrookgc.com", "2026-12-08", "Hi Alex, bumping this.", subj="<script>alert(1)</script> Intro"),
    ])
    t = ca.threads(mb)[0]
    st, ev = ca.claret_status(t)
    act_default, _ = ca.next_action(st, t, ev, rules={"max_touches": 3})
    act_strict, _ = ca.next_action(st, t, ev, rules={"max_touches": 2})
    assert act_default == "follow_up"
    assert act_strict == "close_or_try_other_contact"

    preds = ca.predict(mb)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "dash.html"
        ca.dashboard([t], preds, out)
        txt = out.read_text()
        assert "\\u003cscript>alert(1)" in txt
        assert "<script>alert(1)</script>" not in txt
