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
    return " ".join(raw.split())


def threads(mailbox):
    by = defaultdict(list)
    for mb in mailbox["mailboxes"]:
        for m in mb.get("value", mb.get("messages", [])):
            by[m["conversationId"]].append(m)
    out = []
    for cid, msgs in by.items():
        msgs.sort(key=lambda m: m.get("sentDateTime") or m.get("receivedDateTime") or "")
        conv, booked = [], False
        for m in msgs:
            sender = ((m.get("from") or {}).get("emailAddress") or {}).get("address", "").lower()
            if m.get("meetingMessageType") in ("meetingRequest", "meetingAccepted"):
                booked = True
            when = (m.get("sentDateTime") or m.get("receivedDateTime"))[:10]
            conv.append({"from": "me" if sender.endswith(OURS) else "them", "date": when,
                         "text": (m.get("subject") or "") + " " + text_of(m) if not conv else text_of(m)})
        out.append({"id": cid, "contact": "x y", "company": "", "subject": msgs[0].get("subject", ""),
                    "messages": conv, "_booked": booked})
    return out


BOUNCE = re.compile(r"(couldn't be delivered|could not be delivered|undeliverable|delivery (has )?failed|"
                    r"wasn't found at|address couldn't be found|mailbox (may have been|is) (removed|disabled|full))", re.I)
OOO = re.compile(r"(out of (the )?office|away (travelling|on|until)|i'?m away|will (be )?return|back on|"
                 r"on (annual |parental )?leave|automatic reply|auto-?reply|limited access to email|responses will be delayed)", re.I)
DECLINE = re.compile(r"(not interested|no thanks|not a fit|we'?ll pass|we will pass|decided against|"
                     r"(isn't|is not|not) something we('ll| will| would)? consider|remove me|unsubscribe|"
                     r"don't (contact|email) (me|us)|not for us|no interest)", re.I)
REFERRED = re.compile(r"(not the right person|(please )?(speak|talk) (to|with)|reach (out to )?(him|her|them)|"
                      r"(handles|covers|owns|looks after|manages) (all |our )?(this|debt|financ|fund)|now covers|"
                      r"moved roles|you can reach|better placed|right person|loop(ing)? in|cc'?(ing|ed|'d))", re.I)
NOT_NOW = re.compile(r"(at the moment|right now|for now|not (a )?priority|not yet|too early|check back|reconnect|"
                     r"once we('ve| have)?|after (our|the|we)|in a few (months|weeks)|happy to (talk|chat) then|"
                     r"next (round|year|quarter)|later (this|next) year|fully funded|revisit|circle back|"
                     r"(in|around|by) (january|february|march|april|may|june|july|august|september|october|november|december|q[1-4]|spring|summer|autumn|the new year))", re.I)
BOOKED = re.compile(r"(see you (on |then|monday|tuesday|wednesday|thursday|friday|next)|works for (me|us)|"
                    r"confirmed for|calendar invite|invite (sent|accepted)|booked|that time works|speak (then|on))", re.I)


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
    if REFERRED.search(x) and (re.search(r"@|[A-Z][a-z]+ [A-Z][a-z]+", lt["text"])):
        return "referred", lt
    if t["_booked"] or BOOKED.search(x):
        return "meeting_booked", lt
    if NOT_NOW.search(x) and "?" not in x:
        return "not_now", lt
    return ("live", lt) if msgs[-1]["from"] == "them" else ("awaiting_reply", msgs[-1])


def predict(mailbox):
    preds = {}
    for t in threads(mailbox):
        status, ev = claret_status(t)
        preds[t["id"]] = {"status": status, "evidence": f'{ev["from"]} {ev["date"]}: {ev["text"][:200]}'}
    return preds


if __name__ == "__main__":
    mb = json.load(open(sys.argv[1]))
    p = predict(mb)
    json.dump(p, open(sys.argv[2], "w"), indent=1)
    print(len(p), "threads predicted")
