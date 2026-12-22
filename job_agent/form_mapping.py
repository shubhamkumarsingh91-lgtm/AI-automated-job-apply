"""Conservative, deterministic semantics for repeating employment/education fields."""
import re
from .profile import label_key

_EMPLOYMENT = {
    "company":"employer", "company name":"employer", "employer":"employer",
    "employer name":"employer", "organization":"employer",
    "job title":"job title", "title":"job title", "position":"job title",
    "start date":"start date", "from":"start date", "end date":"end date",
    "to":"end date", "location":"job location", "client":"client", "project":"project"
}
_EDUCATION = {
    "school":"university","school name":"university","institution":"university",
    "university":"university","university name":"university","degree":"degree",
    "field of study":"field of study","major":"field of study","gpa":"gpa",
    "start date":"education start date","from":"education start date",
    "end date":"education end date","to":"education end date"
}

def contextual_label(label, section=""):
    """Only explicitly numbered sections get an index. Never infer DOM order."""
    k=label_key(label)
    section=label_key(section)
    m=re.fullmatch(r"(employment|work experience|professional experience|education|academic history)(?:\s+|\s*#\s*)([1-9]\d*)",section)
    if not m:
        if re.match(r"^(employment|work experience|professional experience|education|academic history)(?:\b|$)", section):
            return f"unindexed section: {k}"
        return k
    fields=_EDUCATION if m[1] in {"education","academic history"} else _EMPLOYMENT
    if k in fields:
        return f"{fields[k]} {m[2]}"
    if k in {f"{value} {m[2]}" for value in fields.values()}:
        return k
    return f"unmapped section: {k}"
