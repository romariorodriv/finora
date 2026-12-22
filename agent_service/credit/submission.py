"""Point 9: an actual submit event in our own offline fixture, not a lender."""
from playwright.sync_api import Error

from .form import _unchanged


def prepare_demo_submission(page):
    """Install a local fixture receiver; no network or real consent."""
    if page.url != "about:blank":
        raise ValueError("OFFLINE_ONLY")
    page.evaluate("""() => {
        const form = document.querySelector('form');
        form.addEventListener('submit', event => {
            event.preventDefault();
            if (window.sarelaDemoReceipt) return;
            window.sarelaDemoReceipt = 'DEMO_RECEIVED';
            const receipt = document.createElement('p');
            receipt.id = 'demo-receipt';
            receipt.textContent = 'Consulta ficticia recibida. No es una evaluación.';
            form.after(receipt);
        });
    }""")


def submit_demo(page, snapshot, result, confirm):
    """Explicit authorization and exactly one click. Never touch live pages."""
    base = {**result, "fixture_submitted": False, "submitted": False}
    if page.url != "about:blank" or result["status"] != "FILLED_PENDING_REVIEW":
        return {**base, "status": "DEMO_NOT_READY"}
    if not confirm():
        return {**base, "status": "CANCELLED"}
    try:
        if not _unchanged(page, snapshot):
            return {**base, "status": "FORM_CHANGED"}
        button = page.locator('form button[type=submit]')
        if button.count() != 1 or not button.is_enabled():
            return {**base, "status": "DEMO_BUTTON_UNAVAILABLE"}
        button.click(timeout=2000)
        if page.url == "about:blank" and page.evaluate("() => window.sarelaDemoReceipt") == "DEMO_RECEIVED":
            return {**base, "status": "DEMO_RECEIVED", "fixture_submitted": True}
        return {**base, "status": "DEMO_RECEIPT_UNCONFIRMED"}
    except Error:
        return {**base, "status": "DEMO_RECEIPT_UNCONFIRMED"}
