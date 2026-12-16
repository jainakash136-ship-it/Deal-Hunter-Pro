
import os
import re
import json
import time
import requests

from bs4 import BeautifulSoup
from urllib.parse import quote, urljoin

# =============== SETTINGS ===============

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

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
    "Accept-Language": "en-IN,en;q=0.9"
}

session = requests.Session()
session.headers.update(HEADERS)


# =============== HELPERS ===============

def money(value):
    if value is None:
        return 0

    if isinstance(value, (int, float)):
        return int(value)

    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else 0


def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(list(seen), f)


def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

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

    if not response.json().get("ok"):
        raise RuntimeError("Telegram message failed")


def add_deal(deals, title, price, old_price, product_url):
    price = money(price)
    old_price = money(old_price)

    if not title or price <= 0 or old_price <= price:
        return

    discount = round(
        (old_price - price) * 100 / old_price
    )

    if discount < MIN_DISCOUNT:
        return

    if not product_url or "/p/" not in product_url:
        return

    deals.append({
        "title": title[:180],
        "price": price,
        "old_price": old_price,
        "discount": discount,
        "url": product_url
    })


# =============== JSON-LD SCANNER ===============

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
                price = offers.get("price", "")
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

                    if "list" in price_type or "msrp" in price_type:
                        old_price = spec.get("price", 0)

                if url:
                    product_url = urljoin(
                        "https://www.flipkart.com", url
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


# =============== HTML SCANNER + DEBUG ===============

def scan_html(soup):
    deals = []

    product_links = soup.select('a[href*="/p/"]')

    print("Product Links Found:", len(product_links))

    # DEBUG: Print first three product cards
    for link in product_links[:3]:

        print("\n========== DEBUG PRODUCT ==========")

        print(
            "DEBUG TITLE:",
            link.get_text(" ", strip=True)[:200]
        )

        print(
            "DEBUG LINK:",
            link.get("href")
        )

        parent = link

        for _ in range(5):
            if parent.parent:
                parent = parent.parent

        print("DEBUG PRODUCT DATA:")
        print(
            parent.get_text(" ", strip=True)[:700]
        )

        print("===================================")

    checked_urls = set()

    for link in product_links:
        href = link.get("href", "")

        product_url = urljoin(
            "https://www.flipkart.com", href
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
                '[class*="price"], [class*="Price"]'
            )

            current_price = 0

            for tag in price_tags:
                classes = " ".join(
                    tag.get("class", [])
                ).lower()

                if any(word in classes for word in [
                    "strike", "mrp", "old", "original"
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
                "del, s, strike, "
                '[class*="strike"], [class*="mrp"], '
                '[class*="oldPrice"], [class*="old-price"]'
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


# =============== FLIPKART SEARCH ===============

def find_deals(keyword):
    search_url = (
        "https://www.flipkart.com/search?q="
        + quote(keyword)
    )

    print("\nSearching:", keyword)

    response = session.get(
        search_url,
        timeout=35
    )

    print("HTTP Status:", response.status_code)
    print("Page Size:", len(response.text))

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    page_title = (
        soup.title.get_text(strip=True)
        if soup.title else "No title"
    )

    print("Page Title:", page_title)

    jsonld_deals = scan_jsonld(soup)

    print(
        "JSON-LD Deals:",
        len(jsonld_deals)
    )

    html_deals = scan_html(soup)

    print(
        "HTML Deals:",
        len(html_deals)
    )

    all_deals = {}

    for deal in jsonld_deals + html_deals:
        all_deals[deal["url"]] = deal

    result = list(all_deals.values())

    print(
        "Product Deals Found:",
        len(result)
    )

    return result


# =============== MAIN PROGRAM ===============

def main():

    seen = load_seen()
    new_seen = set(seen)

    total_found = 0
    total_sent = 0

    print("================================")
    print("DEAL HUNTER PRO STARTED")
    print("FLIPKART DEAL SCANNER")
    print("Minimum Discount:", MIN_DISCOUNT, "%")
    print("================================")

    for keyword in SEARCH_TERMS:

        try:
            deals = find_deals(keyword)

            print(
                "Eligible Deals:",
                len(deals)
            )

            for deal in deals:

                deal_id = deal["url"]

                if deal_id in new_seen:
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
                        "Telegram Error:",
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

    save_seen(new_seen)

    print("================================")
    print("NEW DEALS FOUND:", total_found)
    print("TELEGRAM ALERTS SENT:", total_sent)
    print("DEAL HUNTER PRO FINISHED")
    print("================================")


if __name__ == "__main__":
    main()
