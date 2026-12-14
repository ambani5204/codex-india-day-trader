"""Independent read-only one-minute market archive; no order or trade writes."""
import argparse
import datetime as dt
import json
import math
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote
from india_trader.upstox import UpstoxReader, INDICES
from india_trader.core import IST

SCHEMA = """
CREATE TABLE IF NOT EXISTS candles(
 instrument_key TEXT NOT NULL, timestamp TEXT NOT NULL,
 open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
 volume REAL, oi REAL, PRIMARY KEY(instrument_key,timestamp));
CREATE TABLE IF NOT EXISTS candle_revisions(
 instrument_key TEXT NOT NULL, timestamp TEXT NOT NULL, observed_at TEXT NOT NULL,
 payload TEXT NOT NULL, UNIQUE(instrument_key,timestamp,payload));
"""
def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db

def normalize(row, now, start, end):
    stamp = dt.datetime.fromisoformat(str(row[0]))
    if stamp.tzinfo is None:
        raise ValueError("NAIVE_TIMESTAMP")
    stamp = stamp.astimezone(IST)
    if stamp.second or stamp.microsecond:
        raise ValueError("NOT_MINUTE_ALIGNED")
    if not start <= stamp.date() <= end or not dt.time(9,15) <= stamp.time() < dt.time(15,30):
        return None
    if stamp + dt.timedelta(minutes=1) > now:
        return None
    prices = tuple(float(x) for x in row[1:5])
    if len(prices) != 4 or not all(math.isfinite(x) and x > 0 for x in prices):
        raise ValueError("INVALID_PRICE")
    o,h,l,c = prices
    if not l <= min(o,c) <= max(o,c) <= h:
        raise ValueError("INVALID_OHLC")
    extra = tuple(float(row[i]) if len(row)>i and row[i] is not None else None for i in (5,6))
    if any(x is not None and (not math.isfinite(x) or x < 0) for x in extra):
        raise ValueError("INVALID_VOLUME_OI")
    return (stamp.isoformat(), *prices, *extra)

def collect(db, api, key, day, now):
    encoded = quote(key, safe="")
    if day == now.date():
        path = f"/v3/historical-candle/intraday/{encoded}/minutes/1"
    else:
        path = f"/v3/historical-candle/{encoded}/minutes/1/{day}/{day}"
    response = api.get(path)
    if not isinstance(response,dict) or not isinstance(response.get("candles"),list):
        raise ValueError("INVALID_CANDLE_RESPONSE")
    rows = {}
    for raw in response["candles"]:
        row = normalize(raw, now, day, day)
        if row is not None:
            if row[0] in rows and rows[row[0]] != row:
                raise ValueError("CONFLICTING_RESPONSE")
            rows[row[0]] = row
    with db:
        for row in rows.values():
            old = db.execute("SELECT timestamp,open,high,low,close,volume,oi FROM candles WHERE instrument_key=? AND timestamp=?", (key,row[0])).fetchone()
            if old is None:
                db.execute("INSERT INTO candles VALUES(?,?,?,?,?,?,?,?)", (key,*row))
            elif old != row:
                db.execute("INSERT OR IGNORE INTO candle_revisions VALUES(?,?,?,?)", (key,row[0],now.isoformat(),json.dumps(row)))
    count = db.execute("SELECT count(*) FROM candles WHERE instrument_key=? AND substr(timestamp,1,10)=?", (key,day.isoformat())).fetchone()[0]
    expected = max(0,min(375,int((now-dt.datetime.combine(day,dt.time(9,15),IST)).total_seconds()//60)))
    print(f"{day} {key} stored={count} normal_session_expected={expected} gap={max(0,expected-count)} (calendar unverified)",flush=True)
    return count

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="trader/market_data/candles.sqlite3")
    p.add_argument("--from-date",type=dt.date.fromisoformat)
    p.add_argument("--to-date",type=dt.date.fromisoformat)
    p.add_argument("--instrument",action="append",default=[])
    p.add_argument("--watch",action="store_true")
    args=p.parse_args()
    now=dt.datetime.now(IST)
    start=args.from_date or now.date()
    end=args.to_date or now.date()
    if end<start or end>now.date() or (args.watch and (args.from_date or args.to_date)):
        p.error("invalid date range")
    keys=list(dict.fromkeys([*INDICES.values(),*args.instrument]))
    api=UpstoxReader()
    db=connect(args.db)
    try:
        while True:
            now=dt.datetime.now(IST)
            failures=0
            day=start
            while day<=end:
                if day.weekday()<5:
                    for key in keys:
                        try:
                            collect(db,api,key,day,now)
                        except Exception as exc:
                            print(f"{day} collection failed: {type(exc).__name__}",flush=True)
                            failures+=1
                        time.sleep(1)
                day+=dt.timedelta(days=1)
            if not args.watch or now.time()>=dt.time(15,40) or now.weekday()>=5:
                return int(failures>0)
            time.sleep(60)
            start=end=dt.datetime.now(IST).date()
    finally:
        db.close()

if __name__=="__main__":
    raise SystemExit(main())
