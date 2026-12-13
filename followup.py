"""FollowUp: reads outreach threads, works out where each conversation stands,
and drafts the next follow-up for a person to approve.

Design (reused from an earlier evidence-tracing agent):
  1. Stage: deterministic rules, each backed by a quoted line from the thread.
  2. Draft: Claude writes the follow-up (headless `claude -p`; template fallback offline).
  3. Check: every number and name in the draft must appear in the thread, or it is flagged.
  4. A person approves, edits or skips each draft. Nothing is sent automatically.

Usage: python3 followup.py [inbox.json] [--today YYYY-MM-DD] [--offline]
"""
import json, os, re, subprocess, sys, html, urllib.request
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
        except Exception:
            pass
        return template(thread, st), "template (model unavailable)"
    try:
        r = subprocess.run(["claude", "-p", prompt, "--tools", ""], capture_output=True, text=True, timeout=120)
        out = r.stdout.strip()
        if r.returncode == 0 and out:
            return out, "claude"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return template(thread, st), "template (model unavailable)"


ALLOWED = {"Hi", "Best", "Thanks", "Thank", "I", "We", "Our", "Looking", "Happy", "Great", "Would",
           "Is", "Just", "Following", "Please", "Let", "Hope", "Good", "As", "If", "In", "Do", "Could",
           "Can", "The", "This", "That", "It", "Any", "Here", "Glad", "Many", "Kind", "Regards", "Hello",
           "Dear", "Sure", "No", "Yes", "When", "Once", "How", "Also", "And", "So", "Since", "With", "Hey",
           "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Series", "A", "Will",
           "You", "Your", "January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December", "Ahead", "Best", "Speak", "To", "Talk", "Warm"}


def check(text, thread):
    """Flag numbers and capitalised names in the draft that never appear in the thread."""
    src = " ".join([thread["contact"], thread["company"], thread["subject"]] +
                   [m["text"] for m in thread["messages"]])
    words = set(re.findall(r"[A-Za-z]+", src))
    flags = []
    for n in set(re.findall(r"\d[\d,.:%]*", text)):
        n = n.rstrip(".,:")
        if n and not re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", src):
            flags.append(f"number '{n}' not in thread")
    # Skip capitalised words that only start a sentence or line; check mid-sentence names.
    starts = set(re.findall(r"(?:^|[.!?:]\s+|\n\s*)([A-Z][a-zA-Z]+)", text))
    mid = set(re.findall(r"(?<![.!?:\n])\s([A-Z][a-zA-Z]+)\b", text))
    for w in sorted(mid | (set(re.findall(r"\b[A-Z][a-zA-Z]+\b", text)) - starts)):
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
    cards = []
    for r in rows:
        dr = ""
        if "draft" in r:
            fl = "".join(f"<li>{html.escape(f)}</li>" for f in r["flags"]) or "<li class=ok>No unsupported names or numbers</li>"
            dr = (f"<pre>{html.escape(r['draft'])}</pre><ul class=flags>{fl}</ul>"
                  f"<p class=eng>Drafted by {html.escape(r['engine'])}</p>"
                  "<div class=btns><button onclick=\"this.closest('.card').classList.add('ok')\">Approve</button>"
                  "<button onclick=\"this.closest('.card').classList.add('skip')\">Skip</button></div>")
        cards.append(f"<div class=card><h3>{html.escape(r['contact'])} · {html.escape(r['company'])}</h3>"
                     f"<p class=st>{html.escape(r['stage'])}</p><p>{html.escape(r['action'])}</p>"
                     f"<p class=ev>Evidence: {html.escape(r['evidence'])}</p>{dr}</div>")
    counts = {}
    for r in rows:
        counts[r["stage"]] = counts.get(r["stage"], 0) + 1
    summary = " · ".join(f"{html.escape(k)}: {v}" for k, v in counts.items())
    return f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>FollowUp</title><style>
body{{font:15px/1.45 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
.card{{border:1px solid #ddd;border-radius:8px;padding:1rem 1.2rem;margin:1rem 0}}
.card.ok{{border-color:#2a7d46;background:#f3faf5}} .card.skip{{opacity:.45}}
h3{{margin:0 0 .3rem}} .st{{font-weight:600;color:#7a4b00;margin:.2rem 0}} .ev{{color:#555;font-size:13px}}
pre{{white-space:pre-wrap;background:#f6f6f6;padding:.8rem;border-radius:6px;font:14px/1.45 system-ui}}
.sum{{color:#555;font-size:14px}} .flags{{color:#a11;font-size:13px}} .flags .ok{{color:#2a7d46}} .eng{{font-size:12px;color:#777}}
button{{margin-right:.5rem;padding:.35rem .9rem;border-radius:6px;border:1px solid #999;background:#fff;cursor:pointer}}
</style></head><body><h1>FollowUp</h1><p>{len(rows)} conversations, as of {today}. Nothing is sent without your approval.</p>
<p class=sum>{summary}</p>
{''.join(cards)}</body></html>"""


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
