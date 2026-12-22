"""Offline, portable HTML tracker: no server, network, or scripts needed."""
from html import escape

def dashboard(rows, checks=(), demo=False):
    esc = lambda value: escape(str(value if value is not None else "—"))
    stats = [("Tracked jobs",len(rows)), ("Matches",sum(r.get("decision")=="match" for r in rows)),
             ("Needs review",sum("review" in r["status"] or r.get("decision")=="review" for r in rows)), ("Submitted",sum(r["status"].startswith("submitted") for r in rows)), ("Uncertain attempts",sum(r["status"].startswith("submission attempted") for r in rows))]
    cards = "".join(f'<div class="metric"><small>{esc(label)}</small><strong>{value}</strong></div>' for label,value in stats)
    body = "".join("<tr>"+ "".join(f"<td>{esc(r.get(k))}</td>" for k in ("company","title","score","decision","status","confirmation"))+"</tr>" for r in rows)
    reports = "".join(f"<tr><td>{esc(c['label'])}</td><td>{esc(c['status'])}</td><td>{'Yes' if c['required'] else 'No'}</td></tr>" for c in checks)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Job Agent | Application tracker</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f1f5f9;color:#15273b;font:15px system-ui,sans-serif}}header{{background:#14283e;color:white;padding:32px max(24px,calc((100vw - 1080px)/2))}}header small{{color:#b0c5d9}}h1{{margin:8px 0;font-size:32px}}main{{max-width:1120px;margin:28px auto;padding:0 20px}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:16px}}.metric,section{{background:white;border:1px solid #dce4ed;border-radius:12px;padding:20px}}.metric strong{{display:block;font-size:32px;margin-top:8px}}.metric small{{color:#486079}}section{{margin-top:24px;overflow:auto}}h2{{margin:0 0 15px;font-size:19px}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:14px 8px;border-bottom:1px solid #e4ebf2}}th{{font-size:12px;text-transform:uppercase;color:#5b7289}}.note{{padding:12px;background:#e9f5ff;border-radius:8px;color:#17456d}}footer{{color:#5b7289;margin:24px 0;font-size:13px}}
</style><header><small>LOCAL WORKSPACE</small><h1>Job Application Agent</h1><small>{'Synthetic demo — no live applications' if demo else 'Personal application tracker — review-gated submission'}</small></header><main>
<div class="cards">{cards}</div><section><h2>Application pipeline</h2><table><thead><tr><th>Company</th><th>Role</th><th>Match / 100</th><th>Fit</th><th>Status</th><th>Confirmation</th></tr></thead><tbody>{body}</tbody></table></section>
<section><h2>Resume auto-fill verification</h2><div class="note">Only approved factual answers are corrected. Unapproved questions and attestations require human review.</div><table><thead><tr><th>Field</th><th>Check</th><th>Required</th></tr></thead><tbody>{reports or '<tr><td colspan="3">No form checks in this report.</td></tr>'}</tbody></table></section><footer>Submission requires explicit per-job approval. Uncertain attempts must not be retried. No resume or candidate answer values are included in this report.</footer></main></html>"""
