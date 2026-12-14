"""Read-only derived bars and consistent SQLite snapshots."""
import argparse
import datetime as dt
import sqlite3
from pathlib import Path

def aggregate(db, key, day, minutes):
    if minutes not in (1,3,5,10,15,30,60):
        raise ValueError("UNSUPPORTED_INTERVAL")
    rows=db.execute("SELECT timestamp,open,high,low,close,volume,oi FROM candles WHERE instrument_key=? AND substr(timestamp,1,10)=? ORDER BY timestamp",(key,day)).fetchall()
    groups={}
    for row in rows:
        t=dt.datetime.fromisoformat(row[0])
        offset=t.hour*60+t.minute-555
        if 0<=offset<375:
            groups.setdefault(offset//minutes,[]).append((offset,row))
    result=[]
    for bucket, group in sorted(groups.items()):
        first=bucket*minutes
        if first+minutes>375 or [x[0] for x in group]!=list(range(first,first+minutes)):
            continue
        bars=[x[1] for x in group]
        result.append((bars[0][0],bars[0][1],max(x[2] for x in bars),min(x[3] for x in bars),bars[-1][4],sum(x[5] for x in bars) if all(x[5] is not None for x in bars) else None,bars[-1][6]))
    return result

def backup(path):
    path=Path(path).resolve()
    folder=path.parent/"backups"
    folder.mkdir(exist_ok=True)
    dest=folder/("candles-"+dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".sqlite3")
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as source:
        with sqlite3.connect(dest) as target:
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise RuntimeError("BACKUP_INTEGRITY_FAILED")
    return dest

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="trader/market_data/candles.sqlite3")
    args=p.parse_args()
    print(backup(args.db))
