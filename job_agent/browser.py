"""Headed, human-gated form preparation. Deliberately contains no submit action."""
from collections import Counter
from .discovery import supported_url
from .profile import normalize
from .validation import Field, check_fields

def inspect_form(form):
    # Exact input accessibility labels, only visible, editable controls.
    handles = form.locator("input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]), textarea, select").all()
    controls, fields = [], []
    for node in handles:
        if not node.is_visible() or not node.is_enabled():
            continue
        info = node.evaluate("""e => ({
          label: (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') || '').split(/\\s+/).map(x=>document.getElementById(x)?.textContent||'').join(' ').trim() || Array.from(e.labels || []).map(l=>l.textContent).join(' ').trim()),
          kind: e.tagName === 'SELECT' ? 'select' : e.tagName === 'TEXTAREA' ? 'textarea' : e.type,
          value: e.tagName === 'SELECT' ? (e.selectedOptions[0]?.textContent || '') : e.value,
          required: e.required || e.getAttribute('aria-required') === 'true',
          readonly: e.readOnly || false
        })""")
        if info["kind"] == "file":
            continue
        fields.append(Field(info["label"] or "(unlabelled field)", info["kind"], info["value"], info["required"], info["readonly"]))
        controls.append(node)
    counts = Counter(normalize(f.label) for f in fields)
    for f in fields:
        f.ambiguous = f.ambiguous or counts[normalize(f.label)] > 1
    return controls, fields

def reconcile(form, candidate, correct=True):
    nodes, fields = inspect_form(form)
    def write(i, value):
        target = nodes[i]
        if fields[i].kind == "select":
            target.select_option(label=value, timeout=2500)
            return target.evaluate("e => e.selectedOptions[0]?.textContent || ''")
        target.fill(value, timeout=2500)
        return target.input_value(timeout=2500)
    return check_fields(candidate, fields, write if correct else None)

def prepare(job, candidate, emit):
    if not supported_url(job.url, job.source):
        raise ValueError("Unsupported hosted portal; use a verified Greenhouse/Lever application URL")
    from playwright.sync_api import sync_playwright
    original = candidate.approved_resume()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        try:
            page = browser.new_page()
            page.goto(job.url, wait_until="domcontentloaded", timeout=30000)
            if not supported_url(page.url, job.source):
                raise ValueError("Unexpected destination after redirect")
            print("Open the actual application form manually if needed. If login, verification, or CAPTCHA is required, stop.")
            input("Confirm the visible posting and portal permit automation; press Enter to inspect, or Ctrl+C to stop: ")
            if not supported_url(page.url, job.source):
                raise ValueError("Unexpected destination")
            # Refuse ambiguous forms and any cross-origin iframe.
            forms = page.locator("form").filter(has=page.locator("input[type=file]"))
            if forms.count() != 1:
                raise ValueError("No unique top-level application form with file input; manual review needed")
            form = forms.first
            files = form.locator("input[type=file]")
            candidates = []
            for item in files.all():
                name = item.evaluate("""e => (e.id + ' ' + e.name + ' ' + (e.getAttribute('aria-label') || '') + ' ' + Array.from(e.labels || []).map(l=>l.textContent).join(' ')).toLowerCase()""")
                if "resume" in name or "résumé" in name:
                    candidates.append(item)
            if len(candidates) != 1:
                raise ValueError("Could not uniquely identify the resume upload; manual review needed")
            input("Uploading may transmit your original PDF to this employer now. Press Enter to authorize or Ctrl+C to stop: ")
            if not supported_url(page.url, job.source) or candidate.approved_resume() != original:
                raise ValueError("URL or approved resume changed")
            candidates[0].set_input_files({"name": candidate.resume.name, "mimeType": "application/pdf", "buffer": original})
            input("Wait until any resume auto-fill finishes. Press Enter to compare and correct approved fields: ")
            if not supported_url(page.url, job.source):
                raise ValueError("Unexpected destination after upload")
            first_report = reconcile(form, candidate, correct=False)
            emit("before correction", first_report)
            emit("correction attempt", reconcile(form, candidate))
            emit("final read-back", reconcile(form, candidate, correct=False))
            print("Manual review required. Inspect all employment/education, custom questions, file name, and required fields.")
            print("Agent never clicks Submit. If you choose to submit manually, retain a confirmation reference.")
            input("Press Enter to close the browser when finished: ")
        finally:
            browser.close()
