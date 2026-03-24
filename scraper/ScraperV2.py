# scraper/scraperV2.py
import sys, os
os.environ["PYTHONIOENCODING"] = "utf-8"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from playwright.sync_api import sync_playwright
import json, random, time, pyodbc
from datetime import datetime

BASE_DIR      = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH   = os.path.join(BASE_DIR, "config.json")
PROGRESS_FILE = os.path.join(BASE_DIR, "data", "progress.json")
BATCH_SIZE    = 50

DEFAULT_CATEGORIES = {
    "Home & Kitchen": "https://www.meesho.com/kitchen-utility/pl/66zv",
    "Women Ethnic":   "https://www.meesho.com/women-ethnic",
    "Women Western":  "https://www.meesho.com/women-western",
    "Men":            "https://www.meesho.com/men",
    "Beauty":         "https://www.meesho.com/beauty-and-personal-care",
}


def load_categories():
    if os.path.exists(CONFIG_PATH):
        try:
            cats = json.load(open(CONFIG_PATH))
            if cats:
                print(f"Loaded {len(cats)} categories")
                return cats
        except Exception:
            pass
    json.dump(DEFAULT_CATEGORIES, open(CONFIG_PATH, "w"), indent=2)
    return DEFAULT_CATEGORIES.copy()


def write_progress(status, products=0, category="", cat_idx=0, total_cats=1, done=False):
    try:
        os.makedirs(os.path.dirname(PROGRESS_FILE), exist_ok=True)
        json.dump({
            "status": status, "products": products,
            "category": category, "cat_idx": cat_idx,
            "total_cats": total_cats, "done": done,
            "ts": time.time()
        }, open(PROGRESS_FILE, "w"))
    except Exception:
        pass


def get_db():
    for drv in ["ODBC Driver 17 for SQL Server", "ODBC Driver 18 for SQL Server", "SQL Server"]:
        try:
            c = pyodbc.connect(
                f"DRIVER={{{drv}}};SERVER=ABHAY\\SQLEXPRESS;"
                "DATABASE=meesho products;Trusted_Connection=yes;"
            )
            print(f"DB connected: {drv}")
            return c
        except Exception:
            continue
    raise Exception("Cannot connect to SQL Server")


def setup_db(conn):
    cur = conn.cursor()
    cur.execute("""
    IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='products' AND xtype='U')
    CREATE TABLE products (
        product_id BIGINT PRIMARY KEY, name NVARCHAR(500),
        category NVARCHAR(100), sub_category NVARCHAR(100),
        current_price DECIMAL(10,2), rating DECIMAL(3,1),
        rating_count INT, image_url NVARCHAR(1000),
        scraped_count INT DEFAULT 1, last_seen DATETIME DEFAULT GETDATE()
    )""")
    cur.execute("""
    IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_NAME='products' AND COLUMN_NAME='scraped_count')
    ALTER TABLE products ADD scraped_count INT DEFAULT 1""")
    cur.execute("""
    IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='price_history' AND xtype='U')
    CREATE TABLE price_history (
        id INT IDENTITY PRIMARY KEY, product_id BIGINT,
        price DECIMAL(10,2), recorded_at DATETIME DEFAULT GETDATE()
    )""")
    conn.commit()
    print("DB ready")


def save_batch(cur, conn, products):
    if not products:
        return
    for p in products:
        pid   = p["id"]
        price = p["price"] if p["price"] else None
        cur.execute("""
        IF EXISTS (SELECT 1 FROM products WHERE product_id=?)
            UPDATE products SET name=?,category=?,sub_category=?,
            current_price=?,rating=?,rating_count=?,image_url=?,
            scraped_count=ISNULL(scraped_count,0)+1,last_seen=GETDATE()
            WHERE product_id=?
        ELSE
            INSERT INTO products(product_id,name,category,sub_category,
            current_price,rating,rating_count,image_url,scraped_count,last_seen)
            VALUES(?,?,?,?,?,?,?,?,1,GETDATE())
        """,
        pid, p["name"], p["category"], p["sub_category"],
        price, p["rating"], p["rating_count"], p["image_url"], pid,
        pid, p["name"], p["category"], p["sub_category"],
        price, p["rating"], p["rating_count"], p["image_url"])
        if price:
            cur.execute("INSERT INTO price_history(product_id,price) VALUES(?,?)", pid, price)
    conn.commit()


def parse_item(item, cat):
    return {
        "id":           item.get("id"),
        "name":         item.get("name") or "Unknown",
        "category":     cat,
        "sub_category": item.get("sub_sub_category_name") or "Uncategorized",
        "price":        item.get("min_catalog_price"),
        "rating": (
            item.get("supplier_reviews_summary", {}).get("average_rating") or
            item.get("catalog_reviews_summary", {}).get("average_rating")
        ),
        "rating_count": (
            item.get("supplier_reviews_summary", {}).get("rating_count") or
            item.get("catalog_reviews_summary", {}).get("rating_count") or 0
        ),
        "image_url": item.get("image"),
    }


def slow_scroll(page):
    for _ in range(8):
        page.mouse.wheel(0, 600)
        page.wait_for_timeout(350)


def try_click_more(page):
    for sel in [
        "button:has-text('Show More')", "button:has-text('Load More')",
        "button:has-text('SHOW MORE')", "button:has-text('LOAD MORE')",
        "[class*='ShowMore']", "[class*='show-more']",
    ]:
        try:
            btn = page.locator(sel)
            if btn.is_visible():
                btn.scroll_into_view_if_needed()
                page.wait_for_timeout(400)
                btn.click()
                print(f"  Clicked: {sel}")
                return True
        except Exception:
            continue
    return False


def scrape_meesho():
    CATEGORIES = load_categories()
    all_products = []
    seen_ids     = set()
    saved_ids    = set()

    conn = get_db()
    setup_db(conn)
    cur  = conn.cursor()

    total_cats = len(CATEGORIES)
    write_progress("Starting...", total_cats=total_cats)
    t0 = time.time()

    with sync_playwright() as p:
        # Connect to Chrome — retry 15 times over 30 seconds
        browser = None
        for attempt in range(15):
            try:
                browser = p.chromium.connect_over_cdp("http://localhost:9222")
                print(f"Connected to Chrome (attempt {attempt+1})")
                break
            except Exception:
                if attempt < 14:
                    print(f"Waiting for Chrome... {attempt+1}/15")
                    time.sleep(2)
                else:
                    raise Exception(
                        "Cannot connect to Chrome.\n"
                        "Run start_chrome.bat first, then retry."
                    )

        context = browser.contexts[0]
        page    = context.pages[0]

        current_cat = {"name": ""}

        def on_response(response):
            try:
                if response.status != 200:
                    return
                if "application/json" not in response.headers.get("content-type", ""):
                    return
                data = response.json()
                if not isinstance(data, dict) or "catalogs" not in data:
                    return
                new = 0
                for item in data["catalogs"]:
                    pid = item.get("id")
                    if not pid or pid in seen_ids:
                        continue
                    seen_ids.add(pid)
                    all_products.append(parse_item(item, current_cat["name"]))
                    new += 1
                if new:
                    print(f"  +{new} products (total: {len(all_products)})")
            except Exception:
                pass

        page.on("response", on_response)

        for idx, (cat_name, url) in enumerate(CATEGORIES.items()):
            current_cat["name"] = cat_name
            print(f"\nScraping {idx+1}/{total_cats}: {cat_name}")
            write_progress(f"Loading {cat_name}...", len(all_products),
                           cat_name, idx, total_cats)

            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(4000)
            except Exception as e:
                print(f"  Page load failed: {e}")
                continue

            no_btn = 0
            for scroll_i in range(200):
                write_progress(
                    f"{cat_name} — scroll {scroll_i+1}",
                    len(all_products), cat_name, idx, total_cats
                )
                slow_scroll(page)
                page.wait_for_timeout(random.randint(900, 1800))

                if try_click_more(page):
                    no_btn = 0
                    page.wait_for_timeout(random.randint(1800, 3000))
                else:
                    no_btn += 1
                    if no_btn >= 3:
                        print("  End of products")
                        break
                    page.wait_for_timeout(1200)

            # Save unsaved products to DB
            unsaved = [p for p in all_products if p["id"] not in saved_ids]
            if unsaved:
                print(f"  Saving {len(unsaved)} products...")
                for i in range(0, len(unsaved), BATCH_SIZE):
                    try:
                        save_batch(cur, conn, unsaved[i:i+BATCH_SIZE])
                        for p in unsaved[i:i+BATCH_SIZE]:
                            saved_ids.add(p["id"])
                    except Exception as e:
                        print(f"  DB error: {e}")

    cur.close()
    conn.close()

    os.makedirs("data", exist_ok=True)
    json.dump(all_products, open("data/products.json", "w", encoding="utf-8"),
              indent=2, ensure_ascii=False)

    elapsed = time.time() - t0
    write_progress(f"Done! {len(all_products)} products in {elapsed:.0f}s",
                   len(all_products), done=True,
                   total_cats=total_cats, cat_idx=total_cats)
    print(f"\nDone! {len(all_products)} products in {elapsed:.1f}s")


if __name__ == "__main__":
    scrape_meesho()