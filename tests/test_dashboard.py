import json
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from zoneinfo import ZoneInfo
from job_agent.dashboard import dashboard,local_state
from job_agent.scheduler import Scheduler,atomic_json,validate_config
from job_agent.server import build_server
from job_agent.matching import Job
from job_agent.tracker import Tracker

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=Scheduler(self.root/"schedule.json",self.root/"state.json",self.root/"jobs.sqlite",self.root/"jobs.json",self.root/"prefs.json")
        self.job=Job("career-page","Gainwell Technologies","fake-1","Business Analyst","Remote","Medicaid","https://jobs.gainwelltechnologies.com/job/Example/1/")
    def test_private_state_preserves_status_and_excludes_profile_values(self):
        tr=Tracker(self.s.database)
        tr.add(self.job,80,"review");tr.claim(self.job.key);tr.review(self.job.key);tr.db.close()
        atomic_json(self.s.jobs,[{"key":self.job.key,"job":{"location":"Remote"},"flags":["Review sponsorship"]}])
        audit=self.root/"audits";audit.mkdir()
        atomic_json(audit/"a.json",{"job_key":self.job.key,"stages":[{"stage":"before","checks":[{"label":"First name","status":"mismatch","required":True,"value":"SECRET_PERSONAL_VALUE"}]}]})
        data=local_state(self.s.database,self.s.jobs,audit,self.root/"absent.json")
        self.assertEqual(data["rows"][0]["status"],"review required")
        self.assertEqual(data["rows"][0]["flags"],["Review sponsorship"])
        self.assertNotIn("SECRET_PERSONAL_VALUE",json.dumps(data))
        html=dashboard(state=data)
        self.assertIn("Job queue",html);self.assertIn("Verification history",html)
    def test_schedule_requires_permission_and_valid_time(self):
        with self.assertRaises(ValueError):self.s.update(True,"09:00")
        with self.assertRaises(ValueError):validate_config({"time":"25:01"})
        with self.assertRaises(ValueError):self.s.start()
    def test_scheduler_read_only_merge_and_daily_lock(self):
        atomic_json(self.s.config,{"enabled":True,"time":"00:00","companies":["Gainwell Technologies"],"confirm_public_access_allowed":True})
        atomic_json(self.s.preferences,{"roles":["Business Analyst"],"keywords":["Medicaid"],"minimum_score":65})
        existing={"key":"other","job":{"location":"Remote"}}
        atomic_json(self.s.jobs,[existing])
        with patch("job_agent.scheduler.scan_company",return_value=[self.job]):
            self.assertTrue(self.s.start(scheduled=True))
            deadline=time.monotonic()+2
            while self.s.running and time.monotonic()<deadline:time.sleep(.01)
        self.assertFalse(self.s.running)
        self.assertFalse(self.s.start(scheduled=True))
        self.assertEqual(len(json.loads(self.s.jobs.read_text())),2)
        t=Tracker(self.s.database);self.assertEqual(t.list()[0]["status"],"discovered");t.db.close()
    def test_server_loopback_get_and_csrf_rejection(self):
        server,s=build_server(0,self.s,self.root/"profile.json",self.root/"audits")
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        root=f"http://127.0.0.1:{server.server_port}"
        with urlopen(root,timeout=2) as r:
            page=r.read().decode();self.assertIn("CareerFlow",page);self.assertEqual(r.headers["Cache-Control"],"no-store")
        with urlopen(root+"/api/state",timeout=2) as r:self.assertEqual(json.load(r)["rows"],[])
        with self.assertRaises(HTTPError) as e:urlopen(Request(root+"/api/discover",data=b"{}",method="POST"),timeout=2)
        self.assertEqual(e.exception.code,403)
        with self.assertRaises(HTTPError) as e:urlopen(Request(root+"/api/state",headers={"Host":"evil.invalid"}),timeout=2)
        self.assertEqual(e.exception.code,403)
        # The embedded token enables only requests from the loopback dashboard origin.
        payload=json.loads(page.split('<script type="application/json" id="payload">',1)[1].split("</script>",1)[0])
        headers={"Origin":root,"X-Job-Agent-Token":payload["token"],"Content-Type":"application/json"}
        with urlopen(Request(root+"/api/schedule",data=b'{"enabled":false,"time":"08:30"}',headers=headers,method="POST"),timeout=2) as r:
            self.assertTrue(json.load(r)["saved"])
        self.assertEqual(s.cfg()["time"],"08:30")

if __name__=="__main__":unittest.main()
