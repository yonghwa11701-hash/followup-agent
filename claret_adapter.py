"""Claret Capital outreach follow-up agent: classification, entity extraction,
CRM reconciliation, VC warm-intro routing, sender-tone drafting, and team dashboard.

    python3 claret_adapter.py path/to/mailbox.json claret_predictions.json [--claude]
    python3 path/to/score.py claret_predictions.json
"""
import html
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import followup

TODAY = date(2026, 12, 13)
OURS = "@ashbrookgc.com"
PERSONAL = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com", "me.com"}
HOLIDAYS = {date(2026, 12, 25), date(2026, 12, 28), date(2027, 1, 1)}  # England and Wales, per README
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june",
     "july", "august", "september", "october", "november", "december"], 1)}

DEFAULT_RULES = {
    "nudge_working_days": 7,
    "max_touches": 3,
    "reply_working_days": 2,
    "default_park_days": 90,
    "suppress_months": 12,
}

TO_CLARET = {
    "Declined": "declined",
    "Meeting booked": "meeting_booked",
    "Bounced / OOO": "bounced_ooo",
    "Referred": "referred",
    "We owe a reply": "live",
    "Warm: they asked to resume later": "not_now",
    "Cold": "awaiting_reply",
    "No reply yet": "awaiting_reply",
    "Waiting": "awaiting_reply",
}

QUOTE = re.compile(r"(\n\s*From:.*|\n\s*On .{5,80} wrote:.*|\n-{2,}\s*Original Message.*)", re.S | re.I)

BOUNCE = re.compile(
    r"(couldn't be delivered|could not be delivered|undeliverable|delivery (has )?failed|"
    r"wasn't found at|address couldn't be found|mailbox (may have been|is) (removed|disabled|full))", re.I)
OOO = re.compile(
    r"(out of (the )?office|away (travelling|on|until)|i'?m away|will (be )?return|back on|"
    r"on (annual |parental )?leave|automatic reply|auto-?reply|limited access to email|responses will be delayed)", re.I)
DECLINE = re.compile(
    r"(not interested|no thanks|not a fit|we'?ll pass|we will pass|decided against|"
    r"(isn't|is not|not) something we('ll| will| would)? consider|remove me|unsubscribe|"
    r"don't (contact|email) (me|us)|not for us|no interest|"
    r"(signed|have|closed|agreed) a (debt |credit )?facility with another lender|"
    r"went with another lender|stay equity[- ]only|don't need external financing|we'?re covered)", re.I)
REFERRED = re.compile(
    r"(not the right person|(please )?(speak|talk) (to|with)|reach (out to )?(him|her|them)|"
    r"(handles|covers|owns|looks after|manages) (all |our )?(this|debt|financ|fund)|now covers|"
    r"moved roles|you can reach|better placed|right person|loop(ing)? in|cc'?(ing|ed|'d)|sits with|"
    r"forwarded (this |your (note|email) )?to|(is|are) the (person|one) to|"
    r"copying (in |them|him|her|[A-Z])|(added|adding) [A-Z][a-z]+ (in|to))", re.I)
ROLE = re.compile(r"\b(head of|director|cfo|coo|ceo|vp|vice president|finance|treasur|controller|founder|partner|manager|lead)\b", re.I)
NOT_NOW = re.compile(
    r"(at the moment|right now|for now|not (a )?priority|not yet|too early|check back|reconnect|"
    r"once we('ve| have)?|after (our|the|we)|in a few (months|weeks)|happy to (talk|chat) then|"
    r"next (round|year|quarter)|later (this|next) year|fully funded|well funded|revisit|circle back|parked|ping me then|"
    r"until (q[1-4]|january|february|march|april|may|june|july|august|september|october|november|december|the new year)|"
    r"(in|around|by) (january|february|march|april|may|june|july|august|september|october|november|december|q[1-4]|spring|summer|autumn|the new year))", re.I)
BOOKED = re.compile(
    r"(see you (on |then|monday|tuesday|wednesday|thursday|friday|next)|works for (me|us)|"
    r"confirmed for|calendar invite|invite (sent|accepted)|booked|that time works|speak (then|on)|"
    r"is good for (me|us)|works well for (me|us)|(?<!happy to )(?<!glad to )talk then|"
    r"(grabbed|booked) a slot|booking link)", re.I)
LIVE_INTENT = re.compile(
    r"(let'?s talk|happy to (have a call|chat|learn more)|i'?m free|come back to you with a few times|"
    r"planning 20\d\d|open to (it|a call|chat)|covenants?|warrants?|tranches?|pricing|term sheet)", re.I)

GREET = re.compile(r"^(?:[^,.!?]{0,80}?\b)?(Good morning|Good afternoon|Hi|Hello|Hey|Dear|Morning)\s+([A-Z][a-z]+)", re.S)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
REACTIVATE = ("funding", "round", "raise", "finance_hire", "cfo", "hire")
STAGE_ORDER = {"declined": 6, "meeting_booked": 5, "live": 4, "referred": 3, "not_now": 2, "awaiting_reply": 1, "bounced_ooo": 0}
TARGET_CRM_STAGE = {"meeting_booked": "Meeting", "live": "In discussion", "not_now": "Parked", "declined": "Lost", "awaiting_reply": "Contacted", "referred": "Contacted", "bounced_ooo": "Contacted"}
CLARET_CHECK_ALLOW = {"Warmly", "Bises", "Cheers", "BR", "Speak", "Follow", "Checking", "Re", "FYI", "VC", "Series", "Q1", "Q2", "Q3", "Q4", "UK", "CEO", "CFO", "COO", "VP", "Head", "Finance", "Director"}

SIGNALS = []
NAME_BY_DOMAIN = {}
COMPANY_BY_DOMAIN = {}
COMPANY_BY_ID = {}
COMPANY_DUPLICATES = []
TEAM_BY_ID = {}
TEAM_BY_NAME = {}
VC_BY_ID = {}


def _norm_name(n):
    return re.sub(r"\b(ltd|gmbh|inc|sas|bv|ab|plc|limited|srl|oy|as)\b\.?", "", (n or "").lower()).strip(" ,.")


def text_of(msg):
    """Strip HTML tags, quoted reply chains, and trailing mobile/rule signatures."""
    raw = (msg.get("body") or {}).get("content") or msg.get("bodyPreview") or ""
    raw = re.sub(r"<br\s*/?>|</p>|</div>", "\n", raw, flags=re.I)
    raw = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    raw = QUOTE.split(raw)[0]
    raw = re.sub(r"_{3,}|Sent from my (iPhone|iPad|Android|mobile)", " ", raw)
    return " ".join(raw.split())


def _strip_signoff(text):
    return re.split(r"\s+(?:Best regards|Kind regards|Warm wishes|Warmly|Regards|Cheers|Best|Thanks)\s*,\s+[A-Z]|\s+Sent from\b", text)[0]


def names_someone(text):
    """A referral must point to a real person: an email address, or a name next to a role."""
    body = _strip_signoff(text)
    return bool(EMAIL_RE.search(text)) or (
        bool(re.search(r"[A-Z][a-z]+ [A-Z][a-z]+", body)) and bool(ROLE.search(body)))


def is_bounce_msg(msg):
    if msg.get("is_bounce"):
        return True
    se = msg.get("sender_email", "")
    return any(k in se for k in ("microsoftexchange", "postmaster", "mailer-daemon")) or bool(BOUNCE.search(msg.get("text", "")))


def is_ooo_msg(msg):
    return msg["from"] == "them" and not is_bounce_msg(msg) and bool(OOO.search(followup.norm(msg.get("text", ""))))


def add_wd(d0, n):
    x = d0
    while n > 0:
        x += timedelta(days=1)
        if x.weekday() < 5 and x not in HOLIDAYS:
            n -= 1
    return x


def add_months(d0, months):
    y = d0.year + (d0.month - 1 + months) // 12
    m = (d0.month - 1 + months) % 12 + 1
    import calendar
    return date(y, m, min(d0.day, calendar.monthrange(y, m)[1]))


def find_date(text, after):
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)? (january|february|march|april|may|june|july|august|september|october|november|december)", text, re.I)
    if m:
        mo, dy = MONTHS[m.group(2).lower()], int(m.group(1))
        y = after.year + (1 if (mo, dy) < (after.month, after.day) else 0)
        return date(y, mo, dy)
    m = re.search(r"\bq([1-4])\b", text, re.I)
    if m:
        mo = 3 * int(m.group(1)) - 2
        return date(after.year + (1 if mo <= after.month else 0), mo, 1)
    m = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", text, re.I)
    if m:
        mo = MONTHS[m.group(1).lower()]
        return date(after.year + (1 if mo <= after.month else 0), mo, 1)
    return None


def load_context(folder):
    """Load signals, CRM companies (merging duplicate domains), and team/VC metadata."""
    f = Path(folder)
    SIGNALS[:] = []
    NAME_BY_DOMAIN.clear()
    COMPANY_BY_DOMAIN.clear()
    COMPANY_BY_ID.clear()
    COMPANY_DUPLICATES[:] = []
    TEAM_BY_ID.clear()
    TEAM_BY_NAME.clear()
    VC_BY_ID.clear()

    if (f / "signals.json").exists():
        sig = json.loads((f / "signals.json").read_text())
        SIGNALS[:] = sig.get("signals", sig) if isinstance(sig, dict) else sig

    if (f / "team.json").exists():
        td = json.loads((f / "team.json").read_text())
        for u in td.get("users", []):
            TEAM_BY_ID[u["user_id"]] = u
            TEAM_BY_NAME[u["name"]] = u
        for v in td.get("vc_firms", []):
            vid = v.get("vc_id") or v.get("id")
            if vid:
                VC_BY_ID[vid] = v

    if (f / "crm_export.json").exists():
        crm = json.loads((f / "crm_export.json").read_text())
        companies = crm.get("companies", crm) if isinstance(crm, dict) else crm
        grouped = defaultdict(list)
        for c in companies:
            COMPANY_BY_ID[c["company_id"]] = c
            dom = (c.get("domain") or "").lower().strip()
            if dom:
                grouped[dom].append(c)
        for dom, rows in grouped.items():
            primary = rows[0]
            inv_ids, seen_inv = [], set()
            contacts, seen_email = [], set()
            for r in rows:
                for vid in r.get("investor_ids") or []:
                    if vid not in seen_inv:
                        seen_inv.add(vid)
                        inv_ids.append(vid)
                for ct in r.get("contacts") or []:
                    em = (ct.get("email") or "").lower()
                    if em and em not in seen_email:
                        seen_email.add(em)
                        contacts.append(ct)
            merged = {
                **primary,
                "company_ids": [r["company_id"] for r in rows],
                "names": [r["name"] for r in rows],
                "investor_ids": inv_ids,
                "contacts": contacts,
                "raw_records": rows,
            }
            COMPANY_BY_DOMAIN[dom] = merged
            NAME_BY_DOMAIN[dom] = _norm_name(primary.get("name"))
            if len(rows) > 1:
                COMPANY_DUPLICATES.append({"domain": dom, "records": [{"company_id": r["company_id"], "name": r["name"], "owner_id": r.get("owner_id"), "crm_stage": r.get("crm_stage")} for r in rows]})


def _company_for_thread(t):
    for d in t.get("_domains", ()):
        if d in COMPANY_BY_DOMAIN:
            return COMPANY_BY_DOMAIN[d]
    return None


def threads(mailbox):
    """Group Graph messages by conversationId and enrich with sender/contact/meeting metadata."""
    by = defaultdict(list)
    owner_meta = {}
    for mb in mailbox["mailboxes"]:
        fmap = {f["id"]: f.get("displayName", "") for f in (mb.get("mailFolders") or [])}
        oname = mb.get("displayName") or mb.get("user_id")
        ometa = {
            "name": oname,
            "user_id": mb.get("user_id") or (TEAM_BY_NAME.get(oname) or {}).get("user_id"),
            "email": (mb.get("userPrincipalName") or mb.get("email") or (TEAM_BY_NAME.get(oname) or {}).get("email") or "").lower(),
            "fmap": fmap,
        }
        for m in mb.get("value", mb.get("messages", [])):
            by[m["conversationId"]].append((m, ometa))
            owner_meta[m["conversationId"]] = ometa

    out = []
    for cid, pairs in by.items():
        msgs = [m for m, _ in pairs]
        msgs.sort(key=lambda m: m.get("sentDateTime") or m.get("receivedDateTime") or "")
        ometa = owner_meta[cid]
        conv, booked, meeting_starts = [], False, []
        doms, corp_emails, pers_emails = set(), [], []
        seen_emails = set()

        for m in msgs:
            sender_info = (m.get("from") or {}).get("emailAddress") or {}
            sender_email = (sender_info.get("address") or "").lower()
            sender_name = sender_info.get("name") or ""
            to_emails = [((r or {}).get("emailAddress") or {}).get("address", "").lower() for r in (m.get("toRecipients") or [])]
            cc_emails = [((r or {}).get("emailAddress") or {}).get("address", "").lower() for r in (m.get("ccRecipients") or [])]
            for a in [sender_email] + to_emails + cc_emails:
                if "@" in a and not a.endswith(OURS):
                    dom = a.split("@")[1]
                    doms.add(dom)
                    if a not in seen_emails:
                        seen_emails.add(a)
                        (pers_emails if dom in PERSONAL else corp_emails).append(a)
            if m.get("meetingMessageType") in ("meetingRequest", "meetingAccepted"):
                booked = True
            sdt = m.get("startDateTime")
            m_start = sdt.get("dateTime", "")[:16] if isinstance(sdt, dict) else (str(sdt)[:16] if sdt else None)
            if m_start:
                meeting_starts.append(m_start)
            body_txt = text_of(m)
            bounce = bool(BOUNCE.search(body_txt)) or any(k in sender_email for k in ("microsoftexchange", "postmaster", "mailer-daemon"))
            when = (m.get("sentDateTime") or m.get("receivedDateTime") or TODAY.isoformat())[:10]
            subj = m.get("subject") or ""
            conv.append({
                "from": "me" if sender_email.endswith(OURS) else "them",
                "date": when,
                "text": (subj + " " + body_txt).strip() if not conv else body_txt,
                "body": body_txt,
                "sender_email": sender_email,
                "sender_name": sender_name,
                "is_bounce": bounce,
                "is_meeting_event": m.get("meetingMessageType") in ("meetingRequest", "meetingAccepted"),
                "meeting_start": m_start,
                "folder": ometa["fmap"].get(m.get("parentFolderId"), ""),
            })

        comp = None
        for d in doms:
            if d in COMPANY_BY_DOMAIN:
                comp = COMPANY_BY_DOMAIN[d]
                break
        contact_email = (corp_emails or pers_emails or [""])[0]
        contact_name = ""
        if comp:
            for ct in comp.get("contacts") or []:
                if (ct.get("email") or "").lower() in set(corp_emails + pers_emails):
                    contact_name = ct.get("name") or ""
                    break
        if not contact_name:
            for c in conv:
                if c["from"] == "me" and not c["is_bounce"]:
                    g = GREET.search(c["body"][:200])
                    if g:
                        contact_name = g.group(2)
                        break
        subj = msgs[0].get("subject", "")
        out.append({
            "id": cid,
            "contact": contact_name or "x y",
            "company": comp["name"] if comp else "",
            "subject": subj,
            "messages": conv,
            "_booked": booked,
            "_meeting_start": meeting_starts[-1] if meeting_starts else None,
            "_domains": doms,
            "_owner": ometa["name"],
            "_owner_id": ometa["user_id"],
            "_owner_email": ometa["email"],
            "_contact_email": contact_email,
            "_personal_emails": pers_emails,
            "_company_id": comp["company_id"] if comp else None,
        })
    return out


def claret_status(t):
    """Claret's seven statuses, decided by bounces first, then the latest human inbound message."""
    msgs = t["messages"]
    if not msgs:
        return "awaiting_reply", {"from": "me", "date": TODAY.isoformat(), "text": ""}
    for m in reversed(msgs):
        if is_bounce_msg(m):
            return "bounced_ooo", m
        if m["from"] == "them":
            break
    if msgs[-1]["from"] == "them" and is_ooo_msg(msgs[-1]):
        return "bounced_ooo", msgs[-1]
    human_theirs = [m for m in msgs if m["from"] == "them" and not is_bounce_msg(m) and not is_ooo_msg(m)]
    if not human_theirs:
        return ("meeting_booked", msgs[-1]) if t.get("_booked") else ("awaiting_reply", msgs[-1])
    lt = human_theirs[-1]
    x = followup.norm(lt["text"])
    if DECLINE.search(x):
        return "declined", lt
    if REFERRED.search(x) and names_someone(lt["text"]):
        return "referred", lt
    if t.get("_booked") or BOOKED.search(x):
        return "meeting_booked", lt
    if NOT_NOW.search(x) and "?" not in x:
        return "not_now", lt
    return ("live", lt) if msgs[-1]["from"] == "them" else ("awaiting_reply", msgs[-1])


def reactivation(t, since):
    names = {NAME_BY_DOMAIN.get(d) for d in t["_domains"]} - {None}
    for dom in t["_domains"]:
        c = COMPANY_BY_DOMAIN.get(dom)
        if c:
            names.update(_norm_name(n) for n in c.get("names", [c.get("name")]))
    for s in SIGNALS:
        if not any(k in s["type"].lower() for k in REACTIVATE):
            continue
        hit = (s.get("company_domain") or "").lower() in t["_domains"] or _norm_name(s.get("company_name")) in names
        if hit and since < date.fromisoformat(s["date"]) <= TODAY:
            return s
    return None


def awaiting_touch_count(t):
    msgs = t["messages"]
    last_human = max([i for i, m in enumerate(msgs) if m["from"] == "them" and not is_bounce_msg(m) and not is_ooo_msg(m)], default=-1)
    return sum(1 for m in msgs[last_human + 1:] if m["from"] == "me" and not is_bounce_msg(m) and not m.get("is_meeting_event"))


def next_action(status, t, ev, rules=None):
    cfg = {**DEFAULT_RULES, **(rules or {})}
    msgs, d = t["messages"], lambda m: date.fromisoformat(m["date"])
    if status == "awaiting_reply":
        touches = awaiting_touch_count(t)
        if touches >= cfg["max_touches"]:
            return "close_or_try_other_contact", TODAY
        return "follow_up", add_wd(d(msgs[-1]), cfg["nudge_working_days"])
    if status == "live":
        return "reply", add_wd(d(ev), cfg["reply_working_days"])
    if status == "meeting_booked":
        return "update_crm_stage", TODAY
    if status == "not_now":
        if reactivation(t, d(ev)):
            return "re_engage", TODAY
        when = find_date(ev["text"], d(ev))
        return "park_until", when or d(ev) + timedelta(days=cfg["default_park_days"])
    if status == "referred":
        return "add_contact_and_start_thread", TODAY
    if status == "declined":
        return "close_and_suppress", add_months(d(ev), cfg["suppress_months"])
    if is_bounce_msg(ev):
        return "fix_address", TODAY
    back = find_date(ev["text"], d(ev))
    return "retry_after_return", max(add_wd(back, 1), TODAY) if back else TODAY


def extract_referred_contact(text):
    email_m = EMAIL_RE.search(text)
    email = email_m.group(0).lower() if email_m else None
    body = _strip_signoff(text)
    name, title = None, None
    patterns = [
        r"(?:speak|talk)\s+(?:to|with)\s+([A-Z][a-z]+ [A-Z][a-z]+)\s*\(([^)]+)\)",
        r"([A-Z][a-z]+ [A-Z][a-z]+)\s*\(([^)]+)\)\s+now covers",
        r"([A-Z][a-z]+ [A-Z][a-z]+),\s*(?:our\s+)?([^,.]+?),\s*(?:handles|covers|owns|manages|looks after)",
        r"(?:speak|talk)\s+(?:to|with)\s+([A-Z][a-z]+ [A-Z][a-z]+),\s*who joined recently as\s+([^.]+)",
        r"our\s+([^,]+?),\s+([A-Z][a-z]+ [A-Z][a-z]+)",
    ]
    for idx, pat in enumerate(patterns):
        m = re.search(pat, body)
        if m:
            if idx == 4:
                title, name = m.group(1).strip(), m.group(2).strip()
            else:
                name, title = m.group(1).strip(), m.group(2).strip()
            break
    if not name:
        nm = re.search(r"([A-Z][a-z]+ [A-Z][a-z]+)", body)
        name = nm.group(1) if nm else None
    return {"name": name, "title": title, "email": email}


def extract_fields(status, t, ev, signal=None):
    """Extract structured dates, meeting timestamps, referral details, and signal IDs."""
    ev_date = date.fromisoformat(ev["date"])
    txt = ev.get("text", "")
    if status == "not_now":
        when = find_date(txt, ev_date)
        out = {"revisit_date": when.isoformat() if when else None}
        if signal:
            out["reactivation_signal"] = signal["signal_id"]
        return out
    if status == "referred":
        return {"referred_contact": extract_referred_contact(txt)}
    if status == "bounced_ooo":
        if is_bounce_msg(ev):
            return {}
        back = find_date(txt, ev_date)
        return {"return_date": back.isoformat()} if back else {}
    if status == "meeting_booked":
        if t.get("_meeting_start"):
            return {"meeting": t["_meeting_start"]}
        dt = find_date(txt, ev_date)
        tm = re.search(r"\b(\d{1,2}):(\d{2})\b", txt)
        if dt and tm:
            return {"meeting": f"{dt.isoformat()}T{int(tm.group(1)):02d}:{tm.group(2)}"}
    return {}


def action_reason(status, action, t, ev, extracted, signal=None, rules=None):
    """Plain-English explanation of why this action and due date apply."""
    cfg = {**DEFAULT_RULES, **(rules or {})}
    ev_d = date.fromisoformat(ev["date"])
    first = (t.get("contact") or "Contact").split()[0]
    if first == "x":
        first = contact_first(t)
    if action == "follow_up":
        touches = awaiting_touch_count(t)
        return f"Our message of {ev_d.strftime('%-d %B')} is unanswered; follow up {cfg['nudge_working_days']} working days later (touch {min(touches + 1, cfg['max_touches'])} of {cfg['max_touches']})."
    if action == "close_or_try_other_contact":
        return f"{awaiting_touch_count(t)} unanswered touches since {date.fromisoformat(t['messages'][0]['date']).strftime('%-d %B')}; stop chasing this contact."
    if action == "reply":
        return f"{first} replied on {ev_d.strftime('%-d %B')}; owner to reply within {cfg['reply_working_days']} working days."
    if action == "update_crm_stage":
        mt = (extracted or {}).get("meeting")
        if mt:
            md = date.fromisoformat(mt[:10])
            return f"Call agreed for {md.strftime('%A %-d %B')} at {mt[11:16]}; set CRM stage to Meeting."
        return "Meeting agreed or calendar invite active; set CRM stage to Meeting."
    if action == "re_engage" and signal:
        return f"Deferred earlier, but {signal['headline']} on {date.fromisoformat(signal['date']).strftime('%-d %B')}."
    if action == "park_until":
        rv = (extracted or {}).get("revisit_date")
        if rv:
            return f"{first} asked to revisit in {date.fromisoformat(rv).strftime('%B %Y')}."
        return f"{first} deferred with no date; revisit in {cfg['default_park_days']} days or on a funding signal."
    if action == "add_contact_and_start_thread":
        rc = (extracted or {}).get("referred_contact") or {}
        if rc.get("name"):
            role = f"{rc['title']}, " if rc.get("title") else ""
            return f"Referred to {rc['name']} ({role}{rc.get('email') or 'no email'})."
        return "Prospect referred us to another decision-maker."
    if action == "close_and_suppress":
        return f"Clear no on {ev_d.strftime('%-d %B')}; suppress for {cfg['suppress_months']} months."
    if action == "fix_address":
        bm = EMAIL_RE.search(ev.get("text", ""))
        be = (bm.group(0).lower() if bm else None) or t.get("_contact_email") or "recipient"
        return f"Delivery to {be} failed; fix the address or switch contact."
    ret = (extracted or {}).get("return_date")
    if ret:
        return f"Auto-reply says back on {date.fromisoformat(ret).strftime('%-d %B')}; retry after return."
    return "Out-of-office auto-reply received; follow up after return."


def review_flag(t, status):
    """Flag genuine ambiguities or terse unclassified replies for human inspection."""
    human_theirs = [m for m in t["messages"] if m["from"] == "them" and not is_bounce_msg(m) and not is_ooo_msg(m)]
    if not human_theirs:
        return None
    x = followup.norm(human_theirs[-1]["text"])
    hits = [n for n, r in (("declined", DECLINE), ("referred", REFERRED), ("meeting_booked", BOOKED),
                           ("not_now", NOT_NOW), ("bounced_ooo", OOO)) if r.search(x)]
    if "referred" in hits and not names_someone(human_theirs[-1]["text"]):
        hits.remove("referred")
    if len(hits) > 1:
        return f"Ambiguous reply: matches {', '.join(hits)}. Check before acting."
    if not hits and status == "live" and "?" not in x and not LIVE_INTENT.search(x) and len(x) < 400:
        return "Reply matched no rule and asks nothing. Confirm it is really live."
    return None


def sender_styles(ts):
    """Learn each teammate's greeting, sign-off, tone note, and sample sent emails."""
    greet, sign, examples = defaultdict(Counter), defaultdict(Counter), defaultdict(list)
    for t in ts:
        me = t["_owner"]
        first = me.split()[0]
        for m in t["messages"]:
            if m["from"] != "me" or is_bounce_msg(m) or m.get("is_meeting_event"):
                continue
            txt = m.get("body") or m["text"]
            if len(examples[me]) < 2 and len(txt) > 80:
                examples[me].append(txt[:260])
            g = GREET.search(txt[:160])
            if g:
                greet[me][g.group(1)] += 1
            k = re.search(r"([A-Z][A-Za-z ]{1,20}?),?\s+" + re.escape(first) + r"\s+" + re.escape(me), txt)
            if k:
                words = k.group(1).strip().split()[-2:]
                if words:
                    sign[me][" ".join(words)] += 1
    out = {}
    for o in set(greet) | set(sign) | set(examples) | set(TEAM_BY_NAME):
        gr = greet[o].most_common(1)[0][0] if greet[o] else "Hi"
        sg = sign[o].most_common(1)[0][0] if sign[o] else "Best"
        u = TEAM_BY_NAME.get(o) or {}
        if gr == "Dear":
            tone = "Formal & measured"
        elif sg in ("Bises", "Warmly", "Warm wishes"):
            tone = "Warm & personable"
        elif sg in ("Cheers", "Speak soon") or gr == "Hey":
            tone = "Conversational & brisk"
        elif sg in ("BR", "Best") and gr in ("Hi", "Hello"):
            tone = "Direct & concise"
        else:
            tone = "Courteous & structured"
        out[o] = {
            "greeting": gr,
            "sign_off": sg,
            "tone": tone,
            "signature": u.get("signature") or o,
            "title": u.get("title") or "",
            "office": u.get("office") or "",
            "sectors": u.get("sectors") or [],
            "exemplars": examples[o],
        }
    return out


def contact_first(t):
    for m in t["messages"]:
        if m["from"] == "me" and not is_bounce_msg(m):
            g = GREET.search((m.get("body") or m["text"])[:200])
            if g:
                return g.group(2)
    return "there"


def _reply_body_for_live(lt_text, who_first, comp_name, ev_date=None):
    low = lt_text.lower()
    if "covenant" in low:
        return "We do not typically rely on tight financial covenants for venture-backed teams; we focus on investor backing, cash runway, and milestone progress. Would a brief call help walk through how we structure that?"
    if "pricing" in low or "warrant" in low:
        return "Happy to explain how pricing and modest warrant coverage work in practice without tying up equity. Could we share an illustrative range on a short call this week?"
    if "tranches" in low or "draw all at once" in low:
        return "The facility can usually be drawn in tranches around milestones so you only pay interest on what you draw. Would you like to walk through a simple example on a quick call?"
    if "how long" in low or "close" in low or "sign-off" in low:
        return "We can typically move from intro call to close in roughly six to eight weeks, working closely alongside your existing investors. Would a short call work to align on timing?"
    if "what size" in low or "size of facility" in low:
        return "Facility sizing depends on your last round, cash burn, and runway goals; we usually size commitments across our €3–30m range. Happy to model options if you share a quick update on a call."
    if "other companies in our sector" in low or "references" in low:
        return f"Yes, we actively back companies in {comp_name or 'your sector'}'s space and can share relevant anonymised examples on a quick call. When would suit?"
    if "sample term sheet" in low:
        return "Glad to send over an illustrative term sheet outline for your board discussion. Would you also like a brief call afterward to talk through any questions?"
    if "indicative offer" in low or "what information" in low:
        return "To put together an indicative outline we typically start with your latest investor deck, cash balance, and near-term plan. Would you like to send those over or review them live on a call?"
    if "discuss with our cfo" in low or "few times next week" in low:
        return "Sounds good — take the time you need with your CFO, and feel free to send across a couple of windows that work when you are ready."
    if re.search(r"\b\d{1,2}:\d{2}\b", lt_text):
        slots = re.findall(r"(?:Monday|Tuesday|Wednesday|Thursday|Friday)\s+(\d{1,2}\s+[A-Z][a-z]+\s+at\s+\d{1,2}:\d{2})", lt_text)
        ref_d = date.fromisoformat(ev_date) if ev_date else TODAY
        future_slots = []
        for s in re.finditer(r"((?:Monday|Tuesday|Wednesday|Thursday|Friday)\s+\d{1,2}\s+[A-Z][a-z]+)\s+at\s+(\d{1,2}:\d{2})", lt_text):
            d_parsed = find_date(s.group(1), ref_d)
            if d_parsed and d_parsed >= TODAY:
                future_slots.append(f"{s.group(1)} at {s.group(2)}")
        if future_slots:
            return f"{future_slots[0]} works well for me — I will send across a calendar invite shortly."
        if slots:
            return "Apologies for the delayed reply — as the earlier times you suggested have passed, could you share a couple of slots this week or next for a short call?"
    return "Thanks for getting back to me. Would a short call work to walk through your questions and share relevant options?"


def _check_draft_text(draft, t, extra_text=""):
    check_thread = {
        "contact": t.get("contact") or "",
        "company": t.get("company") or "",
        "subject": t.get("subject") or "",
        "messages": list(t.get("messages") or []) + ([{"from": "me", "date": TODAY.isoformat(), "text": extra_text}] if extra_text else []),
    }
    raw_flags = followup.check(draft, check_thread)
    filtered = []
    for fl in raw_flags:
        m = re.match(r"name '([A-Za-z]+)' not in thread", fl)
        if m and m.group(1) in CLARET_CHECK_ALLOW:
            continue
        filtered.append(fl)
    return filtered


def _claude_draft(t, pred, style, base_draft, signal=None):
    """Return (draft, engine). If Claude fails, keep base_draft and say why in engine."""
    reasons = []
    convo = "\n".join(f"[{m['from']} {m['date']}] {m['text']}" for m in t["messages"])
    ex = "\n---\n".join(style.get("exemplars") or [])
    prompt = (
        f"You are drafting an email reply as {t['_owner']} ({style.get('title')}, {style.get('office')}).\n"
        f"Tone: {style['tone']}. Greeting: '{style['greeting']}'. Sign-off: '{style['sign_off']}'.\n"
        f"Sample sent emails by {t['_owner']}:\n{ex}\n\n"
        f"Thread ({t['company']} - {t['subject']}):\n{convo}\n"
        f"Status: {pred['status']} | Action: {pred['action']} | Reason: {pred['reason']}\n"
        + (f"Signal news: {signal['headline']} ({signal['date']})\n" if signal else "")
        + "Write ONLY the email body under 85 words matching the sender's exact greeting and sign-off, using ONLY facts in the thread/signal. Do not invent numbers, rates, or names."
    )
    key, orkey = os.environ.get("ANTHROPIC_API_KEY"), os.environ.get("OPENROUTER_API_KEY")
    if key or orkey:
        url, model, auth = (("https://api.anthropic.com/v1/messages", followup.MODEL, {"x-api-key": key}) if key else
                            ("https://openrouter.ai/api/v1/messages", "anthropic/" + followup.MODEL.replace("-5-5", "-5.5"), {"authorization": f"Bearer {orkey}"}))
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps({"model": model, "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}).encode(),
                headers={**auth, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                out = "".join(b.get("text", "") for b in json.load(resp)["content"]).strip()
            if out:
                return out, "claude"
            reasons.append("API: empty reply")
        except Exception as e:  # fall through to the CLI, but keep the reason
            reasons.append(f"API: {followup.failure(e)}")
    try:
        r = subprocess.run(["claude", "-p", prompt, "--tools", ""], capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip(), "claude"
        reasons.append(f"CLI: claude exited with code {r.returncode}" if r.returncode else "CLI: empty reply")
    except (OSError, subprocess.TimeoutExpired) as e:
        reasons.append(f"CLI: {followup.failure(e)}")
    return base_draft, followup.unavailable("; ".join(reasons), t["id"])


def _deferral_recall(t):
    """Recall the prospect's own deferral, quoted from the thread, instead of inventing a reason."""
    for m in reversed(t["messages"]):
        if m["from"] != "them":
            continue
        for sent in re.split(r"(?<=[.!?])\s+", m["text"]):
            if NOT_NOW.search(followup.norm(sent)):
                quote = sent.strip().rstrip(".!")
                when = date.fromisoformat(m["date"]).strftime("%-d %B")
                return f"When you wrote on {when}, you said: \u201c{quote}.\u201d"
    return "You mentioned coming back to this later."


def draft_for(t, p, style, signal=None, warm_intro=None, use_claude=False):
    """Build a thread-aware, tone-matched draft + check it for unsupported facts."""
    gr, sg = style["greeting"], style["sign_off"]
    sig_block = style.get("signature") or t["_owner"].split()[0]
    who = contact_first(t)
    subj = re.sub(r"^(re|fw|fwd):\s*", "", t["subject"] or "our note", flags=re.I)
    last_me = next((m for m in reversed(t["messages"]) if m["from"] == "me" and not is_bounce_msg(m)), None)
    when = date.fromisoformat(last_me["date"]).strftime("%-d %B") if last_me else ""
    a = p["action"]
    topic = f"venture debt for {t['company']}" if (t.get("company") and ("introduction" in subj.lower() or "quick intro" in subj.lower() or "<>" in subj)) else subj
    extra_ctx = [sig_block, subj, topic, when]
    to_addr = t.get("_contact_email") or ""

    if a == "follow_up":
        touches = awaiting_touch_count(t)
        if touches >= 2:
            body = f"Final brief check-in on my note of {when} regarding {topic}. If financing is not a priority right now, no problem at all — feel free to let me know when a better window opens."
        else:
            body = f"Following up on my note of {when} regarding {topic}. Would a short call next week be useful to compare notes?"
    elif a == "re_engage" and signal:
        extra_ctx.append(signal["headline"])
        body = f"Congratulations on the news: {signal['headline']}. " + _deferral_recall(t) + " Would now be a good moment for a brief call?"
    elif a == "retry_after_return":
        ret = (p.get("extracted") or {}).get("return_date")
        ret_str = f" (back {date.fromisoformat(ret).strftime('%-d %B')})" if ret else ""
        if ret_str:
            extra_ctx.append(date.fromisoformat(ret).strftime("%-d %B"))
        body = f"Hope your time away{ret_str} went well. Floating my earlier note on {topic} back to the top of your inbox — let me know if a quick call works this week."
    elif a == "reply":
        human_theirs = [m for m in t["messages"] if m["from"] == "them" and not is_bounce_msg(m) and not is_ooo_msg(m)]
        lt_msg = human_theirs[-1] if human_theirs else {"text": "", "date": TODAY.isoformat()}
        body = _reply_body_for_live(lt_msg["text"], who, t.get("company"), ev_date=lt_msg["date"])
    elif a == "add_contact_and_start_thread":
        rc = (p.get("extracted") or {}).get("referred_contact") or {}
        if rc.get("email"):
            to_addr = rc["email"]
        if rc.get("name"):
            who = rc["name"].split()[0]
            extra_ctx.extend([rc["name"], rc.get("title") or "", rc.get("email") or ""])
        ref_from = contact_first(t)
        comp = t.get("company") or "your team"
        body = f"{ref_from} kindly suggested I reach out to you directly on financing for {comp}. At Ashbrook Growth Capital we provide non-dilutive venture debt alongside equity investors — open to a brief intro call?"
    elif a == "close_or_try_other_contact" and warm_intro:
        extra_ctx.extend([warm_intro["intro_name"], warm_intro["partner"], warm_intro["vc_name"]])
        to_addr = warm_intro.get("intro_email") or warm_intro["intro_name"]
        return {
            "to": to_addr,
            "subject": f"Warm intro ask: {t.get('company') or subj}",
            "body": f"Hi {warm_intro['intro_name'].split()[0]},\n\nI have reached three touches with no response at {t.get('company') or subj}. Could you introduce me to {warm_intro['partner']} at {warm_intro['vc_name']} ({warm_intro['strength']} link) for a warm route in?\n\n{sg},\n{sig_block}",
            "flags": [],
            "engine": "warm-intro-template",
            "tone": style["tone"],
        }
    else:
        return None

    draft_text = f"{gr} {who},\n\n{body}\n\n{sg},\n{sig_block}"
    engine = "sender-tone-template"
    if use_claude:
        draft_text, engine = _claude_draft(t, p, style, draft_text, signal)
    flags = _check_draft_text(draft_text, t, " ".join(extra_ctx))
    return {
        "to": to_addr,
        "subject": f"Re: {subj}" if a != "add_contact_and_start_thread" else f"Intro: {t.get('company') or subj}",
        "body": draft_text,
        "flags": flags,
        "engine": engine,
        "tone": style["tone"],
    }


def compute_warm_intros(ts, preds):
    """Rank VC warm-intro routes natively from team.json + merged CRM investors."""
    if not TEAM_BY_ID or not VC_BY_ID:
        return {}
    by_comp = {}
    for t in ts:
        st = preds[t["id"]]["status"]
        if st not in ("awaiting_reply", "not_now", "bounced_ooo"):
            continue
        comp = _company_for_thread(t)
        if not comp:
            continue
        inv_set = set(comp.get("investor_ids") or [])
        if not inv_set:
            continue
        rank_map = {"strong": 0, "medium": 1, "light": 2}
        candidates = []
        for u in TEAM_BY_ID.values():
            if u["name"] == t["_owner"]:
                continue
            for k in u.get("knows_vc_partners") or []:
                if k["vc_id"] in inv_set:
                    vc = VC_BY_ID.get(k["vc_id"], {})
                    candidates.append({
                        "company": comp["name"],
                        "domain": comp["domain"],
                        "owner": t["_owner"],
                        "status": st,
                        "intro_name": u["name"],
                        "intro_email": u.get("email", ""),
                        "partner": k["partner_name"],
                        "vc_id": k["vc_id"],
                        "vc_name": vc.get("name", k["vc_id"]),
                        "strength": k["strength"],
                        "_rank": rank_map.get(k["strength"], 3),
                    })
        if candidates:
            candidates.sort(key=lambda r: (r["_rank"], r["intro_name"]))
            best = dict(candidates[0])
            best.pop("_rank", None)
            by_comp[_norm_name(comp["name"])] = best
    return by_comp


def graph_hints():
    """Optional TuringDB graph outputs if claret_graph.py has been run."""
    g = Path(__file__).with_name("claret_graph_results.json")
    if not g.exists():
        return {}, {}
    r = json.loads(g.read_text())
    conf = defaultdict(set)
    for c in r.get("conflicts", []):
        conf[_norm_name(c["c.name"])].update([c["a.name"], c["b.name"]])
    warm = {}
    for w in r.get("warm_intros", []):
        warm[_norm_name(w["c.name"])] = {
            "company": w["c.name"],
            "owner": w["me.name"],
            "status": w["e.status"],
            "intro_name": w["intro.name"],
            "partner": w["k.partner"],
            "vc_name": w["v.name"],
            "strength": w["k.strength"],
        }
    return conf, warm


def conflicts(ts):
    """Companies (by CRM domain, merging duplicate CRM names) emailed by 2+ teammates."""
    who = defaultdict(set)
    for t in ts:
        for d in t["_domains"] - PERSONAL:
            who[NAME_BY_DOMAIN.get(d, d)].add(t["_owner"])
    return {c: sorted(o) for c, o in who.items() if len(o) > 1}


def conflict_details(ts, preds):
    """Severity-ranked company conflicts with recommended single owner."""
    by_dom = defaultdict(list)
    for t in ts:
        for d in t["_domains"] - PERSONAL:
            by_dom[d].append(t)
    dup_doms = {d["domain"] for d in COMPANY_DUPLICATES}
    out = []
    for dom, items in by_dom.items():
        owners = sorted({t["_owner"] for t in items})
        if len(owners) <= 1:
            continue
        comp = COMPANY_BY_DOMAIN.get(dom)
        cname = comp["name"] if comp else NAME_BY_DOMAIN.get(dom, dom)
        statuses = [preds[t["id"]]["status"] for t in items]
        if "declined" in statuses:
            sev = "CRITICAL"
            rec_reason = "Declined on one thread — suppress outreach across all teammates immediately."
            winner = next(t["_owner"] for t in items if preds[t["id"]]["status"] == "declined")
        elif "meeting_booked" in statuses:
            sev = "CRITICAL"
            best_t = max([t for t in items if preds[t["id"]]["status"] == "meeting_booked"], key=lambda x: x["messages"][-1]["date"])
            winner = best_t["_owner"]
            rec_reason = f"Meeting booked with {winner} — halt duplicate outreach by others."
        elif statuses.count("live") >= 2 or "live" in statuses:
            sev = "HIGH"
            best_t = max(items, key=lambda x: (STAGE_ORDER.get(preds[x["id"]]["status"], 0), x["messages"][-1]["date"]))
            winner = best_t["_owner"]
            rec_reason = f"Active reply with {winner} — consolidate conversation under {winner}."
        else:
            sev = "MEDIUM"
            best_t = max(items, key=lambda x: (STAGE_ORDER.get(preds[x["id"]]["status"], 0), x["messages"][-1]["date"]))
            winner = best_t["_owner"]
            rec_reason = f"Parallel cold/deferred outreach — assign sole ownership to {winner}."
        out.append({
            "company": cname,
            "domain": dom,
            "severity": sev,
            "owners": owners,
            "duplicate_crm": dom in dup_doms,
            "recommended_owner": winner,
            "recommendation": rec_reason,
            "threads": [{
                "thread_id": t["id"],
                "owner": t["_owner"],
                "status": preds[t["id"]]["status"],
                "action": preds[t["id"]]["action"],
                "last_date": t["messages"][-1]["date"],
                "subject": t["subject"],
                "evidence": preds[t["id"]]["evidence"],
            } for t in sorted(items, key=lambda x: x["messages"][-1]["date"], reverse=True)],
        })
    sev_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    out.sort(key=lambda c: (sev_rank[c["severity"]], c["company"]))
    return out


def build_crm_sync_payload(ts, preds):
    """Compute concrete CRM write-back diffs: stage lag, stale dates, owner drift, new contacts, duplicates."""
    stage_updates, date_updates, owner_updates, new_contacts = [], [], [], []
    seen_new_emails = set()
    for t in ts:
        comp = _company_for_thread(t)
        if not comp:
            continue
        p = preds[t["id"]]
        last_dt = t["messages"][-1]["date"]
        target_stage = TARGET_CRM_STAGE.get(p["status"], "Contacted")
        existing_emails = {(c.get("email") or "").lower() for c in comp.get("contacts") or []}
        if p["status"] == "referred":
            rc = (p.get("extracted") or {}).get("referred_contact") or {}
            em = (rc.get("email") or "").lower()
            if em and em not in existing_emails and (comp["company_id"], em) not in seen_new_emails:
                seen_new_emails.add((comp["company_id"], em))
                new_contacts.append({
                    "company_id": comp["company_id"],
                    "company": comp["name"],
                    "name": rc.get("name") or "",
                    "title": rc.get("title") or "",
                    "email": em,
                    "source_thread": t["id"],
                })
        for r in comp.get("raw_records") or [comp]:
            cid = r["company_id"]
            if r.get("crm_stage") != target_stage and STAGE_ORDER.get(p["status"], 0) >= 2:
                stage_updates.append({
                    "company_id": cid, "company": r["name"], "from_stage": r.get("crm_stage"),
                    "to_stage": target_stage, "status": p["status"], "thread_id": t["id"],
                })
            if not r.get("last_contact_date") or r["last_contact_date"] < last_dt:
                date_updates.append({
                    "company_id": cid, "company": r["name"],
                    "from_date": r.get("last_contact_date"), "to_date": last_dt,
                })
            if t.get("_owner_id") and r.get("owner_id") and r["owner_id"] != t["_owner_id"]:
                crm_owner = (TEAM_BY_ID.get(r["owner_id"]) or {}).get("name", r["owner_id"])
                owner_updates.append({
                    "company_id": cid, "company": r["name"],
                    "crm_owner": crm_owner, "mailbox_owner": t["_owner"], "status": p["status"],
                })
    # Dedupe per company_id keeping latest/strongest
    dedup = lambda rows, key: list({r[key]: r for r in rows}.values())
    return {
        "stage_updates": dedup(stage_updates, "company_id"),
        "date_updates": dedup(sorted(date_updates, key=lambda x: x["to_date"]), "company_id"),
        "owner_mismatches": dedup(owner_updates, "company_id"),
        "new_referred_contacts": new_contacts,
        "duplicate_merges": COMPANY_DUPLICATES,
    }


def predict(mailbox, use_claude=False, rules=None):
    """Predict status, next action, due date, reason, extracted fields, notes, and drafts for all threads."""
    preds = {}
    ts_all = threads(mailbox)
    styles = sender_styles(ts_all)
    # First pass for statuses + native/graph warm intros
    base = {}
    for t in ts_all:
        status, ev = claret_status(t)
        action, due = next_action(status, t, ev, rules=rules)
        sig = reactivation(t, date.fromisoformat(ev["date"])) if status == "not_now" and action == "re_engage" else None
        extracted = extract_fields(status, t, ev, sig)
        reason = action_reason(status, action, t, ev, extracted, sig, rules=rules)
        base[t["id"]] = (status, ev, action, due, sig, extracted, reason)

    prelim_preds = {tid: {"status": v[0], "action": v[2]} for tid, v in base.items()}
    g_conf, g_warm = graph_hints()
    native_warm = compute_warm_intros(ts_all, prelim_preds)
    conf_map = conflicts(ts_all)

    for t in ts_all:
        tid = t["id"]
        status, ev, action, due, sig, extracted, reason = base[tid]
        names = {NAME_BY_DOMAIN.get(d) for d in t["_domains"]} - {None}
        note = []
        warm_hit = None
        for n in names:
            others = sorted((set(conf_map.get(n, [])) | g_conf.get(n, set())) - {t["_owner"]})
            if others and status not in ("declined",):
                note.append(f"Conflict: also emailed by {', '.join(others)}. Agree one owner before chasing.")
            w = native_warm.get(n) or g_warm.get(n)
            if w and w["intro_name"] != t["_owner"] and (action in ("close_or_try_other_contact", "re_engage") or status == "not_now"):
                warm_hit = w
                note.append(f"Warm intro: ask {w['intro_name']}, who knows {w['partner']} at {w['vc_name']} ({w['strength']}).")

        flag = review_flag(t, status)
        p0 = {"status": status, "action": action, "extracted": extracted, "reason": reason}
        style = styles.get(t["_owner"]) or {"greeting": "Hi", "sign_off": "Best", "tone": "Direct", "signature": t["_owner"], "exemplars": []}
        dr = draft_for(t, p0, style, sig, warm_hit, use_claude=use_claude)
        preds[tid] = {
            "status": status,
            "action": action,
            "due_date": due.isoformat(),
            "reason": reason,
            "extracted": extracted,
            "notes": note,
            "needs_human": flag,
            "draft": dr["body"] if dr else None,
            "draft_meta": dr,
            "evidence": f'{ev["from"]} {ev["date"]}: {ev["text"][:200]}',
        }
    return preds


def _weekly_digest(ts, preds, conf_list, crm_sync):
    total = len(ts)
    counts = Counter(preds[t["id"]]["status"] for t in ts)
    overdue_live = [t for t in ts if preds[t["id"]]["status"] == "live" and preds[t["id"]]["due_date"] < TODAY.isoformat()]
    re_engage = [t for t in ts if preds[t["id"]]["action"] == "re_engage"]
    crit_conf = [c for c in conf_list if c["severity"] == "CRITICAL"]
    lines = [
        f"Ashbrook Growth Capital — Weekly Outreach Digest ({TODAY:%d %b %Y})",
        f"Pipeline ({total} threads): {counts['live']} live, {counts['meeting_booked']} meetings booked, {counts['not_now']} parked ({len(re_engage)} reactivated by signals), {counts['referred']} referred, {counts['awaiting_reply']} awaiting reply, {counts['bounced_ooo']} bounced/OOO, {counts['declined']} declined.",
        "",
        f"1. Critical conflicts ({len(crit_conf)} of {len(conf_list)} total overlaps): " + ", ".join(f"{c['company']} ({'/'.join(c['owners'])})" for c in crit_conf[:5]),
        f"2. Overdue live replies ({len(overdue_live)}): " + ", ".join(f"{t['company'] or t['subject']} ({t['_owner'].split()[0]})" for t in overdue_live[:6]),
        f"3. Funding/hire reactivations ({len(re_engage)}): " + ", ".join(f"{t['company'] or t['subject']} ({t['_owner'].split()[0]})" for t in re_engage[:6]),
        f"4. CRM sync backlog: {len(crm_sync['stage_updates'])} stage lags, {len(crm_sync['date_updates'])} stale dates, {len(crm_sync['owner_mismatches'])} owner mismatches, {len(crm_sync['new_referred_contacts'])} new contacts, {len(crm_sync['duplicate_merges'])} duplicate merges.",
    ]
    return "\n".join(lines)


def build_dashboard_data(ts, preds):
    """Assemble full structured dataset for the interactive standalone Claret web app."""
    styles = sender_styles(ts)
    conf_list = conflict_details(ts, preds)
    crm_sync = build_crm_sync_payload(ts, preds)
    native_warm = compute_warm_intros(ts, preds)
    _, g_warm = graph_hints()
    warm_rows = list((native_warm or g_warm).values())
    warm_rows.sort(key=lambda w: ({"strong": 0, "medium": 1, "light": 2}.get(w["strength"], 3), w["company"]))

    thread_rows = []
    for t in ts:
        p = preds[t["id"]]
        comp = _company_for_thread(t)
        msgs = t["messages"]
        last_human = max([i for i, m in enumerate(msgs) if m["from"] == "them" and not is_bounce_msg(m) and not is_ooo_msg(m)], default=-1)
        touches_after = sum(1 for m in msgs[last_human + 1:] if m["from"] == "me" and not is_bounce_msg(m) and not m.get("is_meeting_event"))
        last_me = next((m for m in reversed(msgs) if m["from"] == "me" and not is_bounce_msg(m)), None)
        human_theirs = [m for m in msgs if m["from"] == "them" and not is_bounce_msg(m) and not is_ooo_msg(m)]
        ev_date = (human_theirs[-1]["date"] if p["status"] in ("live", "declined", "referred", "not_now", "meeting_booked") and human_theirs else msgs[-1]["date"])
        signal = reactivation(t, date.fromisoformat(ev_date)) if p["status"] == "not_now" else None
        thread_rows.append({
            "id": t["id"],
            "owner": t["_owner"],
            "owner_id": t["_owner_id"],
            "owner_email": t["_owner_email"],
            "company": t["company"] or comp["name"] if comp else (t["subject"] or "Unknown"),
            "company_id": t["_company_id"],
            "domain": next(iter(t["_domains"] - PERSONAL), ""),
            "sector": comp.get("sector", "") if comp else "",
            "funding_stage": comp.get("funding_stage", "") if comp else "",
            "crm_stage": comp.get("crm_stage", "") if comp else "",
            "crm_owner": (TEAM_BY_ID.get(comp.get("owner_id", "")) or {}).get("name", "") if comp else "",
            "contact": t["contact"] if t["contact"] != "x y" else contact_first(t),
            "contact_email": t["_contact_email"],
            "subject": t["subject"],
            "status": p["status"],
            "action": p["action"],
            "due_date": p["due_date"],
            "reason": p["reason"],
            "extracted": p["extracted"],
            "notes": p["notes"],
            "needs_human": p["needs_human"],
            "evidence": p["evidence"],
            "draft_meta": p.get("draft_meta"),
            "signal": signal,
            "touches_after_reply": touches_after,
            "last_msg_date": msgs[-1]["date"],
            "last_me_date": last_me["date"] if last_me else msgs[-1]["date"],
            "ev_date": ev_date,
            "is_bounce": any(is_bounce_msg(m) for m in msgs[-1:]),
            "messages": [{"from": m["from"], "date": m["date"], "text": m.get("body") or m["text"], "is_bounce": m["is_bounce"]} for m in msgs],
        })

    team_list = []
    for owner in sorted({t["_owner"] for t in ts}):
        st = styles.get(owner, {})
        team_list.append({
            "name": owner,
            "user_id": (TEAM_BY_NAME.get(owner) or {}).get("user_id", ""),
            "email": (TEAM_BY_NAME.get(owner) or {}).get("email", ""),
            "title": st.get("title", ""),
            "office": st.get("office", ""),
            "sectors": st.get("sectors", []),
            "tone": st.get("tone", ""),
            "greeting": st.get("greeting", "Hi"),
            "sign_off": st.get("sign_off", "Best"),
            "signature": st.get("signature", owner),
        })

    return {
        "today": TODAY.isoformat(),
        "default_rules": DEFAULT_RULES,
        "holidays": sorted(h.isoformat() for h in HOLIDAYS),
        "team": team_list,
        "threads": thread_rows,
        "conflicts": conf_list,
        "warm_intros": warm_rows,
        "crm_sync": crm_sync,
        "digest": _weekly_digest(ts, preds, conf_list, crm_sync),
    }


def dashboard(ts, preds, path):
    """Render the self-contained interactive standalone Claret web app."""
    data = build_dashboard_data(ts, preds)
    tpl_path = Path(__file__).with_name("claret_dashboard_template.html")
    if not tpl_path.exists():
        raise FileNotFoundError(f"Missing dashboard template: {tpl_path}")
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    rendered = tpl_path.read_text().replace("<!--CLARET_DATA-->", payload)
    Path(path).write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[1:]
    use_claude = "--claude" in args
    pos = [a for a in args if not a.startswith("--")]
    if len(pos) < 2:
        sys.exit(__doc__)
    mb = json.loads(Path(pos[0]).read_text())
    load_context(Path(pos[0]).parent)
    p = predict(mb, use_claude=use_claude)
    Path(pos[1]).write_text(json.dumps(p, indent=1), encoding="utf-8")
    ts = threads(mb)
    c = conflicts(ts)
    dashboard(ts, p, "claret_dashboard.html")
    print(f"{len(c)} conflicts; dashboard written to claret_dashboard.html")
    print(f"{len(p)} threads predicted")
