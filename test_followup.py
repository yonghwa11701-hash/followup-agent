from datetime import date
import json
from followup import stage, check, run

TODAY = date(2026, 12, 13)
T = {t["id"]: t for t in json.load(open("sample_inbox.json"))["threads"]}


def test_stages():
    assert stage(T["T1"], TODAY)[0] == "We owe a reply"
    assert stage(T["T2"], TODAY)[0] == "No reply yet"
    assert stage(T["T3"], TODAY)[0] == "Cold"
    assert stage(T["T4"], TODAY)[0] == "Meeting booked"
    assert stage(T["T5"], TODAY)[0] == "Declined"
    assert stage(T["T6"], TODAY)[0] == "Warm: they asked to resume later"
    assert stage(T["T7"], TODAY)[0] == "Waiting"


def test_evidence_is_a_real_quote():
    for t in T.values():
        ev = stage(t, TODAY)[2]
        assert any(m["text"] in ev for m in t["messages"])


def test_checker_flags_invented_facts():
    flags = check("Hi Priya, our rate is 9.5% and Sarah will join.", T["T1"])
    assert "number '9.5%' not in thread" in flags
    assert "name 'Sarah' not in thread" in flags
    assert check("Hi Priya, thanks for your question. Best,", T["T1"]) == []


def test_offline_run_drafts_only_actionable():
    rows = run("sample_inbox.json", TODAY, offline=True)
    drafted = {r["id"] for r in rows if "draft" in r}
    assert drafted == {"T1", "T2", "T4", "T6"}


def _t(*msgs):
    return {"id": "X", "contact": "Sam Lee", "company": "Acme", "subject": "Intro",
            "messages": [{"from": f, "date": dt, "text": tx} for f, dt, tx in msgs]}


def test_latest_message_decides_stage():
    t = _t(("me", "2026-11-01", "Hi"), ("them", "2026-11-02", "Booked, see you on Monday."),
           ("them", "2026-11-20", "Could we move it? Something came up."))
    assert stage(t, TODAY)[0] == "We owe a reply"


def test_curly_apostrophe_decline():
    t = _t(("me", "2026-11-01", "Hi"), ("them", "2026-11-02", "Thanks, but we’ll pass for now."))
    assert stage(t, TODAY)[0] == "Declined"


def test_empty_thread_does_not_crash():
    assert stage(_t(), TODAY)[0] == "Waiting"


def test_checker_no_substring_or_month_false_flags():
    t = _t(("them", "2026-11-02", "Samuel here, call on 17 December?"))
    assert "name 'Sam' not in thread" not in check("Hi Sam, see you 17 December. Best,", t)  # contact name
    assert check("Hi Sam, Al will join.", t) == ["name 'Al' not in thread"]
    assert check("Hi Sam, at 7.", t) == ["number '7' not in thread"]


def test_later_phrasings_are_warm():
    for txt in ["Let's revisit in spring.", "Busy now, circle back next month?", "Try us again in Q2.",
                "Reach out again after my holiday."]:
        t = _t(("me", "2026-11-01", "Hi"), ("them", "2026-11-02", txt), ("me", "2026-11-03", "Will do, thanks."))
        assert stage(t, TODAY)[0] == "Warm: they asked to resume later", txt


def test_plain_nudge_not_warm():
    t = _t(("me", "2026-11-01", "Hi, worth a call?"), ("them", "2026-11-02", "Maybe, what do you offer?"),
           ("me", "2026-11-03", "Here is a summary."))
    assert stage(t, TODAY)[0] == "No reply yet"


def test_each_stage_gets_its_own_template():
    from followup import template
    assert "your question" in template(T["T1"], "We owe a reply")
    assert "agenda" in template(T["T4"], "Meeting booked")
    assert "following up" in template(T["T2"], "No reply yet")


def test_claret_statuses_and_working_days():
    from datetime import date
    import followup as f
    T = date(2026, 12, 13)
    th = lambda *m: {"contact": "A B", "company": "C", "subject": "x",
                     "messages": [{"from": a, "date": b, "text": c} for a, b, c in m]}
    assert f.stage(th(("me", "2026-12-01", "hi"), ("them", "2026-12-02", "I am out of the office until 5 January.")), T)[0] == "Bounced / OOO"
    assert f.stage(th(("me", "2026-12-01", "hi"), ("them", "2026-12-02", "Please speak to my colleague Sara.")), T)[0] == "Referred"
    assert f.stage(th(("me", "2026-12-07", "hi")), T)[0] == "Waiting"        # 5 working days
    assert f.stage(th(("me", "2026-12-01", "hi")), T)[0] == "No reply yet"   # 8 working days


def test_checker_flags_changed_currency_or_scale():
    t = _t(("me", "2026-11-01", "We can offer £5.75m over 36 months."), ("them", "2026-11-02", "Tell me more?"))
    assert check("Hi Sam, the $5.75m facility runs over 36 months. Best,", t) == ["amount '$5.75m' not in thread"]
    assert check("Hi Sam, the £5.75bn facility. Best,", t) == ["amount '£5.75bn' not in thread"]
    for same in ("£5.75m", "£5.75 million", "£5,750,000", "GBP 5.75m", "5.75m GBP"):
        assert check(f"Hi Sam, the {same} facility. Best,", t) == [], same


def test_checker_flags_amount_when_thread_has_no_currency():
    t = _t(("them", "2026-11-02", "We want about 5m."))
    assert check("Hi Sam, on the £5m. Best,", t) == ["amount '£5m' not in thread"]
    assert check("Hi Sam, on the 5m. Best,", t) == []


def test_checker_flags_unsupported_claims():
    t = _t(("me", "2026-11-01", "Shall I send the covenant package?"), ("them", "2026-11-02", "Yes please."))
    assert check("Hi Sam, the covenant has been signed. Best,", t) == ["claim 'signed' not in thread"]
    assert check("Hi Sam, terms are attached and approved. Best,", t) == [
        "claim 'approved' not in thread", "claim 'attached' not in thread"]
    t2 = _t(("them", "2026-11-02", "The covenant was signed on Monday."))
    assert check("Hi Sam, good to hear it was signed. Best,", t2) == []


def test_checker_accepts_a_message_date_written_out():
    t = _t(("them", "2026-12-11", "Can we talk?"))
    assert check("Hi Sam, thanks for your note of 11 December. Best,", t) == []
    assert check("Hi Sam, thanks for your note of 12 December. Best,", t) == ["number '12' not in thread"]
