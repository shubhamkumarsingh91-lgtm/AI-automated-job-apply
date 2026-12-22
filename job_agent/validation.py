"""Compare form data with approved facts; never invent or coerce answers."""
from dataclasses import dataclass, asdict
import re
from .profile import expected_answer, normalize

@dataclass
class Field:
    label: str
    kind: str
    value: str
    required: bool = False
    ambiguous: bool = False
    options: tuple[str,...] = ()

@dataclass
class Check:
    label: str
    status: str
    required: bool

def values_match(kind, a, b):
    if kind=="tel":
        # Ignore presentation punctuation, not country codes or extensions.
        if re.fullmatch(r"[+\d().\s-]+",a) and re.fullmatch(r"[+\d().\s-]+",b):
            return re.sub(r"\D","",a)==re.sub(r"\D","",b)
    return normalize(a)==normalize(b)

def supported_value(field, expected):
    if field.kind in {"select","radio"} and field.options:
        return sum(normalize(o)==normalize(expected) for o in field.options)==1
    if field.kind=="number":
        return bool(re.fullmatch(r"-?\d+(?:\.\d+)?",expected))
    if field.kind=="month":
        return bool(re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])",expected))
    if field.kind=="date":
        # No guessing a day when the resume supplied only a month.
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}",expected))
    return True

def check_fields(candidate, fields, write=None):
    """Optional write(index, approved_value) returns the actual read-back value.
    Reports labels and statuses only, not private candidate values.
    """
    reports=[]
    for index,field in enumerate(fields):
        expected=expected_answer(candidate,field.label)
        if field.ambiguous:
            status="manual review: ambiguous field"
        elif field.kind not in {"text","email","tel","url","number","textarea","date","month","select","radio"}:
            status="manual review: unsupported control"
        elif expected is None:
            status="manual review: unapproved answer"
        elif not supported_value(field,expected):
            status="manual review: incompatible option or format"
        elif values_match(field.kind,field.value,expected):
            status="verified"
        elif write is None:
            status="mismatch" if field.value else "missing"
        else:
            try:
                actual=write(index,expected)
                status="corrected" if values_match(field.kind,actual,expected) else "manual review: read-back mismatch"
            except Exception:
                status="manual review: fill failed"
        reports.append(Check(field.label,status,field.required))
    return [asdict(report) for report in reports]

def summarize(report):
    summary={"verified":0,"corrected":0,"manual_review":0,"unresolved_required":0}
    for row in report:
        status=row["status"]
        if status in ("verified","corrected"):
            summary[status]+=1
        else:
            summary["manual_review"]+=1
            summary["unresolved_required"]+=bool(row["required"])
    return summary
