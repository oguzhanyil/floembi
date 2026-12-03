"""Yayın geçişinde SQLite yedeği ve mevcut hesap/üyelik ayarlarının doğrulanması."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def read(path):
    return sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)


def verify(connection):
    if connection.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise ValueError("Metadata bütünlük kontrolü geçmedi.")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Metadata başvuruları tutarsız.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "check"])
    parser.add_argument("database", type=Path)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args()
    with closing(read(args.database)) as database:
        if args.action == "backup":
            with args.backup.open("xb"):
                pass
            with closing(sqlite3.connect(args.backup)) as backup:
                database.backup(backup)
                verify(backup)
        else:
            verify(database)
            with closing(read(args.backup)) as backup:
                for table in ("users", "members", "mail_config"):
                    cols = [r[1] for r in backup.execute(f'PRAGMA table_info("{table}")')]
                    if not cols:
                        continue
                    projection = ", ".join('"'+name.replace('"', '""')+'"' for name in cols)
                    sql = f'SELECT {projection} FROM "{table}" ORDER BY rowid'
                    before, current = backup.execute(sql), database.execute(sql)
                    while True:
                        left, right = before.fetchmany(100), current.fetchmany(100)
                        if left != right:
                            raise ValueError("Mevcut hesap, üyelik veya e-posta ayarı değişmiş.")
                        if not left:
                            break


if __name__ == "__main__":
    main()
