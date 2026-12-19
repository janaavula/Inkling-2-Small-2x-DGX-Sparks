#!/usr/bin/env python3
"""Build a small synthetic brokerage database (portfolio.db) and a set of
questions with known answers (questions.jsonl). Everything is made up and
deterministic: the same seed always gives the same files."""
import json
import random
import sqlite3
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
SECURITIES = [
    ("ALFA", "Alfa Semiconductors", "Technology"),
    ("BRVO", "Bravo Cloud Systems", "Technology"),
    ("CHRL", "Charlie Health Group", "Healthcare"),
    ("DLTA", "Delta Regional Bank", "Financials"),
    ("ECHO", "Echo Energy Partners", "Energy"),
    ("FXTR", "Foxtrot Consumer Brands", "Consumer Staples"),
]
START_PRICE = {"ALFA": 142.0, "BRVO": 88.5, "CHRL": 211.0, "DLTA": 47.25, "ECHO": 63.4, "FXTR": 119.8}
ACCOUNTS = [(1, "Brokerage", "taxable"), (2, "Traditional IRA", "retirement"), (3, "Roth IRA", "retirement")]
MONTH_ENDS = ["2026-01-30", "2026-02-27", "2026-03-31", "2026-04-30", "2026-05-29", "2026-06-30",
              "2026-07-31", "2026-08-31", "2026-09-30", "2026-10-30", "2026-11-30"]


def build(seed=7):
    rng = random.Random(seed)
    prices = []  # (ticker, date, close)
    for ticker, start in START_PRICE.items():
        p = start
        for d in MONTH_ENDS:
            p = round(p * (1 + rng.uniform(-0.07, 0.09)), 2)
            prices.append((ticker, d, p))
    close = {(t, d): c for t, d, c in prices}

    trades, held = [], defaultdict(int)
    for tid in range(1, 91):
        acct = rng.choice(ACCOUNTS)[0]
        ticker = rng.choice(SECURITIES)[0]
        month = rng.randrange(len(MONTH_ENDS))
        date = MONTH_ENDS[month][:8] + f"{rng.randint(2, 26):02d}"
        side = "SELL" if held[(acct, ticker)] >= 20 and rng.random() < 0.3 else "BUY"
        qty = rng.randrange(5, 60, 5)
        if side == "SELL":
            qty = min(qty, held[(acct, ticker)])
        held[(acct, ticker)] += qty if side == "BUY" else -qty
        px = round(close[(ticker, MONTH_ENDS[month])] * (1 + rng.uniform(-0.03, 0.03)), 2)
        fee = rng.choice([0.0, 0.0, 1.0, 4.95])
        trades.append((tid, acct, ticker, side, qty, px, fee, date))

    dividends = []
    for (acct, ticker), shares in sorted(held.items()):
        if shares > 0 and ticker in ("DLTA", "ECHO", "FXTR", "CHRL"):
            for d in ("2026-03-15", "2026-06-15", "2026-09-15"):
                dividends.append((acct, ticker, d, round(shares * rng.uniform(0.2, 0.6), 2)))
    return prices, trades, dividends


def write_db(prices, trades, dividends):
    db = HERE / "portfolio.db"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE accounts(account_id INTEGER PRIMARY KEY, name TEXT, type TEXT);
        CREATE TABLE securities(ticker TEXT PRIMARY KEY, name TEXT, sector TEXT);
        CREATE TABLE trades(trade_id INTEGER PRIMARY KEY, account_id INTEGER, ticker TEXT,
            side TEXT, quantity INTEGER, price REAL, fee REAL, trade_date TEXT);
        CREATE TABLE prices(ticker TEXT, price_date TEXT, close REAL);
        CREATE TABLE dividends(account_id INTEGER, ticker TEXT, pay_date TEXT, amount REAL);
    """)
    con.executemany("INSERT INTO accounts VALUES (?,?,?)", ACCOUNTS)
    con.executemany("INSERT INTO securities VALUES (?,?,?)", SECURITIES)
    con.executemany("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)", trades)
    con.executemany("INSERT INTO prices VALUES (?,?,?)", prices)
    con.executemany("INSERT INTO dividends VALUES (?,?,?,?)", dividends)
    con.commit()
    con.close()


def questions(prices, trades, dividends):
    """Answers are computed here in plain Python, not by SQL, so they check the agent independently."""
    last = MONTH_ENDS[-1]
    close = {t: c for t, d, c in prices if d == last}
    sector = {t: s for t, _, s in SECURITIES}
    acct_name = {i: n for i, n, _ in ACCOUNTS}
    held = defaultdict(int)
    for _, a, t, side, q, _, _, _ in trades:
        held[(a, t)] += q if side == "BUY" else -q
    by_ticker, by_sector, by_acct = defaultdict(float), defaultdict(float), defaultdict(float)
    for (a, t), sh in held.items():
        v = sh * close[t]
        by_ticker[t] += v; by_sector[sector[t]] += v; by_acct[acct_name[a]] += v
    total = sum(by_ticker.values())
    buys = [(q, p) for _, _, t, s, q, p, _, _ in trades if t == "ALFA" and s == "BUY"]
    avg_alfa = sum(q * p for q, p in buys) / sum(q for q, _ in buys)
    per_month = defaultdict(int)
    for *_, d in trades:
        per_month[d[:7]] += 1
    busiest = max(sorted(per_month), key=lambda m: per_month[m])
    top = max(by_ticker, key=by_ticker.get)
    brvo_sh = sum(sh for (a, t), sh in held.items() if t == "BRVO")
    bb = [(q, p) for _, _, t, s, q, p, _, _ in trades if t == "BRVO" and s == "BUY"]
    brvo_avg = sum(q * p for q, p in bb) / sum(q for q, _ in bb)
    return [
        ("How much did I pay in trading fees in total, across all accounts?", round(sum(t[6] for t in trades), 2)),
        ("How many shares of DLTA do I currently hold in the Traditional IRA?", held[(2, "DLTA")]),
        (f"What is the total market value of all my holdings at the latest prices ({last})?", round(total, 2)),
        ("Which sector is my largest by market value at the latest prices?", max(by_sector, key=by_sector.get)),
        ("How much in dividends did the Brokerage account receive in the third quarter of 2026?",
         round(sum(a for ac, _, d, a in dividends if ac == 1 and "2026-07-01" <= d <= "2026-09-30"), 2)),
        ("What is my quantity-weighted average purchase price for ALFA across all accounts (buys only)?",
         round(avg_alfa, 2)),
        ("Which account has the highest market value at the latest prices?", max(by_acct, key=by_acct.get)),
        ("What percentage of my total portfolio value is my single largest position (by ticker, all accounts "
         "combined) at the latest prices?", round(100 * by_ticker[top] / total, 2)),
        ("In which month (YYYY-MM) did I make the most trades?", busiest),
        ("What is my unrealized gain or loss on BRVO, defined as shares currently held times (latest close "
         "minus the quantity-weighted average price of all BRVO buys)?", round(brvo_sh * (close["BRVO"] - brvo_avg), 2)),
    ]


if __name__ == "__main__":
    data = build()
    write_db(*data)
    with open(HERE / "questions.jsonl", "w") as f:
        for q, a in questions(*data):
            f.write(json.dumps({"question": q, "answer": a}) + "\n")
    print(f"Wrote portfolio.db ({len(data[1])} trades) and questions.jsonl")
