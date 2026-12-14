"""Explicit CLI-only demo reset. Run while the local API is stopped."""

import argparse
import re

from . import db


def reset(confirmation):
    if not db.DEMO or confirmation != "RESET-DEMO":
        raise PermissionError("Only an explicit demo reset is supported")
    with db.tx() as c:
        if db.one(c, db.revision, "001")["mode"] != "demo":
            raise PermissionError("Not a demo database")
        files = list(c.scalars(db.sa.select(db.files.c.id)))
        outputs = list(
            c.scalars(db.sa.select(db.audit.c.target).where(db.audit.c.event.in_(["export", "registry"])))
        )
        for entity in reversed(db.meta.sorted_tables):
            if entity not in (db.users, db.revision):
                c.execute(entity.delete())
        db.log(c, "local-admin", "demo_reset")
    # Never remove directories recursively; only known managed objects with validated names.
    for digest in files:
        if re.fullmatch(r"[0-9a-f]{64}", digest):
            (db.ROOT / "blobs" / digest).unlink(missing_ok=True)
            folder = db.ROOT / "preview" / digest
            if folder.is_dir() and not folder.is_symlink():
                for n in range(1, 6):
                    (folder / f"{n}.png").unlink(missing_ok=True)
    for name in outputs:
        if re.fullmatch(r"[0-9a-f]{64}\.(csv|xlsx)", name):
            (db.ROOT / "exports" / name).unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", required=True)
    reset(parser.parse_args().confirm)
    print("Demo reset. Restart the API to generate fresh fixtures.")
