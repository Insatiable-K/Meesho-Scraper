# scraper/playwright_meesho.py

from playwright.sync_api import sync_playwright
import json
import os
from datetime import datetime


def scrape_meesho():

    all_products = []
    seen_ids = set()

    with sync_playwright() as p:
        # 🔥 Connect to your REAL Chrome session (already running)
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]
        page = context.pages[0]

        print("✅ Connected to real browser")

        # 🔥 API RESPONSE LISTENER
        def handle_response(response):
            try:
                if response.status != 200:
                    return

                if "application/json" not in response.headers.get("content-type", ""):
                    return

                data = response.json()

                if isinstance(data, dict) and "catalogs" in data:
                    print("📦 Products batch detected")

                    for item in data.get("catalogs", []):
                        pid = item.get("id")

                        if not pid or pid in seen_ids:
                            continue

                        seen_ids.add(pid)

                        product = {
                            "id": pid,
                            "name": item.get("name"),
                            "price": item.get("min_catalog_price"),
                            "rating": (
                                item.get("supplier_reviews_summary", {}).get("average_rating")
                                or item.get("catalog_reviews_summary", {}).get("average_rating")
                            ),
                            "rating_count": (
                                item.get("supplier_reviews_summary", {}).get("rating_count")
                                or item.get("catalog_reviews_summary", {}).get("rating_count")
                            ),
                            "image_url": item.get("image"),
                            "scraped_at": datetime.now().isoformat(),
                        }

                        all_products.append(product)

            except Exception as e:
                print("Parse error:", e)

        page.on("response", handle_response)

        print("🚀 Start loading products...")

        # 🔥 LOAD MORE LOOP
        for i in range(500):  # increase if needed
            print(f"Iteration {i+1}")

            # Scroll to trigger UI updates
            page.mouse.wheel(0, 8000)
            page.wait_for_timeout(1500)

            try:
                button = page.locator("button:has-text('Load More')")

                if button.is_visible():
                    print("👉 Clicking Load More")
                    button.click()
                    page.wait_for_timeout(3000)
                else:
                    print("✅ No more button — end reached")
                    break

            except Exception as e:
                print("⚠️ Click issue:", e)
                break

        print(f"\n📊 Total products collected: {len(all_products)}")

    # 🔥 SAVE OUTPUT
    os.makedirs("data", exist_ok=True)

    with open("data/products.json", "w", encoding="utf-8") as f:
        json.dump(all_products, f, indent=2, ensure_ascii=False)

    print("💾 Saved to data/products.json")


if __name__ == "__main__":
    scrape_meesho()