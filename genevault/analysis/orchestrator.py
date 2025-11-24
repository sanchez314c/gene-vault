"""Main analysis pipeline orchestrator.

Coordinates the full genome analysis pipeline:
    1. Parse genome file
    2. Match against ClinVar + PharmGKB databases
    3. Batch SNPs by category
    4. Generate Genetic Report via Claude API (per-category)
    5. Generate Disease Risk Report via Claude API (by significance type)
    6. Generate Health Protocol via Claude API (synthesis of findings)
    7. Save reports as markdown, HTML, and PDF
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Awaitable, Callable

from openai import OpenAI, RateLimitError, APIError
from sqlalchemy.ext.asyncio import AsyncSession

from genevault.analysis.batcher import (
    SNPBatch,
    create_batches,
    format_findings_summary,
    format_snp_table,
)
from genevault.analysis.prompts import REPORT_PROMPTS
from genevault.analysis.reports import (
    assemble_disease_report,
    assemble_genetic_report,
    assemble_health_protocol,
    generate_pdf,
    markdown_to_html,
)
from genevault.genome.matcher import AnnotatedSNP, annotate_genome
from genevault.genome.parser import parse_genome_file
from genevault.models import Report

logger = logging.getLogger(__name__)

# Z.AI GLM-5 model for detailed reports
_REPORT_MODEL = "glm-5"
_REPORT_MAX_TOKENS = 4096

# Thread pool for running sync Claude API calls from async context
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="claude-api")

# Report output base directory (relative to project root)
_REPORTS_DIR = "data/reports"


class AnalysisOrchestrator:
    """Orchestrates the full genome analysis pipeline through Claude's API."""

    def __init__(self, zai_api_key: str, zai_base_url: str, clinvar_db_path: str):
        if not zai_api_key:
            raise ValueError("Z.AI API key is required for analysis")
        self.client = OpenAI(api_key=zai_api_key, base_url=zai_base_url)
        self.clinvar_db_path = clinvar_db_path

    async def run_full_analysis(
        self,
        genome_file_path: str,
        analysis_id: str,
        user_id: str,
        db_session: AsyncSession,
        progress_callback: Callable[[int, str, str], Awaitable[None]],
    ) -> list[Report]:
        """Run the full analysis pipeline.

        Updates progress via the callback: (percent, step_label, detail).
        Returns a list of 3 Report model instances (genetic, disease, protocol).
        """
        loop = asyncio.get_running_loop()

        # ------------------------------------------------------------------
        # Step 1 (0-10%): Parse genome file
        # ------------------------------------------------------------------
        await progress_callback(5, "Parsing genome file...", "Detecting format...")

        format_name, parsed_snps = await loop.run_in_executor(
            _executor, parse_genome_file, genome_file_path
        )
        total_snps = len(parsed_snps)

        await progress_callback(
            10, "Genome parsed", f"Found {total_snps:,} SNPs in {format_name} format"
        )

        # ------------------------------------------------------------------
        # Step 2 (10-25%): Match against databases
        # ------------------------------------------------------------------
        await progress_callback(
            15, "Matching against ClinVar database...", "Cross-referencing variants..."
        )

        annotated_snps, match_stats = await loop.run_in_executor(
            _executor, annotate_genome, parsed_snps, self.clinvar_db_path
        )

        await progress_callback(
            25,
            "Database matching complete",
            f"{match_stats.significant_count} significant variants found",
        )

        # ------------------------------------------------------------------
        # Step 3 (25-35%): Create batches
        # ------------------------------------------------------------------
        await progress_callback(
            30, "Categorizing variants...", "Grouping by health category..."
        )

        batches = create_batches(annotated_snps)

        await progress_callback(
            35, "Batching complete", f"{len(batches)} categories to analyze"
        )

        # ------------------------------------------------------------------
        # Step 4 (35-65%): Generate Genetic Report
        # ------------------------------------------------------------------
        await progress_callback(35, "Generating Genetic Report...", "")

        genetic_sections: list[str] = []
        for i, batch in enumerate(batches):
            pct = 35 + int((i / max(len(batches), 1)) * 30)
            await progress_callback(
                pct,
                f"Analyzing {batch.category.replace('_', ' ').title()}...",
                f"Category {i + 1}/{len(batches)}",
            )
            section = await loop.run_in_executor(
                _executor, self._generate_report_section, "genetic", batch
            )
            genetic_sections.append(section)

        genetic_content = assemble_genetic_report(
            genetic_sections, format_name, total_snps, match_stats.significant_count
        )

        # ------------------------------------------------------------------
        # Step 5 (65-80%): Generate Disease Risk Report
        # ------------------------------------------------------------------
        await progress_callback(65, "Generating Disease Risk Report...", "")

        disease_content = await loop.run_in_executor(
            _executor, self._generate_disease_report, annotated_snps
        )

        await progress_callback(78, "Disease Risk Report complete", "")

        # ------------------------------------------------------------------
        # Step 6 (80-95%): Generate Health Protocol
        # ------------------------------------------------------------------
        await progress_callback(
            80, "Generating Actionable Health Protocol...", "Synthesizing findings..."
        )

        protocol_content = await loop.run_in_executor(
            _executor,
            self._generate_health_protocol,
            annotated_snps,
            genetic_content,
            disease_content,
        )

        await progress_callback(93, "Health Protocol complete", "")

        # ------------------------------------------------------------------
        # Step 7 (95-100%): Save reports + generate PDFs
        # ------------------------------------------------------------------
        await progress_callback(95, "Saving reports...", "Generating PDFs...")

        genome_info = {
            "format_name": format_name,
            "total_snps": total_snps,
            "significant_count": match_stats.significant_count,
        }

        reports = await self._save_reports(
            analysis_id,
            user_id,
            genetic_content,
            disease_content,
            protocol_content,
            genome_info,
            db_session,
        )

        await progress_callback(100, "Analysis complete!", "3 reports generated")

        return reports

    # ------------------------------------------------------------------
    # Claude API calls (all synchronous, run in thread executor)
    # ------------------------------------------------------------------

    def _generate_report_section(self, report_type: str, batch: SNPBatch) -> str:
        """Call Claude API for one category batch. Returns markdown text."""
        prompts = REPORT_PROMPTS[report_type]
        system_prompt = prompts["system"]
        user_prompt = prompts["user"].format(
            category_name=batch.category.replace("_", " ").title(),
            snp_count=len(batch.snps),
            snp_table=batch.formatted_table,
            prior_findings="",  # Not used for genetic report, but keeps format() happy
        )

        try:
            response = self.client.chat.completions.create(
                model=_REPORT_MODEL,
                max_tokens=_REPORT_MAX_TOKENS,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            text = response.choices[0].message.content
            tokens_used = response.usage.completion_tokens if response.usage else 0
            logger.info(
                "Z.AI API call complete for %s/%s: %d tokens used",
                report_type,
                batch.category,
                tokens_used,
            )
            return text
        except RateLimitError:
            logger.warning("Rate limited on %s/%s, retrying after delay...", report_type, batch.category)
            import time
            time.sleep(30)
            return self._generate_report_section(report_type, batch)
        except APIError as exc:
            logger.error("Z.AI API error for %s/%s: %s", report_type, batch.category, exc)
            return (
                f"## {batch.category.replace('_', ' ').title()}\n\n"
                f"_Analysis could not be completed for this category due to an API error. "
                f"Please retry the analysis._\n"
            )

    def _generate_disease_report(self, annotated_snps: list[AnnotatedSNP]) -> str:
        """Generate the disease risk report by grouping SNPs by significance type.

        Makes 2-3 Claude API calls: one for pathogenic+carrier, one for
        risk factors, and optionally one for protective variants.
        """
        # Group SNPs by significance type
        pathogenic_snps: list[AnnotatedSNP] = []
        carrier_snps: list[AnnotatedSNP] = []
        risk_snps: list[AnnotatedSNP] = []
        protective_snps: list[AnnotatedSNP] = []

        for snp in annotated_snps:
            sig = (snp.clinvar_significance or "").lower()
            if "pathogenic" in sig and "benign" not in sig:
                if "likely" in sig:
                    # Likely pathogenic could be carrier or pathogenic
                    # Heterozygous for recessive = carrier
                    if len(snp.genotype) == 2 and snp.genotype[0] != snp.genotype[1]:
                        carrier_snps.append(snp)
                    else:
                        pathogenic_snps.append(snp)
                else:
                    pathogenic_snps.append(snp)
            elif "risk" in sig or "association" in sig or "affects" in sig:
                risk_snps.append(snp)
            elif "protective" in sig:
                protective_snps.append(snp)
            elif "drug" in sig:
                risk_snps.append(snp)  # Drug response goes into risk factors
            elif snp.significance_score >= 3.0:
                # High-score SNPs without clear classification go to risk
                risk_snps.append(snp)

        prompts = REPORT_PROMPTS["disease_risk"]
        system_prompt = prompts["system"]

        # Generate section for pathogenic + carrier variants (combined call)
        pathogenic_text = ""
        carrier_text = ""
        combined = pathogenic_snps + carrier_snps
        if combined:
            table = format_snp_table(combined)
            user_prompt = prompts["user"].format(
                category_name="Pathogenic and Carrier Variants",
                snp_count=len(combined),
                snp_table=table,
                prior_findings="",
            )
            try:
                response = self.client.chat.completions.create(
                    model=_REPORT_MODEL,
                    max_tokens=_REPORT_MAX_TOKENS,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                full_text = response.choices[0].message.content
                pathogenic_text, carrier_text = _split_pathogenic_carrier(full_text)
                tokens_used = response.usage.completion_tokens if response.usage else 0
                logger.info("Disease report pathogenic/carrier: %d tokens", tokens_used)
            except APIError as exc:
                logger.error("Disease report pathogenic/carrier API error: %s", exc)
                pathogenic_text = "_Could not generate pathogenic variant analysis._"
                carrier_text = "_Could not generate carrier status analysis._"

        # Generate section for risk factors
        risk_text = ""
        if risk_snps:
            table = format_snp_table(risk_snps)
            user_prompt = prompts["user"].format(
                category_name="Risk Factors",
                snp_count=len(risk_snps),
                snp_table=table,
                prior_findings="",
            )
            try:
                response = self.client.chat.completions.create(
                    model=_REPORT_MODEL,
                    max_tokens=_REPORT_MAX_TOKENS,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                risk_text = response.choices[0].message.content
                tokens_used = response.usage.completion_tokens if response.usage else 0
                logger.info("Disease report risk factors: %d tokens", tokens_used)
            except APIError as exc:
                logger.error("Disease report risk factors API error: %s", exc)
                risk_text = "_Could not generate risk factor analysis._"

        # Generate section for protective variants (only if we have any)
        protective_text = ""
        if protective_snps:
            table = format_snp_table(protective_snps)
            user_prompt = prompts["user"].format(
                category_name="Protective Variants",
                snp_count=len(protective_snps),
                snp_table=table,
                prior_findings="",
            )
            try:
                response = self.client.chat.completions.create(
                    model=_REPORT_MODEL,
                    max_tokens=_REPORT_MAX_TOKENS,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                protective_text = response.choices[0].message.content
                tokens_used = response.usage.completion_tokens if response.usage else 0
                logger.info("Disease report protective: %d tokens", tokens_used)
            except APIError as exc:
                logger.error("Disease report protective API error: %s", exc)
                protective_text = "_Could not generate protective variant analysis._"

        # Handle empty sections
        if not pathogenic_text.strip():
            pathogenic_text = "No pathogenic variants were identified in your genome data. This is a positive finding."
        if not carrier_text.strip():
            carrier_text = "No carrier status variants were identified in the analyzed data."
        if not risk_text.strip():
            risk_text = "No significant risk factor variants were identified in the analyzed data."
        if not protective_text.strip():
            protective_text = "No protective variants were identified in the analyzed data."

        return assemble_disease_report(pathogenic_text, carrier_text, risk_text, protective_text)

    def _generate_health_protocol(
        self,
        annotated_snps: list[AnnotatedSNP],
        genetic_content: str,
        disease_content: str,
    ) -> str:
        """Generate the actionable health protocol from prior findings.

        Synthesizes genetic and disease reports into a single Claude call
        with higher context to produce a daily health protocol.
        """
        # Summarize prior findings to fit context budget
        prior_findings = format_findings_summary(genetic_content, disease_content)

        # Build a summary table of the most actionable SNPs
        actionable = [
            s for s in annotated_snps
            if s.significance_score >= 2.0
            or s.pharmgkb_drug
            or (s.clinvar_significance and "pathogenic" in s.clinvar_significance.lower())
        ]
        # Cap at 100 most significant
        actionable.sort(key=lambda s: -s.significance_score)
        actionable = actionable[:100]

        table = format_snp_table(actionable)

        prompts = REPORT_PROMPTS["health_protocol"]
        user_prompt = prompts["user"].format(
            category_name="Health Protocol",
            snp_count=len(actionable),
            snp_table=table,
            prior_findings=prior_findings,
        )

        try:
            response = self.client.chat.completions.create(
                model=_REPORT_MODEL,
                max_tokens=_REPORT_MAX_TOKENS,
                messages=[
                    {"role": "system", "content": prompts["system"]},
                    {"role": "user", "content": user_prompt},
                ],
            )
            protocol_text = response.choices[0].message.content
            tokens_used = response.usage.completion_tokens if response.usage else 0
            logger.info("Health protocol: %d tokens", tokens_used)
        except APIError as exc:
            logger.error("Health protocol API error: %s", exc)
            protocol_text = (
                "## Health Protocol\n\n"
                "_The health protocol could not be generated due to an API error. "
                "Please retry the analysis._\n"
            )

        genome_info = {
            "format_name": "Unknown",
            "total_snps": len(annotated_snps),
            "significant_count": len(actionable),
        }
        return assemble_health_protocol(protocol_text, genome_info)

    # ------------------------------------------------------------------
    # Report persistence
    # ------------------------------------------------------------------

    async def _save_reports(
        self,
        analysis_id: str,
        user_id: str,
        genetic_content: str,
        disease_content: str,
        protocol_content: str,
        genome_info: dict,
        db_session: AsyncSession,
    ) -> list[Report]:
        """Save all three reports as markdown, HTML, and PDF.

        Returns a list of 3 Report model instances.
        """
        loop = asyncio.get_running_loop()

        # Determine report output directory
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        reports_dir = os.path.join(base_dir, _REPORTS_DIR, analysis_id)
        os.makedirs(reports_dir, exist_ok=True)

        report_specs = [
            ("genetic", "GeneVault Genetic Analysis Report", genetic_content),
            ("disease_risk", "GeneVault Disease Risk Assessment", disease_content),
            ("health_protocol", "GeneVault Personalized Health Protocol", protocol_content),
        ]

        reports: list[Report] = []

        for report_type, title, md_content in report_specs:
            # Convert markdown to HTML
            html_content = markdown_to_html(md_content, title)

            # Generate PDF in executor (WeasyPrint is CPU-heavy)
            pdf_filename = f"{report_type}_{analysis_id}.pdf"
            pdf_path = os.path.join(reports_dir, pdf_filename)

            try:
                await loop.run_in_executor(
                    _executor, generate_pdf, html_content, pdf_path
                )
            except Exception as exc:
                logger.error("PDF generation failed for %s: %s", report_type, exc)
                pdf_path = None

            # Count tokens (rough estimate: 1 token per 4 chars)
            token_estimate = len(md_content) // 4

            # Create Report model instance
            report = Report(
                id=str(uuid.uuid4()),
                analysis_id=analysis_id,
                user_id=user_id,
                report_type=report_type,
                content_md=md_content,
                content_html=html_content,
                pdf_path=pdf_path,
                model_used=_REPORT_MODEL,
                token_count=token_estimate,
            )

            db_session.add(report)
            reports.append(report)

            logger.info(
                "Saved %s report: %d chars markdown, PDF at %s",
                report_type,
                len(md_content),
                pdf_path or "N/A",
            )

        await db_session.flush()

        return reports


def _split_pathogenic_carrier(text: str) -> tuple[str, str]:
    """Split a combined pathogenic/carrier response into two sections.

    Looks for section headers like "Pathogenic" and "Carrier" to split.
    If splitting fails, returns the full text as pathogenic with empty carrier.
    """
    lines = text.split("\n")
    pathogenic_lines: list[str] = []
    carrier_lines: list[str] = []
    current_target = pathogenic_lines

    for line in lines:
        lower = line.lower().strip()
        # Detect transition to carrier section
        if ("carrier" in lower and lower.startswith("#")) or lower.startswith("## carrier"):
            current_target = carrier_lines
        elif ("pathogenic" in lower and lower.startswith("#")) and current_target is carrier_lines:
            # If we somehow hit pathogenic again after carrier, stay in carrier
            pass
        current_target.append(line)

    pathogenic_text = "\n".join(pathogenic_lines).strip()
    carrier_text = "\n".join(carrier_lines).strip()

    # If we couldn't split, put everything in pathogenic
    if not carrier_text:
        return pathogenic_text, ""

    return pathogenic_text, carrier_text
