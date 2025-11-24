"""GeneVault genome processing pipeline.

Modules:
    parser      - Multi-format genome file parser (23andMe, AncestryDNA, etc.)
    normalizer  - Genotype normalization and complementation
    matcher     - Cross-reference SNPs against ClinVar and PharmGKB databases
    categories  - Curated SNP knowledge base with ~200 well-studied variants
"""

from genevault.genome.parser import ParsedSNP, detect_format, parse_genome_file
from genevault.genome.normalizer import (
    complement_base,
    complement_genotype,
    normalize_genotype,
)
from genevault.genome.matcher import AnnotatedSNP, MatchStats, annotate_genome
from genevault.genome.categories import (
    CATEGORY_NAMES,
    CuratedSNP,
    get_curated_rsids,
    get_curated_snps,
)

__all__ = [
    "ParsedSNP",
    "detect_format",
    "parse_genome_file",
    "complement_base",
    "complement_genotype",
    "normalize_genotype",
    "AnnotatedSNP",
    "MatchStats",
    "annotate_genome",
    "CATEGORY_NAMES",
    "CuratedSNP",
    "get_curated_rsids",
    "get_curated_snps",
]
