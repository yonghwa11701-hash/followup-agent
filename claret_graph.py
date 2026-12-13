"""Claret's outreach as a graph in TuringDB (embedded): who is emailing whom, and who has a warm intro.

    pip install turingdb          # Business Source License 1.1, not an OSI open-source licence
    python3 claret_graph.py path/to/claret-outreach

Graph:
  (:Teammate)-[:EMAILED {status}]->(:Company)
  (:VC)-[:INVESTED_IN]->(:Company)
  (:Teammate)-[:KNOWS {partner, strength}]->(:VC)

Questions it answers with Cypher:
  1. Conflicts: companies emailed by two or more teammates.
  2. Warm intros: for companies awaiting a reply or parked as "not now", a teammate who knows
     a partner at one of the company's investors.
"""
import json
import sys
import tempfile
from pathlib import Path

from turingdb import TuringDB

import claret_adapter as ca


def q(s):
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"


def build(folder, data_dir=None):
    folder = Path(folder)
    ca.load_context(folder)
    team = json.load(open(folder / "team.json"))
    crm = json.load(open(folder / "crm_export.json"))
    companies = crm.get("companies", crm) if isinstance(crm, dict) else crm
    mb = json.load(open(folder / "mailbox.json"))
    ts = ca.threads(mb)
    preds = ca.predict(mb)
    by_domain = {}
    canonical_companies = []
    seen_domains = {}
    for c in companies:
        dom = (c.get("domain") or "").lower()
        if dom and dom in seen_domains:
            canon = seen_domains[dom]
            canon["investor_ids"] = list(dict.fromkeys((canon.get("investor_ids") or []) + (c.get("investor_ids") or [])))
            continue
        copy_c = dict(c)
        canonical_companies.append(copy_c)
        if dom:
            seen_domains[dom] = copy_c
            by_domain[dom] = copy_c
    companies = canonical_companies

    db = TuringDB(type="embedded", data_dir=data_dir or tempfile.mkdtemp(prefix="claret-tdb-"))
    db.create_graph("claret")
    db.set_graph("claret")
    db.new_change()

    stmts = []
    for u in team["users"]:
        stmts.append(f"CREATE (:Teammate {{uid:{q(u['user_id'])}, name:{q(u['name'])}}})")
    for v in team["vc_firms"]:
        stmts.append(f"CREATE (:VC {{vid:{q(v.get('vc_id') or v.get('id'))}, name:{q(v.get('name'))}}})")
    for c in companies:
        stmts.append(f"CREATE (:Company {{cid:{q(c['company_id'])}, name:{q(c['name'])}, domain:{q(c.get('domain') or '')}}})")
    for s in stmts:
        db.query(s)
    db.query("COMMIT")   # nodes must be committed before MATCH can see them

    rels = []
    for c in companies:
        for vid in c.get("investor_ids") or []:
            rels.append(f"MATCH (v:VC {{vid:{q(vid)}}}), (c:Company {{cid:{q(c['company_id'])}}}) CREATE (v)-[:INVESTED_IN]->(c)")
    for u in team["users"]:
        for k in u.get("knows_vc_partners") or []:
            rels.append(f"MATCH (t:Teammate {{uid:{q(u['user_id'])}}}), (v:VC {{vid:{q(k['vc_id'])}}}) "
                        f"CREATE (t)-[:KNOWS {{partner:{q(k['partner_name'])}, strength:{q(k['strength'])}}}]->(v)")
    names = {u["name"]: u["user_id"] for u in team["users"]}
    for t in ts:
        c = next((by_domain[d] for d in t["_domains"] if d in by_domain), None)
        uid = names.get(t["_owner"])
        if c and uid:
            rels.append(f"MATCH (t:Teammate {{uid:{q(uid)}}}), (c:Company {{cid:{q(c['company_id'])}}}) "
                        f"CREATE (t)-[:EMAILED {{status:{q(preds[t['id']]['status'])}, thread:{q(t['id'])}}}]->(c)")
    for r in rels:
        db.query(r)
    db.query("COMMIT")
    db.query("CHANGE SUBMIT")
    db.checkout("main")
    return db


CONFLICTS = """MATCH (a:Teammate)-[:EMAILED]->(c:Company)<-[:EMAILED]-(b:Teammate)
WHERE a.uid < b.uid RETURN DISTINCT c.name, a.name, b.name"""

WARM = """MATCH (me:Teammate)-[e:EMAILED]->(c:Company)<-[:INVESTED_IN]-(v:VC)<-[k:KNOWS]-(intro:Teammate)
WHERE e.status = 'awaiting_reply' OR e.status = 'not_now'
RETURN c.name, me.name, e.status, intro.name, k.partner, v.name, k.strength"""


if __name__ == "__main__":
    db = build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    conf = db.query(CONFLICTS)
    warm = db.query(WARM)
    warm = warm[warm["me.name"] != warm["intro.name"]]
    rank = {"strong": 0, "medium": 1, "light": 2}
    warm = (warm.assign(r=warm["k.strength"].map(rank)).sort_values(["c.name", "r"])
                .drop_duplicates("c.name").drop(columns="r"))
    print(f"Conflicts (companies emailed by 2+ teammates): {len(conf)}")
    print(conf.to_string(index=False))
    print(f"\nBest warm intro per stalled company: {len(warm)}")
    print(warm.head(15).to_string(index=False))
    Path("claret_graph_results.json").write_text(json.dumps(
        {"conflicts": conf.to_dict("records"), "warm_intros": warm.to_dict("records")}, indent=1))
    print("\nwrote claret_graph_results.json")
