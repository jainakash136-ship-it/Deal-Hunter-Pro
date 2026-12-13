import os
import json
import requests
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

def send_alert(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    requests.post(url, data={
        "chat_id": CHAT_ID,
        "text": message
    }, timeout=20)

def get_price(url):
    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    response = requests.get(
        url, headers=headers, timeout=20
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    meta = soup.find(
        "meta", property="product:price:amount"
    )

    if meta and meta.get("content"):
        return float(meta["content"])

    for script in soup.find_all(
        "script", type="application/ld+json"
    ):
        try:
            data = json.loads(script.string or script.get_text())
            items = data if isinstance(data, list) else [data]

            for item in items:
                offers = item.get("offers", {})
                if isinstance(offers, list):
                    offers = offers[0]

                price = offers.get("price")
                if price:
                    return float(price)
        except Exception:
            continue

    return None

def main():
    with open("products.json", encoding="utf-8") as f:
        products = json.load(f)

    for product in products:
        try:
            price = get_price(product["url"])

            if price is None:
                print("Price not found:", product["name"])
                continue

            print(product["name"], price)

            if price <= product["target_price"]:
                send_alert(
                    f"🔥 DEAL ALERT!\n"
                    f"{product['name']}\n"
                    f"Price: ₹{price}\n"
                    f"Target: ₹{product['target_price']}\n"
                    f"{product['url']}"
                )

        except Exception as e:
            print("Error:", e)

if __name__ == "__main__":
    main()
