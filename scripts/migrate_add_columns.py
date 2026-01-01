import sqlite3
import os

base_dir = os.path.abspath(os.path.dirname(__file__) + "\..")
db_path = os.path.join(base_dir, 'prospects.db')
print('DB path:', db_path)
if not os.path.exists(db_path):
    print('No DB file found at', db_path)
    raise SystemExit(1)

con = sqlite3.connect(db_path)
cur = con.cursor()
cur.execute("PRAGMA table_info(prospect);")
cols = [r[1] for r in cur.fetchall()]
print('Existing columns:', cols)
changes = []
if 'user_id' not in cols:
    print('Adding user_id column...')
    cur.execute("ALTER TABLE prospect ADD COLUMN user_id INTEGER;")
    changes.append('user_id')
else:
    print('user_id already present')

if 'next_call_at' not in cols:
    print('Adding next_call_at column...')
    cur.execute("ALTER TABLE prospect ADD COLUMN next_call_at DATETIME;")
    changes.append('next_call_at')
else:
    print('next_call_at already present')

con.commit()
con.close()
print('Done. Added:', changes)
