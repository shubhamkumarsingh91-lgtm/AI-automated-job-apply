import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from job_agent.matching import Job
from job_agent.tracker import Tracker
from job_agent.profile import Candidate,digest
from job_agent.submission import confirmation_evidence, execute_submission, submit_button, inspect_ready

ROOT=Path(__file__).resolve().parent.parent

class SubmissionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.job=Job("greenhouse","Fictional","1","Analyst","US","", "https://job-boards.greenhouse.io/fictional/jobs/1")
        self.tracker=Tracker(self.path/"jobs.sqlite")
        self.tracker.add(self.job,90,"match")
        self.tracker.claim(self.job.key)
        self.addCleanup(self.tracker.db.close)
        pdf=self.path/"resume.pdf";pdf.write_bytes(b"%PDF-1.4\nfictional")
        self.candidate=Candidate({"first name":"Taylor","last name":"Example","email":"taylor@example.invalid"},{},pdf,digest(pdf.read_bytes()))
    def test_receipt_strict(self):
        self.assertEqual(confirmation_evidence(["Your application has been submitted.","Confirmation number: DEMO-1001"]),"Portal receipt: DEMO-1001")
        self.assertIsNone(confirmation_evidence(["Submit application","Thank you for your interest","Confirmation number: DEMO-1001"]))
        self.assertIsNone(confirmation_evidence(["Your application has been submitted but failed validation."]))
        self.assertIn("unavailable",confirmation_evidence(["Thank you for applying","Reference number: ABCD","Reference number: ZXCV"]))
    def test_atomic_lock_survives_reopen(self):
        self.tracker.begin_submission(self.job.key)
        self.tracker.review(self.job.key)
        other=Tracker(self.path/"jobs.sqlite");self.addCleanup(other.db.close)
        with self.assertRaises(ValueError): other.begin_submission(self.job.key)
        with self.assertRaises(ValueError): other.claim(self.job.key)
        self.assertIn("confirmation unknown", other.status(self.job.key))
        other.mark_submitted(self.job.key,"verified manual receipt")
        self.assertEqual(self.tracker.status(self.job.key),"submitted (user recorded)")
    def test_duplicate_url_and_requisition(self):
        same_url=dataclasses.replace(self.job,source="career-page",id="alias",url=self.job.url+"?utm_source=example")
        same_requisition=dataclasses.replace(self.job,source="career-page",url=self.job.url+"/alternate")
        for job in (same_url,same_requisition):
            self.tracker.add(job,90,"match")
            with self.assertRaisesRegex(ValueError,"duplicate"): self.tracker.claim(job.key)
    def test_exclusion_blocks_reservation(self):
        self.tracker.add(self.job,90,"excluded")
        with self.assertRaisesRegex(ValueError,"exclusion"): self.tracker.begin_submission(self.job.key)
    def test_click_error_keeps_attempt_locked(self):
        page=Mock();page.url=self.job.url
        scope=Mock();button=Mock();button.click.side_effect=TimeoutError
        with patch("job_agent.submission.inspect_ready"),patch("job_agent.submission.visible_messages",return_value=[]),patch("job_agent.submission.submit_button",return_value=button):
            self.assertIsNone(execute_submission(page,scope,self.candidate,self.tracker,self.job.key,lambda:None,lambda url:True,timeout=0))
            button.click.assert_called_once()
            with self.assertRaises(ValueError):
                execute_submission(page,scope,self.candidate,self.tracker,self.job.key,lambda:None,lambda url:True,timeout=0)
            button.click.assert_called_once()
    def test_no_click_when_readback_fails(self):
        button=Mock()
        with patch("job_agent.submission.inspect_ready",side_effect=ValueError("mismatch")),patch("job_agent.submission.submit_button",return_value=button):
            with self.assertRaises(ValueError):
                execute_submission(Mock(),Mock(),self.candidate,self.tracker,self.job.key,lambda:None,lambda url:True)
        button.click.assert_not_called()
        self.assertEqual(self.tracker.status(self.job.key),"preparing")
    def test_positive_confirmation_locked(self):
        page=Mock();page.url=self.job.url
        scope=Mock();scope.is_visible.return_value=False
        button=Mock()
        with patch("job_agent.submission.inspect_ready"),patch("job_agent.submission.visible_messages",side_effect=[[],["Your application was submitted.","Application ID: DEMO-1001"]]),patch("job_agent.submission.submit_button",return_value=button):
            self.assertEqual(execute_submission(page,scope,self.candidate,self.tracker,self.job.key,lambda:None,lambda url:True),"Portal receipt: DEMO-1001")
        button.click.assert_called_once()
        self.assertEqual(self.tracker.status(self.job.key),"submitted (portal confirmation observed)")
    def test_wrong_action_and_ambiguous_button(self):
        page=Mock();page.url=self.job.url
        scope=Mock();button=Mock()
        button.is_visible.return_value=button.is_enabled.return_value=True
        info={"text":"Submit application","action":"https://evil.invalid/apply","method":"post","target":"","attached":True,"bypass":False}
        button.evaluate.return_value=info
        scope.locator.return_value.element_handles.return_value=[button]
        with self.assertRaises(ValueError): submit_button(scope,page,lambda url:True)
        info["action"]=self.job.url
        scope.locator.return_value.element_handles.return_value=[button,button]
        with self.assertRaises(ValueError): submit_button(scope,page,lambda url:True)
        scope.locator.return_value.element_handles.return_value=[button]
        self.assertIs(submit_button(scope,page,lambda url:True),button)
    def test_browser_fixture(self):
        try:
            from playwright.sync_api import sync_playwright,Error
        except ImportError:
            self.skipTest("Install browser extra")
        fixture=(ROOT/"examples/submission_form.html").read_text()
        with sync_playwright() as p:
            try:
                browser=p.chromium.launch(headless=True)
            except Error as exc:
                if "Executable doesn't exist" in str(exc):
                    self.skipTest("Run playwright install chromium")
                raise
            try:
                ctx=browser.new_context()
                url="https://fictional.invalid/fictional/apply"
                ctx.route("**/*",lambda r:r.fulfill(status=200,content_type="text/html",body=fixture) if r.request.url==url and r.request.method=="GET" else r.abort())
                page=ctx.new_page();page.goto(url)
                scope=page.locator("form")
                allowed=lambda u:u==url
                def guard():
                    if not allowed(page.url): raise ValueError("Unexpected URL")
                # A required attestation must be completed by the human, not the agent.
                with self.assertRaises(ValueError):
                    inspect_ready(scope,self.candidate,guard)
                self.assertFalse(page.locator("input[type=checkbox]").is_checked())
                self.assertEqual(page.evaluate("window.submissionClicks"),0)
                page.locator("input[type=checkbox]").check() # simulated operator
                receipt=execute_submission(page,scope,self.candidate,self.tracker,self.job.key,guard,allowed)
                self.assertEqual(receipt,"Portal receipt: DEMO-1001")
                self.assertEqual(page.evaluate("window.submissionClicks"),1)
            finally:
                browser.close()

if __name__=="__main__":unittest.main()
