# AI Job Application Agent

A local-first, privacy-conscious Python assistant for healthcare, Medicaid/MMIS, EDS/EDI and business analyst roles. This is **v0.3, review-first**: it discovers jobs, scores fit, verifies auto-filled fields, and tracks submission attempts. By default it never clicks Submit. An experimental opt-in workflow permits exactly one explicitly approved submission on a supported native form; live employer integration is not yet verified.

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

1. Opens the verified official career-page or supported Greenhouse/Lever posting. You manually navigate Apply and handle login or verification. Type PREPARE only after confirming job eligibility, location, sponsorship and allowed automation.
2. Checks the destination against the original company portal. A narrow employer-specific external ATS allowlist includes UHG's linked Taleo host. Other redirects, ambiguous top-level forms, embedded forms, and custom widgets need manual review. A user still must confirm the exact job on every page.
3. Type UPLOAD to permit sending the unchanged approved PDF. It may transmit to the employer immediately. The agent checks original SHA-256 and verifies the selected file locally when possible; it cannot establish server-side acceptance.
4. Wait for resume parsing to finish. The agent compares visible native controls with approved profile fields and shows the before-check. Type FILL to correct known mismatches and independently inspect the page again. Indexed repeat sections such as Employment 1, Employment 2 and Education 1 are mapped conservatively; no positional guessing. Exact approved radio/select choices are supported. Unapproved answers, attestation checkboxes, unknown date precision, ambiguous repeated fields, custom controls and readonly fields stay manual.
5. Each page is reviewed separately. You must manually advance the portal and type NEXT; the agent does not click Next or Submit in default preparation mode. The local audit records checks, field labels, statuses and job key only (no candidate values). Depending on the portal, data may transmit before submission. The agent cannot guarantee server-side accuracy or prevent website-initiated actions. Actual portal end-to-end testing is pending.
6. Record a verified confirmation manually after your own submission or an uncertain agent submission:
```bash
python -m job_agent.cli mark-submitted --key "greenhouse:company:123" --confirmation "actual reference"
```
The tracker refuses another preparation for the same job key or a possible duplicate (matching normalized posting URL or company and requisition ID). Interrupted preparations remain review-required; do not reset or delete tracker data to bypass the duplicate check. Applications made outside the system, aliases and cross-board identifiers still require your own history check.

## Submit a reviewed application (Phase 6, experimental)

This workflow is built and covered by offline tests. The real browser integration and employer-specific application forms are **not yet verified**. Start with a test fixture and verify the actual portal before using this option. Never enable it on a portal that prohibits automated submission.

```bash
python -m job_agent.cli prepare --key "greenhouse:company:123" --profile private/profile.json --enable-submission
```

- Start with the existing PREPARE, UPLOAD and FILL gates. You must manually navigate pages, finish unknown questions or attestations yourself, and confirm that the portal accepted your original resume.
- On the actual final application form, enter `SUBMISSION REVIEW`. The agent refuses known factual mismatches, ambiguous known fields, invalid required controls, ambiguous or non-native submit buttons, GET targets and cross-origin form submission targets. A portal with custom widgets, an unsupported final review page, or a different action layout needs manual handling. Native validation cannot guarantee every custom field or server rule is satisfied.
- Review **all pages**, role eligibility, H-1B sponsorship or transfer, resume acceptance, accurate answers, and your own prior application history. Type the exact `SUBMIT <job key>` phrase only if you authorize that application. The program makes one click; it does not automatically accept legal attestations or retry.
- SQLite commits the attempt lock **before** the click. A timeout, crash, redirect or absent receipt stays `submission attempted: confirmation unknown`. Do not try again; inspect the employer portal or confirmation email. An observed standalone success message on an allowed destination after the form disappears is recorded along with an application/reference number if detectable. This is UI evidence, not independent verification of an employer's database. A user-confirmed actual receipt can later be recorded using `mark-submitted`.
- Check `data/dashboard.html` and the local audit. Confirmation references are private; never publish the data folder. No scheduling or unattended mass-submission feature is enabled.

The simulated browser fixture `examples/submission_form.html` uses fictional data, intercepts every network request and checks the required attestation is not clicked by the agent. The GitHub Actions workflow installs Chromium and tests offline only.

## Interactive CareerFlow dashboard (Phase 7)

Open a private, self-contained snapshot of the current local tracker:

```bash
python -m job_agent.cli dashboard
```

Open `data/dashboard.html` in a browser. Search by company or role, filter by eligibility/status, sort by match score or update date, open job details, copy the preparation command, and export the filtered queue locally. Select Verification to inspect recorded form-check audits. The snapshot includes only profile-integrity counts, not the resume or candidate answer values. Do not publish it or the exported queue.

For live updates, run from the project folder:

```bash
python -m job_agent.cli serve-dashboard
```

Open **http://127.0.0.1:8765** on the same computer. The server binds exclusively to loopback and refreshes tracker data; it does not expose any submission endpoint. It must remain running for local scheduling. Do not port-forward this private server or deploy it publicly.

### Optional daily read-only discovery

Copy `examples/scheduler.example.json` to `private/scheduler.json`. Choose only supported companies whose terms permit automated public page reads and explicitly set `confirm_public_access_allowed` to true. Keep the configuration private. In the live dashboard, select Discovery schedule, choose the time (default 09:00 America/Chicago), enable it and save. Use Run discovery for an approved one-off scan. The scheduler records attempts before reading, bounds each company's requests, merges discovered postings into the existing queue, and never submits applications. No companies are pre-approved and scheduling is off by default. The scheduler runs only while the local server process is active; there is no background cloud deployment. If a scheduled time is missed, enabling/restarting the server later that day permits one scan for that day. Incomplete/blocked scans need manual verification. Do not run separate concurrent discovery processes against the same jobs JSON.

A public, fictional dashboard preview is available in `docs/index.html` (download and open locally); the actual candidate queue must stay in ignored `data/`.

## Files and architecture

- `job_agent/profile.py`: immutable resume checksum, local candidate facts, exact approved answers.
- `job_agent/discovery.py`: public GET-only Greenhouse and Lever job feeds.
- `job_agent/matching.py`: deterministic scoring and optional AI advisory review.
- `job_agent/browser.py`: Playwright form inspection, conservative filling, read-back verification.
- `job_agent/validation.py`: manual review checks, no guessing.
- `job_agent/tracker.py`: SQLite state, cross-source duplicate checks, atomic submission lock.
- `job_agent/submission.py`: opt-in final form validation, single click, conservative receipt detection.
- `job_agent/dashboard.py` and `job_agent/ui/dashboard.html`: portable interactive workspace, safe data embedding, tracker/audit views.
- `job_agent/server.py`: private loopback dashboard API.
- `job_agent/scheduler.py`: approved, read-only local daily discovery.
- `tests/`: offline unit tests and a fictional application browser test.
- `.github/workflows/tests.yml`: offline CI; no real applications or credentials.

Official public feed references: [Greenhouse Job Board API](https://docs.greenhouse.io/job-board), [Lever Postings API](https://github.com/lever/postings-api). Optional AI: [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart).

## Roadmap

- [ ] Verify public job boards for target healthcare employers.
- [ ] Test Greenhouse, Lever and official employer portal forms end-to-end, one employer at a time.
- [x] Implement conservative native-controls mapping, indexed sections, exact-choice radio/select verification, manual navigation and file read-back checks.
- [ ] Add tested per-employer custom-widget mappings and form-specific dates after live portal validation.
- [ ] Implement Workday, Taleo and iCIMS separately with human login/verification support.
- [x] Add interactive dashboard, job search/filtering, verification history, and opt-in local daily discovery.
- [x] Implement experimental approval-gated submission, pre-click attempt lock and confirmation handling.
- [ ] Validate browser integration and real employer portals before operational use.
