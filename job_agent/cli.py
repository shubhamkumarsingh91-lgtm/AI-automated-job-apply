"""CLI orchestrator with opt-in single-application submission."""
import argparse
import json
from pathlib import Path
from .dashboard import dashboard
from .discovery import discover
from .matching import Job, match, ai_review
from .profile import Candidate, digest, approval_digest
from .tracker import Tracker
from .validation import Field, check_fields

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def report(path, rows, checks=(), demo=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dashboard(rows, checks, demo), encoding="utf-8")
    print(f"Dashboard: {path}")

def demo(args):
    root = Path(args.examples)
    prefs = load(root / "preferences.json")
    jobs = [Job(**j) for j in load(root / "demo_jobs.json")]
    candidate = Candidate.load(root / "profile.example.json")
    fields = [
        Field("First name", "text", "Tayler", True),
        Field("Last name", "text", "Example", True),
        Field("Email", "email", "bad@example.invalid", True),
        Field("Employer 1", "text", "Incorrect Employer", True),
        Field("Degree 1", "text", "Master's", True),
        Field("Will you require sponsorship?", "select", "", True),
        Field("I certify that the application is accurate", "checkbox", "", True),
    ]
    def simulated_write(i, value):
        fields[i].value = value
        return fields[i].value
    checks = check_fields(candidate, fields, simulated_write)
    rows = []
    for job in jobs:
        result = match(job, prefs)
        rows.append({"company": job.company, "title": job.title, "score": result["score"],
                     "decision": result["decision"], "status": "review required" if result["decision"] == "review" else "demo match"})
    report(args.output, rows, checks, True)
    print(json.dumps({"mode":"offline simulation", "checks":checks, "submitted":0}, indent=2))

def scan(args):
    prefs, sources = load(args.preferences), load(args.sources)
    tracker = Tracker(Path(args.database))
    jobs = []
    for source in sources:
        if source["board"].startswith("REPLACE_"):
            raise ValueError("Replace example board slugs with verified public employer board slugs")
        try:
            batch = discover(**source)
        except Exception as exc:
            print(f"Feed failed for {source.get('company', 'unknown')}: {type(exc).__name__}: {exc}")
            continue
        for job in batch:
            result = match(job, prefs)
            tracker.add(job, result["score"], result["decision"])
            jobs.append(result)
    # Full job descriptions remain local; no candidate data.
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
    print(f"Discovered {len(jobs)} postings; {sum(j['decision']=='match' for j in jobs)} matched; no applications submitted.")
    report(args.dashboard, tracker.list())

def record_career_jobs(args, jobs):
    prefs = load(args.preferences)
    tracker = Tracker(Path(args.database))
    matches = [match(job, prefs) for job in jobs]
    for result, job in zip(matches,jobs):
        tracker.add(job, result["score"], result["decision"])
    destination=Path(args.output)
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(matches,indent=2),encoding="utf-8")
    print(json.dumps({"found":len(jobs),"excluded":sum(x["decision"]=="excluded" for x in matches),
                      "review":sum(x["decision"]=="review" for x in matches),"submitted":0},indent=2))
    report(args.dashboard,tracker.list())

def career_catalog(args):
    from .career_sites import SITES
    print(json.dumps([{"company":k,"careers_url":v[0],"adapter":"public-html (experimental)" if v[1] else "manual"}
                      for k,v in SITES.items()],indent=2))

def career_scan(args):
    from .career_sites import scan_company
    if not args.confirm_public_access_allowed:
        raise ValueError("Confirm the employer permits automated public-page reading first")
    jobs=scan_company(args.company,load(args.preferences),args.limit)
    if not jobs:
        print("No matching postings found on the scanned listing page. Dynamic pages and other result pages need manual review.")
    record_career_jobs(args,jobs)

def career_import(args):
    from .career_sites import import_postings
    record_career_jobs(args,import_postings(load(args.postings)))

def find_job(path, key):
    matches = [item for item in load(path) if item["key"] == key]
    if len(matches) != 1:
        raise ValueError("Select exactly one discovered job key")
    return Job(**matches[0]["job"]), matches[0]

def prepare(args):
    from .browser import prepare as browser_prepare
    job, row = find_job(args.jobs, args.key)
    if row.get("decision") == "excluded":
        raise ValueError("Explicit job eligibility exclusion; cannot prepare this application")
    candidate = Candidate.load(Path(args.profile), require_approval=True)
    candidate.approved_resume()
    tracker = Tracker(Path(args.database))
    tracker.add(job, row["score"], row["decision"])
    tracker.claim(job.key)
    checks = []
    stages = []
    def emit(stage, values):
        nonlocal checks
        if stage.endswith("final read-back"):
            # Preserve review outcomes across all manually navigated pages.
            checks.extend(values)
        stages.append({"stage":stage,"checks":values})
        print(stage + ": " + json.dumps(values, indent=2))
    try:
        browser_prepare(job, candidate, emit, tracker=tracker, enable_submission=args.enable_submission)
    finally:
        tracker.review(job.key)
        from datetime import datetime, timezone
        audit=Path(args.audit_directory)
        audit.mkdir(parents=True,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        # Use a non-personal key hash, never raw field values, profile or screenshots.
        name=digest(job.key.encode())[:12]+"-"+stamp+".json"
        record={"job_key":job.key,"timestamp":stamp,"mode":"review-gated submission" if args.enable_submission else "manual-review only",
                "final_tracker_status":tracker.status(job.key),"stages":stages}
        path=audit/name
        path.write_text(json.dumps(record,indent=2),encoding="utf-8")
        print(f"Local audit: {path}")
        report(args.dashboard, tracker.list(), checks)

def ai(args):
    job, _ = find_job(args.jobs, args.key)
    print(ai_review(job, load(args.preferences)))

def mark(args):
    tracker = Tracker(Path(args.database))
    tracker.mark_submitted(args.key, args.confirmation)
    report(args.dashboard, tracker.list())

def profile_check(args):
    path = Path(args.profile)
    candidate = Candidate.load(path)
    candidate.approved_resume()
    obj = load(path)
    print(json.dumps({"resume_checksum_valid": True,
                      "profile_approved": obj.get("profile_approval_sha256") == approval_digest(obj),
                      "factual_fields": len(candidate.fields),
                      "screening_answers": len(candidate.answers)}, indent=2))

def profile_approve(args):
    path = Path(args.profile)
    candidate = Candidate.load(path)
    candidate.approved_resume()
    obj = load(path)
    print("Review the exact information below. This prints your private profile only in your local terminal.")
    print(json.dumps({"resume_file": obj["resume_file"], "fields": obj["fields"],
                      "answers": obj["answers"], "review_notes": obj.get("review_notes", [])}, indent=2))
    if input("Type APPROVE to confirm these facts and permitted screening answers: ").strip() != "APPROVE":
        print("No approval recorded")
        return
    obj["profile_approval_sha256"] = approval_digest(obj)
    # Exclusive temporary file + replace; avoid exposing the contents in permissions.
    import os
    import tempfile
    fd, name = tempfile.mkstemp(prefix=".profile-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(obj, out, indent=2)
            out.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    print("Profile approved. Any changes to autofill facts or resume reference require reapproval.")

def snapshot(args):
    from .dashboard import local_state
    from .scheduler import Scheduler
    path=Path(args.output)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(dashboard(state=local_state(schedule=Scheduler().snapshot())),encoding="utf-8")
    print(f"Private interactive dashboard: {path}")

def serve_dashboard(args):
    from .server import serve
    serve(args.port)

def main():
    parser = argparse.ArgumentParser(description="Local job application assistant — explicit per-job submission approval")
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("demo", help="Offline synthetic preview")
    p.add_argument("--examples", default="examples")
    p.add_argument("--output", default="data/demo-dashboard.html")
    p.set_defaults(func=demo)
    p = sub.add_parser("dashboard", help="Create a portable interactive private dashboard snapshot")
    p.add_argument("--output",default="data/dashboard.html")
    p.set_defaults(func=snapshot)
    p = sub.add_parser("serve-dashboard", help="Run the local interactive dashboard and optional discovery scheduler")
    p.add_argument("--port",type=int,default=8765)
    p.set_defaults(func=serve_dashboard)
    p = sub.add_parser("hash-resume", help="Compute PDF SHA-256 for explicit approval")
    p.add_argument("pdf")
    p.set_defaults(func=lambda a: print(digest(Path(a.pdf).read_bytes())))
    p = sub.add_parser("profile-check", help="Validate the local resume checksum and candidate approval without printing personal data")
    p.add_argument("--profile", required=True)
    p.set_defaults(func=profile_check)
    p = sub.add_parser("profile-approve", help="Review and explicitly approve the local candidate profile")
    p.add_argument("--profile", required=True)
    p.set_defaults(func=profile_approve)
    p = sub.add_parser("discover", help="Read public employer ATS feeds; no uploads")
    p.add_argument("--sources", required=True)
    p.add_argument("--preferences", default="examples/preferences.json")
    p.add_argument("--database", default="data/jobs.sqlite")
    p.add_argument("--output", default="data/jobs.json")
    p.add_argument("--dashboard", default="data/dashboard.html")
    p.set_defaults(func=scan)
    p = sub.add_parser("career-catalog",help="List official employer career sites")
    p.set_defaults(func=career_catalog)
    p = sub.add_parser("career-scan",help="Read one official public career listing and bounded job details")
    p.add_argument("--company",required=True)
    p.add_argument("--limit",type=int,default=10)
    p.add_argument("--confirm-public-access-allowed",action="store_true")
    p.set_defaults(func=career_scan)
    q = sub.add_parser("career-import",help="Import operator-verified job records from official employer sites")
    q.add_argument("--postings",required=True)
    q.set_defaults(func=career_import)
    for c in (p,q):
        c.add_argument("--preferences",default="examples/preferences.json")
        c.add_argument("--database",default="data/jobs.sqlite")
        c.add_argument("--output",default="data/jobs.json")
        c.add_argument("--dashboard",default="data/dashboard.html")
    p = sub.add_parser("prepare", help="Open one hosted application and correct approved fields only with local approval")
    p.add_argument("--key", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--enable-submission", action="store_true", help="Allow one explicitly approved final native-form submit attempt; off by default")
    p.add_argument("--audit-directory", default="data/audits")
    p.add_argument("--jobs", default="data/jobs.json")
    p.add_argument("--database", default="data/jobs.sqlite")
    p.add_argument("--dashboard", default="data/dashboard.html")
    p.set_defaults(func=prepare)
    p = sub.add_parser("ai-review", help="Opt-in: send public listing and target preferences to OpenAI for advisory review")
    p.add_argument("--key", required=True)
    p.add_argument("--jobs", default="data/jobs.json")
    p.add_argument("--preferences", default="examples/preferences.json")
    p.set_defaults(func=ai)
    p = sub.add_parser("mark-submitted", help="Record a verified confirmation after manual submission or an uncertain attempt")
    p.add_argument("--key", required=True)
    p.add_argument("--confirmation", required=True)
    p.add_argument("--database", default="data/jobs.sqlite")
    p.add_argument("--dashboard", default="data/dashboard.html")
    p.set_defaults(func=mark)
    args = parser.parse_args()
    try:
        args.func(args)
    except (ValueError, OSError, KeyError, ImportError) as exc:
        parser.exit(1, f"Stopped: {exc}\n")

if __name__ == "__main__":
    main()
