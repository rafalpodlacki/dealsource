"""
DealSource Scraper
Scans Rightmove & Zoopla for Doncaster properties below market value,
compares against Land Registry sold prices, saves to Firestore,
and sends Telegram alerts.
"""

import os
import json
import time
import logging
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
import firebase_admin
from firebase_admin import credentials, firestore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── Config from environment variables (set in GitHub Actions secrets) ──────────
TELEGRAM_TOKEN  = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT   = os.environ["TELEGRAM_CHAT_ID"]
FIREBASE_KEY    = os.environ["FIREBASE_SERVICE_ACCOUNT"]   # JSON string

BMV_THRESHOLD   = float(os.getenv("BMV_THRESHOLD", "15"))  # alert at 15%+ below market
MAX_PRICE       = int(os.getenv("MAX_PRICE", "200000"))
MIN_BEDS        = int(os.getenv("MIN_BEDS", "2"))

POSTCODES = ["DN1", "DN2", "DN3", "DN4", "DN5", "DN6"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}

# ── Firebase init ─────────────────────────────────────────────────────────────
def init_firebase():
    key = json.loads(FIREBASE_KEY)
    cred = credentials.Certificate(key)
    firebase_admin.initialize_app(cred)
    return firestore.client()

# ── Land Registry: get average sold price for postcode + property type ────────
def get_market_value(postcode: str, prop_type: str) -> float | None:
    """
    Calls the free HM Land Registry Price Paid API.
    Returns average sold price over last 24 months, or None if no data.
    Prop type codes: D=detached, S=semi-detached, T=terraced, F=flat
    """
    type_map = {
        "detached": "D", "semi-detached": "S",
        "terraced": "T", "flat": "F", "maisonette": "F"
    }
    lr_type = type_map.get(prop_type.lower(), "T")
    cutoff  = (datetime.now() - timedelta(days=730)).strftime("%Y-%m-%d")

    url = (
        f"https://landregistry.data.gov.uk/data/ppi/transaction-record.json"
        f"?propertyAddress.postcode={postcode.replace(' ', '+')}"
        f"&propertyType.prefLabel={lr_type}"
        f"&min-date={cutoff}"
        f"&_pageSize=50"
        f"&_sort=-transactionDate"
    )
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        items = r.json().get("result", {}).get("items", [])
        prices = [i["pricePaid"] for i in items if "pricePaid" in i]
        if prices:
            avg = sum(prices) / len(prices)
            log.info(f"  Land Registry: {postcode} {prop_type} → avg £{avg:,.0f} ({len(prices)} sales)")
            return avg
    except Exception as e:
        log.warning(f"  Land Registry error for {postcode}: {e}")
    return None

# ── Rightmove scraper ─────────────────────────────────────────────────────────
def scrape_rightmove(postcode: str) -> list[dict]:
    results = []
    url = (
        f"https://www.rightmove.co.uk/property-for-sale/find.html"
        f"?searchLocation={postcode}&useLocationIdentifier=false"
        f"&locationIdentifier=OUTCODE^{postcode.replace(' ', '')}"
        f"&maxPrice={MAX_PRICE}&minBedrooms={MIN_BEDS}"
        f"&propertyTypes=detached,semi-detached,terraced,flat"
        f"&primaryDisplayPropertyType=houses"
        f"&_includeSSTC=on&index=0"
    )
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        cards = soup.select("div.l-searchResult")
        log.info(f"Rightmove {postcode}: found {len(cards)} listings")
        for card in cards[:24]:
            try:
                price_el = card.select_one("span.propertyCard-priceValue")
                addr_el  = card.select_one("address.propertyCard-address")
                beds_el  = card.select_one("h2.propertyCard-title")
                link_el  = card.select_one("a.propertyCard-link")
                added_el = card.select_one("span.propertyCard-branchSummary-addedOrReduced")
                if not (price_el and addr_el):
                    continue
                price_str = price_el.text.strip().replace("£", "").replace(",", "")
                price = int(price_str) if price_str.isdigit() else None
                if not price or price > MAX_PRICE:
                    continue
                title = beds_el.text.strip() if beds_el else ""
                prop_type = "terraced"
                for t in ["detached", "semi-detached", "terraced", "flat", "bungalow"]:
                    if t in title.lower():
                        prop_type = t
                        break
                added_txt = added_el.text.strip() if added_el else ""
                results.append({
                    "address":   addr_el.text.strip(),
                    "price":     price,
                    "prop_type": prop_type,
                    "source":    "Rightmove",
                    "url":       "https://www.rightmove.co.uk" + (link_el["href"] if link_el else ""),
                    "postcode":  postcode,
                    "added_txt": added_txt,
                })
            except Exception:
                continue
        time.sleep(3)   # polite delay
    except Exception as e:
        log.warning(f"Rightmove scrape error {postcode}: {e}")
    return results

# ── Zoopla scraper ────────────────────────────────────────────────────────────
def scrape_zoopla(postcode: str) -> list[dict]:
    results = []
    url = (
        f"https://www.zoopla.co.uk/for-sale/property/{postcode.lower()}/"
        f"?price_max={MAX_PRICE}&beds_min={MIN_BEDS}&results_sort=newest_listings"
    )
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        cards = soup.select("div[data-testid='search-result']")
        log.info(f"Zoopla {postcode}: found {len(cards)} listings")
        for card in cards[:24]:
            try:
                price_el = card.select_one("p[data-testid='listing-price']")
                addr_el  = card.select_one("address")
                title_el = card.select_one("h2")
                link_el  = card.select_one("a[data-testid='listing-details-link']")
                if not (price_el and addr_el):
                    continue
                price_str = price_el.text.strip().replace("£", "").replace(",", "").split()[0]
                price = int(price_str) if price_str.isdigit() else None
                if not price or price > MAX_PRICE:
                    continue
                title = title_el.text.strip().lower() if title_el else ""
                prop_type = "terraced"
                for t in ["detached", "semi-detached", "terraced", "flat"]:
                    if t in title:
                        prop_type = t
                        break
                results.append({
                    "address":   addr_el.text.strip(),
                    "price":     price,
                    "prop_type": prop_type,
                    "source":    "Zoopla",
                    "url":       "https://www.zoopla.co.uk" + (link_el["href"] if link_el else ""),
                    "postcode":  postcode,
                    "added_txt": "",
                })
            except Exception:
                continue
        time.sleep(3)
    except Exception as e:
        log.warning(f"Zoopla scrape error {postcode}: {e}")
    return results

# ── BMV calculation ───────────────────────────────────────────────────────────
def calculate_bmv(listing: dict) -> dict | None:
    mkt = get_market_value(listing["postcode"], listing["prop_type"])
    if not mkt or mkt <= 0:
        return None
    discount = round((1 - listing["price"] / mkt) * 100, 1)
    if discount < BMV_THRESHOLD:
        return None
    listing["market_value"]  = round(mkt)
    listing["discount_pct"]  = discount
    listing["day1_equity"]   = round(mkt - listing["price"])
    listing["gross_yield"]   = round((listing["price"] * 0.00085 * 12) / listing["price"] * 100, 1)
    listing["scanned_at"]    = datetime.utcnow().isoformat()
    listing["status"]        = "new"
    return listing

# ── Firestore: save deal, skip if already seen ────────────────────────────────
def save_deal(db, deal: dict) -> bool:
    """Returns True if this is a new deal (not already in Firestore)."""
    key = deal["url"].split("/")[-2] if "/" in deal["url"] else deal["address"][:30]
    doc_ref = db.collection("deals").document(key)
    if doc_ref.get().exists:
        return False   # already stored
    doc_ref.set(deal)
    log.info(f"  Saved to Firestore: {deal['address']} ({deal['discount_pct']}% BMV)")
    return True

# ── Telegram alert ────────────────────────────────────────────────────────────
def send_telegram(deal: dict):
    emoji = "🔥" if deal["discount_pct"] >= 25 else "✅"
    msg = (
        f"{emoji} *New BMV Deal — {deal['discount_pct']}% below market*\n\n"
        f"📍 {deal['address']}, {deal['postcode']}\n"
        f"🏠 {deal['prop_type'].title()}\n"
        f"💷 Asking: £{deal['price']:,}\n"
        f"📊 Est. market value: £{deal['market_value']:,}\n"
        f"💰 Day-1 equity: £{deal['day1_equity']:,}\n"
        f"📈 Est. gross yield: {deal['gross_yield']}%\n"
        f"🔗 [View listing]({deal['url']})\n\n"
        f"_Source: {deal['source']}_"
    )
    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT, "text": msg, "parse_mode": "Markdown"},
        timeout=10,
    )
    log.info(f"  Telegram sent for {deal['address']}")

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    log.info("=== DealSource scan starting ===")
    db = init_firebase()
    all_listings = []
    for pc in POSTCODES:
        all_listings += scrape_rightmove(pc)
        all_listings += scrape_zoopla(pc)

    log.info(f"Total listings collected: {len(all_listings)}")
    new_deals = 0
    for listing in all_listings:
        deal = calculate_bmv(listing)
        if not deal:
            continue
        is_new = save_deal(db, deal)
        if is_new:
            send_telegram(deal)
            new_deals += 1
        time.sleep(1)

    # Update scan summary in Firestore (dashboard reads this)
    db.collection("meta").document("last_scan").set({
        "scanned_at":    datetime.utcnow().isoformat(),
        "listings_checked": len(all_listings),
        "new_deals":     new_deals,
        "postcodes":     POSTCODES,
    })
    log.info(f"=== Scan complete. {new_deals} new deals found. ===")

if __name__ == "__main__":
    main()
