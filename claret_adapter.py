"""Run FollowUp's stage rules on Claret's mailbox.json (Microsoft Graph format)
and write predictions for score.py.

    python3 claret_adapter.py path/to/mailbox.json predictions.json
    python3 path/to/score.py predictions.json
"""
import html
import json
import re
import sys
from collections import defaultdict
from datetime import date

import followup

TODAY = date(2026, 12, 13)
OURS = "@ashbrookgc.com"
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


def text_of(msg):
    raw = (msg.get("body") or {}).get("content") or msg.get("bodyPreview") or ""
    raw = re.sub(r"<br\s*/?>|</p>|</div>", "\n", raw, flags=re.I)
    raw = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    raw = QUOTE.split(raw)[0]
    raw = re.sub(r"_{3,}|Sent from my (iPhone|iPad|Android|mobile)", " ", raw)
    return " ".join(raw.split())


def threads(mailbox):
    by = defaultdict(list)
    owner = {}
    for mb in mailbox["mailboxes"]:
        for m in mb.get("value", mb.get("messages", [])):
            by[m["conversationId"]].append(m)
            owner[m["conversationId"]] = mb.get("displayName") or mb.get("user_id")
    out = []
    for cid, msgs in by.items():
        msgs.sort(key=lambda m: m.get("sentDateTime") or m.get("receivedDateTime") or "")
        conv, booked, doms = [], False, set()
        for m in msgs:
            for r in [m.get("from")] + (m.get("toRecipients") or []) + (m.get("ccRecipients") or []):
                a = ((r or {}).get("emailAddress") or {}).get("address", "").lower()
                if "@" in a and not a.endswith(OURS):
                    doms.add(a.split("@")[1])
            sender = ((m.get("from") or {}).get("emailAddress") or {}).get("address", "").lower()
            if m.get("meetingMessageType") in ("meetingRequest", "meetingAccepted"):
                booked = True
            when = (m.get("sentDateTime") or m.get("receivedDateTime"))[:10]
            conv.append({"from": "me" if sender.endswith(OURS) else "them", "date": when,
                         "text": (m.get("subject") or "") + " " + text_of(m) if not conv else text_of(m)})
        out.append({"id": cid, "contact": "x y", "company": "", "subject": msgs[0].get("subject", ""),
                    "messages": conv, "_booked": booked, "_domains": doms, "_owner": owner[cid]})
    return out


BOUNCE = re.compile(r"(couldn't be delivered|could not be delivered|undeliverable|delivery (has )?failed|"
                    r"wasn't found at|address couldn't be found|mailbox (may have been|is) (removed|disabled|full))", re.I)
OOO = re.compile(r"(out of (the )?office|away (travelling|on|until)|i'?m away|will (be )?return|back on|"
                 r"on (annual |parental )?leave|automatic reply|auto-?reply|limited access to email|responses will be delayed)", re.I)
DECLINE = re.compile(r"(not interested|no thanks|not a fit|we'?ll pass|we will pass|decided against|"
                     r"(isn't|is not|not) something we('ll| will| would)? consider|remove me|unsubscribe|"
                     r"don't (contact|email) (me|us)|not for us|no interest|"
                     r"(signed|have|closed|agreed) a (debt |credit )?facility with another lender|we'?re covered)", re.I)
REFERRED = re.compile(r"(not the right person|(please )?(speak|talk) (to|with)|reach (out to )?(him|her|them)|"
                      r"(handles|covers|owns|looks after|manages) (all |our )?(this|debt|financ|fund)|now covers|"
                      r"moved roles|you can reach|better placed|right person|loop(ing)? in|cc'?(ing|ed|'d)|sits with|"
                      r"(is|are) the (person|one) to|copying (in )?[A-Z]|(added|adding) [A-Z][a-z]+ (in|to))", re.I)
ROLE = re.compile(r"\b(head of|director|cfo|coo|ceo|vp|vice president|finance|treasur|controller|founder|partner|manager|lead)\b", re.I)


def names_someone(text):
    """A referral must point to a real person: an email address, or a name next to a role.
    A signature's capitalised name alone is not enough."""
    body = re.split(r"\b(Best|Thanks|Regards|Cheers|Kind regards|Sent from)\b", text)[0]
    return bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)) or (
        bool(re.search(r"[A-Z][a-z]+ [A-Z][a-z]+", body)) and bool(ROLE.search(body)))
NOT_NOW = re.compile(r"(at the moment|right now|for now|not (a )?priority|not yet|too early|check back|reconnect|"
                     r"once we('ve| have)?|after (our|the|we)|in a few (months|weeks)|happy to (talk|chat) then|"
                     r"next (round|year|quarter)|later (this|next) year|fully funded|revisit|circle back|parked|ping me then|"
                     r"until (q[1-4]|january|february|march|april|may|june|july|august|september|october|november|december|the new year)|"
                     r"(in|around|by) (january|february|march|april|may|june|july|august|september|october|november|december|q[1-4]|spring|summer|autumn|the new year))", re.I)
BOOKED = re.compile(r"(see you (on |then|monday|tuesday|wednesday|thursday|friday|next)|works for (me|us)|"
                    r"confirmed for|calendar invite|invite (sent|accepted)|booked|that time works|speak (then|on)|"
                    r"is good for me|works well for me|(?<!happy to )(?<!glad to )talk then)", re.I)


def claret_status(t):
    """Claret's seven statuses, decided by the latest message that is not ours."""
    msgs = t["messages"]
    for m in reversed(msgs):                       # a bounce anywhere after our last real send
        if BOUNCE.search(m["text"]):
            return "bounced_ooo", m
        if m["from"] == "them":
            break
    theirs = [m for m in msgs if m["from"] == "them"]
    if not theirs:
        return ("meeting_booked", msgs[-1]) if t["_booked"] else ("awaiting_reply", msgs[-1])
    lt = theirs[-1]
    x = followup.norm(lt["text"])
    if OOO.search(x) and msgs[-1] is lt:
        return "bounced_ooo", lt
    if DECLINE.search(x):
        return "declined", lt
    if REFERRED.search(x) and names_someone(lt["text"]):
        return "referred", lt
    if t["_booked"] or BOOKED.search(x):
        return "meeting_booked", lt
    if NOT_NOW.search(x) and "?" not in x:
        return "not_now", lt
    return ("live", lt) if msgs[-1]["from"] == "them" else ("awaiting_reply", msgs[-1])


from datetime import timedelta

HOLIDAYS = {date(2026, 12, 25), date(2026, 12, 28), date(2027, 1, 1)}   # England and Wales, per README
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                      "august", "september", "october", "november", "december"], 1)}


def add_wd(d0, n):
    x = d0
    while n > 0:
        x += timedelta(days=1)
        if x.weekday() < 5 and x not in HOLIDAYS:
            n -= 1
    return x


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


SIGNALS, NAME_BY_DOMAIN = [], {}
REACTIVATE = ("funding", "round", "raise", "finance_hire", "cfo", "hire")


def _norm_name(n):
    return re.sub(r"\b(ltd|gmbh|inc|sas|bv|ab|plc|limited|srl|oy|as)\b\.?", "", (n or "").lower()).strip(" ,.")


def load_context(folder):
    import pathlib
    f = pathlib.Path(folder)
    sig = json.load(open(f / "signals.json"))
    SIGNALS[:] = sig.get("signals", sig) if isinstance(sig, dict) else sig
    crm = json.load(open(f / "crm_export.json"))
    for c in (crm.get("companies", crm) if isinstance(crm, dict) else crm):
        if c.get("domain"):
            NAME_BY_DOMAIN[c["domain"].lower()] = _norm_name(c.get("name"))


def reactivation(t, since):
    names = {NAME_BY_DOMAIN.get(d) for d in t["_domains"]} - {None}
    for s in SIGNALS:
        if not any(k in s["type"].lower() for k in REACTIVATE):
            continue
        hit = (s.get("company_domain") or "").lower() in t["_domains"] or _norm_name(s.get("company_name")) in names
        if hit and since < date.fromisoformat(s["date"]) <= TODAY:
            return s
    return None


def next_action(status, t, ev):
    msgs, d = t["messages"], lambda m: date.fromisoformat(m["date"])
    if status == "awaiting_reply":
        last_them = max([i for i, m in enumerate(msgs) if m["from"] == "them"], default=-1)
        touches = sum(1 for m in msgs[last_them + 1:] if m["from"] == "me")
        if touches >= 3:
            return "close_or_try_other_contact", TODAY
        return "follow_up", add_wd(d(msgs[-1]), 7)
    if status == "live":
        return "reply", add_wd(d(ev), 2)
    if status == "meeting_booked":
        return "update_crm_stage", TODAY
    if status == "not_now":
        if reactivation(t, d(ev)):
            return "re_engage", TODAY
        when = find_date(ev["text"], d(ev))
        return "park_until", when or d(ev) + timedelta(days=90)
    if status == "referred":
        return "add_contact_and_start_thread", TODAY
    if status == "declined":
        e = d(ev)
        return "close_and_suppress", e.replace(year=e.year + 1)
    if BOUNCE.search(ev["text"]):
        return "fix_address", TODAY
    back = find_date(ev["text"], d(ev))
    return "retry_after_return", max(add_wd(back, 1), TODAY) if back else TODAY


def review_flag(t, status):
    """Orchestra-style 'ask a human' flag: say when the rules are unsure instead of guessing."""
    theirs = [m for m in t["messages"] if m["from"] == "them"]
    if not theirs:
        return None
    x = followup.norm(theirs[-1]["text"])
    hits = [n for n, r in (("declined", DECLINE), ("referred", REFERRED), ("meeting_booked", BOOKED),
                           ("not_now", NOT_NOW), ("bounced_ooo", OOO)) if r.search(x)]
    if len(hits) > 1:
        return f"Ambiguous reply: matches {', '.join(hits)}. Check before acting."
    if not hits and status == "live" and "?" not in x and len(x) < 400:
        return "Reply matched no rule and asks nothing. Confirm it is really live."
    return None


GREET = re.compile(r"^(?:[^,.!?]{0,80}?\b)?(Hi|Hello|Hey|Dear|Good morning|Good afternoon|Morning)\s+([A-Z][a-z]+)", re.S)


def sender_styles(ts):
    """Each teammate's usual greeting and sign-off, learned from their own sent emails."""
    from collections import Counter
    greet, sign = defaultdict(Counter), defaultdict(Counter)
    for t in ts:
        me = t["_owner"]
        first = me.split()[0]
        for m in t["messages"]:
            if m["from"] != "me" or BOUNCE.search(m["text"]):
                continue
            g = GREET.search(m["text"][:160])
            if g:
                greet[me][g.group(1)] += 1
            k = re.search(r"([A-Z][A-Za-z ]{1,20}?),?\s+" + re.escape(first) + r"\s+" + re.escape(me), m["text"])
            if k:
                sign[me][k.group(1).strip().split()[-2:] and " ".join(k.group(1).strip().split()[-2:])] += 1
    return {o: (greet[o].most_common(1)[0][0] if greet[o] else "Hi",
                sign[o].most_common(1)[0][0] if sign[o] else "Best") for o in set(greet) | set(sign)}


def contact_first(t):
    for m in t["messages"]:
        if m["from"] == "me":
            g = GREET.search(m["text"][:200])
            if g:
                return g.group(2)
    return "there"


def draft_for(t, p, style, signal=None):
    """Plain, checkable drafts in the sender's own greeting and sign-off. No model, so nothing invented."""
    greet, sign = style
    me = t["_owner"].split()[0]
    who = contact_first(t)
    subj = re.sub(r"^(re|fw|fwd):\s*", "", t["subject"] or "our note", flags=re.I)
    last_me = next((m for m in reversed(t["messages"]) if m["from"] == "me"), None)
    when = date.fromisoformat(last_me["date"]).strftime("%-d %B") if last_me else ""
    a = p["action"]
    if a == "follow_up":
        body = f"Following up on my note of {when} about {subj}. Would a short call be useful?"
    elif a == "re_engage" and signal:
        body = f"I saw the news: {signal['headline']}. Congratulations. You mentioned coming back to this later, so is now a better time for a short call?"
    elif a == "retry_after_return":
        body = f"I hope your time away went well. Sending my note about {subj} back to the top of your inbox."
    elif a == "reply":
        body = "Thanks for your question. [Answer to be written by the owner: see their message above.]"
    else:
        return None
    return f"{greet} {who},\n\n{body}\n\n{sign},\n{me}"


def graph_hints():
    """Conflicts and warm intros from claret_graph.py (TuringDB), if it has been run."""
    g = __import__("pathlib").Path(__file__).with_name("claret_graph_results.json")
    if not g.exists():
        return {}, {}
    r = json.loads(g.read_text())
    conf = defaultdict(set)
    for c in r.get("conflicts", []):
        conf[_norm_name(c["c.name"])].update([c["a.name"], c["b.name"]])
    warm = {_norm_name(w["c.name"]): w for w in r.get("warm_intros", [])}
    return conf, warm


def predict(mailbox):
    preds = {}
    conf, warm = graph_hints()
    ts_all = threads(mailbox)
    styles = sender_styles(ts_all)
    for t in ts_all:
        status, ev = claret_status(t)
        action, due = next_action(status, t, ev)
        names = {NAME_BY_DOMAIN.get(d) for d in t["_domains"]} - {None}
        note = []
        for n in names:
            others = sorted(conf.get(n, set()) - {t["_owner"]})
            if others and status not in ("declined",):
                note.append(f"Conflict: also emailed by {', '.join(others)}. Agree one owner before chasing.")
            w = warm.get(n)
            if w and w["intro.name"] != t["_owner"] and (action in ("close_or_try_other_contact", "re_engage") or status == "not_now"):
                note.append(f"Warm intro: ask {w['intro.name']}, who knows {w['k.partner']} at {w['v.name']} ({w['k.strength']}).")
        flag = review_flag(t, status)
        sig = reactivation(t, date.fromisoformat(ev["date"])) if action == "re_engage" else None
        p0 = {"action": action}
        preds[t["id"]] = {"status": status, "action": action, "due_date": due.isoformat(), "notes": note,
                          "needs_human": flag, "draft": draft_for(t, p0, styles.get(t["_owner"], ("Hi", "Best")), sig),
                          "evidence": f'{ev["from"]} {ev["date"]}: {ev["text"][:200]}'}
    return preds


PERSONAL = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com", "me.com"}


def conflicts(ts):
    """Companies (by CRM domain, so duplicate CRM names merge) emailed by more than one teammate."""
    who = defaultdict(set)
    for t in ts:
        for d in t["_domains"] - PERSONAL:
            who[NAME_BY_DOMAIN.get(d, d)].add(t["_owner"])
    return {c: sorted(o) for c, o in who.items() if len(o) > 1}


def dashboard(ts, preds, path):
    e = html.escape
    rows_today = defaultdict(list)
    for t in ts:
        p = preds[t["id"]]
        if p["due_date"] <= TODAY.isoformat() and p["action"] not in ("close_and_suppress", "park_until"):
            dr = ("<pre style='white-space:pre-wrap;margin:4px 0;background:#f6f6f6;padding:6px'>" + e(p["draft"]) + "</pre>") if p.get("draft") else ""
            rows_today[t["_owner"]].append((p["due_date"], e(p["action"] + "".join(" — " + n for n in p.get("notes", []))) + dr, t["subject"], p["evidence"]))
    pipe = defaultdict(lambda: defaultdict(int))
    for t in ts:
        pipe[t["_owner"]][preds[t["id"]]["status"]] += 1
    sts = ["awaiting_reply", "live", "meeting_booked", "not_now", "referred", "declined", "bounced_ooo"]
    out = ["<meta charset=utf-8><title>FollowUp: Claret team view</title><style>body{font:14px system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem}"
           "table{border-collapse:collapse;margin:.5rem 0 1.5rem}td,th{border:1px solid #ddd;padding:4px 8px;text-align:left;vertical-align:top}"
           "h2{margin-top:2rem}small{color:#666}</style>",
           f"<h1>FollowUp: team view, {TODAY:%d %b %Y}</h1><small>Status by rules with quoted evidence. Nothing is sent. · <a href='/agent'>Agent view: watch it work</a> · <a href='/3d'>3D view: who is talking to whom</a> · <a href='/pitch'>Pitch</a></small>",
           "<h2>Conflicts: companies emailed by more than one person</h2><table><tr><th>Company</th><th>Teammates</th></tr>"]
    out += [f"<tr><td>{e(c)}</td><td>{e(', '.join(o))}</td></tr>" for c, o in sorted(conflicts(ts).items())]
    out.append("</table><h2>Team pipeline</h2><table><tr><th>Owner</th>" + "".join(f"<th>{s}</th>" for s in sts) + "</tr>")
    out += [f"<tr><td>{e(o)}</td>" + "".join(f"<td>{pipe[o][s] or ''}</td>" for s in sts) + "</tr>" for o in sorted(pipe)]
    out.append("</table>")
    g = __import__("pathlib").Path("claret_graph_results.json")
    if g.exists():
        w = json.loads(g.read_text()).get("warm_intros", [])
        out.append(f"<h2>Warm intros for stalled threads ({len(w)}), from the TuringDB graph</h2>"
                   "<small>A teammate who knows a partner at one of the company's investors. Strongest link first.</small>"
                   "<table><tr><th>Company</th><th>Stuck with</th><th>Status</th><th>Ask</th><th>Partner</th><th>VC</th><th>Link</th></tr>")
        out += [f"<tr><td>{e(r['c.name'])}</td><td>{e(r['me.name'])}</td><td>{e(r['e.status'])}</td><td>{e(r['intro.name'])}</td>"
                f"<td>{e(r['k.partner'])}</td><td>{e(r['v.name'])}</td><td>{e(r['k.strength'])}</td></tr>"
                for r in sorted(w, key=lambda r: ({'strong': 0, 'medium': 1, 'light': 2}.get(r['k.strength'], 3), r['c.name']))]
        out.append("</table>")
    flagged = [(t, preds[t["id"]]) for t in ts if preds[t["id"]].get("needs_human")]
    out.append(f"<h2>Needs a human look ({len(flagged)})</h2><small>The rules were unsure, so FollowUp asks instead of guessing.</small>"
               "<table><tr><th>Owner</th><th>Thread</th><th>Status given</th><th>Why unsure</th></tr>")
    out += [f"<tr><td>{e(t['_owner'])}</td><td>{e(t['subject'])}</td><td>{p['status']}</td><td>{e(p['needs_human'])}</td></tr>" for t, p in flagged]
    out.append("</table>")
    out.append("<h2>Actions due today or overdue, by person</h2>")
    for o in sorted(rows_today):
        out.append(f"<h3>{e(o)} ({len(rows_today[o])})</h3><table><tr><th>Due</th><th>Action</th><th>Thread</th><th>Why</th></tr>")
        out += [f"<tr><td>{d}</td><td>{a}</td><td>{e(sj)}</td><td><small>{e(ev)}</small></td></tr>" for d, a, sj, ev in sorted(rows_today[o], key=lambda r: r[0])]
        out.append("</table>")
    open(path, "w").write("\n".join(out))


if __name__ == "__main__":
    mb = json.load(open(sys.argv[1]))
    load_context(__import__("pathlib").Path(sys.argv[1]).parent)
    p = predict(mb)
    json.dump(p, open(sys.argv[2], "w"), indent=1)
    ts = threads(mb)
    c = conflicts(ts)
    dashboard(ts, p, "claret_dashboard.html")
    print(len(c), "conflicts; dashboard written to claret_dashboard.html")
    print(len(p), "threads predicted")
