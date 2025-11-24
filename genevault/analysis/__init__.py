"""Claude API analysis engine for GeneVault.

Orchestrates genome analysis through Claude's API to produce three reports:
    1. Genetic Report - detailed per-category variant analysis
    2. Disease Risk Report - pathogenic/carrier/risk classification
    3. Health Protocol - actionable daily supplement and lifestyle plan
"""

from genevault.analysis.batcher import SNPBatch, create_batches, format_snp_table
from genevault.analysis.orchestrator import AnalysisOrchestrator
from genevault.analysis.reports import (
    assemble_disease_report,
    assemble_genetic_report,
    assemble_health_protocol,
    generate_pdf,
    markdown_to_html,
)

__all__ = [
    "AnalysisOrchestrator",
    "SNPBatch",
    "assemble_disease_report",
    "assemble_genetic_report",
    "assemble_health_protocol",
    "create_batches",
    "format_snp_table",
    "generate_pdf",
    "markdown_to_html",
]
