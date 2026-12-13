"""Agent view: replay, step by step, what FollowUp does with one Claret thread.

    python3 claret_agent_view.py path/to/claret-outreach    # writes claret_agent.html

Each step shows its input and the exact evidence it used, so a reviewer can see why the agent
did what it did. Nothing is sent.
"""
import html
import json
import sys
from datetime import date
from pathlib import Path

import claret_adapter as ca
import followup

DISPLAY = {}
RULES = [("Bounced (delivery failure)", "BOUNCE"), ("Out of office", "OOO"), ("Declined", "DECLINE"),
         ("Referred", "REFERRED"), ("Meeting booked", "BOOKED"), ("Not now", "NOT_NOW")]


def trace(t, p, styles):
    steps = []
    msgs = t["messages"]
    company = sorted({DISPLAY.get(d, d) for d in t["_domains"]} - {None}) or ["(unknown)"]
    steps.append(("Read the thread", f"{len(msgs)} messages in {t['_owner']}'s mailbox (Microsoft Graph). "
                  f"Matched to CRM company: {', '.join(company)}. Quoted replies and signatures stripped."))
    theirs = [m for m in msgs if m["from"] == "them"]
    latest = theirs[-1] if theirs else None
    steps.append(("Find whose move it is", (f"Their latest reply ({latest['date']}): “{latest['text'][:260]}”" if latest
                                            else "They have never replied.") +
                  f" Last message overall is from {'them' if msgs[-1]['from'] == 'them' else 'us'} on {msgs[-1]['date']}."))
    checks = []
    x = followup.norm(latest["text"]) if latest else ""
    for name, rx in RULES:
        r = getattr(ca, rx)
        hit = r.search(x) if latest else None
        if rx == "BOUNCE":
            hit = next((r.search(m["text"]) for m in reversed(msgs) if r.search(m["text"])), None)
        checks.append((name, hit.group(0) if hit else None))
    if t["_booked"]:
        checks.append(("Calendar invite in the thread", "meetingRequest / meetingAccepted"))
    steps.append(("Check each rule", checks))
    steps.append(("Decide the status", f"<b>{p['status']}</b>. Evidence: “{p['evidence']}”"))
    steps.append(("Set the next action", f"<b>{p['action']}</b>, due <b>{p['due_date']}</b> "
                  f"(Claret's default rules: working days, England and Wales bank holidays)."))
    steps.append(("Check the relationship graph (TuringDB)", " ".join(p.get("notes") or []) or "No conflict and no warm intro needed."))
    if p.get("draft"):
        sigs = [g["headline"] for g in ca.SIGNALS
                if (g.get("company_domain") or "").lower() in t["_domains"] or g.get("company_name") in company]
        flags = followup.check(p["draft"], {**t, "contact": "", "company": " ".join(company + sigs)})
        src_note = f" Sources: the thread, plus {len(sigs)} matching item(s) in signals.json." if sigs else " Source: the thread."
        steps.append(("Write the draft in the sender's style", p["draft"]))
        steps.append(("Fact-check the draft", ("Flags: " + "; ".join(flags) if flags else
                      "Every name and number in the draft appears in its sources.") + src_note))
    else:
        steps.append(("Write the draft", "No draft for this action."))
    steps.append(("Hand over", ("⚠ Ask a human: " + p["needs_human"]) if p.get("needs_human")
                  else "Ready for the owner to approve, edit or skip. Nothing is sent automatically."))
    return steps


def render(cases):
    e = html.escape
    opts, panes = [], []
    for i, (label, steps) in enumerate(cases):
        opts.append(f"<option value={i}>{e(label)}</option>")
        lis = []
        for n, (title, body) in enumerate(steps, 1):
            if isinstance(body, list):
                body = "<ul class=rules>" + "".join(
                    f"<li class={'hit' if h else 'miss'}>{'✓' if h else '✗'} {e(nm)}" + (f": “{e(h)}”" if h else "") + "</li>"
                    for nm, h in body) + "</ul>"
            elif title.startswith("Write the draft in"):
                body = f"<pre>{e(body)}</pre>"
            elif not ("<b>" in body):
                body = e(body)
            lis.append(f"<li class=step><span class=n>{n}</span><div><h3>{e(title)}</h3><div>{body}</div></div></li>")
        panes.append(f"<ol class=pane id=p{i} hidden>{''.join(lis)}</ol>")
    return f"""<!doctype html><meta charset=utf-8><title>FollowUp: agent view</title>
<style>body{{font:15px system-ui;max-width:900px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
.step{{display:flex;gap:12px;margin:10px 0;padding:10px 12px;border:1px solid #e3e3e3;border-radius:8px;opacity:0;transform:translateY(6px);transition:all .35s}}
.step.on{{opacity:1;transform:none}} .n{{flex:0 0 28px;height:28px;border-radius:50%;background:#1f6feb;color:#fff;display:grid;place-items:center;font-weight:600}}
h3{{margin:2px 0 6px;font-size:15px}} ol{{list-style:none;padding:0}} pre{{white-space:pre-wrap;background:#f6f8fa;padding:8px;border-radius:6px}}
.rules{{margin:0;padding-left:0;list-style:none}} .hit{{color:#1a7f37;font-weight:600}} .miss{{color:#888}}
select,button{{font:15px system-ui;padding:6px 10px}} button{{background:#1f6feb;color:#fff;border:0;border-radius:6px;cursor:pointer}}</style>
<h1>FollowUp: agent view</h1>
<p>Watch the agent work through one of Claret's threads, step by step, with the evidence for each decision. Nothing is sent.
<a href=/claret>Team view</a> · <a href=/3d>3D view</a> · <a href=/pitch>Pitch</a></p>
<p><select id=s>{''.join(opts)}</select> <button id=run>Run the agent</button></p>
{''.join(panes)}
<script>
const s=document.getElementById('s');let timers=[];
function run(){{timers.forEach(clearTimeout);timers=[];document.querySelectorAll('.pane').forEach(p=>p.hidden=true);
const p=document.getElementById('p'+s.value);p.hidden=false;const st=p.querySelectorAll('.step');st.forEach(x=>x.classList.remove('on'));
st.forEach((x,i)=>timers.push(setTimeout(()=>x.classList.add('on'),400*i)));}}
document.getElementById('run').onclick=run;s.onchange=run;run();
</script>"""


def main(folder):
    folder = Path(folder)
    ca.load_context(folder)
    crm = json.load(open(folder / "crm_export.json"))
    for c in (crm.get("companies", crm) if isinstance(crm, dict) else crm):
        if c.get("domain"):
            DISPLAY[c["domain"].lower()] = c["name"]
    mb = json.load(open(folder / "mailbox.json"))
    ts = ca.threads(mb)
    preds = ca.predict(mb)
    styles = ca.sender_styles(ts)
    picked, seen = [], set()
    order = ["referred", "not_now", "bounced_ooo", "meeting_booked", "declined", "live", "awaiting_reply"]
    for st in order:      # one clear example per status, preferring ones with a graph note or a draft
        cand = [t for t in ts if preds[t["id"]]["status"] == st and not preds[t["id"]].get("needs_human")]
        cand.sort(key=lambda t: (not preds[t["id"]].get("notes"), not preds[t["id"]].get("draft"), t["id"]))
        if cand:
            picked.append(cand[0]); seen.add(cand[0]["id"])
    picked += [t for t in ts if preds[t["id"]].get("needs_human") and t["id"] not in seen][:3]
    cases = []
    for t in picked:
        p = preds[t["id"]]
        tag = "needs a human" if p.get("needs_human") else p["status"].replace("_", " ")
        cases.append((f"{tag}: {t['subject'][:60]} ({t['_owner']})", trace(t, p, styles)))
    Path("claret_agent.html").write_text(render(cases))
    print(f"wrote claret_agent.html with {len(cases)} threads")


if __name__ == "__main__":
    main(sys.argv[1])
