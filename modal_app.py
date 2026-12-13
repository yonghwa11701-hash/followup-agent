"""Hosted demo of FollowUp on Modal.

  modal deploy modal_app.py

GET /  runs the sample inbox; POST / with a pasted inbox JSON runs yours.
Claude drafts use the Modal Secret "openrouter" (OPENROUTER_API_KEY); without it, template drafts.
"""
import html
import json
from datetime import date

import modal

image = (modal.Image.debian_slim().pip_install("fastapi[standard]")
         .add_local_file("followup.py", "/root/followup.py")
         .add_local_file("sample_inbox.json", "/root/sample_inbox.json"))
app = modal.App("followup-agent", image=image)

FORM = """<form method=post style="max-width:860px;margin:2rem auto;padding:0 1rem;font:15px system-ui">
<h2>Try your own threads</h2><p>Paste an inbox in the same JSON format as
<a href="https://github.com/yonghwa11701-hash/followup-agent/blob/main/sample_inbox.json">sample_inbox.json</a>.
Up to 20 threads. Use fictional or anonymised threads only.</p>
<textarea name=inbox rows=10 style="width:100%;font:13px monospace">{sample}</textarea>
<p><button type=submit>Run FollowUp</button></p></form>"""


@app.function(secrets=[modal.Secret.from_name("openrouter")], timeout=300)
@modal.concurrent(max_inputs=10)
@modal.asgi_app()
def web():
    import sys
    sys.path.insert(0, "/root")
    from fastapi import FastAPI, Form
    from fastapi.responses import HTMLResponse
    import followup

    api = FastAPI()
    sample = open("/root/sample_inbox.json").read()
    cache = {}

    def page(inbox, today):
        rows = followup.run(inbox, today)
        out = followup.to_html(rows, today)
        return out.replace("</body>", FORM.format(sample=html.escape(sample)) + "</body>")

    @api.get("/", response_class=HTMLResponse)
    def index():
        if "sample" not in cache:  # fixed date so the sample stages match the README
            cache["sample"] = page("/root/sample_inbox.json", date(2026, 12, 13))
        return cache["sample"]

    @api.post("/", response_class=HTMLResponse)
    def custom(inbox: str = Form(...)):
        if len(inbox) > 200_000:
            return HTMLResponse("<p>Inbox too large for the demo (200 KB max).</p>", status_code=413)
        try:
            data = json.loads(inbox)
        except json.JSONDecodeError as e:
            return HTMLResponse(f"<p>That is not valid JSON: {html.escape(str(e))}</p>", status_code=400)
        threads = data.get("threads", []) if isinstance(data, dict) else data
        if not isinstance(threads, list) or len(threads) > 20:
            return HTMLResponse("<p>The demo takes a list of up to 20 threads.</p>", status_code=400)
        try:
            return page(data, date.today())
        except (KeyError, TypeError, ValueError) as e:
            return HTMLResponse(f"<p>Inbox format problem: {html.escape(repr(e))}</p>", status_code=400)

    return api
