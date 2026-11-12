import sqlite3

connection = sqlite3.connect("student.db")
tables = connection.execute("""
    SELECT name
    FROM sqlite_master
    WHERE type = 'table'
      AND name NOT LIKE 'sqlite_%'
    ORDER BY name
""").fetchall()

for (table_name,) in tables:
    columns = connection.execute(
        f'PRAGMA table_info("{table_name}")'
    ).fetchall()

    print(f"\nTable: {table_name}")
    for column in columns:
        print(f"  {column[1]} ({column[2]})")

connection.close()
