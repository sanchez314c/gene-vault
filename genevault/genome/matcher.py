"""Cross-reference parsed SNPs against ClinVar and PharmGKB SQLite databases.

Provides batch querying in chunks and annotation of genome data with clinical
significance, drug interactions, and curated category assignments.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field

from genevault.genome.categories import (
    calculate_significance_score,
    categorize_snp,
    get_curated_rsids,
    get_curated_snp,
)
from genevault.genome.parser import ParsedSNP

logger = logging.getLogger(__name__)

# Batch size for SQLite IN-clause queries
_BATCH_SIZE = 500

# ClinVar significance values considered "significant" for filtering
_SIGNIFICANT_CLINVAR = frozenset({
    "pathogenic",
    "likely pathogenic",
    "likely_pathogenic",
    "pathogenic/likely pathogenic",
    "pathogenic/likely_pathogenic",
    "risk factor",
    "risk_factor",
    "drug response",
    "drug_response",
    "association",
    "affects",
    "protective",
})


@dataclass(frozen=True, slots=True)
class ClinVarMatch:
    """A ClinVar database match for a single rsID."""

    rsid: str
    gene: str
    condition: str
    significance: str
    review_status: str


@dataclass(frozen=True, slots=True)
class PharmGKBMatch:
    """A PharmGKB database match for a single rsID (one per drug interaction)."""

    rsid: str
    gene: str
    drug: str
    phenotype: str
    evidence_level: str


@dataclass(frozen=True, slots=True)
class AnnotatedSNP:
    """A fully annotated SNP with clinical and pharmacogenomic data."""

    rsid: str
    chromosome: str
    position: int
    genotype: str
    # ClinVar fields (None if no match)
    clinvar_significance: str | None = None
    clinvar_gene: str | None = None
    clinvar_condition: str | None = None
    clinvar_review_status: str | None = None
    # PharmGKB fields (None if no match)
    pharmgkb_gene: str | None = None
    pharmgkb_drug: str | None = None
    pharmgkb_phenotype: str | None = None
    pharmgkb_evidence_level: str | None = None
    # Category assignment
    category: str | None = None
    significance_score: float = 0.0


@dataclass(slots=True)
class MatchStats:
    """Statistics from the annotation process."""

    total_snps: int = 0
    clinvar_matches: int = 0
    pharmgkb_matches: int = 0
    significant_count: int = 0
    curated_count: int = 0
    categories: dict[str, int] = field(default_factory=dict)


def _chunked(items: list[str], size: int) -> list[list[str]]:
    """Split a list into chunks of the given size."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    """Check if a table exists in the SQLite database."""
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return cursor.fetchone() is not None


def _get_column_names(conn: sqlite3.Connection, table_name: str) -> list[str]:
    """Get column names for a table."""
    cursor = conn.execute(f"PRAGMA table_info({table_name})")
    return [row[1] for row in cursor.fetchall()]


def match_against_clinvar(
    rsids: list[str],
    clinvar_db_path: str,
) -> dict[str, ClinVarMatch]:
    """Batch query rsIDs against the ClinVar SQLite database.

    Queries in chunks of 500 for efficiency. Returns a dict keyed by rsid.
    If a rsid has multiple ClinVar entries, the most significant one is kept.
    """
    results: dict[str, ClinVarMatch] = {}

    try:
        conn = sqlite3.connect(clinvar_db_path)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        logger.error("Failed to connect to ClinVar DB at %s: %s", clinvar_db_path, exc)
        return results

    try:
        # Determine which table and columns exist
        # Common table names: clinvar_variants, variants, clinvar
        table_name = None
        for candidate in ("clinvar_variants", "variants", "clinvar"):
            if _table_exists(conn, candidate):
                table_name = candidate
                break

        if table_name is None:
            logger.error("No recognized ClinVar table found in %s", clinvar_db_path)
            return results

        columns = _get_column_names(conn, table_name)
        col_set = set(c.lower() for c in columns)

        # Map expected fields to actual column names
        rsid_col = "rsid" if "rsid" in col_set else "rs_id" if "rs_id" in col_set else "snp_id"
        gene_col = next((c for c in columns if c.lower() in ("gene", "gene_symbol", "gene_name", "genesymbol")), "gene")
        sig_col = next((c for c in columns if c.lower() in ("significance", "clinical_significance", "clinicalsignificance", "clnsig")), "significance")
        cond_col = next((c for c in columns if c.lower() in ("condition", "disease", "condition_name", "phenotype", "rcv_conditions")), "condition")
        review_col = next((c for c in columns if c.lower() in ("review_status", "reviewstatus", "review", "clnrevstat")), "review_status")

        for chunk in _chunked(rsids, _BATCH_SIZE):
            placeholders = ",".join("?" for _ in chunk)
            query = f"""
                SELECT {rsid_col}, {gene_col}, {sig_col}, {cond_col}, {review_col}
                FROM {table_name}
                WHERE {rsid_col} IN ({placeholders})
            """
            try:
                cursor = conn.execute(query, chunk)
            except sqlite3.OperationalError as exc:
                logger.warning("ClinVar query error (trying fallback): %s", exc)
                # Fallback: try SELECT * and extract by position
                query_fallback = f"SELECT * FROM {table_name} WHERE {rsid_col} IN ({placeholders})"
                try:
                    cursor = conn.execute(query_fallback, chunk)
                except sqlite3.OperationalError as exc2:
                    logger.error("ClinVar fallback query also failed: %s", exc2)
                    continue

            for row in cursor:
                row_dict = dict(row)
                rsid = str(row_dict.get(rsid_col, "")).strip()
                if not rsid:
                    continue

                gene = str(row_dict.get(gene_col, "") or "").strip()
                significance = str(row_dict.get(sig_col, "") or "").strip()
                condition = str(row_dict.get(cond_col, "") or "").strip()
                review_status = str(row_dict.get(review_col, "") or "").strip()

                match = ClinVarMatch(
                    rsid=rsid,
                    gene=gene,
                    condition=condition,
                    significance=significance,
                    review_status=review_status,
                )

                # Keep the most significant entry per rsid
                existing = results.get(rsid)
                if existing is None or _significance_rank(significance) > _significance_rank(existing.significance):
                    results[rsid] = match

    except sqlite3.Error as exc:
        logger.error("Error querying ClinVar DB: %s", exc)
    finally:
        conn.close()

    logger.info("ClinVar: matched %d of %d queried rsIDs", len(results), len(rsids))
    return results


def match_against_pharmgkb(
    rsids: list[str],
    clinvar_db_path: str,
) -> dict[str, list[PharmGKBMatch]]:
    """Batch query rsIDs against the PharmGKB table in the SQLite database.

    A single SNP can have multiple drug interaction entries.
    Returns a dict mapping rsid -> list of PharmGKBMatch.
    """
    results: dict[str, list[PharmGKBMatch]] = {}

    try:
        conn = sqlite3.connect(clinvar_db_path)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        logger.error("Failed to connect to PharmGKB DB at %s: %s", clinvar_db_path, exc)
        return results

    try:
        # Check for PharmGKB tables
        table_name = None
        for candidate in ("pharmgkb_variants", "pharmgkb", "pharmacogenomics", "drug_variants"):
            if _table_exists(conn, candidate):
                table_name = candidate
                break

        if table_name is None:
            logger.warning("No recognized PharmGKB table found in %s", clinvar_db_path)
            return results

        columns = _get_column_names(conn, table_name)
        col_set = set(c.lower() for c in columns)

        rsid_col = "rsid" if "rsid" in col_set else "rs_id" if "rs_id" in col_set else "snp_id"
        gene_col = next((c for c in columns if c.lower() in ("gene", "gene_symbol", "gene_name")), "gene")
        drug_col = next((c for c in columns if c.lower() in ("drug", "drug_name", "chemical", "medication")), "drug")
        pheno_col = next((c for c in columns if c.lower() in ("phenotype", "phenotype_category", "effect", "annotation")), "phenotype")
        ev_col = next((c for c in columns if c.lower() in ("evidence_level", "evidence", "level_of_evidence", "level")), "evidence_level")

        for chunk in _chunked(rsids, _BATCH_SIZE):
            placeholders = ",".join("?" for _ in chunk)
            query = f"""
                SELECT {rsid_col}, {gene_col}, {drug_col}, {pheno_col}, {ev_col}
                FROM {table_name}
                WHERE {rsid_col} IN ({placeholders})
            """
            try:
                cursor = conn.execute(query, chunk)
            except sqlite3.OperationalError as exc:
                logger.warning("PharmGKB query error: %s", exc)
                continue

            for row in cursor:
                row_dict = dict(row)
                rsid = str(row_dict.get(rsid_col, "")).strip()
                if not rsid:
                    continue

                match = PharmGKBMatch(
                    rsid=rsid,
                    gene=str(row_dict.get(gene_col, "") or "").strip(),
                    drug=str(row_dict.get(drug_col, "") or "").strip(),
                    phenotype=str(row_dict.get(pheno_col, "") or "").strip(),
                    evidence_level=str(row_dict.get(ev_col, "") or "").strip(),
                )

                results.setdefault(rsid, []).append(match)

    except sqlite3.Error as exc:
        logger.error("Error querying PharmGKB DB: %s", exc)
    finally:
        conn.close()

    total_matches = sum(len(v) for v in results.values())
    logger.info(
        "PharmGKB: matched %d rsIDs with %d total drug interactions",
        len(results),
        total_matches,
    )
    return results


def _significance_rank(significance: str) -> int:
    """Rank ClinVar significance for tie-breaking (higher = more significant)."""
    sig_lower = significance.lower().strip()
    if "pathogenic" in sig_lower and "likely" not in sig_lower and "benign" not in sig_lower:
        return 6
    if "likely pathogenic" in sig_lower or "likely_pathogenic" in sig_lower:
        return 5
    if "risk factor" in sig_lower or "risk_factor" in sig_lower:
        return 4
    if "drug response" in sig_lower or "drug_response" in sig_lower:
        return 4
    if "association" in sig_lower:
        return 3
    if "affects" in sig_lower:
        return 3
    if "protective" in sig_lower:
        return 2
    if "uncertain" in sig_lower:
        return 1
    return 0


def _is_significant(significance: str) -> bool:
    """Check if a ClinVar significance value is considered significant."""
    sig_lower = significance.lower().strip()
    for keyword in _SIGNIFICANT_CLINVAR:
        if keyword in sig_lower:
            return True
    return False


def annotate_genome(
    parsed_snps: dict[str, ParsedSNP],
    clinvar_db_path: str,
) -> tuple[list[AnnotatedSNP], MatchStats]:
    """Annotate parsed SNPs against ClinVar and PharmGKB databases.

    This is the main entry point for the matching pipeline. It:
    1. Queries both databases in batches
    2. Filters to significant variants (Pathogenic, Likely pathogenic, etc.)
    3. Always includes SNPs from the curated knowledge base
    4. Assigns categories and calculates significance scores

    Returns:
        Tuple of (list of AnnotatedSNP, MatchStats).
    """
    stats = MatchStats(total_snps=len(parsed_snps))

    all_rsids = list(parsed_snps.keys())
    curated_rsids = get_curated_rsids()

    logger.info(
        "Starting genome annotation: %d total SNPs, %d curated rsIDs to check",
        stats.total_snps,
        len(curated_rsids),
    )

    # Batch query both databases
    clinvar_matches = match_against_clinvar(all_rsids, clinvar_db_path)
    pharmgkb_matches = match_against_pharmgkb(all_rsids, clinvar_db_path)

    stats.clinvar_matches = len(clinvar_matches)
    stats.pharmgkb_matches = len(pharmgkb_matches)

    # Determine which rsIDs to include in the annotated output
    # Include: significant ClinVar matches + any PharmGKB matches + curated SNPs
    include_rsids: set[str] = set()

    for rsid, cv_match in clinvar_matches.items():
        if _is_significant(cv_match.significance):
            include_rsids.add(rsid)

    for rsid in pharmgkb_matches:
        include_rsids.add(rsid)

    # Always include curated SNPs that are present in the user's genome
    for rsid in curated_rsids:
        if rsid in parsed_snps:
            include_rsids.add(rsid)
            stats.curated_count += 1

    # Build annotated SNP list
    annotated: list[AnnotatedSNP] = []

    for rsid in include_rsids:
        snp = parsed_snps.get(rsid)
        if snp is None:
            continue

        cv = clinvar_matches.get(rsid)
        pgkb_list = pharmgkb_matches.get(rsid, [])
        curated = get_curated_snp(rsid)
        is_curated = curated is not None

        # Use first PharmGKB match for the primary fields (full list available via match_against_pharmgkb)
        pgkb = pgkb_list[0] if pgkb_list else None

        # Determine gene name: prefer ClinVar, then PharmGKB, then curated
        gene = None
        if cv and cv.gene:
            gene = cv.gene
        elif pgkb and pgkb.gene:
            gene = pgkb.gene
        elif curated:
            gene = curated.gene

        # Assign category
        category = categorize_snp(rsid, gene)

        # Calculate significance score
        sig_score = calculate_significance_score(
            clinvar_significance=cv.significance if cv else None,
            pharmgkb_evidence=pgkb.evidence_level if pgkb else None,
            is_curated=is_curated,
        )

        annotated_snp = AnnotatedSNP(
            rsid=rsid,
            chromosome=snp.chromosome,
            position=snp.position,
            genotype=snp.genotype,
            clinvar_significance=cv.significance if cv else None,
            clinvar_gene=cv.gene if cv else None,
            clinvar_condition=cv.condition if cv else None,
            clinvar_review_status=cv.review_status if cv else None,
            pharmgkb_gene=pgkb.gene if pgkb else None,
            pharmgkb_drug=pgkb.drug if pgkb else None,
            pharmgkb_phenotype=pgkb.phenotype if pgkb else None,
            pharmgkb_evidence_level=pgkb.evidence_level if pgkb else None,
            category=category,
            significance_score=sig_score,
        )

        annotated.append(annotated_snp)

        # Track category counts
        if category:
            stats.categories[category] = stats.categories.get(category, 0) + 1

    # Sort by significance score descending, then by chromosome/position
    annotated.sort(
        key=lambda a: (-a.significance_score, a.chromosome, a.position),
    )

    stats.significant_count = len(annotated)

    logger.info(
        "Annotation complete: %d significant variants found "
        "(ClinVar: %d, PharmGKB: %d, curated in genome: %d)",
        stats.significant_count,
        stats.clinvar_matches,
        stats.pharmgkb_matches,
        stats.curated_count,
    )

    return annotated, stats
