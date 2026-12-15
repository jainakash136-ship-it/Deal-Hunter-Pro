
import os
import re
import json
import requests
from bs4 import BeautifulSoup
from urllib.parse import quote, urljoin

# TELEGRAM SETTINGS
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# FLIPKART SETTINGS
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
    "Accept-Language": "en-US,en;q=0.9"
}


def load_seen():
    try:
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen), f)


def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": message
        },
        timeout=25
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError("Telegram API rejected the message")


def get_price(tag):
    if not tag:
        return 0

    digits = re.sub(
        r"[^\d]",
        "",
        tag.get_text(" ", strip=True)
    )

    return int(digits) if digits else 0


def find_deals(keyword):

    search_url = (
        "https://www.flipkart.com/search?q="
        + quote(keyword)
    )

    print("\nSearching:", keyword)

    response = requests.get(
        search_url,
        headers=HEADERS,
        timeout=30
    )

    print("HTTP Status:", response.status_code)
    print("Page Size:", len(response.text))

    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    page_title = soup.title.get_text(strip=True) if soup.title else "No title"
    print("Page Title:", page_title)

    cards = soup.select(
        "._1AtVbE, ._2kHMtA, ._4ddWXP, "
        "._1xHGtK, .slAVV4"
    )

    print("Product Cards Found:", len(cards))

    deals = []

    for card in cards:

        link = card.select_one("a[href]")

        price_tag = card.select_one(
            "._30jeq3, .Nx9bqj"
        )

        old_price_tag = card.select_one(
            "._3I9_wc, .yRaY8j"
        )

        if not link or not price_tag or not old_price_tag:
            continue

        title_tag = card.select_one(
            "._4rR01T, .s1Q9rs, .KzDlHZ"
        )

        title = (
            title_tag.get_text(" ", strip=True)
            if title_tag
            else link.get("title", "Flipkart Product")
        )

        price = get_price(price_tag)
        old_price = get_price(old_price_tag)

        if price <= 0 or old_price <= price:
            continue

        discount = round(
            (old_price - price) * 100 / old_price
        )

        if discount < MIN_DISCOUNT:
            continue

        product_url = urljoin(
            "https://www.flipkart.com",
            link.get("href", "")
        )

        if "/p/" not in product_url:
            continue

        deals.append({
            "title": title,
            "price": price,
            "old_price": old_price,
            "discount": discount,
            "url": product_url
        })

    return deals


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

            print("Eligible Deals:", len(deals))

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

                    print("TELEGRAM ALERT SENT:", deal["title"])

                except Exception as error:
                    print("Telegram Error:", error)

        except requests.RequestException as error:
            print("FLIPKART REQUEST ERROR:", keyword, error)

        except Exception as error:
            print("SEARCH ERROR:", keyword, error)

    save_seen(new_seen)

    print("================================")
    print("NEW DEALS FOUND:", total_found)
    print("TELEGRAM ALERTS SENT:", total_sent)
    print("DEAL HUNTER PRO FINISHED")
    print("================================")


if __name__ == "__main__":
    main()
