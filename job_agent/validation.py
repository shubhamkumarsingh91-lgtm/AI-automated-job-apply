"""Compare form data with approved facts; never invent answers."""
from dataclasses import dataclass, asdict
from .profile import expected_answer, normalize

@dataclass
class Field:
    label: str
    kind: str
    value: str
    required: bool = False
    ambiguous: bool = False

@dataclass
class Check:
    label: str
    status: str
    required: bool

def check_fields(candidate, fields, write=None):
    """Optional write(index, approved_value) returns the actual read-back value.
    Reports labels and statuses only, not private candidate values.
    """
    reports = []
    for index, field in enumerate(fields):
        expected = expected_answer(candidate, field.label)
        if field.ambiguous:
            status = "manual review: ambiguous field"
        elif field.kind not in {"text", "email", "tel", "url", "number", "textarea", "date", "select"}:
            status = "manual review: unsupported control"
        elif expected is None:
            status = "manual review: unapproved answer"
        elif normalize(field.value) == normalize(expected):
            status = "verified"
        elif write is None:
            status = "mismatch" if field.value else "missing"
        else:
            try:
                actual = write(index, expected)
                status = "corrected" if normalize(actual) == normalize(expected) else "manual review: read-back mismatch"
            except Exception:
                status = "manual review: fill failed"
        reports.append(Check(field.label, status, field.required))
    return [asdict(report) for report in reports]
