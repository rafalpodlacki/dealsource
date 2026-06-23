import os, json, time, logging, requests, re
from datetime import datetime, timedelta
import firebase_admin
from firebase_admin import credentials, firestore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT  = os.environ["TELEGRAM_CHAT_ID"]
FIREBASE_KEY   = os.environ["FIREBASE_SERVICE_ACCOUNT"]
BMV_THRESHOLD  = float(os.getenv("BMV_THRESHOLD", "15"))
MAX_PRICE      = int(os.getenv("MAX_PRICE", "200000"))
POSTCODES      = ["DN1","DN2","DN3","DN4","DN5","DN6"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-GB,en;q=0.9",
}

def init_firebase():
    key = json.loads(FIREBASE_KEY)
    cred = credentials.Certificate(key)
    firebase_admin.initialize_app(cred)
    return firestore.client()

def get_market_value(postcode, prop_type):
    type_map = {"detached":"D","semi-detached":"S","terraced":"T","flat":"F"}
    lr_type = type_map.get(prop_type.lower(), "T")
    cutoff = (datetime.now()-timedelta(days=730)).strftime("%Y-%m-%d")
    url = (f"https://landregistry.data.gov.uk/data/ppi/transaction-record.json"
           f"?propertyAddress.postcode={postcode.replace(' ', '+')}"
           f"&propertyType.prefLabel={lr_type}&min-date={cutoff}&_pageSize=50")
    try:
        r = requests.get(url, timeout=15)
        items = r.json().get("result",{}).get("items",[])
        prices = [i["pricePaid"] for i in items if "pricePaid" in i]
        if prices:
            avg = sum(prices)/len(prices)
            log.info(f"  LR {postcode} {prop_type}: avg £{avg:,.0f} ({len(prices)} sales)")
            return avg
    except Exception as e:
        log.warning(f"  LR error: {e}")
    return None

def scrape_zoopla(postcode):
    results = []
    url = f"https://www.zoopla.co.uk/for-sale/property/{postcode.lower()}/?price_max={MAX_PRICE}&results_sort=newest_listings&pn=1"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        log.info(f"Zoopla {postcode}: status {r.status_code}, size {len(r.text)}")
        match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', r.text, re.DOTALL)
        if match:
            data = json.loads(match.group(1))
            listings = data.get("props",{}).get("pageProps",{}).get("regularListingsFormatted",[])
            log.info(f"  Zoopla {postcode}: {len(listings)} listings")
            for prop in listings[:30]:
                try:
                    price = prop.get("price",{}).get("value")
                    if not price or int(price) > MAX_PRICE:
                        continue
                    addr = prop.get("address","")
                    ptype = prop.get("propertyType","terraced").lower()
                    for t in ["detached","semi-detached","terraced","flat"]:
                        if t in ptype:
                            ptype = t
                            break
                    link = prop.get("listingUris",{}).get("detail","")
                    results.append({
                        "address":   addr,
                        "price":     int(price),
                        "prop_type": ptype,
                        "source":    "Zoopla",
                        "url":       "https://www.zoopla.co.uk" + link,
                        "postcode":  postcode,
                    })
                except Exception as ex:
                    log.warning(f"  prop error: {ex}")
        else:
            log.warning(f"  No NEXT_DATA for Zoopla {postcode}")
    except Exception as e:
        log.warning(f"  Zoopla error {postcode}: {e}")
    time.sleep(3)
    return results

def scrape_onthemarket(postcode):
    results = []
    url = f"https://www.onthemarket.com/for-sale/property/{postcode.lower()}/?max-price={MAX_PRICE}&min-bedrooms=2"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        log.info(f"OTM {postcode}: status {r.status_code}, size {len(r.text)}")
        match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.DOTALL)
        if match:
            data = json.loads(match.group(1))
            props = data.get("props",{}).get("pageProps",{}).get("propertiesById",{})
            log.info(f"  OTM {postcode}: {len(props)} listings")
            for prop in list(props.values())[:30]:
                try:
                    price = prop.get("pricePence",0) // 100
                    if not price or price > MAX_PRICE:
                        continue
                    addr = prop.get("streetAddress","") or prop.get("address","")
                    ptype = prop.get("propertyType","terraced").lower()
                    for t in ["detached","semi-detached","terraced","flat"]:
                        if t in ptype:
                            ptype = t
                            break
                    prop_id = prop.get("id","")
                    results.append({
                        "address":   addr,
                        "price":     int(price),
                        "prop_type": ptype,
                        "source":    "OnTheMarket",
                        "url":       f"https://www.onthemarket.com/details/{prop_id}/",
                        "postcode":  postcode,
                    })
                except:
                    continue
        else:
            log.warning(f"  No NEXT_DATA for OTM {postcode}")
    except Exception as e:
        log.warning(f"  OTM error: {e}")
    time.sleep(3)
    return results

def calculate_bmv(listing):
    mkt = get_market_value(listing["postcode"], listing["prop_type"])
    if not mkt:
        return None
    discount = round((1 - listing["price"]/mkt)*100, 1)
    if discount < BMV_THRESHOLD:
        return None
    listing.update({
        "market_value": round(mkt),
        "discount_pct": discount,
        "day1_equity":  round(mkt - listing["price"]),
        "gross_yield":  round((listing["price"]*0.0085*12)/listing["price"]*100, 1),
        "scanned_at":   datetime.utcnow().isoformat(),
        "status":       "new",
    })
    return listing

def save_deal(db, deal):
    key = (deal["url"].split("/")[-1] or deal["address"][:40].replace(" ","_"))[:80]
    if not key:
        key = deal["address"][:40].replace(" ","_")
    ref = db.collection("deals").document(key)
    if ref.get().exists:
        return False
    ref.set(deal)
    log.info(f"  Saved: {deal['address']} ({deal['discount_pct']}% BMV)")
    return True

def send_telegram(deal):
    emoji = "🔥" if deal["discount_pct"] >= 25 else "✅"
    msg = (f"{emoji} *{deal['discount_pct']}% BMV*\n"
           f"📍 {deal['address']}\n"
           f"💷 £{deal['price']:,} → 📊 £{deal['market_value']:,}\n"
           f"💰 £{deal['day1_equity']:,} equity · {deal['gross_yield']}% yield\n"
           f"🔗 [View]({deal['url']})")
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id":TELEGRAM_CHAT,"text":msg,"parse_mode":"Markdown"},
            timeout=10)
        log.info("  Telegram sent")
    except Exception as e:
        log.warning(f"  Telegram error: {e}")

def main():
    log.info("=== DealSource v4 scan ===")
    db = init_firebase()
    all_listings = []
    for pc in POSTCODES:
        log.info(f"--- {pc} ---")
        all_listings += scrape_zoopla(pc)
        all_listings += scrape_onthemarket(pc)
        time.sleep(1)
    seen, unique = set(), []
    for l in all_listings:
        if l["url"] not in seen:
            seen.add(l["url"])
            unique.append(l)
    log.info(f"Total unique listings: {len(unique)}")
    new_deals = 0
    for listing in unique:
        deal = calculate_bmv(listing)
        if not deal:
            continue
        if save_deal(db, deal):
            send_telegram(deal)
            new_deals += 1
        time.sleep(1)
    db.collection("meta").document("last_scan").set({
        "scanned_at":       datetime.utcnow().isoformat(),
        "listings_checked": len(unique),
        "new_deals":        new_deals,
        "postcodes":        POSTCODES,
    })
    log.info(f"=== Done. {new_deals} new deals from {len(unique)} listings ===")

if __name__ == "__main__":
    main()