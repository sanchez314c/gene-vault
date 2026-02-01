"""
GeneVault database setup orchestrator.

Runs both ClinVar and PharmGKB imports sequentially, then reports
combined database statistics.

Run:  python -m genevault.data.setup_databases
"""

import os
import sqlite3
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_DIR / "data" / "db" / "clinvar.db"


def main() -> None:
    print("=" * 60)
    print("  GeneVault - Full Database Setup")
    print("=" * 60)
    print()

    overall_start = time.time()

    # --- Step 1: ClinVar ---
    print("[SETUP] Step 1/2: Importing ClinVar variants...")
    print("-" * 60)
    from genevault.data.import_clinvar import main as import_clinvar
    import_clinvar()
    print()

    # --- Step 2: PharmGKB ---
    print("[SETUP] Step 2/2: Importing PharmGKB annotations...")
    print("-" * 60)
    from genevault.data.import_pharmgkb import main as import_pharmgkb
    import_pharmgkb()
    print()

    # --- Summary ---
    elapsed = time.time() - overall_start

    if not DB_PATH.exists():
        print("[SETUP] ERROR: Database file not found after import!")
        sys.exit(1)

    db_size_mb = DB_PATH.stat().st_size / (1024 * 1024)

    conn = sqlite3.connect(str(DB_PATH))

    cursor = conn.execute("SELECT COUNT(*) FROM clinvar_variants")
    clinvar_count = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(DISTINCT rsid) FROM clinvar_variants")
    clinvar_rsids = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(*) FROM pharmgkb_annotations")
    pharmgkb_count = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(DISTINCT rsid) FROM pharmgkb_annotations")
    pharmgkb_rsids = cursor.fetchone()[0]

    conn.close()

    print("=" * 60)
    print("  GeneVault Database Setup Complete")
    print("=" * 60)
    print(f"  Database file:    {DB_PATH}")
    print(f"  Database size:    {db_size_mb:.1f} MB")
    print(f"  Total time:       {elapsed:.0f}s")
    print()
    print("  ClinVar:")
    print(f"    Variants:       {clinvar_count:>10,}")
    print(f"    Unique rsIDs:   {clinvar_rsids:>10,}")
    print()
    print("  PharmGKB:")
    print(f"    Annotations:    {pharmgkb_count:>10,}")
    print(f"    Unique rsIDs:   {pharmgkb_rsids:>10,}")
    print("=" * 60)


if __name__ == "__main__":
    main()
