"""Offline browser regression against the production bundle. No real HTTP traffic."""
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1] / "dist/frontend/browser"
WIDTHS = [360, 390, 768, 1024, 1440]
HOME = "https://sarelaapp.com/"
API = "https://api.sarelaapp.com/api/v1/"
mimetypes.add_type("text/javascript", ".js")


def run(browser):
    context = browser.new_context(service_workers="block", offline=True)
    session = {"role": None, "mode": "ok"}
    money_alerts = []
    events, searches, ratings, errors = [], [], [], []
    public_events, previews, starts, votes = [], [], [], []
    tags = dict(utm_source="instagram", utm_medium="paid_social", utm_campaign="fx_piloto_01", utm_content="video_01")

    def respond(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.url.startswith(HOME):
            file = (ROOT / (path.lstrip("/") or "index.html")).resolve()
            if ROOT in file.parents and file.is_file():
                route.fulfill(path=file, content_type=mimetypes.guess_type(str(file))[0] or "application/octet-stream")
                return
        if not req.url.startswith(API):
            errors.append(path)
            return route.abort()
        headers = {"access-control-allow-origin":HOME[:-1], "access-control-allow-credentials":"true",
                   "access-control-allow-methods":"GET, POST, DELETE", "access-control-allow-headers":"content-type"}
        def reply(data, status=200):
            route.fulfill(status=status, headers=headers, json=data)
        if req.method == "OPTIONS":
            return reply({})
        name = req.url[len(API):]
        if name == "account":
            return reply({"role":session["role"], "userId":7, "name":"QA"}, 200 if session["role"] else 401)
        if name == "auth/google/start":
            starts.append(req.post_data_json)
            session["role"] = "USER"
            return reply({"authorizationUrl": HOME+"?auth=connected&new=1"})
        if name == "credit/events":
            if set(req.post_data_json) != {"event"} or "referer" in req.headers:
                errors.append("unexpected event metadata")
            events.append(req.post_data_json["event"])
            return reply({})
        if name == "public/events":
            assert set(req.post_data_json) <= {"product","visit","event","acquisition","tags","attempt"}
            public_events.append(req.post_data_json)
            return route.fulfill(status=204,headers=headers)
        if name == "public/feedback":
            votes.append(req.post_data_json)
            return reply({"stored":True},201) if len(votes)!=2 else reply({},503)
        if name == "public/credit/preview":
            previews.append(req.post_data_json)
            return reply({"receipt":"credit-qa","status":"CANDIDATES_FOUND","candidates":[{"domain":"example.invalid","url":"https://example.invalid/","title":"Canal QA","checked_at":"2026-12-26T00:00:00Z"}],"api_requests":0,"total_tokens":0})
        if name == "public/fx/compare":
            previews.append(req.post_data_json)
            quotes = [{"company":"Casa QA "+rate, "url":"https://example.invalid/", "rate":rate,
                       "counter_amount":amount,"observed_at":"2026-12-26T00:00:00Z"}
                      for rate, amount in [("3.40","340.00"),("3.400","340.00"),("3.50","350.00")]]
            return reply({"receipt":"fx-qa","status":"QUOTES_FOUND","quotes":quotes,"unavailable":[],
                          "sources_checked":3,"api_requests":0,"total_tokens":0})
        if name == "credit/search":
            searches.append(req.post_data_json)
            if session["mode"] == "error":
                return reply({"code":"CREDIT_SEARCH_FAILED","research_id":"case3"}, 502)
            ok = session["mode"] == "ok"
            return reply({"status":"CANDIDATES_FOUND" if ok else "NO_CITATIONS",
                          "research_id":"case1" if ok else "case2", "search_id":"ticket" if ok else None,
                          "candidates":[{"domain":"example.invalid", "url":"https://example.invalid/",
                                         "title":"Prueba"}] if ok else [],"api_requests":0})
        if name == "credit/inspect":
            assert req.post_data_json == {"search_id":"ticket", "confirmed":True, "fill_test":False}
            return reply({"status":"HTTP_FORBIDDEN","attempts":[],"pages_attempted":1})
        if name == "credit/feedback":
            ratings.append(req.post_data_json)
            return reply({})
        if name == "money/capabilities":
            return reply({"enabled":True,"alerts":True,"email":False,"discovery":False,"whatsapp":False})
        if name == "money/compare":
            assert req.post_data_json == {"currency":"USD","counter":"PEN","side":"BUY","amount":100}
            return reply({"status":"QUOTES_FOUND","quotes":[{"company":"Casa QA","url":"https://example.invalid/","rate":"3.40","counter_amount":"340.00","observed_at":"2026-12-24T17:00:00Z"}],"unavailable":[],"sources_checked":1})
        if name == "money/alerts":
            if req.method == "GET":
                return reply(money_alerts)
            assert req.post_data_json == {"currency":"USD","counter":"PEN","side":"BUY","condition":"LTE","target":3.4,"channel":"APP"}
            created = {**req.post_data_json,"id":"test-alert","state":"ACTIVE","delivery":"NONE","expires_at":"2027-01-23"}
            money_alerts.append(created)
            return reply(created)
        if name == "money/alerts/test-alert" and req.method == "DELETE":
            money_alerts[0]["state"] = "CANCELLED"
            return route.fulfill(status=204, headers=headers)
        if name == "credit/metrics" and session["role"] == "ADMIN":
            return reply({"summary":{"total":4,"positive":1,"negative":1,"failed":1,"average_ms":100},
                          "reasons":[{"reason":"slow","hits":1}],"days":[],"events":[]})
        errors.append(name)
        route.abort()

    context.route("**/*", respond)
    page = context.new_page()
    page.set_default_timeout(6000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    problems = []

    def layout(name):
        for width in WIDTHS:
            page.set_viewport_size({"width":width, "height":880})
            size = page.evaluate("document.documentElement.scrollWidth")
            if size > width + 1:
                problems.append((name, width, size))
            if os.getenv("SARELA_QA_SHOTS") and width in (390,1440) and name in ("home","auth","feedback"):
                page.screenshot(path=Path(os.environ["SARELA_QA_SHOTS"])/f"{name}-{width}.png")

    urls = [e.text for e in ElementTree.parse(ROOT/"sitemap.xml").iterfind(".//{*}loc")]
    assert len(urls) == len(set(urls)) == 31
    titles, descriptions = set(), set()
    for url in urls:
        assert url.startswith(HOME)
        page.goto(url)
        assert page.locator("html").get_attribute("lang") == "es-PE"
        assert page.locator("h1").count() == 1, url
        assert page.locator('link[rel="canonical"]').get_attribute("href") == url
        assert not page.locator("img:not([alt])").count()
        assert page.locator('meta[property="og:url"]').get_attribute("content") == url
        assert page.locator('meta[name="twitter:title"]').get_attribute("content") == page.title()
        titles.add(page.title())
        descriptions.add(page.locator('meta[name="description"]').get_attribute("content"))
        for data in page.locator('script[type="application/ld+json"]').all_text_contents():
            assert json.loads(data)["@graph"]
        layout("home" if url == HOME else url.split("/")[-1])
    assert len(titles) == len(descriptions) == len(urls)
    print("public checks",len(urls)*len(WIDTHS), "overflow",problems, flush=True)
    page.goto(HOME)
    assert page.evaluate("Array.from(new FormData(document.querySelector('.hero-actions'))).length") == 0
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    page.locator(".hero .jump").click()
    expect(page).to_have_url(HOME + "sarela-credit.html")
    page.goto(HOME)
    page.locator('.hero a[href="#credit"]').click()
    expect(page.locator("#goal-amount")).to_be_in_viewport()
    page.locator(".sample").scroll_into_view_if_needed()
    page.wait_for_timeout(250)
    page.locator('#goal-amount').fill("3210")
    page.locator('#goal-term').fill("18")
    page.locator(".hero-actions .primary").press("Enter")
    expect(page.locator("#preview-form input[name=amount]")).to_have_value("3210")
    expect(page.locator("#preview-form input[name=term_months]")).to_have_value("18")
    page.locator("#preview-form button").click()
    expect(page.locator("#preview-result")).to_contain_text("Canal QA")
    assert session["role"] is None and not searches
    page.locator("#preview-feedback [data-rating=yes]").click()
    page.locator("#rating-details button").click()
    expect(page.locator("#preview-result")).to_contain_text("Opinión guardada")
    page.locator("#preview-next a").click()
    expect(page.locator(".google-access")).to_be_visible()
    layout("auth")
    assert "3210" not in page.url
    page.locator(".google-access").click()
    expect(page.locator("#credit-amount")).to_have_value("3210")
    expect(page.locator("#credit-term")).to_have_value("18")
    assert "3210" not in page.url and not searches
    expect(page.locator(".credit-results")).to_contain_text("Canal QA")
    assert not page.get_by_text("Métricas de Credit",exact=True).count()
    assert page.evaluate("sessionStorage.getItem('sarela.credit.pending')") is None
    layout("credit")
    search = page.get_by_role("button", name="Buscar préstamos")
    search.click()
    expect(page.get_by_text("¿Esta búsqueda te ayudó?")).to_be_visible()
    expect(page.get_by_text("sin verificar",exact=False).first).to_be_visible()
    page.locator(".credit-entity a").first.evaluate("(a)=>{a.addEventListener('click',e=>e.preventDefault());a.click()}")
    inspect = page.get_by_role("button", name="Inspeccionar páginas")
    expect(inspect).to_be_disabled()
    page.locator(".credit-approval input").first.check()
    inspect.click()
    expect(page.get_by_text("Resultado de la inspección")).to_be_visible()
    page.locator(".rating input").last.check()
    page.locator(".rating select").select_option("incorrect")
    page.locator(".rating textarea").fill("Ejemplo de QA")
    layout("feedback")
    page.locator(".rating button").click()
    expect(page.locator(".rating")).to_contain_text("Gracias")
    assert ratings == [dict(research_id="case1",helpful=False,reason="incorrect",comment="Ejemplo de QA")]
    session["mode"]="empty"
    search.click()
    expect(page.get_by_text("No encontré páginas",exact=False)).to_be_visible()
    assert not page.locator(".rating textarea").count()
    session["mode"]="error"
    search.click()
    expect(page.locator(".credit-error")).to_be_visible()
    assert searches == [dict(amount=3210,term_months=18)]*3
    session["role"]="ADMIN"
    page.goto(HOME)
    page.get_by_text("Métricas de Credit",exact=True).click()
    expect(page.get_by_text("Completadas · 75.0%")).to_be_visible()
    layout("admin")
    expected = set("landing_view credit_cta_click credit_demo_view signup_started signup_completed credit_search_started credit_search_completed credit_search_failed credit_source_clicked credit_feedback_submitted credit_repeat_search".split())
    assert set(events) == expected, expected-set(events)
    # Independent FX visitor: result before login, and cached result after OAuth.
    session["role"]=None
    page.goto(HOME+"?utm_source=instagram&utm_medium=paid_social&utm_campaign=fx_piloto_01&utm_content=video_01&amount=3210")
    expect(page.locator("app-landing")).to_be_visible()
    page.goto(HOME+"sarela-moneycambio.html")
    page.locator("#preview-form select").select_option("BUY")
    page.locator("#preview-form button").click()
    expect(page.locator("#preview-result")).to_contain_text("Casa QA")
    assert session["role"] is None
    expect(page.locator(".winner")).to_have_count(2)
    expect(page.locator(".preview-benefit")).to_contain_text("10.00 menos")
    expect(page.locator(".preview-access")).to_have_css("color","rgb(255, 255, 255)")
    layout("comparison")
    page.locator("[data-rating=no]").click()
    page.select_option("#rating-details select","coverage")
    page.fill("#rating-details textarea","Más casas")
    page.click("#rating-details button")
    expect(page.locator("#rating-status")).to_contain_text("No pudimos confirmar")
    page.click("#rating-details button")
    expect(page.locator("#preview-result")).to_contain_text("Opinión guardada")
    assert votes[-1]==dict(tags=tags, product="fx", receipt="fx-qa", helpful=False,reason="coverage",comment="Más casas")
    page.locator("#preview-next a").click()
    expect(page.locator(".google-access")).to_be_visible()
    link=page.locator(".browser-help a").get_attribute("href")
    assert "3210" not in link and "utm_campaign=fx_piloto_01" in link, link
    page.locator(".auth-back").click()
    expect(page.locator("#preview-result")).to_contain_text("Cotización recuperada")
    expect(page.locator("#preview-result")).to_contain_text("Casa QA")
    page.locator("#preview-next a").click()
    page.locator(".google-access").click()
    expect(page.locator("app-money-agent")).to_be_visible()
    expect(page.locator("app-money-agent")).to_contain_text("Casa QA")
    assert starts[-1]=={"receipt":"fx-qa","attribution":{"product":"fx","tags":tags}}, starts
    assert not any(e["event"]=="signup_completed" for e in public_events)
    assert {"result_viewed","preview_started","comparable_result","signup_started"} <= {
        e["event"] for e in public_events if e["product"]=="fx" and e["tags"]==tags}
    assert previews == [{"amount":3210,"term_months":18},{"currency":"USD","counter":"PEN","side":"BUY","amount":100}]
    assert not errors, errors
    assert not problems, problems
    print("PASS: public Credit/FX previews, simulated OAuth, cancellation/return, result continuity without repeated calls, private views, feedback and metrics")
    context.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROME_BIN") or None)
        try:
            run(browser)
        finally:
            browser.close()

