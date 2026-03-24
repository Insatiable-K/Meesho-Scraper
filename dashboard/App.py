# dashboard/app.py
import streamlit as st
import pyodbc
import pandas as pd
import plotly.express as px
import subprocess, sys, os, json, time, threading

st.set_page_config(page_title="Meesho Seller Intelligence",
                   page_icon="🛒", layout="wide")
st.markdown("<style>div[data-testid='stButton'] button{width:100%}</style>",
            unsafe_allow_html=True)

BASE_DIR      = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH   = os.path.join(BASE_DIR, "config.json")
PROGRESS_FILE = os.path.join(BASE_DIR, "data", "progress.json")
SCRAPER_PATH  = os.path.join(BASE_DIR, "scraper", "scraperV2.py")
CLEANER_PATH  = os.path.join(BASE_DIR, "scraper", "clean_data.py")
LOG_PATH      = os.path.join(BASE_DIR, "data", "scheduler.log")

DEFAULT_CATEGORIES = {
    "Home & Kitchen": "https://www.meesho.com/kitchen-utility/pl/66zv",
    "Women Ethnic":   "https://www.meesho.com/women-ethnic",
    "Women Western":  "https://www.meesho.com/women-western",
    "Men":            "https://www.meesho.com/men",
    "Beauty":         "https://www.meesho.com/beauty-and-personal-care",
}


# ── CONFIG ────────────────────────────────────────────────────────────────────
def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            return json.load(open(CONFIG_PATH))
        except Exception:
            pass
    json.dump(DEFAULT_CATEGORIES, open(CONFIG_PATH, "w"), indent=2)
    return DEFAULT_CATEGORIES.copy()

def save_config(cats):
    json.dump(cats, open(CONFIG_PATH, "w"), indent=2)

def read_progress():
    try:
        if os.path.exists(PROGRESS_FILE):
            return json.load(open(PROGRESS_FILE))
    except Exception:
        pass
    return {}


# ── DB ────────────────────────────────────────────────────────────────────────
def get_conn():
    for drv in ["ODBC Driver 17 for SQL Server",
                "ODBC Driver 18 for SQL Server", "SQL Server"]:
        try:
            return pyodbc.connect(
                f"DRIVER={{{drv}}};SERVER=ABHAY\\SQLEXPRESS;"
                "DATABASE=meesho products;Trusted_Connection=yes;timeout=5;")
        except Exception:
            continue
    return None

@st.cache_data(ttl=300)
def load_products():
    conn = get_conn()
    if not conn:
        return pd.DataFrame()
    try:
        df = pd.read_sql("""
            SELECT product_id, name, category, sub_category,
                   current_price, rating, rating_count,
                   ISNULL(scraped_count,1) as scraped_count,
                   image_url, last_seen
            FROM products ORDER BY rating_count DESC
        """, conn)
        conn.close()
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    df["product_id"]    = pd.to_numeric(df["product_id"],    errors="coerce").fillna(0).astype(int)
    df["name"]          = df["name"].fillna("Unknown").astype(str)
    df["category"]      = df["category"].fillna("Uncategorized").astype(str)
    df["sub_category"]  = df["sub_category"].fillna("Uncategorized").astype(str)
    df["image_url"]     = df["image_url"].fillna("").astype(str)
    df["current_price"] = pd.to_numeric(df["current_price"],  errors="coerce")
    df["rating"]        = pd.to_numeric(df["rating"],          errors="coerce")
    df["rating_count"]  = pd.to_numeric(df["rating_count"],   errors="coerce").fillna(0).astype(int)
    df["scraped_count"] = pd.to_numeric(df["scraped_count"],  errors="coerce").fillna(1).astype(int)
    return df

@st.cache_data(ttl=300)
def load_price_history():
    conn = get_conn()
    if not conn:
        return pd.DataFrame()
    try:
        df = pd.read_sql(
            "SELECT product_id,price,recorded_at FROM price_history "
            "ORDER BY product_id,recorded_at", conn)
        conn.close()
        return df
    except Exception:
        return pd.DataFrame()


# ── TREND SCORING ─────────────────────────────────────────────────────────────
def calc_score(row):
    s  = 0
    rc = int(row.get("rating_count", 0) or 0)
    if rc > 10000: s += 35
    elif rc > 5000: s += 28
    elif rc > 1000: s += 21
    elif rc > 500:  s += 14
    elif rc > 100:  s += 7

    r = row.get("rating") or 0
    if pd.notna(r) and r > 0:
        if r >= 4.5:    s += 25
        elif r >= 4.0:  s += 18
        elif r >= 3.5:  s += 10

    sc = int(row.get("scraped_count", 1) or 1)
    if sc >= 10: s += 25
    elif sc >= 7: s += 20
    elif sc >= 5: s += 15
    elif sc >= 3: s += 10
    elif sc >= 2: s += 5

    p = row.get("current_price") or 0
    if pd.notna(p) and p > 0:
        if p < 100:    s += 15
        elif p < 300:  s += 11
        elif p < 500:  s += 7
        elif p < 1000: s += 3
    return min(s, 100)

def trend_label(s):
    if s >= 70:   return "🔥 Hot"
    elif s >= 45: return "📈 Trending"
    elif s >= 25: return "✅ Stable"
    else:         return "💤 Low"


# ── SCRAPER LAUNCH ────────────────────────────────────────────────────────────
def launch_chrome(url):
    """Open Chrome with remote debugging. Works whether Chrome is open or not."""
    import subprocess
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    try:
        # Try to open a new tab in existing Chrome debug session
        import urllib.request
        urllib.request.urlopen("http://localhost:9222/json", timeout=2)
        # Chrome already running with debug — just navigate existing tab
        print("Chrome already running with debug port")
    except Exception:
        # Chrome not running — launch it
        subprocess.Popen([chrome, "--remote-debugging-port=9222", url])
        time.sleep(8)

result_holder = {"code": None}

def run_scraper_thread():
    r = subprocess.run(
        [sys.executable, "-u", SCRAPER_PATH],
        capture_output=True, text=True,
        encoding="utf-8", errors="replace"
    )
    result_holder["code"] = r.returncode

def run_cleaner():
    subprocess.run([sys.executable, CLEANER_PATH],
                   capture_output=True, text=True)


# ════════════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ════════════════════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("## 🛒 Seller Intelligence")
    st.markdown("---")

    # ── CATEGORY MANAGER ──────────────────────────────────────────────────────
    st.markdown("### 🌐 Categories (max 5)")
    cats = load_config()

    to_remove = None
    for name, url in cats.items():
        c1, c2 = st.columns([3, 1])
        with c1:
            st.markdown(f"**{name}**")
            st.caption(url[:45] + "..." if len(url) > 45 else url)
        with c2:
            if st.button("✕", key=f"rm_{name}"):
                to_remove = name
    if to_remove:
        del cats[to_remove]
        save_config(cats)
        st.rerun()

    if len(cats) < 5:
        with st.expander("➕ Add category"):
            nn = st.text_input("Name",  placeholder="e.g. Kids",   key="nn")
            nu = st.text_input("URL",   placeholder="https://www.meesho.com/...", key="nu")
            if st.button("Add", key="add_cat"):
                if nn and nu:
                    if not nu.startswith("https://www.meesho.com"):
                        st.error("Must be a meesho.com URL")
                    else:
                        cats[nn] = nu
                        save_config(cats)
                        st.success(f"Added {nn}")
                        st.rerun()
    else:
        st.caption("Max 5 categories reached. Remove one to add another.")

    st.markdown("---")

    # ── SCRAPER CONTROLS ──────────────────────────────────────────────────────
    st.markdown("### ⚡ Controls")
    st.caption("Make sure Chrome is open before clicking Refresh.")

    if st.button("🔄 Refresh Data", type="primary", use_container_width=True):

        # Step 1 — ensure Chrome is open
        first_url = list(cats.values())[0] if cats else "https://www.meesho.com"
        with st.spinner("Checking Chrome..."):
            launch_chrome(first_url)

        # Step 2 — progress UI
        st.markdown("**Progress:**")
        prog_bar    = st.progress(0.0)
        prog_text   = st.empty()
        prod_metric = st.empty()
        log_exp     = st.expander("Detailed log", expanded=False)
        log_box     = log_exp.empty()

        prog_text.caption("Starting scraper...")

        # Step 3 — run scraper in background thread
        result_holder["code"] = None
        t = threading.Thread(target=run_scraper_thread, daemon=True)
        t.start()

        log_lines = []
        while t.is_alive() or result_holder["code"] is None:
            prog = read_progress()
            if prog:
                total  = max(prog.get("total_cats", 1), 1)
                ci     = prog.get("cat_idx", 0)
                prods  = prog.get("products", 0)
                status = prog.get("status", "Running...")
                done   = prog.get("done", False)
                pct    = min((ci / total) + (0.8 / total), 0.99)
                if done:
                    pct = 1.0
                prog_bar.progress(pct)
                prog_text.caption(status)
                prod_metric.metric("Products collected", f"{prods:,}")

            if not t.is_alive():
                break
            time.sleep(1)

        code = result_holder["code"]
        if code != 0:
            prog_bar.progress(1.0)
            prog_text.error("Scraper finished with errors.")
        else:
            prog_bar.progress(1.0)
            final = read_progress()
            prog_text.success(f"Done! {final.get('products',0):,} products collected.")
            with st.spinner("Cleaning data..."):
                run_cleaner()
            st.cache_data.clear()
            st.rerun()

    st.markdown("---")

    # ── FILTERS ───────────────────────────────────────────────────────────────
    st.markdown("### 🔍 Filters")
    df_all = load_products()

    trend_f = sub_f = sort_by = None
    price_range = (0, 10000)
    page_size   = 24

    if not df_all.empty:
        df_all["score"] = df_all.apply(calc_score, axis=1)
        df_all["label"] = df_all["score"].apply(trend_label)

        trend_f  = st.selectbox("Trend",
            ["All","🔥 Hot","📈 Trending","✅ Stable","💤 Low"])
        sub_cats = ["All"] + sorted(df_all["sub_category"].dropna().unique().tolist())
        sub_f    = st.selectbox("Sub-category", sub_cats)
        mn = int(df_all["current_price"].min() or 0)
        mx = int(df_all["current_price"].max() or 10000)
        price_range = st.slider("Price (₹)", mn, mx, (mn, mx))
        sort_by  = st.selectbox("Sort by", [
            "Trend Score","Rating","Review Count",
            "Most Consistent","Price Low→High","Price High→Low"
        ])
        page_size = st.select_slider("Per page", [12,24,48,96], value=24)

    st.markdown("---")
    st.markdown("### 📊 Stats")
    if not df_all.empty:
        st.metric("Products", len(df_all))
        st.metric("Sub-categories", df_all["sub_category"].nunique())
        st.metric("Avg appearances", f"{df_all['scraped_count'].mean():.1f}x")
        if df_all["last_seen"].notna().any():
            last = pd.to_datetime(df_all["last_seen"]).max()
            st.caption(f"Last scraped: {last.strftime('%d %b %Y %I:%M %p')}")

    st.markdown("---")
    st.markdown("### 🕐 Scheduler")
    if os.path.exists(LOG_PATH):
        lines = open(LOG_PATH, encoding="utf-8", errors="replace").readlines()
        for l in lines[-3:]:
            st.caption(l.strip())
    else:
        st.caption("Not running.")
        st.caption("Run `python scheduler.py` for auto daily scraping.")

    st.markdown("---")
    st.markdown("### 📥 Export")
    if not df_all.empty:
        if "score" not in df_all.columns:
            df_all["score"] = df_all.apply(calc_score, axis=1)
            df_all["label"] = df_all["score"].apply(trend_label)
        csv = df_all[[
            "name","category","sub_category","current_price",
            "rating","rating_count","scraped_count","score","label","last_seen"
        ]].to_csv(index=False).encode("utf-8")
        st.download_button("⬇ Download CSV", csv,
            f"meesho_{pd.Timestamp.now().strftime('%Y%m%d')}.csv",
            "text/csv", use_container_width=True)


# ════════════════════════════════════════════════════════════════════════════════
# MAIN
# ════════════════════════════════════════════════════════════════════════════════
st.title("🛒 Meesho Seller Intelligence")
st.caption("Trending products to sell or run ads on — updated by scheduler nightly")

df = load_products()
if df.empty:
    st.info("No data yet. Run the scraper: `python scraper/scraperV2.py`")
    st.stop()

df["score"] = df.apply(calc_score, axis=1)
df["label"] = df["score"].apply(trend_label)

# Apply filters
fdf = df.copy()
if trend_f and trend_f != "All":
    fdf = fdf[fdf["label"] == trend_f]
if sub_f and sub_f != "All":
    fdf = fdf[fdf["sub_category"] == sub_f]
fdf = fdf[(fdf["current_price"] >= price_range[0]) &
          (fdf["current_price"] <= price_range[1])]
if sort_by == "Trend Score":        fdf = fdf.sort_values("score",         ascending=False)
elif sort_by == "Rating":           fdf = fdf.sort_values("rating",        ascending=False)
elif sort_by == "Review Count":     fdf = fdf.sort_values("rating_count",  ascending=False)
elif sort_by == "Most Consistent":  fdf = fdf.sort_values("scraped_count", ascending=False)
elif sort_by == "Price Low→High":   fdf = fdf.sort_values("current_price", ascending=True)
elif sort_by == "Price High→Low":   fdf = fdf.sort_values("current_price", ascending=False)

# Top metrics
m1,m2,m3,m4 = st.columns(4)
m1.metric("🔥 Hot",       len(df[df["label"]=="🔥 Hot"]))
m2.metric("📈 Trending",  len(df[df["label"]=="📈 Trending"]))
m3.metric("💰 Avg Price", f"₹{df['current_price'].mean():.0f}")
m4.metric("⭐ Rated 4+",  len(df[df["rating"]>=4.0]))
st.markdown("---")

tab1, tab2, tab3 = st.tabs(["🛍️ Products","📊 Analytics","💡 Seller Insights"])

# ── TAB 1: PRODUCTS ───────────────────────────────────────────────────────────
with tab1:
    total = len(fdf)
    pages = max(1, (total + page_size - 1) // page_size)
    ci, cp = st.columns([2,1])
    with ci: st.markdown(f"**{total}** products · **{pages}** pages")
    with cp: pg = st.number_input("Page", 1, pages, 1, label_visibility="collapsed")

    ph_df = load_price_history()
    start = (pg-1)*page_size
    page_df = fdf.iloc[start:start+page_size]

    for i in range(0, len(page_df), 3):
        chunk = page_df.iloc[i:i+3]
        cols  = st.columns(3)
        for col, (_, p) in zip(cols, chunk.iterrows()):
            with col:
                if p["image_url"]:
                    st.image(p["image_url"], use_container_width=True)
                else:
                    st.image("https://via.placeholder.com/300x200?text=No+Image",
                             use_container_width=True)

                b1,b2 = st.columns([1,1])
                with b1: st.markdown(f"**{p['label']}**")
                with b2: st.caption(p["sub_category"])

                name = str(p["name"])
                st.markdown(f"**{name[:55]}{'...' if len(name)>55 else ''}**")

                if pd.notna(p["current_price"]) and p["current_price"]:
                    st.markdown(f"### ₹{int(p['current_price']):,}")

                r  = float(p["rating"]) if pd.notna(p["rating"]) else 0.0
                rc = int(p["rating_count"]) if pd.notna(p["rating_count"]) else 0
                st.markdown(f"{'⭐'*min(int(round(r)),5)} **{r:.1f}** · {rc:,} reviews")
                st.progress(int(p["score"])/100, text=f"Trend score: {int(p['score'])}/100")

                sc = int(p.get("scraped_count",1) or 1)
                if sc >= 5:
                    st.markdown(f"🔁 **Seen {sc}x** across runs")
                elif sc >= 2:
                    st.caption(f"Seen {sc}x across runs")

                pid  = int(p["product_id"])
                hist = ph_df[ph_df["product_id"]==pid] if not ph_df.empty else pd.DataFrame()
                if st.button("📈 Price History", key=f"ph_{pid}"):
                    if not hist.empty and len(hist) > 1:
                        p1 = float(hist.iloc[0]["price"])
                        p2 = float(hist.iloc[-1]["price"])
                        if p1 > 0:
                            pct = ((p2-p1)/p1)*100
                            if pct < 0:   st.success(f"Price dropped {abs(pct):.1f}%")
                            elif pct > 0: st.warning(f"Price rose {pct:.1f}%")
                            else:         st.info("Price unchanged")
                        fig = px.line(hist, x="recorded_at", y="price",
                                      title=name[:40], labels={"recorded_at":"Date","price":"₹"})
                        st.plotly_chart(fig, use_container_width=True)
                    else:
                        st.info("Scrape multiple times to build price history.")
                st.markdown("---")


# ── TAB 2: ANALYTICS ─────────────────────────────────────────────────────────
with tab2:
    c1,c2 = st.columns(2)
    with c1:
        st.subheader("⭐ Top Rated")
        top = df.dropna(subset=["rating"]).nlargest(10,"rating")[["name","rating","rating_count"]].copy()
        top["name"] = top["name"].str[:35]
        fig = px.bar(top, x="rating", y="name", orientation="h",
                     color="rating", color_continuous_scale="RdYlGn",
                     labels={"rating":"Rating","name":"Product"})
        fig.update_layout(yaxis=dict(autorange="reversed"), height=400)
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        st.subheader("📦 By Sub-category")
        sc = df["sub_category"].value_counts().head(10).reset_index()
        sc.columns = ["sub_category","count"]
        fig = px.pie(sc, values="count", names="sub_category", hole=0.4)
        fig.update_layout(height=400)
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("💰 Price Distribution")
    pdf = df.dropna(subset=["current_price"])
    if not pdf.empty:
        cut = pdf["current_price"].quantile(0.95)
        fig = px.histogram(pdf[pdf["current_price"]<cut], x="current_price",
                           nbins=40, color_discrete_sequence=["#f43f5e"],
                           labels={"current_price":"Price (₹)"})
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("🔥 Trend Distribution")
    tc = df["label"].value_counts().reset_index()
    tc.columns = ["label","count"]
    fig = px.bar(tc, x="label", y="count", color="label",
                 color_discrete_map={"🔥 Hot":"#f43f5e","📈 Trending":"#ff9800",
                                     "✅ Stable":"#4caf50","💤 Low":"#9e9e9e"})
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("🔁 Most Consistent Products")
    st.caption("Products appearing in every scraper run = truly trending")
    cons = df.nlargest(10,"scraped_count")[
        ["name","sub_category","current_price","rating_count","scraped_count"]].copy()
    cons.columns = ["Product","Sub-category","Price (₹)","Reviews","Times Scraped"]
    st.dataframe(cons, use_container_width=True, hide_index=True)


# ── TAB 3: SELLER INSIGHTS ────────────────────────────────────────────────────
with tab3:
    st.subheader("💡 What Should You Sell?")
    i1,i2,i3 = st.columns(3)

    with i1:
        st.markdown("### 🔥 Best for Ads")
        st.caption("Highest reviews = proven buyer demand")
        for _, row in df.nlargest(5,"rating_count").iterrows():
            ps = f"₹{int(row['current_price']):,}" if pd.notna(row["current_price"]) else "N/A"
            rc = int(row["rating_count"]) if pd.notna(row["rating_count"]) else 0
            st.markdown(f"**{str(row['name'])[:45]}**")
            st.caption(f"{ps} · {rc:,} reviews · {row['sub_category']}")
            st.markdown("---")

    with i2:
        st.markdown("### 💰 Best Margin")
        st.caption("High price + high rating = premium segment")
        bm = df.dropna(subset=["rating"])
        bm = bm[bm["rating"]>=4.0].nlargest(5,"current_price")
        for _, row in bm.iterrows():
            ps = f"₹{int(row['current_price']):,}" if pd.notna(row["current_price"]) else "N/A"
            st.markdown(f"**{str(row['name'])[:45]}**")
            st.caption(f"{ps} · ⭐{row['rating']:.1f} · {row['sub_category']}")
            st.markdown("---")

    with i3:
        st.markdown("### 🚀 Emerging Niches")
        st.caption("Few products but high ratings = opportunity")
        ni = df.groupby("sub_category").agg(
            count=("product_id","count"),
            avg_rating=("rating","mean"),
            avg_price=("current_price","mean")
        ).reset_index().dropna(subset=["avg_rating"])
        em = ni[(ni["count"]<50)&(ni["avg_rating"]>=4.0)].nlargest(5,"avg_rating")
        for _, row in em.iterrows():
            st.markdown(f"**{row['sub_category']}**")
            st.caption(f"{int(row['count'])} products · ⭐{row['avg_rating']:.1f} · ₹{int(row['avg_price']):,} avg")
            st.markdown("---")

    st.markdown("---")
    st.subheader("📋 Full Trend Table")
    tbl = df[["name","sub_category","current_price","rating",
              "rating_count","scraped_count","score","label"]].copy()
    tbl.columns = ["Product","Sub-category","Price (₹)","Rating",
                   "Reviews","Times Scraped","Trend Score","Label"]
    st.dataframe(tbl.sort_values("Trend Score",ascending=False),
                 use_container_width=True, height=400, hide_index=True)