# AI Job Application Agent

A local-first, privacy-conscious Python assistant for healthcare, Medicaid/MMIS, EDS/EDI and business analyst roles. This is **v0.1, review-first**: it discovers jobs, scores fit, verifies auto-filled fields, and tracks attempts. It never submits an application automatically and has no live submission endpoint.

## Quick demo (no account, no API fee, no resume needed)

Install Python 3.10+ and open a terminal in this project.

```bash
python -m job_agent.cli demo
```

Open `data/demo-dashboard.html` in your browser. All three employers and all candidate details in the demo are fictional. The demo simulates erroneous resume parsing, verifies five factual fields, corrects three, and flags sponsorship and certification for human review. No browser or website is contacted.

## Local setup

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell instead:
# .venv\Scripts\Activate.ps1
python -m pip install -e ".[browser]"
python -m playwright install chromium
python -m unittest discover -s tests -v
```

The browser integration requires a normal local desktop/browser. Do not run it in headless CI against real employer sites. Public feeds and actual company form layouts have not yet been validated end-to-end.

## Your verified candidate profile

1. Create a **private/** folder (ignored by Git), copy `examples/profile.example.json` to `private/profile.json`, and put your ORIGINAL approved PDF in that folder. Never store the actual PDF, credentials or profile in GitHub.
2. Replace all fake example details with accurate, explicitly approved data. Only approved answers keyed to the exact question text are permitted. Do not guess employment dates, education, US work authorization, sponsorship, salary, relocation or skill years. Remove unused fields.
3. Run `python -m job_agent.cli hash-resume private/resume.pdf`. Review the actual original PDF and paste the output into `approved_resume_sha256`. Update `resume_file` if the original filename differs. The upload is refused if the PDF changes. The agent uploads exact original bytes; never edits or generates a PDF.
4. Keep your profile local. Never add passwords, identity numbers, financial information, or medical data.
5. Validate the resume checksum with `python -m job_agent.cli profile-check --profile private/profile.json`.
6. Review and explicitly approve the profile locally: `python -m job_agent.cli profile-approve --profile private/profile.json`. The command requires typing APPROVE. Changing any approved field, screening answer, or resume reference invalidates the approval; preparation will stop until you reapprove. This is a local integrity check, not an identity verification service or a digital signature. Fictional demo fixtures are not approved for live preparation.

## Discover real jobs (read-only)

Copy `examples/sources.example.json` to `private/sources.json` and replace its placeholders with real employer names and **verified official Greenhouse or Lever board slugs** from their career sites. Do not guess company slugs. Only US healthcare-related roles are intended; verify each location and work authorization before preparing.

```bash
python -m job_agent.cli discover --sources private/sources.json
```

See `data/jobs.json` for keys, URLs, roles, matching evidence and flags. `data/dashboard.html` tracks the pipeline. Matching is a transparent keyword heuristic, not a probability of hiring or an authoritative eligibility determination. Sponsorship exclusion phrases are review flags, not an exhaustive eligibility check. Unknown geography, employer-specific restrictions and experience requirements must be assessed manually.

### Official healthcare employer career sites (Phase 3)

Run `python -m job_agent.cli career-catalog` for official portals in the registry. For one site's first listing page, after confirming that employer permits automated public-page reading, run:

```bash
python -m job_agent.cli career-scan --company "Gainwell Technologies" --confirm-public-access-allowed --preferences examples/preferences.json
```

The experimental adapter checks robots policies, uses bounded GET requests, refuses redirects, limits detail requests, and extracts JobPosting JSON-LD where available. It stops for access errors and does not bypass authentication, verification or anti-bot blocks. Dynamic pages, page redesigns, closed postings and missing structured details need manual verification. Listing pages are not a comprehensive inventory, and employers have not yet been integration-tested against this local scanner. Maximus is manual only in this version.

You can import public job records verified through company career websites without scraping:

```bash
python -m job_agent.cli career-import --postings private/public_postings.json --preferences private/preferences.json
```

The input is a JSON array of records with company (exact catalog name), official job detail URL, title, location, description (paraphrased factual summary), and optional stable ID. The command checks company/host/path, deduplicates and applies candidate preferences. Keep preferences and any candidate-specific results local. When preferences contain `"work_arrangements":["remote","hybrid"]` and `"requires_sponsorship":true`, uncertain location or visa requirements require review, and explicit no-sponsorship restrictions are excluded. Absence of a restriction is not confirmation of sponsorship. This is a conservative heuristic, not a legal or hiring eligibility decision. Posting links are discovery-only; additional portal-specific application adapters are required.

### Optional AI job-fit review

If desired, use a paid API key with an OpenAI model ID you have access to. This is independent of your ChatGPT subscription. The API is **not required** for matching or the application checker.

```bash
python -m pip install -e ".[ai]"
# Export OPENAI_API_KEY securely in your local terminal (never commit it).
# Export OPENAI_MODEL to a model identifier available in your API account.
python -m job_agent.cli ai-review --key "greenhouse:company:123"
```

This is opt-in: it sends only the public job title, location and description plus role/keyword criteria, not your resume, name, contact information, or profile. The model provides advisory feedback only; it cannot issue browser commands or invent screening answers.

## Prepare one application (manual gates)

Only use automation where allowed by the employer and portal. Verify the match, location, requirements and work authorization first. Never bypass CAPTCHA, access controls, MFA or bot restrictions.

```bash
python -m job_agent.cli prepare --key "greenhouse:company:123" --profile private/profile.json
```

1. Opens one supported hosted job link, waits for you to confirm the posting and actual form.
2. Stops if the top-level form or resume field is ambiguous. It does not handle logins or separate external/embedded forms.
3. Explicitly asks before uploading the unchanged PDF (an upload can transmit information to the employer before final submission).
4. Waits for you to confirm resume auto-fill finished. Reads visible native controls, compares exact known fields, corrects mismatches, and reads them again. Unknown, repeated, unsupported, readonly and sensitive/attestation fields are always manual review. Employment and education fields with ambiguous or changing labels need manual attention. Custom dropdowns, multi-page applications, and server-side validation are not supported yet.
5. No submit click or form-submit method exists. You can choose to submit yourself after reviewing. The agent cannot guarantee employer server-side accuracy or prevent a site's own automatic actions.
6. Record confirmation manually only after submission:
```bash
python -m job_agent.cli mark-submitted --key "greenhouse:company:123" --confirmation "actual reference"
```
The tracker refuses another prepare for that job key. Interrupted preparations remain review-required; review locally before resetting database state. The tracker cannot identify applications you made outside this system or overlapping job IDs across different boards.

## Files and architecture

- `job_agent/profile.py`: immutable resume checksum, local candidate facts, exact approved answers.
- `job_agent/discovery.py`: public GET-only Greenhouse and Lever job feeds.
- `job_agent/matching.py`: deterministic scoring and optional AI advisory review.
- `job_agent/browser.py`: Playwright form inspection, conservative filling, read-back verification.
- `job_agent/validation.py`: manual review checks, no guessing.
- `job_agent/tracker.py`: SQLite state and duplicate protection.
- `job_agent/dashboard.py`: local static HTML pipeline/report.
- `tests/`: offline unit tests and a fictional application browser test.
- `.github/workflows/tests.yml`: offline CI; no real applications or credentials.

Official public feed references: [Greenhouse Job Board API](https://docs.greenhouse.io/job-board), [Lever Postings API](https://github.com/lever/postings-api). Optional AI: [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart).

## Roadmap

- [ ] Verify public job boards for target healthcare employers.
- [ ] Test Greenhouse and Lever portal forms, one employer at a time.
- [ ] Add explicit per-employer mappings for employment/education dates and multi-page verification.
- [ ] Implement Workday, Taleo and iCIMS separately with human login/verification support.
- [ ] Add a richer interactive dashboard and local scheduler.
- [ ] Add permitted, explicit approval-gated submission only after real form validation, including confirmation handling and robust eligibility controls.
