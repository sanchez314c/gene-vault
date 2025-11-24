"""Group annotated SNPs into Claude-sized batches by category.

Each batch contains a pre-formatted markdown table ready for injection into
the Claude prompt template.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from genevault.genome.matcher import AnnotatedSNP

logger = logging.getLogger(__name__)

# Maximum SNPs per batch to stay well within Claude's context window
_MAX_BATCH_SIZE = 150

# Uncategorized SNPs must exceed this significance score to be included
_UNCATEGORIZED_MIN_SCORE = 2.0


@dataclass(frozen=True, slots=True)
class SNPBatch:
    """A group of annotated SNPs in one category, ready for a Claude prompt."""

    category: str
    snps: list[AnnotatedSNP]
    formatted_table: str  # Pre-formatted markdown table


def format_snp_table(snps: list[AnnotatedSNP]) -> str:
    """Format a list of AnnotatedSNPs as a markdown table for Claude prompts.

    Columns: rsID | Gene | Genotype | ClinVar Significance | PharmGKB Drug | Score
    """
    if not snps:
        return "_No variants in this category._"

    lines: list[str] = []
    lines.append("| rsID | Gene | Genotype | ClinVar Significance | Condition | PharmGKB Drug | Score |")
    lines.append("|------|------|----------|---------------------|-----------|---------------|-------|")

    for s in snps:
        gene = s.clinvar_gene or s.pharmgkb_gene or "-"
        clinvar = s.clinvar_significance or "-"
        condition = s.clinvar_condition or "-"
        # Truncate long condition strings to keep the table readable
        if len(condition) > 60:
            condition = condition[:57] + "..."
        drug = s.pharmgkb_drug or "-"
        score = f"{s.significance_score:.1f}"
        lines.append(f"| {s.rsid} | {gene} | {s.genotype} | {clinvar} | {condition} | {drug} | {score} |")

    return "\n".join(lines)


def create_batches(annotated_snps: list[AnnotatedSNP]) -> list[SNPBatch]:
    """Group annotated SNPs by category and format each as a markdown table.

    SNPs are grouped by their assigned category. Uncategorized SNPs are only
    included if they have a significance score above the threshold.

    Each category group is split into sub-batches of at most _MAX_BATCH_SIZE
    SNPs to stay within Claude's context window.

    Returns a list of SNPBatch objects sorted by category name.
    """
    # Group by category
    groups: dict[str, list[AnnotatedSNP]] = {}
    for snp in annotated_snps:
        cat = snp.category or "uncategorized"
        groups.setdefault(cat, []).append(snp)

    # Filter uncategorized: only keep high-significance ones
    if "uncategorized" in groups:
        filtered = [
            s for s in groups["uncategorized"]
            if s.significance_score >= _UNCATEGORIZED_MIN_SCORE
        ]
        if filtered:
            groups["uncategorized"] = filtered
        else:
            del groups["uncategorized"]

    batches: list[SNPBatch] = []

    for category in sorted(groups.keys()):
        snps = groups[category]
        # Sort within category by significance score descending
        snps.sort(key=lambda s: -s.significance_score)

        # Split into sub-batches if needed
        for i in range(0, len(snps), _MAX_BATCH_SIZE):
            chunk = snps[i : i + _MAX_BATCH_SIZE]
            table = format_snp_table(chunk)
            batches.append(SNPBatch(category=category, snps=chunk, formatted_table=table))

    logger.info(
        "Created %d batches across %d categories from %d annotated SNPs",
        len(batches),
        len(groups),
        len(annotated_snps),
    )

    return batches


def format_findings_summary(genetic_content: str, disease_content: str) -> str:
    """Summarize key findings from reports 1 and 2 for the health protocol prompt.

    Extracts the most important information (pathogenic variants, drug
    interactions, high-significance findings) and keeps it under ~3000 tokens
    so it fits within the health protocol's context budget.
    """
    summary_parts: list[str] = []

    # Extract pathogenic and high-risk findings from genetic report
    genetic_highlights = _extract_highlights(genetic_content, max_chars=4000)
    if genetic_highlights:
        summary_parts.append("### Key Genetic Findings\n")
        summary_parts.append(genetic_highlights)

    # Extract disease risk classifications from disease report
    disease_highlights = _extract_highlights(disease_content, max_chars=4000)
    if disease_highlights:
        summary_parts.append("\n### Key Disease Risk Findings\n")
        summary_parts.append(disease_highlights)

    result = "\n".join(summary_parts)

    # Hard cap at ~12000 chars (~3000 tokens)
    if len(result) > 12000:
        result = result[:11900] + "\n\n_(findings truncated for context limit)_"

    return result if result.strip() else "_No significant findings from prior reports._"


def _extract_highlights(content: str, max_chars: int = 4000) -> str:
    """Extract the most important lines from a report section.

    Prioritizes lines containing keywords like Pathogenic, risk, drug,
    warning, important, carrier, and actionable findings.
    """
    if not content:
        return ""

    priority_patterns = [
        re.compile(r"pathogenic", re.IGNORECASE),
        re.compile(r"likely.pathogenic", re.IGNORECASE),
        re.compile(r"risk.factor", re.IGNORECASE),
        re.compile(r"drug.(?:response|interaction)", re.IGNORECASE),
        re.compile(r"carrier", re.IGNORECASE),
        re.compile(r"protective", re.IGNORECASE),
        re.compile(r"(?:warning|important|attention|flag)", re.IGNORECASE),
    ]

    lines = content.split("\n")
    scored_lines: list[tuple[int, str]] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Headers always get included
        if stripped.startswith("#"):
            scored_lines.append((10, line))
            continue

        # Score each line by how many priority patterns it matches
        score = 0
        for pattern in priority_patterns:
            if pattern.search(stripped):
                score += 1

        if score > 0:
            scored_lines.append((score, line))

    # Sort by score descending, take enough to fit within budget
    scored_lines.sort(key=lambda x: -x[0])

    result_lines: list[str] = []
    char_count = 0
    for _, line in scored_lines:
        if char_count + len(line) + 1 > max_chars:
            break
        result_lines.append(line)
        char_count += len(line) + 1

    return "\n".join(result_lines)
