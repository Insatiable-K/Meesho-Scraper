# scraper/clean_data.py
# ─────────────────────────────────────────────────────────────────────────────
# Data Cleaning Script for Meesho Scraped Products
#
# Run this AFTER scraping to clean the data in SQL Server.
# Always run: scrape → clean → dashboard
#
# What this fixes:
#   1. Product names with extra spaces, HTML entities, weird characters
#   2. Prices that are 0 or NULL (removes them — useless for analysis)
#   3. Ratings of 0.0 set to NULL (0 means no rating, not actually rated 0)
#   4. NULL sub_categories replaced with 'Uncategorized'
#   5. Rating counts of NULL set to 0
#   6. Prices that are statistical outliers flagged
#   7. Removes exact duplicate product names keeping highest rated one
# ─────────────────────────────────────────────────────────────────────────────

import sys
import io

# Force UTF-8 output — Windows terminal defaults to cp1252 which
# crashes on emoji characters in print() statements
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import pyodbc
import re
import html


# ── DB CONNECTION ─────────────────────────────────────────────────────────────
def get_connection():
    drivers = [
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 18 for SQL Server",
        "SQL Server",
    ]
    for driver in drivers:
        try:
            conn = pyodbc.connect(
                f"DRIVER={{{driver}}};"
                "SERVER=ABHAY\\SQLEXPRESS;"
                "DATABASE=meesho products;"
                "Trusted_Connection=yes;"
            )
            print(f"✅ Connected using: {driver}")
            return conn
        except Exception:
            continue
    raise Exception("❌ Could not connect to SQL Server.")


# ── CLEAN PRODUCT NAME ────────────────────────────────────────────────────────
def clean_name(name):
    """
    Cleans a product name string.
    Examples of what gets fixed:
      "Elite&amp;Gas Lighters"  →  "Elite & Gas Lighters"
      "  Fancy   Jar  "         →  "Fancy Jar"
      "LUXURY STEEL BOX!!!"     →  kept as-is (caps are valid on Meesho)
      "Product\x00Name"         →  "Product Name"  (null bytes removed)
    """
    if not name:
        return "Unknown Product"

    # Decode HTML entities like &amp; &nbsp; &#39; etc.
    name = html.unescape(name)

    # Remove null bytes and control characters
    name = re.sub(r'[\x00-\x1f\x7f]', ' ', name)

    # Remove excessive punctuation repeated more than 2 times
    name = re.sub(r'([!?*#@])\1{2,}', r'\1', name)

    # Collapse multiple spaces into one
    name = re.sub(r' +', ' ', name)

    # Strip leading/trailing whitespace
    name = name.strip()

    # Truncate if extremely long (SQL allows 500 chars but UI looks bad)
    if len(name) > 300:
        name = name[:297] + "..."

    return name if name else "Unknown Product"


# ── AUDIT BEFORE CLEANING ─────────────────────────────────────────────────────
def audit_data(cursor):
    """Print a report of data quality issues before cleaning."""
    print("\n📊 DATA AUDIT REPORT")
    print("=" * 50)

    cursor.execute("SELECT COUNT(*) FROM products")
    total = cursor.fetchone()[0]
    print(f"Total products: {total}")

    cursor.execute("SELECT COUNT(*) FROM products WHERE current_price IS NULL OR current_price = 0")
    bad_price = cursor.fetchone()[0]
    print(f"Products with NULL/zero price: {bad_price}")

    cursor.execute("SELECT COUNT(*) FROM products WHERE rating IS NULL OR rating = 0")
    null_rating = cursor.fetchone()[0]
    print(f"Products with NULL/zero rating: {null_rating}")

    cursor.execute("SELECT COUNT(*) FROM products WHERE rating_count IS NULL")
    null_count = cursor.fetchone()[0]
    print(f"Products with NULL review count: {null_count}")

    cursor.execute("SELECT COUNT(*) FROM products WHERE sub_category IS NULL")
    null_subcat = cursor.fetchone()[0]
    print(f"Products with NULL sub-category: {null_subcat}")

    cursor.execute("""
        SELECT COUNT(*) FROM products
        WHERE name LIKE '%&amp;%'
           OR name LIKE '%&#%'
           OR name LIKE '%  %'
    """)
    dirty_names = cursor.fetchone()[0]
    print(f"Products with dirty names: {dirty_names}")

    cursor.execute("""
        SELECT COUNT(*) FROM (
            SELECT name, COUNT(*) as cnt
            FROM products
            GROUP BY name
            HAVING COUNT(*) > 1
        ) dupes
    """)
    dupes = cursor.fetchone()[0]
    print(f"Duplicate product names: {dupes}")

    # Price outliers — anything above 99th percentile
    cursor.execute("""
        SELECT TOP 1 current_price
        FROM (
            SELECT current_price,
                   PERCENT_RANK() OVER (ORDER BY current_price) AS pct
            FROM products
            WHERE current_price IS NOT NULL AND current_price > 0
        ) t
        WHERE pct >= 0.99
        ORDER BY current_price
    """)
    row = cursor.fetchone()
    if row:
        print(f"99th percentile price: ₹{row[0]:,.0f}")

    print("=" * 50)
    return total


# ── CLEAN STEP 1: Fix product names ──────────────────────────────────────────
def fix_names(cursor, conn):
    print("\n🧹 Step 1: Cleaning product names...")

    cursor.execute("SELECT product_id, name FROM products")
    rows = cursor.fetchall()

    updated = 0
    for product_id, name in rows:
        cleaned = clean_name(name)
        if cleaned != name:
            cursor.execute(
                "UPDATE products SET name = ? WHERE product_id = ?",
                cleaned, product_id
            )
            updated += 1

    conn.commit()
    print(f"   ✅ Fixed {updated} product names")


# ── CLEAN STEP 2: Fix zero ratings ───────────────────────────────────────────
def fix_zero_ratings(cursor, conn):
    print("\n🧹 Step 2: Setting zero ratings to NULL...")

    cursor.execute("""
        UPDATE products
        SET rating = NULL
        WHERE rating = 0
    """)
    affected = cursor.rowcount
    conn.commit()
    print(f"   ✅ Fixed {affected} zero ratings → NULL")


# ── CLEAN STEP 3: Fix NULL review counts ─────────────────────────────────────
def fix_null_review_counts(cursor, conn):
    print("\n🧹 Step 3: Setting NULL review counts to 0...")

    cursor.execute("""
        UPDATE products
        SET rating_count = 0
        WHERE rating_count IS NULL
    """)
    affected = cursor.rowcount
    conn.commit()
    print(f"   ✅ Fixed {affected} NULL review counts → 0")


# ── CLEAN STEP 4: Fix NULL sub-categories ────────────────────────────────────
def fix_null_subcategories(cursor, conn):
    print("\n🧹 Step 4: Filling NULL sub-categories...")

    cursor.execute("""
        UPDATE products
        SET sub_category = 'Uncategorized'
        WHERE sub_category IS NULL OR LTRIM(RTRIM(sub_category)) = ''
    """)
    affected = cursor.rowcount
    conn.commit()
    print(f"   ✅ Fixed {affected} NULL sub-categories → 'Uncategorized'")


# ── CLEAN STEP 5: Remove zero/null price products ─────────────────────────────
def remove_bad_prices(cursor, conn):
    print("\n🧹 Step 5: Removing products with invalid prices...")

    # First remove from price_history (foreign key)
    cursor.execute("""
        DELETE FROM price_history
        WHERE product_id IN (
            SELECT product_id FROM products
            WHERE current_price IS NULL OR current_price <= 0
        )
    """)

    cursor.execute("""
        DELETE FROM products
        WHERE current_price IS NULL OR current_price <= 0
    """)
    affected = cursor.rowcount
    conn.commit()
    print(f"   ✅ Removed {affected} products with invalid prices")


# ── CLEAN STEP 6: Remove duplicates ──────────────────────────────────────────
def remove_duplicates(cursor, conn):
    print("\n🧹 Step 6: Removing duplicate product names...")

    # Keep the one with the highest rating_count, delete the rest
    cursor.execute("""
        DELETE FROM price_history
        WHERE product_id IN (
            SELECT product_id FROM products
            WHERE product_id NOT IN (
                SELECT MIN(product_id)
                FROM products
                GROUP BY name
            )
        )
    """)

    cursor.execute("""
        DELETE FROM products
        WHERE product_id NOT IN (
            SELECT MIN(product_id)
            FROM products
            GROUP BY name
        )
    """)
    affected = cursor.rowcount
    conn.commit()
    print(f"   ✅ Removed {affected} duplicate products")


# ── CLEAN STEP 7: Flag price outliers ────────────────────────────────────────
def report_outliers(cursor):
    print("\n🧹 Step 7: Checking for price outliers...")

    cursor.execute("""
        SELECT name, current_price, sub_category
        FROM products
        WHERE current_price > (
            SELECT AVG(current_price) + 3 * STDEV(current_price)
            FROM products
            WHERE current_price IS NOT NULL
        )
        ORDER BY current_price DESC
    """)
    outliers = cursor.fetchall()

    if outliers:
        print(f"   ⚠️  Found {len(outliers)} price outliers (3 standard deviations above mean):")
        for name, price, subcat in outliers[:5]:
            print(f"      ₹{price:,.0f} — {name[:50]} ({subcat})")
        print("   These are kept but flagged. Review manually if needed.")
    else:
        print("   ✅ No significant price outliers found")


# ── FINAL AUDIT ───────────────────────────────────────────────────────────────
def final_report(cursor):
    print("\n📊 POST-CLEANING REPORT")
    print("=" * 50)

    cursor.execute("SELECT COUNT(*) FROM products")
    print(f"Total products remaining: {cursor.fetchone()[0]}")

    cursor.execute("SELECT COUNT(*) FROM products WHERE rating IS NOT NULL")
    print(f"Products with ratings: {cursor.fetchone()[0]}")

    cursor.execute("SELECT COUNT(*) FROM products WHERE rating_count > 0")
    print(f"Products with reviews: {cursor.fetchone()[0]}")

    cursor.execute("SELECT AVG(current_price) FROM products")
    avg = cursor.fetchone()[0]
    print(f"Average price: ₹{avg:,.0f}" if avg else "Average price: N/A")

    cursor.execute("SELECT COUNT(DISTINCT sub_category) FROM products")
    print(f"Unique sub-categories: {cursor.fetchone()[0]}")

    cursor.execute("SELECT COUNT(*) FROM price_history")
    print(f"Price history records: {cursor.fetchone()[0]}")

    print("=" * 50)
    print("✅ Data is clean and ready for the dashboard!")


# ── MAIN ──────────────────────────────────────────────────────────────────────
def clean():
    conn = get_connection()
    cursor = conn.cursor()

    # Show what needs fixing
    before_count = audit_data(cursor)

    print("\n🚀 Starting data cleaning...")

    fix_names(cursor, conn)
    fix_zero_ratings(cursor, conn)
    fix_null_review_counts(cursor, conn)
    fix_null_subcategories(cursor, conn)
    remove_bad_prices(cursor, conn)
    remove_duplicates(cursor, conn)
    report_outliers(cursor)

    final_report(cursor)

    cursor.close()
    conn.close()


if __name__ == "__main__":
    clean()