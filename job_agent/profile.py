"""An immutable, user-approved profile and original resume."""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

def approval_digest(obj: dict) -> str:
    """Seal only the candidate data that may be used for application autofill."""
    payload = {key: obj[key] for key in ("fields", "answers", "resume_file", "approved_resume_sha256")}
    return digest(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

def normalize(value):
    return " ".join(str(value).casefold().split())

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

@dataclass(frozen=True)
class Candidate:
    fields: dict[str, str]
    answers: dict[str, str]
    resume: Path
    expected_sha256: str

    @classmethod
    def load(cls, path: Path, *, require_approval: bool = False):
        obj = json.loads(path.read_text(encoding="utf-8"))
        for section in ("fields", "answers"):
            if not isinstance(obj.get(section), dict) or not all(
                isinstance(k, str) and isinstance(v, str) and k.strip()
                for k, v in obj[section].items()
            ):
                raise ValueError(f"{section} must map exact field names to approved strings")
        fields = {normalize(k): v.strip() for k, v in obj["fields"].items()}
        answers = {normalize(k): v.strip() for k, v in obj["answers"].items()}
        if any(not fields.get(k) for k in ("first name", "last name", "email")):
            raise ValueError("first name, last name and email are required in fields")
        if len(fields) != len(obj["fields"]) or len(answers) != len(obj["answers"]):
            raise ValueError("Duplicate field labels after normalization")
        if set(fields) & set(answers):
            raise ValueError("Field and screening answer names must not overlap")
        if require_approval and obj.get("profile_approval_sha256") != approval_digest(obj):
            raise ValueError("Candidate profile is not approved or was changed. Review it and run profile-approve before preparing an application.")
        file = (path.parent / obj["resume_file"]).resolve()
        return cls(fields, answers, file, obj["approved_resume_sha256"].lower())

    def approved_resume(self) -> bytes:
        if self.resume.suffix.lower() != ".pdf":
            raise ValueError("Only the original approved PDF resume is supported")
        data = self.resume.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise ValueError("Resume is not a PDF")
        if digest(data) != self.expected_sha256:
            raise ValueError("Resume differs from your approved SHA-256; no upload performed")
        return data

ALIASES = {
    "first name": "first name", "given name": "first name",
    "last name": "last name", "surname": "last name", "family name": "last name",
    "email": "email", "email address": "email", "e-mail": "email",
    "phone": "phone", "phone number": "phone", "mobile phone": "phone",
    "linkedin": "linkedin", "linkedin profile": "linkedin",
    "linkedin profile url": "linkedin", "linkedin url": "linkedin",
    "full name": "full name", "name": "full name",
}

BLOCKED_LABELS = ("signature", "certify", "certification", "consent", "agree",
                  "privacy", "social security", "ssn", "passport", "driver's license",
                  "race", "ethnicity", "disability", "veteran", "gender", "date of birth",
                  "password", "captcha", "terms", "authorize background", "acknowledge")

def label_key(label: str) -> str:
    return normalize(label.strip().strip("*").strip())

def expected_answer(candidate: Candidate, label: str):
    key = label_key(label)
    if not key or any(word in key for word in BLOCKED_LABELS):
        return None
    canonical = ALIASES.get(key, key)
    if canonical == "full name":
        return f"{candidate.fields['first name']} {candidate.fields['last name']}"
    return candidate.fields.get(canonical) or candidate.answers.get(key)
