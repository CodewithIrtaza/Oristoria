import psycopg

DSN = "postgresql://oristoria@localhost:5433/oristoria"
with psycopg.connect(DSN, autocommit=True, connect_timeout=5) as c:
    print("OK", c.execute("select version()").fetchone()[0][:40])
    rows = c.execute(
        "select tablename from pg_tables where schemaname = 'public' order by tablename"
    ).fetchall()
    print("tables:", [r[0] for r in rows])
