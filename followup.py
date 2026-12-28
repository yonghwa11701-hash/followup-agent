"""FollowUp: reads outreach threads, works out where each conversation stands,
and drafts the next follow-up for a person to approve.

Design (reused from an earlier evidence-tracing agent):
  1. Stage: deterministic rules, each backed by a quoted line from the thread.
  2. Draft: Claude writes the follow-up (headless `claude -p`; template fallback offline).
  3. Check: numbers, amounts, names and claims such as "signed" must appear in the thread, or they are flagged.
  4. A person approves, edits or skips each draft. Nothing is sent automatically.

Usage: python3 followup.py [inbox.json] [--today YYYY-MM-DD] [--offline]
"""
import json, os, re, subprocess, sys, html, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

NUDGE_DAYS = 7      # chase after this many WORKING days with no movement (Claret default)
MAX_NUDGES = 3      # after this many unanswered messages, stop and mark cold
MODEL = os.environ.get("FOLLOWUP_MODEL", "claude-sonnet-5-5")

DECLINE = re.compile(r"\b(not interested|no thanks|not a fit|we'll pass|we will pass)\b", re.I)
BOOKED = re.compile(r"\b(confirmed for|calendar invite|booked|see you on)\b", re.I)
LATER = re.compile(r"\b(after (our|the|my) [a-z ]+|pick this up|revisit|circle back|reach out again|"
                   r"(in )?(early|mid|late) [A-Z][a-z]+|next (week|month|quarter|year)|in the new year|"
                   r"in (the )?(spring|summer|autumn|fall|winter|january|february|march|april|may|june|july|"
                   r"august|september|october|november|december|q[1-4]))\b", re.I)
BOUNCE = re.compile(r"\b(out of (the )?office|auto-?reply|automatic reply|undeliverable|delivery (has )?failed|returned to sender|mailbox (is )?(full|unavailable)|on (annual )?leave until)\b", re.I)
REFERRED = re.compile(r"\b(speak to|talk to|reach out to|get in touch with|contact) (my colleague|our|[A-Z][a-z]+)|\b(looping in|cc'?ing|better person|right person)\b", re.I)
ASK = re.compile(r"\?|\b(could you|can you|please send|send over)\b", re.I)


def d(s):
    return date.fromisoformat(s)


def working_days(a, b):
    """Mon-Fri days from a (exclusive) to b (inclusive)."""
    from datetime import timedelta
    n, x = 0, a
    while x < b:
        x += timedelta(days=1)
        n += x.weekday() < 5
    return n


def norm(text):
    """Straight apostrophes so "we’ll pass" matches like "we'll pass"."""
    return text.replace("\u2019", "'").replace("\u2018", "'")


def quote(msg):
    return f'{msg["from"]} {msg["date"]}: "{msg["text"]}"'


def stage(thread, today):
    """Return (stage, action, evidence, days_since_last). Pure rules, no model."""
    msgs = thread.get("messages") or []
    if not msgs:
        return "Waiting", "Empty thread: nothing to act on.", "(no messages)", 0
    last = msgs[-1]
    days = (today - d(last["date"])).days
    theirs = [m for m in msgs if m["from"] == "them"]
    trailing_mine = 0
    for m in reversed(msgs):
        if m["from"] != "me":
            break
        trailing_mine += 1

    # Only their latest message decides: an old "booked" or "no thanks" can be overtaken.
    latest = theirs[-1] if theirs else None
    lt = norm(latest["text"]) if latest else ""
    if latest and DECLINE.search(lt):
        return "Declined", "No follow-up. Log reason and revisit in 6 months.", quote(latest), days
    if latest and BOOKED.search(lt):
        return "Meeting booked", "No chase. Send prep note before the meeting.", quote(latest), days
    if latest and last["from"] == "them" and BOUNCE.search(lt):
        return "Bounced / OOO", "Fix the address, or retry after their return date.", quote(latest), days
    if latest and last["from"] == "them" and REFERRED.search(lt):
        return "Referred", "Add the new contact and start a thread with them.", quote(latest), days
    if last["from"] == "them":
        act = "Reply owed by us: answer their question." if ASK.search(lt) else "Reply owed by us."
        return "We owe a reply", act, quote(last), days
    if latest and LATER.search(lt):
        return "Warm: they asked to resume later", "Check back at the time they named.", quote(theirs[-1]), days
    if trailing_mine >= MAX_NUDGES:
        return "Cold", f"Stop chasing: {trailing_mine} messages with no reply.", quote(last), days
    wdays = working_days(d(last["date"]), today)
    if wdays >= NUDGE_DAYS:
        return "No reply yet", f"Nudge: {wdays} working days since our last message.", quote(last), days
    return "Waiting", f"Too soon to chase ({days} days).", quote(last), days


NEEDS_DRAFT = {"We owe a reply", "Warm: they asked to resume later", "No reply yet", "Meeting booked"}


def template(thread, st):
    first = thread["contact"].split()[0]
    if st == "Meeting booked":
        return f"Hi {first}, looking forward to our call. I will send a short agenda the day before. Best,"
    if st == "We owe a reply":
        return f"Hi {first}, thanks for your question. I will send that over today. Best,"
    return f"Hi {first}, following up on my note about {thread['subject'][:1].lower() + thread['subject'][1:]}. Is this worth a short call? Best,"


def failure(e):
    """A short, safe reason for a failed model call: no request contents or keys."""
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code}"
    if isinstance(e, FileNotFoundError):
        return "claude command not found"
    if isinstance(e, (TimeoutError, subprocess.TimeoutExpired)):
        return "timed out"
    return type(e).__name__


def unavailable(why, where):
    """Report a failed model call and return the label shown beside the template draft."""
    print(f"warning: model call failed for {where}: {why}; using a template draft", file=sys.stderr)
    return f"template (model unavailable: {why})"


def draft(thread, st, action, offline):
    if offline:
        return template(thread, st), "template"
    convo = "\n".join(f'[{m["from"]} {m["date"]}] {m["text"]}' for m in thread["messages"])
    prompt = (f"You write short outreach follow-up emails for a fund's deal team.\n"
              f"Contact: {thread['contact']} at {thread['company']}. Stage: {st}. Action: {action}\n"
              f"Thread:\n{convo}\n\n"
              "Write ONLY the email body, under 90 words, warm and plain. Use only facts in the thread: "
              "do not invent numbers, dates, names, terms or attachments. If they asked for something we "
              "don't have in the thread, say we will send it, without making it up. Do not assume a meeting, "
              "event or deadline mentioned in the thread has already happened. End with 'Best,'.")
    key, orkey = os.environ.get("ANTHROPIC_API_KEY"), os.environ.get("OPENROUTER_API_KEY")
    if key or orkey:  # hosted (Modal) path: Messages API over HTTP, no SDK needed
        if key:
            url, model, auth = "https://api.anthropic.com/v1/messages", MODEL, {"x-api-key": key}
        else:
            url, model, auth = ("https://openrouter.ai/api/v1/messages", "anthropic/" + MODEL.replace("-5-5", "-5.5"),
                                {"authorization": f"Bearer {orkey}"})
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps({"model": model, "max_tokens": 400,
                                 "messages": [{"role": "user", "content": prompt}]}).encode(),
                headers={**auth, "anthropic-version": "2023-06-01", "content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                out = "".join(b.get("text", "") for b in json.load(resp)["content"]).strip()
            if out:
                return out, "claude"
            why = "empty reply"
        except Exception as e:  # keep the run going, but say what failed
            why = failure(e)
        return template(thread, st), unavailable(why, thread["id"])
    try:
        r = subprocess.run(["claude", "-p", prompt, "--tools", ""], capture_output=True, text=True, timeout=120)
        out = r.stdout.strip()
        if r.returncode == 0 and out:
            return out, "claude"
        why = f"claude exited with code {r.returncode}" if r.returncode else "empty reply"
    except (OSError, subprocess.TimeoutExpired) as e:
        why = failure(e)
    return template(thread, st), unavailable(why, thread["id"])


ALLOWED = {"Hi", "Best", "Thanks", "Thank", "I", "We", "Our", "Looking", "Happy", "Great", "Would",
           "Is", "Just", "Following", "Please", "Let", "Hope", "Good", "As", "If", "In", "Do", "Could",
           "Can", "The", "This", "That", "It", "Any", "Here", "Glad", "Many", "Kind", "Regards", "Hello",
           "Dear", "Sure", "No", "Yes", "When", "Once", "How", "Also", "And", "So", "Since", "With", "Hey",
           "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Series", "A", "Will",
           "You", "Your", "January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December", "Ahead", "Best", "Speak", "To", "Talk", "Warm"}


CURRENCY = {"£": "GBP", "$": "USD", "€": "EUR", "gbp": "GBP", "usd": "USD", "eur": "EUR"}
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "million": 1e6,
         "b": 1e9, "bn": 1e9, "billion": 1e9}
_AMOUNT = r"(\d[\d,]*(?:\.\d+)?)(?:\s?(thousand|million|billion|mn|mm|bn|k|m|b)\b)?"
MONEY = re.compile(r"(?:([£$€])\s?|\b(gbp|usd|eur)\s?)" + _AMOUNT + r"|\b" + _AMOUNT + r"\s?(gbp|usd|eur)\b", re.I)
# Statements that something has happened or is promised. The draft may only repeat them, not introduce them.
CLAIM = re.compile(r"\b(signed|approved|agreed|confirmed|finalised|finalized|guaranteed?|attached|enclosed)\b", re.I)
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def money(text):
    """Return [(matched text, (currency, value))], so "£5.75m" equals "GBP 5,750,000" but not "$5.75m"."""
    out = []
    for m in MONEY.finditer(text):
        sym, code, n1, s1, n2, s2, code2 = m.groups()
        cur = CURRENCY[(sym or code or code2).lower()]
        value = float((n1 or n2).replace(",", "")) * SCALE.get((s1 or s2 or "").lower(), 1)
        out.append((m.group(0), (cur, round(value, 2))))
    return out


def check(text, thread):
    """Flag numbers, amounts, names and claims in the draft that never appear in the thread."""
    src = " ".join([thread["contact"], thread["company"], thread["subject"]] +
                   [m["text"] for m in thread["messages"]])
    words = set(re.findall(r"[A-Za-z]+", src))
    flags = []
    plain = text  # what is left for the plain number check
    known = {amount for _, amount in money(src)}
    for shown, amount in money(text):
        if amount not in known:
            flags.append(f"amount '{shown}' not in thread")
        plain = plain.replace(shown, " ", 1)
    for m in thread["messages"]:  # "11 December" is fine when a message has that date
        sent = d(m["date"])
        plain = re.sub(rf"\b{sent.day} {MONTHS[sent.month - 1]}\b", " ", plain)
    said = {c.lower() for c in CLAIM.findall(src)}
    flags += [f"claim '{c}' not in thread" for c in {c.lower() for c in CLAIM.findall(text)} - said]
    for n in set(re.findall(r"\d[\d,.:%]*", plain)):
        n = n.rstrip(".,:")
        if n and not re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", src):
            flags.append(f"number '{n}' not in thread")
    # Skip capitalised words that only start a sentence or line; check mid-sentence names.
    starts = set(re.findall(r"(?:^|[.!?:]\s+|\n\s*)([A-Z][a-zA-Z]+)", plain))
    mid = set(re.findall(r"(?<![.!?:\n])\s([A-Z][a-zA-Z]+)\b", plain))
    for w in sorted(mid | (set(re.findall(r"\b[A-Z][a-zA-Z]+\b", plain)) - starts)):
        if w not in ALLOWED and w not in words:
            flags.append(f"name '{w}' not in thread")
    return sorted(flags)


def run(inbox, today, offline=False):
    data = json.loads(Path(inbox).read_text()) if isinstance(inbox, (str, Path)) else inbox
    threads = data["threads"] if isinstance(data, dict) else data
    rows = []
    for t in threads:
        st, action, ev, days = stage(t, today)
        rows.append({"id": t["id"], "contact": t["contact"], "company": t["company"], "subject": t["subject"],
                     "stage": st, "action": action, "evidence": ev, "days": days, "thread": t})
    todo = [r for r in rows if r["stage"] in NEEDS_DRAFT]
    with ThreadPoolExecutor(max(1, min(6, len(todo)))) as ex:
        outs = list(ex.map(lambda r: draft(r["thread"], r["stage"], r["action"], offline), todo))
    for r, (txt, engine) in zip(todo, outs):
        r["draft"], r["engine"] = txt, engine
        r["flags"] = check(txt, r["thread"])
    order = {"We owe a reply": 0, "No reply yet": 1, "Warm: they asked to resume later": 2,
             "Meeting booked": 3, "Waiting": 4, "Cold": 5, "Declined": 6}
    rows.sort(key=lambda r: order.get(r["stage"], 9))
    return rows


def to_html(rows, today):
    hot = {"We owe a reply", "No reply yet"}
    cards = []
    for r in rows:
        dr = ""
        if "draft" in r:
            fl = "".join(f"<li>{html.escape(f)}</li>" for f in r["flags"]) or "<li class=ok>No unsupported names, numbers or claims found</li>"
            dr = (f"<pre>{html.escape(r['draft'])}</pre><ul class=flags>{fl}</ul>"
                  f"<div class=foot><span class=eng>Drafted by {html.escape(r['engine'])}</span><span class=btns>"
                  "<button class=primary onclick=\"this.closest('.card').classList.add('ok')\">Approve</button>"
                  "<button onclick=\"this.closest('.card').classList.add('skip')\">Skip</button></span></div>")
        tag = "tag hot" if r["stage"] in hot else "tag"
        cards.append(f"<div class=card><div class=cardTop><h3>{html.escape(r['contact'])} · {html.escape(r['company'])}</h3>"
                     f"<span class='{tag}'>{html.escape(r['stage'])}</span></div><p class=act>{html.escape(r['action'])}</p>"
                     f"<p class=ev>Evidence: {html.escape(r['evidence'])}</p>{dr}</div>")
    counts = {}
    for r in rows:
        counts[r["stage"]] = counts.get(r["stage"], 0) + 1
    summary = "".join(f"<span class=pill>{html.escape(k)} <b>{v}</b></span>" for k, v in counts.items())
    drafts = sum(1 for r in rows if "draft" in r)
    flagged = sum(1 for r in rows if r.get("flags"))
    owe = sum(1 for r in rows if r["stage"] in hot)
    kpis = [("Conversations", len(rows), ""), ("Chase or reply now", owe, "hot"),
            ("Drafts written", drafts, ""), ("Drafts flagged", flagged, "hot" if flagged else "")]
    kpi_html = "".join(f"<div class=kpi><span>{l}</span><strong class='{c}'>{v}</strong></div>" for l, v, c in kpis)
    return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>FollowUp</title><style>
:root{{--ink:#1c2638;--soft:#606b7a;--line:#e0e3e7;--bg:#f6f7f9;--accent:#eb511a;--rust:#b73808;--peach:#fff2e9;--muted:#f1f3f6;--slate:#485a70}}
*{{box-sizing:border-box}} body{{margin:0;font:15px/1.5 Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;color:var(--ink);background:var(--bg)}}
a{{color:inherit}} h1,h2,h3{{margin:0;font-weight:650;letter-spacing:-.03em;line-height:1.25}}
header{{background:#fff;border-bottom:1px solid var(--line)}}
.nav{{height:68px;display:flex;align-items:center;gap:16px}} .wrap{{width:min(94%,1100px);margin:auto}}
.brand{{display:flex;align-items:center;gap:6px;font-size:24px;font-weight:650;letter-spacing:-1px}}
.navLabel{{font-size:14px;color:var(--soft);border-left:1px solid #d4d7de;padding-left:16px}} .spacer{{flex:1}}
.navLink{{font-size:14px;font-weight:600;text-decoration:none}} .navLink:hover{{color:var(--accent)}}
.demo{{font-size:12px;font-weight:550;background:var(--muted);color:#4b5666;padding:4px 9px;border-radius:6px}}
main{{padding:26px 0 10px}} h1{{font-size:clamp(26px,2.2vw,34px)}} .meta{{color:var(--soft);font-size:14px;margin-top:6px}}
.box{{background:#fff;border:1px solid var(--line);border-radius:14px}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);padding:20px 0;margin:20px 0 14px}}
.kpi{{padding:2px 24px;border-left:1px solid var(--line)}} .kpi:first-child{{border-left:0}}
.kpi span{{font-size:14px;font-weight:550;color:var(--slate)}} .kpi strong{{display:block;font-size:40px;font-weight:650;letter-spacing:-.04em;line-height:1.15}}
.kpi strong.hot{{color:var(--accent)}}
.pills{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:6px}} .pill{{background:#fff;border:1px solid var(--line);border-radius:999px;padding:5px 13px;font-size:13.5px;color:var(--slate)}}
.pill b{{color:var(--ink);margin-left:3px}}
.teamLink{{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:16px 22px;margin:14px 0;text-decoration:none;border-color:#f7c3a8;background:var(--peach)}}
.teamLink b{{color:var(--rust)}} .teamLink:hover{{border-color:var(--accent)}}
.card{{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 24px;margin:14px 0}}
.card.ok{{border-color:#2a7d46;box-shadow:inset 4px 0 0 #2a7d46}} .card.skip{{opacity:.45}}
.cardTop{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}} h3{{font-size:17px}}
.tag{{font-size:12.5px;font-weight:600;padding:3px 10px;border-radius:6px;background:var(--muted);color:var(--slate)}}
.tag.hot{{background:var(--peach);color:var(--rust)}}
.act{{margin:8px 0 4px;font-weight:550}} .ev{{color:var(--soft);font-size:13.5px;border-left:3px solid var(--line);padding:2px 0 2px 12px;margin:8px 0}}
pre{{white-space:pre-wrap;background:#fafbfc;border:1px solid var(--line);padding:14px 16px;border-radius:10px;font:14.5px/1.55 Inter,-apple-system,sans-serif;margin:12px 0 8px}}
.flags{{list-style:none;padding:0;margin:0;color:var(--rust);font-size:13.5px}} .flags .ok{{color:#2a7d46}} .flags .ok:before{{content:"✓ "}}
.foot{{display:flex;justify-content:space-between;align-items:center;margin-top:10px}} .eng{{font-size:12.5px;color:var(--soft)}}
button{{font:inherit;font-size:14px;font-weight:600;padding:8px 16px;border-radius:9px;border:1px solid var(--line);background:#fff;cursor:pointer;margin-left:8px;color:var(--ink)}}
button.primary,form button{{background:var(--accent);border-color:var(--accent);color:#fff}} button:hover{{border-color:var(--accent)}}
form{{width:min(94%,1100px)!important;max-width:none!important;margin:10px auto 40px!important;padding:22px 24px!important;background:#fff;border:1px solid var(--line);border-radius:14px;font:15px Inter,-apple-system,sans-serif!important}}
form textarea{{border:1px solid #d4d7de;border-radius:10px;padding:12px}} form button{{margin-left:0}}
@media(max-width:800px){{.kpis{{grid-template-columns:repeat(2,1fr);row-gap:14px}} .navLabel{{display:none}}}}
</style></head><body>
<header><div class="wrap nav"><div class=brand><svg viewBox="0 0 36 36" width=34 height=34 aria-hidden=true><g fill=none stroke="#ed531c" stroke-width="4.4" stroke-linecap=round><path d="M6 18h17"/><path d="M17 9l9 9-9 9"/></g><circle cx=30 cy=18 r="3.6" fill="#ed531c"/></svg>FollowUp</div>
<span class=navLabel>Whose move is it in each thread? Here is the next message.</span><div class=spacer></div>
<a class=navLink href="/claret">Team view (250 threads) →</a><span class=demo>Demo data</span></div></header>
<main class=wrap><h1>Sample inbox</h1><p class=meta>{len(rows)} conversations, as of {today}. Nothing is sent without your approval.</p>
<section class="box kpis" aria-label="Key numbers">{kpi_html}</section>
<div class=pills>{summary}</div>
<a class="box teamLink" href="/claret"><span>See the same agent on Claret's mailbox: <b>250 threads across 10 teammates</b>, with a pipeline map, clashes and CRM fixes.</span><b>Open team view →</b></a>
{''.join(cards)}</main></body></html>"""

if __name__ == "__main__":
    args = sys.argv[1:]
    offline = "--offline" in args
    today = date.fromisoformat(args[args.index("--today") + 1]) if "--today" in args else date.today()
    pos = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--today")]
    inbox = pos[0] if pos else "sample_inbox.json"
    rows = run(inbox, today, offline)
    for r in rows:
        print(f"[{r['stage']}] {r['contact']} ({r['company']}): {r['action']}")
        if "draft" in r:
            print("   draft:", r["draft"].replace("\n", " ")[:160], "| flags:", r["flags"] or "none")
    Path("report.html").write_text(to_html(rows, today))
    print("Wrote report.html")
