
import os
import json
import re
import requests
from bs4 import BeautifulSoup
from urllib.parse import quote

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

SEARCH_TERMS = [
    "mobile",
    "laptop",
    "electronics",
    "home appliances",
    "shoes",
    "watches",
    "fashion",
    "furniture"
]

SEEN_FILE = "seen_deals.json"

def load_seen():
    try:
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    except:
        return set()

def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen), f)

def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    response = requests.post(
        url,
        data={"chat_id": CHAT_ID, "text": message},
        timeout=20
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")

def find_deals(keyword):
    url = "https://www.flipkart.com/search?q=" + quote(keyword)

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
        )
    }

    response = requests.get(url, headers=headers, timeout=25)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    deals = []

    cards = soup.select("._1AtVbE, ._2kHMtA, ._4ddWXP, ._1xHGtK")
print(f"{keyword}: Product cards found = {len(cards)}")
    for card in cards:
        link = card.select_one("a[href]")
        price_tag = card.select_one("._30jeq3")
        old_price_tag = card.select_one("._3I9_wc")

        if not link or not price_tag or not old_price_tag:
            continue

        title_tag = card.select_one("._4rR01T, .s1Q9rs")
        title = (
            title_tag.get_text(" ", strip=True)
            if title_tag else link.get("title", "Flipkart Product")
        )

        def get_price(tag):
            digits = re.sub(r"[^\d]", "", tag.get_text())
            return int(digits) if digits else 0

        price = get_price(price_tag)
        old_price = get_price(old_price_tag)

        if price <= 0 or old_price <= price:
            continue

        discount = round((old_price - price) * 100 / old_price)

        if discount >= 80:
            product_url = link.get("href", "")
            if product_url.startswith("/"):
                product_url = "https://www.flipkart.com" + product_url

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
    found = 0

    for keyword in SEARCH_TERMS:
        try:
            deals = find_deals(keyword)

            for deal in deals:
                deal_id = deal["url"]

                if deal_id in seen:
                    continue

                message = (
                    "🔥 FLIPKART DEAL ALERT 🔥\n\n"
                    f"Product: {deal['title']}\n"
                    f"Old Price: ₹{deal['old_price']}\n"
                    f"Current Price: ₹{deal['price']}\n"
                    f"Discount: {deal['discount']}%\n\n"
                    f"Buy Link: {deal['url']}\n\n"
                    "Deal Hunter Pro"
                )

                send_telegram(message)
                seen.add(deal_id)
                found += 1

        except Exception as e:
            print(f"Search failed for {keyword}: {e}")

    save_seen(seen)
    print(f"New deals sent: {found}")

if __name__ == "__main__":
    main()
