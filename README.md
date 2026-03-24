# 🛒 Meesho Seller Intelligence Dashboard

A full-stack data engineering project that scrapes trending products from Meesho and presents them in an interactive seller intelligence dashboard — helping sellers identify what to sell and where to run ads.

---

## 🎯 What It Does

- Scrapes live product data from Meesho using Playwright + browser automation
- Stores data in SQL Server with full price history tracking
- Cleans and normalizes raw scraped data automatically
- Displays products in a Streamlit dashboard with trend scoring
- Helps sellers find **hot products**, **emerging niches**, and **best products for ads**

---

## 🧠 Trend Scoring System

Each product gets a **Trend Score (0–100)** based on:

| Signal | Weight | Why |
|--------|--------|-----|
| Review count | 50% | High reviews = real buyers = proven demand |
| Rating | 30% | High rating = customer satisfaction = safe to sell |
| Price | 20% | Low price = volume product = easier to sell |

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Scraping | Python, Playwright, Browser CDP |
| Database | Microsoft SQL Server (SQLEXPRESS) |
| Data Cleaning | Python, pyodbc |
| Dashboard | Streamlit, Plotly |
| Version Control | Git, GitHub |

---

## 📁 Project Structure

```
meesho-scraper/
├── scraper/
│   ├── scraperV2.py        ← Main scraper (Playwright + SQL Server)
│   └── clean_data.py       ← Data cleaning pipeline
├── dashboard/
│   └── app.py              ← Streamlit dashboard
├── data/                   ← JSON backups (gitignored)
├── start_chrome.bat        ← Launch Chrome with remote debugging
├── requirements.txt
└── README.md
```

---

## 🚀 How to Run

### Prerequisites
- Python 3.11+
- Google Chrome installed
- Microsoft SQL Server (SQLEXPRESS)
- ODBC Driver 17 for SQL Server

### Setup

```bash
# Clone the repo
git clone https://github.com/Insatiable-K/Meesho-Scraper.git
cd Meesho-Scraper

# Create virtual environment
python -m venv venv
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
playwright install chromium
```

### Create the database
Open SQL Server Management Studio and run:
```sql
CREATE DATABASE [meesho products];
```

### Run the scraper
```bash
# Step 1 — Start Chrome with remote debugging
start_chrome.bat

# Step 2 — Run the scraper
python scraper/scraperV2.py

# Step 3 — Clean the data
python scraper/clean_data.py

# Step 4 — Launch the dashboard
streamlit run dashboard/app.py
```

---

## 📊 Dashboard Features

- **Product Grid** — Meesho-style cards with images, price, rating, trend score
- **Analytics Tab** — Top rated products, sub-category breakdown, price distribution
- **Seller Insights Tab** — Best products for ads, best margin products, emerging niches
- **Price History** — Track how product prices change over time
- **One-click Scraping** — Start scraper directly from the dashboard

---

## 🗄️ Database Schema

```sql
products (
    product_id      BIGINT PRIMARY KEY,
    name            NVARCHAR(500),
    category        NVARCHAR(100),
    sub_category    NVARCHAR(100),
    current_price   DECIMAL(10,2),
    rating          DECIMAL(3,1),
    rating_count    INT,
    image_url       NVARCHAR(1000),
    last_seen       DATETIME
)

price_history (
    id              INT IDENTITY PRIMARY KEY,
    product_id      BIGINT,
    price           DECIMAL(10,2),
    recorded_at     DATETIME
)
```

---

## 👤 Author

**Abhay Raj Jaiswal**
Logistics & Supply Chain | Data Analytics | Python
[GitHub](https://github.com/Insatiable-K) · [LinkedIn](https://linkedin.com/in/abhay-raj-jaiswal)