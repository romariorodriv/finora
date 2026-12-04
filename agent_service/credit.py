import asyncio
from playwright.async_api import async_playwright, Error

BANKS = {
    "BCP": "https://www.viabcp.com/",
    "BBVA": "https://www.bbva.pe/",
    "Interbank": "https://interbank.pe/",
    "Scotiabank": "https://www.scotiabank.com.pe/",
}

async def inspect(browser, bank, url):
    context = await browser.new_context(accept_downloads=False)
    try:
        page = await context.new_page()
        response = await page.goto(url, wait_until="domcontentloaded", timeout=15000)
        if not response or response.status >= 400:
            return {"bank": bank, "status": "ERROR", "url": url}
        return {"bank": bank, "status": "CHANNEL_REVIEW_REQUIRED", "url": url}
    except Error:
        return {"bank": bank, "status": "ERROR", "url": url}
    finally:
        await context.close()

async def discover():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            results = await asyncio.gather(*(inspect(browser, bank, url) for bank, url in BANKS.items()))
        finally:
            await browser.close()
    return {"mode": "discovery", "results": results, "message": "Solo se comprobó acceso a portales públicos. No se enviaron datos ni se evaluaron ofertas."}
