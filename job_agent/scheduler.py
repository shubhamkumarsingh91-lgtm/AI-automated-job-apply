"""Opt-in, read-only local discovery scheduler; no application activity."""
import json
import re
import os
import tempfile
import threading
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from .career_sites import SITES, scan_company
from .matching import match
from .tracker import Tracker
from .dashboard import read_json

DEFAULT={"enabled":False,"time":"09:00","timezone":"America/Chicago","companies":[],"confirm_public_access_allowed":False}

def atomic_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=".jobagent-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:json.dump(value,out,indent=2);out.write("\n")
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def validate_config(value):
    if not isinstance(value,dict):raise ValueError("Invalid schedule configuration")
    cfg={**DEFAULT,**value}
    if not isinstance(cfg["enabled"],bool) or not isinstance(cfg["confirm_public_access_allowed"],bool):
        raise ValueError("Schedule flags must be booleans")
    if not isinstance(cfg["time"],str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",cfg["time"]):
        raise ValueError("Enter a valid 24-hour time")
    ZoneInfo(cfg["timezone"])
    c=cfg["companies"]
    if not isinstance(c,list) or len(c)>8 or any(not isinstance(x,str) or x not in SITES or not SITES[x][1] for x in c):
        raise ValueError("Choose up to eight supported career sources")
    cfg["companies"]=list(dict.fromkeys(c))
    if cfg["enabled"] and (not cfg["confirm_public_access_allowed"] or not c):
        raise ValueError("Confirm automated public access is allowed before enabling")
    return cfg

class Scheduler:
    def __init__(self, config="private/scheduler.json", state="data/scheduler-state.json",
                 database="data/jobs.sqlite",jobs="data/jobs.json",preferences="private/preferences.json"):
        self.config=Path(config);self.state=Path(state);self.database=Path(database);self.jobs=Path(jobs);self.preferences=Path(preferences)
        self.lock=threading.RLock();self.running=False;self.stop=threading.Event()
    def cfg(self):
        return validate_config(read_json(self.config,DEFAULT))
    def snapshot(self):
        with self.lock:
            try:cfg=self.cfg()
            except (ValueError,TypeError,KeyError):
                return {**DEFAULT,"running":False,"result":"Invalid local configuration"}
            log=read_json(self.state,{})
            return {"enabled":cfg["enabled"],"time":cfg["time"],"timezone":cfg["timezone"],
                    "companies":cfg["companies"] if cfg["confirm_public_access_allowed"] else [],
                    "running":self.running,"last_run":log.get("last_run"),"result":log.get("result")}
    def update(self, enabled,time):
        with self.lock:
            cfg=validate_config({**self.cfg(),"enabled":enabled,"time":time})
            atomic_json(self.config,cfg)
    def start(self,scheduled=False):
        with self.lock:
            cfg=self.cfg()
            if self.running:raise ValueError("Discovery already running")
            if not cfg["confirm_public_access_allowed"] or not cfg["companies"]:raise ValueError("No operator-approved public career sources configured")
            now=datetime.now(ZoneInfo(cfg["timezone"]))
            previous=read_json(self.state,{})
            if scheduled and (not cfg["enabled"] or now.strftime("%H:%M")<cfg["time"] or previous.get("day")==now.date().isoformat()):
                return False
            # Record the attempt before network work, so a restart does not automatically retry.
            atomic_json(self.state,{"day":now.date().isoformat(),"last_run":now.isoformat(),"result":"Started; result not yet available"})
            self.running=True
            threading.Thread(target=self._run,args=(cfg,now),daemon=True).start()
            return True
    def _run(self,cfg,now):
        total=0;failed=0;tracker=None
        try:
            prefs=read_json(self.preferences,None)
            if not prefs:raise ValueError("Missing verified private job preferences")
            tracker=Tracker(self.database)
            records={r["key"]:r for r in read_json(self.jobs,[]) if isinstance(r,dict) and "key" in r}
            for company in cfg["companies"]:
                try:
                    for job in scan_company(company,prefs,limit=10):
                        result=match(job,prefs);tracker.add(job,result["score"],result["decision"]);records[job.key]=result;total+=1
                except Exception:
                    failed+=1
            atomic_json(self.jobs,list(records.values()))
            result=f"{total} postings refreshed; {failed} sources need review"
        except Exception:
            result="Discovery stopped; check local configuration"
        finally:
            if tracker:tracker.db.close()
            with self.lock:
                try:atomic_json(self.state,{"day":now.date().isoformat(),"last_run":now.isoformat(),"result":result})
                finally:self.running=False
    def loop(self):
        while not self.stop.is_set():
            try:self.start(scheduled=True)
            except (ValueError,KeyError,TypeError,OSError):pass
            self.stop.wait(30)
