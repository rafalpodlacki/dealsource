import os, json, time, logging, requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
import firebase_admin
from firebase_admin import credentials, firestore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN  = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT   = os.environ["TELEGRAM_CHAT_ID"]
FIREBASE_KEY    = os.environ["FIREBASE_SERVICE_ACCOUNT"]
SCRAPER_API_KEY = os.environ.get("SCRAPER_API_KEY", "")
BMV_THRESHOLD   = float(os.getenv("BMV_THRESHOLD", "15"))
MAX_PRICE       = int(os.getenv("MAX_PRICE", "200000"))
MIN_BEDS        = int(os.getenv("MIN_BEDS", "2"))
POSTCODES       = ["DN1","DN2","DN3","DN4","DN5","DN6"]

def get_url(url):
    headers = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36","Accept-Language":"en-GB,en;q=0.9"}
    try:
        if SCRAPER_API_KEY:
            r = requests.get(f"http://api.scraperapi.com", params={"api_key":SCRAPER_API_KEY,"url":url,"country_code":"gb"}, timeout=30)
        else:
            r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        return r
    except Exception as e:
        log.warning(f"Request failed: {e}")
        return None

def init_firebase():
    key = json.loads(FIREBASE_KEY)
    cred = credentials.Certificate(key)
    firebase_admin.initialize_app(cred)
    return firestore.client()

def get_market_value(postcode, prop_type):
    type_map = {"detached":"D","semi-detached":"S","terraced":"T","flat":"F"}
    lr_type = type_map.get(prop_type.lower(),"T")
    cutoff = (datetime.now()-timedelta(days=730)).strftime("%Y-%m-%d")
    url = f"https://landregistry.data.gov.uk/data/ppi/transaction-record.json?propertyAddress.postcode={postcode.replace(' ','+')}&propertyType.prefLabel={lr_type}&min-date={cutoff}&_pageSize=50"
    try:
        r = requests.get(url, timeout=15)
        items = r.json().get("result",{}).get("items",[])
        prices = [i["pricePaid"] for i in items if "pricePaid" in i]
        if prices:
            avg = sum(prices)/len(prices)
            log.info(f"LR: {postcode} {prop_type} avg £{avg:,.0f} ({len(prices)} sales)")
            return avg
    except Exception as e:
        log.warning(f"Land Registry error: {e}")
    return None

def scrape_rightmove(postcode):
    results = []
    url = f"https://www.rightmove.co.uk/property-for-sale/find.html?locationIdentifier=OUTCODE%5E{postcode}&maxPrice={MAX_PRICE}&minBedrooms={MIN_BEDS}&sortType=6&index=0"
    r = get_url(url)
    if not r: return results
    soup = BeautifulSoup(r.text, "html.parser")
    for script in soup.find_all("script"):
        if "window.jsonModel" in (script.string or ""):
            try:
                raw = script.string.split("window.jsonModel = ")[1].rsplit(";",1)[0]
                data = json.loads(raw)
                for prop in data.get("properties",[]):
                    price = prop.get("price",{}).get("amount")
                    if not price or price > MAX_PRICE: continue
                    ptype = prop.get("propertySubType","terraced").lower()
                    for t in ["detached","semi-detached","terraced","flat"]:
                        if t in ptype: ptype=t; break
                    results.append({"address":prop.get("displayAddress",""),"price":int(price),"prop_type":ptype,"source":"Rightmove","url":"https://www.rightmove.co.uk/properties/"+str(prop.get("id","")),"postcode":postcode})
                break
            except Exception as e:
                log.warning(f"RM parse error: {e}")
    log.info(f"Rightmove {postcode}: {len(results)}")
    time.sleep(4)
    return results

def scrape_onthemarket(postcode):
    results = []
    url = f"https://www.onthemarket.com/for-sale/property/{postcode.lower()}/?max-price={MAX_PRICE}&min-bedrooms={MIN_BEDS}"
    r = get_url(url)
    if not r: return results
    soup = BeautifulSoup(r.text, "html.parser")
    for card in soup.select("li.otm-PropertyCardInfo")[:24]:
        try:
            price_el = card.select_one("span.otm-Price")
            addr_el = card.select_one("a.otm-PropertyCardInfo__address")
            if not (price_el and addr_el): continue
            price_str = price_el.text.strip().replace("£","").replace(",","").strip()
            price = int(price_str) if price_str.isdigit() else None
            if not price or price > MAX_PRICE: continue
            results.append({"address":addr_el.text.strip(),"price":price,"prop_type":"terraced","source":"OnTheMarket","url":"https://www.onthemarket.com"+(addr_el.get("href","")),"postcode":postcode})
        except: continue
    log.info(f"OnTheMarket {postcode}: {len(results)}")
    time.sleep(3)
    return results

def calculate_bmv(listing):
    mkt = get_market_value(listing["postcode"], listing["prop_type"])
    if not mkt: return None
    discount = round((1 - listing["price"]/mkt)*100, 1)
    if discount < BMV_THRESHOLD: return None
    listing.update({"market_value":round(mkt),"discount_pct":discount,"day1_equity":round(mkt-listing["price"]),"gross_yield":round((listing["price"]*0.0085*12)/listing["price"]*100,1),"scanned_at":datetime.utcnow().isoformat(),"status":"new"})
    return listing

def save_deal(db, deal):
    key = deal["url"].split("/")[-1][:80] or deal["address"][:40].replace(" ","_")
    ref = db.collection("deals").doc
cat > /workspaces/dealsource/scraper/scraper.py << 'EOF'
import os, json, time, logging, requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
import firebase_admin
from firebase_admin import credentials, firestore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN  = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT   = os.environ["TELEGRAM_CHAT_ID"]
FIREBASE_KEY    = os.environ["FIREBASE_SERVICE_ACCOUNT"]
SCRAPER_API_KEY = os.environ.get("SCRAPER_API_KEY", "")
BMV_THRESHOLD   = float(os.getenv("BMV_THRESHOLD", "15"))
MAX_PRICE       = int(os.getenv("MAX_PRICE", "200000"))
MIN_BEDS        = int(os.getenv("MIN_BEDS", "2"))
POSTCODES       = ["DN1","DN2","DN3","DN4","DN5","DN6"]

def get_url(url):
    headers = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36","Accept-Language":"en-GB,en;q=0.9"}
    try:
        if SCRAPER_API_KEY:
            r = requests.get(f"http://api.scraperapi.com", params={"api_key":SCRAPER_API_KEY,"url":url,"country_code":"gb"}, timeout=30)
        else:
            r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        return r
    except Exception as e:
        log.warning(f"Request failed: {e}")
        return None

def init_firebase():
    key = json.loads(FIREBASE_KEY)
    cred = credentials.Certificate(key)
    firebase_admin.initialize_app(cred)
    return firestore.client()

def get_market_value(postcode, prop_type):
    type_map = {"detached":"D","semi-detached":"S","terraced":"T","flat":"F"}
    lr_type = type_map.get(prop_type.lower(),"T")
    cutoff = (datetime.now()-timedelta(days=730)).strftime("%Y-%m-%d")
    url = f"https://landregistry.data.gov.uk/data/ppi/transaction-record.json?propertyAddress.postcode={postcode.replace(' ','+')}&propertyType.prefLabel={lr_type}&min-date={cutoff}&_pageSize=50"
    try:
        r = requests.get(url, timeout=15)
        items = r.json().get("result",{}).get("items",[])
        prices = [i["pricePaid"] for i in items if "pricePaid" in i]
        if prices:
            avg = sum(prices)/len(prices)
            log.info(f"LR: {postcode} {prop_type} avg £{avg:,.0f} ({len(prices)} sales)")
            return avg
    except Exception as e:
        log.warning(f"Land Registry error: {e}")
    return None

def scrape_rightmove(postcode):
    results = []
    url = f"https://www.rightmove.co.uk/property-for-sale/find.html?locationIdentifier=OUTCODE%5E{postcode}&maxPrice={MAX_PRICE}&minBedrooms={MIN_BEDS}&sortType=6&index=0"
    r = get_url(url)
    if not r: return results
    soup = BeautifulSoup(r.text, "html.parser")
    for script in soup.find_all("script"):
        if "window.jsonModel" in (script.string or ""):
            try:
                raw = script.string.split("window.jsonModel = ")[1].rsplit(";",1)[0]
                data = json.loads(raw)
                for prop in data.get("properties",[]):
                    price = prop.get("price",{}).get("amount")
                    if not price or price > MAX_PRICE: continue
                    ptype = prop.get("propertySubType","terraced").lower()
                    for t in ["detached","semi-detached","terraced","flat"]:
                        if t in ptype: ptype=t; break
                    results.append({"address":prop.get("displayAddress",""),"price":int(price),"prop_type":ptype,"source":"Rightmove","url":"https://www.rightmove.co.uk/properties/"+str(prop.get("id","")),"postcode":postcode})
                break
            except Exception as e:
                log.warning(f"RM parse error: {e}")
    log.info(f"Rightmove {postcode}: {len(results)}")
    time.sleep(4)
    return results

def scrape_onthemarket(postcode):
    results = []
    url = f"https://www.onthemarket.com/for-sale/property/{postcode.lower()}/?max-price={MAX_PRICE}&min-bedrooms={MIN_BEDS}"
    r = get_url(url)
    if not r: return results
    soup = BeautifulSoup(r.text, "html.parser")
    for card in soup.select("li.otm-PropertyCardInfo")[:24]:
        try:
            price_el = card.select_one("span.otm-Price")
            addr_el = card.select_one("a.otm-PropertyCardInfo__address")
            if not (price_el and addr_el): continue
            price_str = price_el.text.strip().replace("£","").replace(",","").strip()
            price = int(price_str) if price_str.isdigit() else None
            if not price or price > MAX_PRICE: continue
            results.append({"address":addr_el.text.strip(),"price":price,"prop_type":"terraced","source":"OnTheMarket","url":"https://www.onthemarket.com"+(addr_el.get("href","")),"postcode":postcode})
        except: continue
    log.info(f"OnTheMarket {postcode}: {len(results)}")
    time.sleep(3)
    return results

def calculate_bmv(listing):
    mkt = get_market_value(listing["postcode"], listing["prop_type"])
    if not mkt: return None
    discount = round((1 - listing["price"]/mkt)*100, 1)
    if discount < BMV_THRESHOLD: return None
    listing.update({"market_value":round(mkt),"discount_pct":discount,"day1_equity":round(mkt-listing["price"]),"gross_yield":round((listing["price"]*0.0085*12)/listing["price"]*100,1),"scanned_at":datetime.utcnow().isoformat(),"status":"new"})
    return listing

def save_deal(db, deal):
    key = deal["url"].split("/")[-1][:80] or deal["address"][:40].replace(" ","_")
    ref = db.collection("deals").document(key)
    if ref.get().exists: return False
    ref.set(deal)
    log.info(f"Saved: {deal['address']} ({deal['discount_pct']}% BMV)")
    return True

def send_telegram(deal):
    emoji = "🔥" if deal["discount_pct"] >= 25 else "✅"
    msg = f"{emoji} *{deal['discount_pct']}% BMV Deal*\n\n📍 {deal['address']}, {deal['postcode']}\n🏠 {deal['prop_type'].title()}\n💷 Asking: £{deal['price']:,}\n📊 Market: £{deal['market_value']:,}\n💰 Equity: £{deal['day1_equity']:,}\n📈 Yield: {deal['gross_yield']}%\n🔗 [View]({deal['url']})"
    try:
        requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage", json={"chat_id":TELEGRAM_CHAT,"text":msg,"parse_mode":"Markdown"}, timeout=10)
        log.info("Telegram sent")
    except Exception as e:
        log.warning(f"Telegram error: {e}")

def main():
    log.info("=== DealSource scan starting ===")
    db = init_firebase()
    all_listings = []
    for pc in POSTCODES:
        log.info(f"--- {pc} ---")
        all_listings += scrape_rightmove(pc)
        all_listings += scrape_onthemarket(pc)
        time.sleep(2)
    seen, unique = set(), []
    for l in all_listings:
        if l["url"] not in seen:
            seen.add(l["url"]); unique.append(l)
    log.info(f"Unique listings: {len(unique)}")
    new_deals = 0
    for listing in unique:
        deal = calculate_bmv(listing)
        if not deal: continue
        if save_deal(db, deal):
            send_telegram(deal); new_deals += 1
        time.sleep(1)
    db.collection("meta").document("last_scan").set({"scanned_at":datetime.utcnow().isoformat(),"listings_checked":len(unique),"new_deals":new_deals,"postcodes":POSTCODES})
    log.info(f"=== Done. {new_deals} new deals ===")

if __name__ == "__main__":
    main()
