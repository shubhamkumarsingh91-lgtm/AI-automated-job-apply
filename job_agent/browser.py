"""Headed, human-gated application preparation and opt-in submission.

Use only on portals that permit automation. Login, CAPTCHA, custom widgets,
attestations and navigation remain manual. Final submission requires explicit opt-in and approval.
"""
from collections import Counter
from dataclasses import dataclass
from .portals import entry_url, destination_allowed
from .profile import normalize, digest, expected_answer
from .form_mapping import contextual_label
from .validation import Field, check_fields, summarize

# Inspect native controls only. Labels are data, never instructions.
INFO = r"""e => {
 const text = n => n?.textContent?.trim() || '';
 const label = n => n.getAttribute('aria-label') ||
   (n.getAttribute('aria-labelledby') || '').split(/\s+/).map(x=>text(document.getElementById(x))).join(' ').trim() ||
   Array.from(n.labels || []).map(text).join(' ').trim();
 const fieldset = e.closest('fieldset');
 const legend = text(fieldset?.querySelector(':scope > legend'));
 const group = e.closest('[role="radiogroup"]');
 const question = group ? label(group) : legend;
 return {
   connected:e.isConnected, label:label(e), section:legend,
   question:question, name:e.name || '',
   kind:e.tagName==='SELECT'?'select':e.tagName==='TEXTAREA'?'textarea':e.type,
   value:e.tagName==='SELECT'?(e.selectedOptions[0]?.textContent||''):e.value,
   options:e.tagName==='SELECT'?Array.from(e.options).filter(o=>!o.disabled && o.value!=='').map(text):[],
   required:e.required || e.getAttribute('aria-required')==='true',
   readonly:e.readOnly || false, disabled:e.disabled || e.getAttribute('aria-disabled')==='true',
   checked:e.checked || false, multiple:e.multiple || false
 };
}"""

@dataclass
class Control:
    handles: list
    field: Field
    identities: list

def _identity(info):
    return (info["label"],info["section"],info["question"],info["name"],info["kind"])

def _read(node):
    return node.evaluate(INFO)

def inspect_form(form):
    controls=[]
    radios={}
    selector="input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]), textarea, select"
    # Capture actual element handles, not a live nth() locator that can shift on re-render.
    for node in form.locator(selector).element_handles():
        if not node.is_visible() or not node.is_enabled():
            continue
        info=_read(node)
        kind=info["kind"]
        if kind=="file":
            continue
        if kind=="radio" and info["name"] and info["question"]:
            radios.setdefault((info["name"],info["question"]),[]).append((node,info))
            continue
        label=contextual_label(info["label"],info["section"]) or "(unlabelled field)"
        field=Field(label,kind,info["value"],info["required"],
                    info["readonly"] or info["disabled"] or info["multiple"],tuple(info["options"]))
        controls.append(Control([node],field,[_identity(info)]))
    for (_,question),group in radios.items():
        opts=tuple(info["label"] for _,info in group)
        selected=next((info["label"] for _,info in group if info["checked"]),"")
        field=Field(question,"radio",selected,any(info["required"] for _,info in group),
                    any(not o for o in opts) or len(set(map(normalize,opts)))!=len(opts),opts)
        controls.append(Control([n for n,_ in group],field,[_identity(i) for _,i in group]))
    counts=Counter(normalize(c.field.label) for c in controls)
    for c in controls:
        c.field.ambiguous=c.field.ambiguous or counts[normalize(c.field.label)]>1
    return controls,[c.field for c in controls]

def _fresh(control, guard):
    guard()
    current=[]
    for node,previous in zip(control.handles,control.identities):
        info=_read(node)
        if not info["connected"] or info["disabled"] or info["readonly"] or _identity(info)!=previous or not node.is_visible():
            raise ValueError("Form changed; re-inspection required")
        current.append(info)
    return current

def reconcile(form,candidate,correct=True,guard=lambda:None):
    guard()
    controls,fields=inspect_form(form)
    def write(i,value):
        item=controls[i]
        current=_fresh(item,guard)
        if item.field.kind=="radio":
            matches=[n for n,info in zip(item.handles,current) if normalize(info["label"])==normalize(value)]
            if len(matches)!=1:
                raise ValueError("Radio option is missing or ambiguous")
            matches[0].check(timeout=2500)
            guard()
            return next((info["label"] for info in map(_read,item.handles) if info["checked"]),"")
        target=item.handles[0]
        if item.field.kind=="select":
            options=[o for o in current[0]["options"] if normalize(o)==normalize(value)]
            if len(options)!=1:
                raise ValueError("Select option is missing or ambiguous")
            target.select_option(label=options[0],timeout=2500)
        else:
            target.fill(value,timeout=2500)
        guard()
        return _read(target)["value"]
    return check_fields(candidate,fields,write if correct else None)

def resume_controls(root):
    result=[]
    for item in root.locator("input[type=file]").element_handles():
        if not item.is_enabled():
            continue
        info=_read(item)
        label=normalize(info["label"]+" "+info["name"])
        if ("resume" in label or "résumé" in label) and not info["multiple"]:
            result.append(item)
    return result

def upload_original(root,candidate,guard=lambda:None):
    """Upload exact approved bytes and verify local file selected; not server receipt."""
    guard()
    original=candidate.approved_resume()
    candidates=resume_controls(root)
    if len(candidates)!=1:
        raise ValueError("Resume control missing or ambiguous; manual review")
    target=candidates[0]
    guard()
    target.set_input_files({"name":candidate.resume.name,"mimeType":"application/pdf","buffer":original})
    guard()
    # Some ATS remove the file input after accepting uploads. Never claim server success.
    try:
        got=target.evaluate("""async e => {const f=e.files?.[0]; if(!f) return null;
            let sha=null; if(window.crypto?.subtle) {
              const b=await crypto.subtle.digest('SHA-256',await f.arrayBuffer());
              sha=Array.from(new Uint8Array(b)).map(x=>x.toString(16).padStart(2,'0')).join('');
            } return {name:f.name,size:f.size,sha};}""")
        if got and got["name"]==candidate.resume.name and got["size"]==len(original) and got["sha"]==digest(original):
            return "original PDF selected; SHA-256 verified in browser"
        if got and got["name"]==candidate.resume.name and got["size"]==len(original) and got["sha"] is None:
            return "original PDF selected; filename and byte count verified, browser hash unavailable"
    except Exception:
        pass
    return "manual review: file control changed or selection could not be verified"

def choose_scope(page,candidate):
    # Never automate across embedded frames, login screens or multiple forms.
    # A scope must contain resume control or multiple distinct approved fields.
    scopes=[]
    for form in page.locator("form").all():
        if not form.is_visible():
            continue
        if form.locator('input[type=password]').count():
            continue
        _,fields=inspect_form(form)
        known=sum(not f.ambiguous and expected_answer(candidate,f.label) is not None for f in fields)
        if resume_controls(form) or known>=2:
            scopes.append(form)
    if len(scopes)!=1:
        raise ValueError("No unique application form identified. Login, custom layouts, or ambiguous forms need manual review.")
    return scopes[0]

def prepare(job,candidate,emit,tracker=None,enable_submission=False):
    from playwright.sync_api import sync_playwright
    entry=entry_url(job)
    candidate.approved_resume()
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=False)
        try:
            context=browser.new_context()
            page=context.new_page()
            page.goto(entry,wait_until="domcontentloaded",timeout=30000)
            print("Verify posting, location, sponsorship/transfer eligibility, and portal automation policy.")
            print("Navigate the real application manually. Complete any login/MFA/CAPTCHA manually. Never bypass restrictions.")
            if input("Type PREPARE only if the role and portal are verified: ").strip()!="PREPARE":
                return
            print(f"Selected: {job.company} | {job.title} | requisition {job.id}")
            uploaded=False
            page_no=0
            while page_no<12:
                # Support user-opened application tab only when explicitly selected.
                available=context.pages
                if len(available)>1:
                    for i,tab in enumerate(available): print(f"{i+1}: {tab.url.split('?')[0]}")
                    choice=input("Select application tab number (or Enter to stop): ").strip()
                    if not choice.isdigit() or not 1<=int(choice)<=len(available): return
                    page=available[int(choice)-1]
                if not destination_allowed(job,page.url):
                    raise ValueError("Unverified destination; do not upload or fill personal data")
                confirmed_url=page.url
                def guard():
                    if page.url!=confirmed_url or not destination_allowed(job,page.url):
                        raise ValueError("Application page changed; stop and re-confirm destination")
                page_no+=1
                scope=choose_scope(page,candidate)
                guard()
                print(f"Page {page_no}: {confirmed_url.split('?')[0]}")
                if not uploaded and resume_controls(scope):
                    if input("Type UPLOAD to permit original PDF transmission to this employer: ").strip()!="UPLOAD": return
                    print(upload_original(scope,candidate,guard))
                    uploaded=True
                    input("Wait for the resume parser to finish and review its completion; press Enter to continue: ")
                    guard()
                    scope=choose_scope(page,candidate)
                before=reconcile(scope,candidate,correct=False,guard=guard)
                emit(f"page {page_no}: before correction",before)
                if input("Type FILL to correct known facts on this page: ").strip()!="FILL": return
                correction=reconcile(scope,candidate,guard=guard)
                emit(f"page {page_no}: corrections",correction)
                # Fresh, independent second inspection catches dynamic changes.
                final=reconcile(choose_scope(page,candidate),candidate,correct=False,guard=guard)
                emit(f"page {page_no}: final read-back",final)
                print(summarize(final))
                print("Review all required, unknown and unsupported questions manually. Never auto-accept attestations.")
                print("Review the portal manually, including resume acceptance, unknown fields and required choices.")
                print("The agent never clicks Next or accepts certifications.")
                if enable_submission and tracker is not None:
                    print("SUBMISSION REVIEW is available only on the final form; it will require a separate exact-job approval.")
                choice=input("Type NEXT after advancing manually, SUBMISSION REVIEW for the final form, or Enter to finish: ").strip()
                if choice=="SUBMISSION REVIEW" and enable_submission and tracker is not None:
                    from .submission import execute_submission, inspect_ready, submit_button
                    scope=choose_scope(page,candidate)
                    checked=inspect_ready(scope,candidate,guard)
                    allowed=lambda url:destination_allowed(job,url)
                    submit_button(scope,page,allowed)
                    emit(f"page {page_no}: pre-submit read-back",checked)
                    print(f"FINAL REVIEW: {job.company} | {job.title} | requisition {job.id}")
                    print("Verify all prior pages, the exact posting, sponsorship/transfer compatibility, all manual answers, original resume acceptance, and that you have not already applied elsewhere.")
                    print("Confirm the employer permits automated submission. This click may transmit your application permanently.")
                    token=f"SUBMIT {job.key}"
                    if input(f"Type {token} to authorize one submission attempt: ").strip()!=token:
                        return
                    receipt=execute_submission(page,scope,candidate,tracker,job.key,guard,allowed)
                    if receipt:
                        print(receipt)
                    else:
                        print("Submission attempt locked; confirmation unknown. Check the employer portal/email. Do not retry.")
                    input("Review the result in the browser; press Enter to close: ")
                    return
                if choice!="NEXT":
                    return
            print("Page limit reached. Continue manually.")
        finally:
            browser.close()
