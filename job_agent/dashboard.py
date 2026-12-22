"""Self-contained interactive HTML dashboard; no CDN, no external scripts."""
import json
from pathlib import Path
from datetime import datetime, timezone
from .profile import Candidate
from .tracker import Tracker

TEMPLATE=Path(__file__).parent/"ui/dashboard.html"

def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,ValueError):
        return default

def local_state(database="data/jobs.sqlite",jobs="data/jobs.json",audits="data/audits",profile="private/profile.json",schedule=None):
    tracker=Tracker(Path(database))
    try:
        rows=tracker.list()
    finally:
        tracker.db.close()
    matches={i["key"]:i for i in read_json(jobs,[]) if isinstance(i,dict) and "key" in i}
    for row in rows:
        item=matches.get(row["key"],{})
        row.update(location=item.get("job",{}).get("location",""),flags=item.get("flags",[]),
                   keywords=item.get("keywords",[]),roles=item.get("roles",[]))
    history=[]
    for path in sorted(Path(audits).glob("*.json"),key=lambda x:x.stat().st_mtime,reverse=True)[:100]:
        item=read_json(path,{})
        if not isinstance(item,dict) or not isinstance(item.get("stages"),list):
            continue
        # Only approved, non-value audit fields are exported.
        stages=[]
        for stage in item["stages"]:
            if isinstance(stage,dict) and isinstance(stage.get("checks"),list):
                stages.append({"stage":str(stage.get("stage","Review")),"checks":[
                    {k:c[k] for k in ("label","status","required") if k in c}
                    for c in stage["checks"] if isinstance(c,dict)]})
        history.append({"job_key":item.get("job_key"),"timestamp":item.get("timestamp"),"stages":stages,"status":item.get("final_tracker_status","review required")})
    identity={"approved":False,"resume_valid":False,"facts":0,"answers":0}
    try:
        c=Candidate.load(Path(profile),require_approval=True)
        c.approved_resume()
        identity={"approved":True,"resume_valid":True,"facts":len(c.fields),"answers":len(c.answers)}
    except (ValueError,OSError,KeyError,TypeError):
        pass
    return {"rows":rows,"checks":[],"history":history,"profile":identity,"schedule":schedule or {},
            "generated":datetime.now(timezone.utc).isoformat(),"demo":False}

def dashboard(rows=(),checks=(),demo=False,*,state=None,live=False,token=""):
    payload=state or {"rows":list(rows),"checks":list(checks),"history":[],"profile":{},"schedule":{},"demo":demo,
                      "generated":datetime.now(timezone.utc).isoformat()}
    # JSON data is escaped for the script element, not evaluated as JavaScript.
    safe=json.dumps({**payload,"live":live,"token":token},ensure_ascii=True).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    return TEMPLATE.read_text(encoding="utf-8").replace("%%DASHBOARD_PAYLOAD%%",safe,1)
