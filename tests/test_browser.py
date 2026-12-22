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
