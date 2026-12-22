"""Explicitly reviewed, one-click submission and conservative receipt recognition."""
import re
import time
from urllib.parse import urlsplit
from .profile import normalize, expected_answer
from .validation import supported_value
from .browser import inspect_form, reconcile

_SUCCESS = re.compile(r"^(?:thank you for applying[!.]?|your application (?:has been|was) (?:successfully )?(?:submitted|received)[!.]?|application (?:successfully submitted|submitted successfully|received)[!.]?)$", re.I)
_REFERENCE = re.compile(r"^(?:application|confirmation|reference)\s+(?:id|number|#)\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9_-]{3,63})$", re.I)

def confirmation_evidence(texts):
    """Recognize only standalone visible success messages; never persist page text."""
    texts=[" ".join(t.split()) for t in texts]
    if not any(_SUCCESS.fullmatch(t) for t in texts):
        return None
    references={m[1] for t in texts if (m := _REFERENCE.fullmatch(t))}
    if len(references)==1:
        return "Portal receipt: "+next(iter(references))
    return "Portal success message observed; receipt ID unavailable"

def visible_messages(page):
    return [n.inner_text(timeout=1000) for n in page.locator("h1,h2,h3,[role=status],[role=alert],p").all() if n.is_visible()]

def inspect_ready(scope,candidate,guard):
    guard()
    candidate.approved_resume()
    _,fields=inspect_form(scope)
    checks=reconcile(scope,candidate,correct=False,guard=guard)
    for field,check in zip(fields,checks):
        expected=expected_answer(candidate,field.label)
        if expected is not None and (field.ambiguous or not supported_value(field,expected) or check["status"]!="verified"):
            raise ValueError("Approved factual answer remains unresolved; correct or submit manually")
    if not scope.evaluate("f => f.isConnected && f.tagName==='FORM' && !f.querySelector(':invalid')"):
        raise ValueError("Native form is incomplete or invalid")
    # Unknown/unapproved questions must be checked by the operator. Never check attestations.
    return checks

def submit_button(scope,page,allowed):
    candidates=[]
    for button in scope.locator("button:not([type]),button[type=submit],input[type=submit]").element_handles():
        if not button.is_visible() or not button.is_enabled():
            continue
        info=button.evaluate("""b => ({text:b.tagName==='INPUT'?b.value:b.textContent,
            action:b.hasAttribute('formaction')?b.formAction:b.form?.action,
            method:b.hasAttribute('formmethod')?b.formMethod:b.form?.method,
            target:b.hasAttribute('formtarget')?b.formTarget:b.form?.target,
            attached:!!b.form && b.isConnected,
            bypass:b.formNoValidate || b.form?.noValidate || false})""")
        if normalize(info["text"] or "") not in {"submit","submit application","send application"}:
            continue
        # GET submissions and other origins can leak private answers; do not automate them.
        action=info["action"] or page.url
        a,b=urlsplit(action),urlsplit(page.url)
        if not info["attached"] or info["bypass"] or info["method"]!="post" or info["target"] not in ("","_self"):
            continue
        if (a.scheme,a.hostname,a.port)!=(b.scheme,b.hostname,b.port) or not allowed(action):
            continue
        candidates.append(button)
    if len(candidates)!=1:
        raise ValueError("No unique supported final submit button with a verified POST target; use manual submission")
    return candidates[0]

def execute_submission(page,scope,candidate,tracker,key,guard,allowed,timeout=12):
    """Reserve before click. A failed/ambiguous attempt is never automatically retried."""
    inspect_ready(scope,candidate,guard)
    if confirmation_evidence(visible_messages(page)):
        raise ValueError("Existing success message detected; verify prior submission manually")
    button=submit_button(scope,page,allowed)
    # The reservation survives a crash, timeout, missing receipt or click exception.
    guard()
    tracker.begin_submission(key)
    try:
        guard()
        button.click(timeout=3000)
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if not allowed(page.url):
                break
            try:
                # A success message alongside the original visible form is ambiguous.
                if not scope.is_visible():
                    receipt=confirmation_evidence(visible_messages(page))
                    if receipt:
                        tracker.confirm_submission(key,receipt)
                        return receipt
            except Exception:
                pass
            page.wait_for_timeout(250)
    except Exception:
        pass
    return None
