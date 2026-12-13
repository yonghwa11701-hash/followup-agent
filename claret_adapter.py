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


def predict(mailbox):
    preds = {}
    for t in threads(mailbox):
        st = followup.stage(t, TODAY)[0]
        status = "meeting_booked" if t["_booked"] and st not in ("Declined",) else TO_CLARET.get(st, "awaiting_reply")
        preds[t["id"]] = {"status": status, "stage": st}
    return preds


if __name__ == "__main__":
    mb = json.load(open(sys.argv[1]))
    p = predict(mb)
    json.dump(p, open(sys.argv[2], "w"), indent=1)
    print(len(p), "threads predicted")
