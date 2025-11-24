"""Multi-format genome file parser.

Supported formats:
    - 23andMe (tab-delimited, 4 columns)
    - AncestryDNA (tab-delimited, 5 columns with separate alleles)
    - MyHeritage (CSV, CAPS headers, RESULT column)
    - FamilyTreeDNA (CSV, CAPS headers, dash-separated RESULT)
    - LivingDNA (tab-delimited, same layout as 23andMe)
"""

from __future__ import annotations

import csv
import io
import logging
import os
from dataclasses import dataclass

from genevault.genome.normalizer import normalize_genotype

logger = logging.getLogger(__name__)

FORMAT_23ANDME = "23andMe"
FORMAT_ANCESTRYDNA = "AncestryDNA"
FORMAT_MYHERITAGE = "MyHeritage"
FORMAT_FAMILYTREEDNA = "FamilyTreeDNA"
FORMAT_LIVINGDNA = "LivingDNA"
FORMAT_UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ParsedSNP:
    """A single parsed SNP from a genome file."""

    rsid: str  # e.g. rs12345
    chromosome: str  # 1-22, X, Y, MT
    position: int
    genotype: str  # Normalized: AA, AG, etc.


def _strip_bom(line: str) -> str:
    """Remove UTF-8 BOM if present."""
    if line.startswith("\ufeff"):
        return line[1:]
    return line


def _normalize_chromosome(chrom: str) -> str:
    """Normalize chromosome identifiers."""
    c = chrom.strip().upper()
    # Remove 'CHR' prefix if present
    if c.startswith("CHR"):
        c = c[3:]
    # Normalize mitochondrial
    if c in ("M", "26", "MITO"):
        return "MT"
    return c


def _is_valid_rsid(rsid: str) -> bool:
    """Check if string looks like a valid rsID or internal ID."""
    rsid = rsid.strip().lower()
    if rsid.startswith("rs"):
        return len(rsid) > 2
    # Some files use 'i' prefix for internal IDs (23andMe)
    if rsid.startswith("i"):
        return len(rsid) > 1
    return False


def detect_format(file_path: str) -> str:
    """Detect the genome file format by reading the first 20 lines.

    Returns one of: '23andMe', 'AncestryDNA', 'MyHeritage', 'FamilyTreeDNA',
    'LivingDNA', or 'unknown'.
    """
    lines: list[str] = []
    with open(file_path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for i, raw_line in enumerate(fh):
            if i >= 20:
                break
            lines.append(_strip_bom(raw_line).rstrip("\r\n"))

    if not lines:
        return FORMAT_UNKNOWN

    # Collect comment and data lines
    comment_lines: list[str] = []
    data_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            comment_lines.append(stripped)
        else:
            data_lines.append(stripped)

    # Check for CSV formats (MyHeritage / FamilyTreeDNA)
    # They have uppercase header rows like RSID,CHROMOSOME,POSITION,RESULT
    for line in data_lines[:3]:
        upper = line.upper()
        if "RSID" in upper and "CHROMOSOME" in upper and "POSITION" in upper:
            # CSV with caps headers
            if "RESULT" in upper:
                # Distinguish MyHeritage from FamilyTreeDNA by checking data rows
                for data_line in data_lines[1:]:
                    if "," in data_line:
                        parts = data_line.split(",")
                        if len(parts) >= 4:
                            result = parts[3].strip().strip('"')
                            if "-" in result and len(result) == 3:
                                return FORMAT_FAMILYTREEDNA
                return FORMAT_MYHERITAGE

    # Check for AncestryDNA: tab-delimited, header with 'allele1' and 'allele2'
    for line in data_lines[:3]:
        lower = line.lower()
        if "allele1" in lower and "allele2" in lower:
            return FORMAT_ANCESTRYDNA

    # Check for tab-delimited formats (23andMe / LivingDNA)
    # 23andMe comment header: "# rsid\tchromosome\tposition\tgenotype"
    for cl in comment_lines:
        lower = cl.lower()
        if "rsid" in lower and "chromosome" in lower:
            # Both 23andMe and LivingDNA look similar
            # LivingDNA sometimes has a specific header marker
            if "livingdna" in lower or "living dna" in lower:
                return FORMAT_LIVINGDNA
            return FORMAT_23ANDME

    # Check data lines for tab-delimited 4-column format
    for line in data_lines:
        if "\t" in line:
            parts = line.split("\t")
            if len(parts) == 4 and _is_valid_rsid(parts[0]):
                return FORMAT_23ANDME
            if len(parts) == 5 and _is_valid_rsid(parts[0]):
                return FORMAT_ANCESTRYDNA

    # Check comment text for provider hints
    all_comments = " ".join(comment_lines).lower()
    if "23andme" in all_comments:
        return FORMAT_23ANDME
    if "ancestrydna" in all_comments or "ancestry" in all_comments:
        return FORMAT_ANCESTRYDNA
    if "myheritage" in all_comments:
        return FORMAT_MYHERITAGE
    if "family tree dna" in all_comments or "familytreedna" in all_comments:
        return FORMAT_FAMILYTREEDNA
    if "livingdna" in all_comments or "living dna" in all_comments:
        return FORMAT_LIVINGDNA

    return FORMAT_UNKNOWN


def _parse_23andme_line(parts: list[str]) -> ParsedSNP | None:
    """Parse a 23andMe / LivingDNA tab-delimited data line (4 columns)."""
    if len(parts) < 4:
        return None
    rsid = parts[0].strip()
    if not _is_valid_rsid(rsid):
        return None
    chrom = _normalize_chromosome(parts[1])
    try:
        pos = int(parts[2].strip())
    except ValueError:
        return None
    genotype = normalize_genotype(parts[3])
    return ParsedSNP(rsid=rsid, chromosome=chrom, position=pos, genotype=genotype)


def _parse_ancestry_line(parts: list[str]) -> ParsedSNP | None:
    """Parse an AncestryDNA tab-delimited data line (5 columns)."""
    if len(parts) < 5:
        return None
    rsid = parts[0].strip()
    if not _is_valid_rsid(rsid):
        return None
    chrom = _normalize_chromosome(parts[1])
    try:
        pos = int(parts[2].strip())
    except ValueError:
        return None
    allele1 = parts[3].strip().upper()
    allele2 = parts[4].strip().upper()
    genotype = normalize_genotype(allele1 + allele2)
    return ParsedSNP(rsid=rsid, chromosome=chrom, position=pos, genotype=genotype)


def _parse_csv_line(parts: list[str], is_ftdna: bool) -> ParsedSNP | None:
    """Parse a MyHeritage or FamilyTreeDNA CSV data line."""
    if len(parts) < 4:
        return None
    rsid = parts[0].strip().strip('"')
    if not _is_valid_rsid(rsid):
        return None
    chrom = _normalize_chromosome(parts[1].strip().strip('"'))
    try:
        pos = int(parts[2].strip().strip('"'))
    except ValueError:
        return None
    result = parts[3].strip().strip('"')
    genotype = normalize_genotype(result)
    return ParsedSNP(rsid=rsid, chromosome=chrom, position=pos, genotype=genotype)


def parse_genome_file(file_path: str) -> tuple[str, dict[str, ParsedSNP]]:
    """Parse a genome file and return the detected format and parsed SNPs.

    Streams the file line-by-line for memory efficiency (handles 600K+ lines).

    Returns:
        Tuple of (format_name, dict mapping rsid -> ParsedSNP).
    """
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"Genome file not found: {file_path}")

    fmt = detect_format(file_path)
    snps: dict[str, ParsedSNP] = {}
    line_count = 0
    skip_count = 0
    is_csv = fmt in (FORMAT_MYHERITAGE, FORMAT_FAMILYTREEDNA)
    is_ftdna = fmt == FORMAT_FAMILYTREEDNA
    is_ancestry = fmt == FORMAT_ANCESTRYDNA
    header_seen = False

    with open(file_path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for raw_line in fh:
            line_count += 1
            line = _strip_bom(raw_line).rstrip("\r\n")
            stripped = line.strip()

            # Skip empty lines and comments
            if not stripped:
                continue
            if stripped.startswith("#"):
                continue

            # Skip header row for CSV and AncestryDNA formats
            if not header_seen:
                upper = stripped.upper()
                if "RSID" in upper and ("CHROMOSOME" in upper or "CHR" in upper):
                    header_seen = True
                    continue

            parsed: ParsedSNP | None = None

            if is_csv:
                # Use csv reader for proper quoting support
                reader = csv.reader(io.StringIO(stripped))
                for row in reader:
                    parsed = _parse_csv_line(row, is_ftdna)
                    break
            elif is_ancestry:
                parts = stripped.split("\t")
                parsed = _parse_ancestry_line(parts)
            else:
                # 23andMe / LivingDNA / unknown (try tab-delimited)
                parts = stripped.split("\t")
                parsed = _parse_23andme_line(parts)

            if parsed is not None:
                snps[parsed.rsid] = parsed
            else:
                skip_count += 1
                if skip_count <= 10:
                    logger.warning(
                        "Skipping malformed line %d in %s: %s",
                        line_count,
                        file_path,
                        stripped[:120],
                    )

    if skip_count > 10:
        logger.warning(
            "Skipped %d additional malformed lines in %s",
            skip_count - 10,
            file_path,
        )

    logger.info(
        "Parsed %s: format=%s, snps=%d, skipped=%d, total_lines=%d",
        file_path,
        fmt,
        len(snps),
        skip_count,
        line_count,
    )

    return fmt, snps
