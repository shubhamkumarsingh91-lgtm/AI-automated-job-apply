"""Local synthetic form integration test. Skips if Chromium isn't installed."""
import unittest
from pathlib import Path
from job_agent.profile import Candidate
from job_agent.browser import reconcile

ROOT = Path(__file__).resolve().parent.parent

class BrowserTests(unittest.TestCase):
    def test_form_correction_never_submits(self):
        try:
            from playwright.sync_api import sync_playwright, Error
        except ImportError:
            self.skipTest("Install the browser extra")
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Error as exc:
                if "Executable doesn't exist" in str(exc):
                    self.skipTest("Run playwright install chromium")
                raise
            try:
                page = browser.new_page()
                page.on("request", lambda req: None)
                page.set_content((ROOT / "examples/demo_form.html").read_text())
                profile = Candidate.load(ROOT / "examples/profile.example.json")
                before = reconcile(page.locator("form"), profile, correct=False)
                self.assertEqual(before[0]["status"], "mismatch")
                after = reconcile(page.locator("form"), profile)
                self.assertEqual(page.locator("#first").input_value(), "Taylor")
                self.assertEqual(page.locator("#employer").input_value(), "Example Health")
                self.assertEqual(page.locator("#sponsor").input_value(), "")
                self.assertFalse(page.locator("#certify").is_checked())
                self.assertEqual(page.locator("#submitted").inner_text(), "NOT SUBMITTED")
                self.assertEqual(after[0]["status"], "corrected")
            finally:
                browser.close()

    def test_upload_unchanged_pdf_verify_repeated_sections_and_radio(self):
        import tempfile
        from job_agent.profile import digest
        from job_agent.browser import upload_original, choose_scope
        try:
            from playwright.sync_api import sync_playwright, Error
        except ImportError:
            self.skipTest("Install the browser extra")
        with tempfile.TemporaryDirectory() as tmp:
            pdf=Path(tmp)/"resume.pdf"
            original=b"%PDF-1.4\nfictional resume fixture\n"
            pdf.write_bytes(original)
            candidate=Candidate({"first name":"Taylor","last name":"Example","email":"taylor@example.invalid",
                     "employer 1":"Example Health","employer 2":"Example Software","job title 1":"Business Analyst",
                     "job title 2":"Analyst","start date 1":"2024-08","university 1":"Example University","degree 1":"Master's"},
                     {"will you require sponsorship?":"Yes"},pdf,digest(original))
            with sync_playwright() as p:
                try:
                    browser=p.chromium.launch(headless=True)
                except Error as exc:
                    if "Executable doesn't exist" in str(exc):
                        self.skipTest("Run playwright install chromium")
                    raise
                try:
                    ctx=browser.new_context()
                    ctx.route("**/*",lambda route:route.abort())
                    page=ctx.new_page()
                    page.set_content((ROOT/"examples/parsed_resume_form.html").read_text())
                    scope=choose_scope(page,candidate)
                    receipt=upload_original(scope,candidate)
                    self.assertIn("original PDF selected",receipt)
                    self.assertEqual(page.locator("#parse-status").inner_text(),"Parsed")
                    before=reconcile(scope,candidate,correct=False)
                    self.assertTrue(any(r["status"]=="mismatch" for r in before))
                    reconcile(scope,candidate,correct=True)
                    final=reconcile(scope,candidate,correct=False)
                    self.assertEqual(page.locator("#company1").input_value(),"Example Health")
                    self.assertEqual(page.locator("#company2").input_value(),"Example Software")
                    self.assertEqual(page.locator("#start1").input_value(),"2024-08")
                    self.assertTrue(page.locator('input[value=yes]').is_checked())
                    self.assertFalse(page.locator("#attestation").is_checked())
                    self.assertEqual(page.locator("#date").input_value(),"")
                    self.assertEqual(page.locator("#submitted").inner_text(),"NOT SUBMITTED")
                    self.assertEqual(pdf.read_bytes(),original)
                    self.assertTrue(any(r["status"]=="manual review: unapproved answer" for r in final))
                finally:
                    browser.close()
