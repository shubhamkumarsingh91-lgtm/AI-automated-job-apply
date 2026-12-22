import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from job_agent.profile import Candidate, digest, expected_answer
from job_agent.validation import Field, check_fields
from job_agent.discovery import feed_url, parse_feed, supported_url
from job_agent.matching import Job, match
from job_agent.tracker import Tracker
from job_agent.dashboard import dashboard

ROOT = Path(__file__).resolve().parent.parent
PREFS = json.loads((ROOT / "examples/preferences.json").read_text())

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        resume = self.path / "resume.pdf"
        resume.write_bytes(b"%PDF-1.4\nfixture")
        self.candidate = Candidate({"first name":"Taylor","last name":"Example","email":"taylor@example.invalid"},
                                   {"will you require sponsorship?":"Yes","i certify the facts":"Yes"}, resume, digest(resume.read_bytes()))
        self.job = Job("greenhouse", "Fictional", "1", "Senior Business Analyst", "US", "Medicaid MMIS claims SQL EDI healthcare", "https://job-boards.greenhouse.io/fictional/jobs/1")

    def test_original_resume_unchanged(self):
        original = self.candidate.approved_resume()
        self.assertEqual(original, self.candidate.resume.read_bytes())
        self.candidate.resume.write_bytes(original + b"modified")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.candidate.approved_resume()

    def test_exact_approved_screening_not_invented(self):
        self.assertEqual(expected_answer(self.candidate,"Will you require sponsorship?"),"Yes")
        self.assertIsNone(expected_answer(self.candidate,"Are you a citizen?"))
        self.assertIsNone(expected_answer(self.candidate,"I certify the facts"))

    def test_verification_and_correction(self):
        fields=[Field("First name","text","Tayler",True), Field("Last name","text","Example",True),
                Field("Email","email","",True), Field("Years of experience","text","",True)]
        writes=[]
        def writer(index,value):
            writes.append((index,value))
            return value
        reports=check_fields(self.candidate,fields,writer)
        self.assertEqual([r["status"] for r in reports],["corrected","verified","corrected","manual review: unapproved answer"])
        self.assertEqual(writes,[(0,"Taylor"),(2,"taylor@example.invalid")])
        self.assertNotIn("taylor@example.invalid",json.dumps(reports))

    def test_ambiguous_and_failed_write(self):
        fields=[Field("First name","text","Bad",True,True),Field("Last name","text","Bad",True)]
        reports=check_fields(self.candidate,fields,lambda i,v:"Bad")
        self.assertEqual(reports[0]["status"],"manual review: ambiguous field")
        self.assertEqual(reports[1]["status"],"manual review: read-back mismatch")

    def test_no_write_in_dry_run(self):
        fields=[Field("First name","text","Bad",True),Field("Email","email","",True)]
        self.assertEqual([x["status"] for x in check_fields(self.candidate,fields)],["mismatch","missing"])

    def test_match_flags(self):
        self.assertEqual(match(self.job,PREFS)["decision"],"match")
        excluded=dataclasses.replace(self.job,description=self.job.description+" no sponsorship")
        self.assertEqual(match(excluded,PREFS)["decision"],"review")
        other=dataclasses.replace(self.job,title="Chef")
        self.assertEqual(match(other,PREFS)["decision"],"review")

    def test_feed_adapters(self):
        gh=parse_feed("greenhouse", "X", {"jobs":[{"id":123,"title":"BA","content":"&lt;p&gt;SQL&lt;/p&gt;","location":{"name":"US"},"absolute_url":self.job.url}]})
        self.assertEqual(gh[0].description,"SQL")
        lv=parse_feed("lever","Y",[{"id":"a","text":"BA","categories":{"location":"US"},"descriptionPlain":"EDI","applyUrl":"https://jobs.lever.co/y/a/apply"}])
        self.assertEqual(lv[0].description,"EDI")
        self.assertTrue(supported_url(lv[0].url,"lever"))
        self.assertFalse(supported_url("https://jobs.lever.co.evil.invalid/x"))
        with self.assertRaises(ValueError): feed_url("lever","../bad")

    def test_tracker_duplicate_and_manual_confirmation(self):
        t=Tracker(self.path / "jobs.sqlite")
        t.add(self.job,90,"match")
        t.add(self.job,95,"match")
        self.assertEqual(len(t.list()),1)
        t.claim(self.job.key)
        with self.assertRaises(ValueError): t.claim(self.job.key)
        t.review(self.job.key)
        with self.assertRaises(ValueError): t.mark_submitted(self.job.key,"")
        t.mark_submitted(self.job.key,"manual receipt")
        t.add(self.job,99,"match")
        self.assertEqual(t.list()[0]["status"],"submitted (user recorded)")

    def test_dashboard_escapes_untrusted_posting(self):
        markup=dashboard([{"company":"<script>evil</script>","title":"BA","status":"discovered","score":90,"decision":"match"}])
        self.assertIn(r"\u003cscript\u003eevil",markup)
        self.assertNotIn("<script>evil",markup)

if __name__=="__main__":
    unittest.main()
