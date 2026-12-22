import json
import tempfile
import unittest
from pathlib import Path
from job_agent.profile import Candidate, approval_digest, digest


class ProfileApprovalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        pdf = self.root / "resume.pdf"
        pdf.write_bytes(b"%PDF-1.4\nfixture")
        self.path = self.root / "profile.json"
        self.obj = {"fields": {"first name": "Taylor", "last name": "Example",
                              "email": "taylor@example.invalid"},
                    "answers": {}, "resume_file": "resume.pdf",
                    "approved_resume_sha256": digest(pdf.read_bytes())}

    def write(self):
        self.path.write_text(json.dumps(self.obj), encoding="utf-8")

    def test_unapproved_profile_rejected_for_preparation(self):
        self.write()
        with self.assertRaisesRegex(ValueError, "not approved"):
            Candidate.load(self.path, require_approval=True)

    def test_approved_profile_and_resume_validate(self):
        self.obj["profile_approval_sha256"] = approval_digest(self.obj)
        self.write()
        candidate = Candidate.load(self.path, require_approval=True)
        self.assertTrue(candidate.approved_resume().startswith(b"%PDF-"))

    def test_profile_change_requires_reapproval(self):
        self.obj["profile_approval_sha256"] = approval_digest(self.obj)
        self.obj["answers"]["Will you require sponsorship?"] = "Yes"
        self.write()
        with self.assertRaisesRegex(ValueError, "not approved"):
            Candidate.load(self.path, require_approval=True)

    def test_fictional_profile_not_approved_for_live_prepare(self):
        path = Path(__file__).resolve().parents[1] / "examples/profile.example.json"
        with self.assertRaisesRegex(ValueError, "not approved"):
            Candidate.load(path, require_approval=True)


if __name__ == "__main__":
    unittest.main()
