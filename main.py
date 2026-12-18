
import os
import re
import json
import time
import requests

from bs4 import BeautifulSoup
from urllib.parse import quote, urljoin

# ==========================================
# DEAL HUNTER PRO
# FLIPKART DEAL SCANNER
# TELEGRAM AUTO ALERT
# ==========================================

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

MIN_DISCOUNT = 80

SEARCH_TERMS = [
    "mobile",
    "laptop",
    "electronics",
    "television",
    "refrigerator",
    "washing machine",
    "shoes",
    "watches",
    "home appliances",
    "furniture",
    "fashion",
    "headphones"
]

SEEN_FILE = "seen_deals.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-IN,en;q=0.9",
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    )
}

session = requests.Session()
session.headers.update(HEADERS)


# ==========================================
# PRICE CONVERSION
# ==========================================

def money(value):
    if value is None:
        return 0

    if isinstance(value, (int, float)):
        return int(value)

    value = str(value)
    value = value.replace(",", "")

    match = re.search(r"\d+(?:\.\d+)?", value)

    if match:
        return int(float(match.group()))

    return 0


# ==========================================
# OLD DEAL DATABASE
# ==========================================

def load_seen():

    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

            if isinstance(data, list):
                return set(data)

            return set()

    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):

    try:
        with open(SEEN_FILE, "w", encoding="utf-8") as file:
            json.dump(list(seen), file)

    except Exception as error:
        print("DATABASE SAVE ERROR:", error)


# ==========================================
# TELEGRAM ALERT
# ==========================================

def send_telegram(message):

    if not BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN missing")

    if not CHAT_ID:
        raise RuntimeError("TELEGRAM_CHAT_ID missing")

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendMessage"
    )

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": message,
            "disable_web_page_preview": False
        },
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(
            "Telegram API Error: " + str(result)
        )

    print("TELEGRAM MESSAGE SENT")


# ==========================================
# DISCOUNT CALCULATOR
# ==========================================

def add_deal(
    deals,
    title,
    price,
    old_price,
    product_url
):

    price = money(price)
    old_price = money(old_price)

    if not title:
        return

    if price <= 0 or old_price <= 0:
        return

    if old_price <= price:
        return

    discount = round(
        (old_price - price) * 100 / old_price
    )

    if discount < MIN_DISCOUNT:
        return

    if not product_url:
        return

    if "/p/" not in product_url:
        return

    deals.append({
        "title": title[:180],
        "price": price,
        "old_price": old_price,
        "discount": discount,
        "url": product_url
    })


# ==========================================
# JSON-LD PRODUCT SCANNER
# ==========================================

def scan_jsonld(soup):

    deals = []

    def walk(data):

        if isinstance(data, list):

            for item in data:
                walk(item)

            return

        if not isinstance(data, dict):
            return

        item_type = data.get("@type", "")

        if isinstance(item_type, list):
            is_product = "Product" in item_type
        else:
            is_product = item_type == "Product"

        if is_product:

            offers = data.get("offers", {})

            if isinstance(offers, list):
                offers = offers[0] if offers else {}

            if isinstance(offers, dict):

                title = data.get("name", "")
                url = data.get("url", "")

                price = offers.get("price", 0)
                old_price = 0

                specifications = offers.get(
                    "priceSpecification", []
                )

                if isinstance(specifications, dict):
                    specifications = [specifications]

                for spec in specifications:

                    if not isinstance(spec, dict):
                        continue

                    price_type = str(
                        spec.get("priceType", "")
                    ).lower()

                    if (
                        "list" in price_type
                        or "msrp" in price_type
                    ):
                        old_price = spec.get("price", 0)

                if not old_price:
                    old_price = (
                        offers.get("highPrice", 0)
                    )

                if url:

                    product_url = urljoin(
                        "https://www.flipkart.com",
                        url
                    )

                    add_deal(
                        deals,
                        title,
                        price,
                        old_price,
                        product_url
                    )

        for value in data.values():

            if isinstance(value, (dict, list)):
                walk(value)

    for script in soup.select(
        'script[type="application/ld+json"]'
    ):

        try:

            data = json.loads(
                script.string or script.get_text()
            )

            walk(data)

        except (json.JSONDecodeError, TypeError):
            continue

    return deals


# ==========================================
# HTML PRODUCT SCANNER
# ==========================================

def scan_html(soup):

    deals = []

    product_links = soup.select(
        'a[href*="/p/"]'
    )

    print(
        "PRODUCT LINKS FOUND:",
        len(product_links)
    )

    checked_urls = set()

    for link in product_links:

        href = link.get("href", "")

        product_url = urljoin(
            "https://www.flipkart.com",
            href
        )

        if product_url in checked_urls:
            continue

        checked_urls.add(product_url)

        title = (
            link.get("title")
            or link.get_text(" ", strip=True)
        )

        if not title or len(title) < 3:
            continue

        parent = link

        for _ in range(8):

            if parent.parent:
                parent = parent.parent

            price_tags = parent.select(
                '[class*="price"],'
                '[class*="Price"]'
            )

            current_price = 0

            for tag in price_tags:

                classes = " ".join(
                    tag.get("class", [])
                ).lower()

                if any(word in classes for word in [
                    "strike",
                    "mrp",
                    "old",
                    "original"
                ]):
                    continue

                found = re.search(
                    r"₹\s*([\d,]+)",
                    tag.get_text(" ", strip=True)
                )

                if found:

                    current_price = money(
                        found.group(1)
                    )

                    break

            old_price = 0

            old_tags = parent.select(
                "del, s, strike,"
                '[class*="strike"],'
                '[class*="mrp"],'
                '[class*="oldPrice"],'
                '[class*="old-price"]'
            )

            for tag in old_tags:

                found = re.search(
                    r"₹\s*([\d,]+)",
                    tag.get_text(" ", strip=True)
                )

                if found:

                    old_price = money(
                        found.group(1)
                    )

                    break

            if current_price and old_price:

                add_deal(
                    deals,
                    title,
                    current_price,
                    old_price,
                    product_url
                )

                break

    return deals


# ==========================================
# FLIPKART SEARCH
# ==========================================

def find_deals(keyword):

    search_url = (
        "https://www.flipkart.com/search?q="
        + quote(keyword)
    )

    print("\n================================")
    print("SEARCHING:", keyword)
    print("URL:", search_url)
    print("================================")

    response = session.get(
        search_url,
        timeout=35
    )

    print(
        "HTTP STATUS:",
        response.status_code
    )

    print(
        "PAGE SIZE:",
        len(response.text)
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    page_title = (
        soup.title.get_text(strip=True)
        if soup.title
        else "No title"
    )

    print("PAGE TITLE:", page_title)

    jsonld_deals = scan_jsonld(soup)

    print(
        "JSON-LD DEALS:",
        len(jsonld_deals)
    )

    html_deals = scan_html(soup)

    print(
        "HTML DEALS:",
        len(html_deals)
    )

    all_deals = {}

    for deal in jsonld_deals + html_deals:

        all_deals[deal["url"]] = deal

    result = list(all_deals.values())

    print(
        "PRODUCT DEALS FOUND:",
        len(result)
    )

    return result


# ==========================================
# MAIN SCANNER
# ==========================================

def main():

    seen = load_seen()
    new_seen = set(seen)

    total_found = 0
    total_sent = 0
    total_products = 0

    print("================================")
    print("DEAL HUNTER PRO STARTED")
    print("FLIPKART DEAL SCANNER")
    print("MINIMUM DISCOUNT:", MIN_DISCOUNT, "%")
    print("CATEGORIES:", len(SEARCH_TERMS))
    print("================================")

    for keyword in SEARCH_TERMS:

        try:

            deals = find_deals(keyword)

            print(
                "ELIGIBLE DEALS:",
                len(deals)
            )

            total_products += len(deals)

            for deal in deals:

                deal_id = deal["url"]

                if deal_id in new_seen:
                    print(
                        "OLD DEAL SKIPPED:",
                        deal["title"]
                    )

                    continue

                message = (
                    "🔥 FLIPKART DEAL ALERT 🔥\n\n"
                    f"Product: {deal['title']}\n\n"
                    f"Old Price: ₹{deal['old_price']}\n"
                    f"Current Price: ₹{deal['price']}\n"
                    f"Discount: {deal['discount']}% OFF\n\n"
                    f"Buy Link:\n{deal['url']}\n\n"
                    "Deal Hunter Pro"
                )

                total_found += 1

                try:

                    send_telegram(message)

                    new_seen.add(deal_id)
                    total_sent += 1

                    print(
                        "TELEGRAM ALERT SENT:",
                        deal["title"]
                    )

                    time.sleep(1)

                except Exception as error:

                    print(
                        "TELEGRAM ERROR:",
                        error
                    )

        except requests.RequestException as error:

            print(
                "FLIPKART REQUEST ERROR:",
                keyword,
                error
            )

        except Exception as error:

            print(
                "SEARCH ERROR:",
                keyword,
                error
            )

        time.sleep(3)

    save_seen(new_seen)

    print("================================")
    print("TOTAL PRODUCTS:", total_products)
    print("NEW DEALS FOUND:", total_found)
    print("TELEGRAM ALERTS SENT:", total_sent)
    print("DEAL HUNTER PRO FINISHED")
    print("================================")


# ==========================================
# START APPLICATION
# ==========================================

if __name__ == "__main__":

    try:
        main()

    except Exception as error:

        print("FATAL ERROR:", error)

        try:
            send_telegram(
                "⚠️ DEAL HUNTER PRO ERROR\n\n"
                + str(error)
            )

        except Exception:
            pass

        raise
