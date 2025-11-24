"""
ClinVar variant_summary.txt.gz importer.

Downloads the NCBI ClinVar tab-delimited dump and imports filtered
germline SNVs with valid rsIDs into data/db/clinvar.db.

Run:  python -m genevault.data.import_clinvar
"""

import gzip
import os
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

CLINVAR_URL = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/variant_summary.txt.gz"

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DOWNLOAD_DIR = BASE_DIR / "data" / "clinvar"
DB_PATH = BASE_DIR / "data" / "db" / "clinvar.db"

BATCH_SIZE = 10_000
PROGRESS_EVERY = 100_000

# Column indices (0-based) in variant_summary.txt
# Verified against actual header: #AlleleID(0), Type(1), Name(2), GeneID(3),
# GeneSymbol(4), HGNC_ID(5), ClinicalSignificance(6), ClinSigSimple(7),
# LastEvaluated(8), RS#(9), nsv/esv(10), RCVaccession(11), PhenotypeIDS(12),
# PhenotypeList(13), Origin(14), OriginSimple(15), Assembly(16),
# ChromosomeAccession(17), Chromosome(18), Start(19), Stop(20),
# ReferenceAllele(21), AlternateAllele(22), Cytogenetic(23),
# ReviewStatus(24), NumberSubmitters(25)
COL_ALLELE_ID = 0
COL_TYPE = 1
COL_GENE_SYMBOL = 4
COL_CLIN_SIG = 6
COL_RS = 9
COL_PHENOTYPE = 13
COL_ORIGIN = 14
COL_ASSEMBLY = 16
COL_CHROMOSOME = 18
COL_START = 19
COL_REVIEW_STATUS = 24
COL_NUM_SUBMITTERS = 25


def download_clinvar(dest_path: Path) -> Path:
    """Download variant_summary.txt.gz if not already present."""
    gz_file = dest_path / "variant_summary.txt.gz"

    if gz_file.exists():
        size_mb = gz_file.stat().st_size / (1024 * 1024)
        print(f"[CLINVAR] File already exists: {gz_file} ({size_mb:.1f} MB)")
        print("[CLINVAR] Delete it manually to force re-download.")
        return gz_file

    dest_path.mkdir(parents=True, exist_ok=True)
    print(f"[CLINVAR] Downloading from {CLINVAR_URL}")
    print(f"[CLINVAR] Destination: {gz_file}")
    print("[CLINVAR] This is ~100 MB, please wait...")

    tmp_file = gz_file.with_suffix(".gz.partial")
    start = time.time()

    try:
        req = urllib.request.Request(CLINVAR_URL, headers={"User-Agent": "GeneVault/1.0"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            with open(tmp_file, "wb") as f:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = downloaded * 100 / total
                        mb = downloaded / (1024 * 1024)
                        print(f"\r[CLINVAR] Downloaded {mb:.1f} MB ({pct:.1f}%)", end="", flush=True)

        print()
        tmp_file.rename(gz_file)
        elapsed = time.time() - start
        size_mb = gz_file.stat().st_size / (1024 * 1024)
        print(f"[CLINVAR] Download complete: {size_mb:.1f} MB in {elapsed:.0f}s")
        return gz_file

    except Exception as e:
        if tmp_file.exists():
            tmp_file.unlink()
        print(f"\n[CLINVAR] Download failed: {e}")
        sys.exit(1)


def create_tables(conn: sqlite3.Connection) -> None:
    """Create the clinvar_variants table (drops existing)."""
    conn.execute("DROP TABLE IF EXISTS clinvar_variants")
    conn.execute("""
        CREATE TABLE clinvar_variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rsid TEXT NOT NULL,
            gene_symbol TEXT,
            clinical_significance TEXT,
            review_status TEXT,
            condition TEXT,
            origin TEXT,
            variation_type TEXT,
            chromosome TEXT,
            position INTEGER,
            num_submitters INTEGER,
            assembly TEXT
        )
    """)
    conn.execute("CREATE INDEX idx_clinvar_rsid ON clinvar_variants(rsid)")
    conn.execute("CREATE INDEX idx_clinvar_significance ON clinvar_variants(clinical_significance)")
    conn.commit()


def parse_and_import(gz_path: Path, conn: sqlite3.Connection) -> dict:
    """Stream-parse the gzipped TSV and insert filtered rows."""
    stats = {
        "total_lines": 0,
        "skipped_header": 0,
        "skipped_no_rsid": 0,
        "skipped_type": 0,
        "skipped_origin": 0,
        "inserted": 0,
        "duplicates_resolved": 0,
    }

    # First pass: collect best rows per (rsid, significance) pair.
    # We keep the row with more submitters and prefer GRCh38.
    best_rows: dict[tuple[str, str], tuple] = {}

    print("[CLINVAR] Parsing variant_summary.txt.gz (streaming)...")
    start = time.time()

    with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as f:
        for line_num, line in enumerate(f):
            if line_num == 0:
                stats["skipped_header"] = 1
                continue

            stats["total_lines"] = line_num

            if line_num % PROGRESS_EVERY == 0:
                elapsed = time.time() - start
                print(f"[CLINVAR] Processed {line_num:,} lines ({elapsed:.0f}s)...")

            cols = line.rstrip("\n").split("\t")
            if len(cols) < 26:
                continue

            # Filter: must have valid rsID
            rs_raw = cols[COL_RS].strip()
            if rs_raw == "-1" or rs_raw == "" or rs_raw == "-":
                stats["skipped_no_rsid"] += 1
                continue

            # Filter: single nucleotide variant only
            var_type = cols[COL_TYPE].strip()
            if var_type != "single nucleotide variant":
                stats["skipped_type"] += 1
                continue

            # Filter: germline origin
            origin = cols[COL_ORIGIN].strip().lower()
            if "germline" not in origin:
                stats["skipped_origin"] += 1
                continue

            rsid = f"rs{rs_raw}"
            clin_sig = cols[COL_CLIN_SIG].strip()
            gene = cols[COL_GENE_SYMBOL].strip()
            review = cols[COL_REVIEW_STATUS].strip()
            phenotype = cols[COL_PHENOTYPE].strip()
            chrom = cols[COL_CHROMOSOME].strip()
            assembly = cols[COL_ASSEMBLY].strip()

            try:
                position = int(cols[COL_START].strip())
            except (ValueError, IndexError):
                position = None

            try:
                num_sub = int(cols[COL_NUM_SUBMITTERS].strip())
            except (ValueError, IndexError):
                num_sub = 0

            key = (rsid, clin_sig)
            row = (rsid, gene, clin_sig, review, phenotype, origin,
                   var_type, chrom, position, num_sub, assembly)

            if key in best_rows:
                stats["duplicates_resolved"] += 1
                existing = best_rows[key]
                existing_is_38 = existing[10] == "GRCh38"
                new_is_38 = assembly == "GRCh38"
                existing_subs = existing[9] or 0

                # Prefer GRCh38; if same assembly, prefer more submitters
                if (new_is_38 and not existing_is_38) or \
                   (new_is_38 == existing_is_38 and num_sub > existing_subs):
                    best_rows[key] = row
            else:
                best_rows[key] = row

    # Bulk insert
    print(f"[CLINVAR] Inserting {len(best_rows):,} filtered variants...")

    insert_sql = """
        INSERT INTO clinvar_variants
            (rsid, gene_symbol, clinical_significance, review_status,
             condition, origin, variation_type, chromosome, position,
             num_submitters, assembly)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    batch = []
    inserted = 0
    for row in best_rows.values():
        batch.append(row)
        if len(batch) >= BATCH_SIZE:
            conn.executemany(insert_sql, batch)
            conn.commit()
            inserted += len(batch)
            batch.clear()

    if batch:
        conn.executemany(insert_sql, batch)
        conn.commit()
        inserted += len(batch)

    stats["inserted"] = inserted

    # Count unique rsIDs
    cursor = conn.execute("SELECT COUNT(DISTINCT rsid) FROM clinvar_variants")
    unique_rsids = cursor.fetchone()[0]

    return {**stats, "unique_rsids": unique_rsids}


def main() -> None:
    print("=" * 60)
    print("  GeneVault - ClinVar Database Importer")
    print("=" * 60)

    gz_path = download_clinvar(DOWNLOAD_DIR)

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    print(f"[CLINVAR] Database: {DB_PATH}")
    create_tables(conn)

    stats = parse_and_import(gz_path, conn)

    conn.close()

    db_size = DB_PATH.stat().st_size / (1024 * 1024)

    print()
    print("=" * 60)
    print("  ClinVar Import Complete")
    print("=" * 60)
    print(f"  Total lines scanned:    {stats['total_lines']:>12,}")
    print(f"  Skipped (no rsID):      {stats['skipped_no_rsid']:>12,}")
    print(f"  Skipped (not SNV):      {stats['skipped_type']:>12,}")
    print(f"  Skipped (not germline): {stats['skipped_origin']:>12,}")
    print(f"  Duplicates resolved:    {stats['duplicates_resolved']:>12,}")
    print(f"  Variants inserted:      {stats['inserted']:>12,}")
    print(f"  Unique rsIDs:           {stats['unique_rsids']:>12,}")
    print(f"  Database size:          {db_size:>11.1f} MB")
    print("=" * 60)


if __name__ == "__main__":
    main()
