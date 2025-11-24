"""Chat-with-genome handler.

Provides a conversational AI assistant that can answer questions about a
user's genetic data, reports, and health implications. Uses Claude Haiku
for fast, cost-effective responses with the user's genome context injected
into the system prompt.
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor

from openai import OpenAI, RateLimitError, APIError

from genevault.genome.matcher import AnnotatedSNP
from genevault.models import Report

logger = logging.getLogger(__name__)

_CHAT_MODEL = "glm-5"
_CHAT_MAX_TOKENS = 2048

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="claude-chat")

_CHAT_SYSTEM_TEMPLATE = """You are a friendly genetic health assistant. You have access to this person's genetic data and analysis reports. Answer questions about their health, supplements, diet, exercise, or genetic variants in plain, accessible language. Always note that you're providing informational content, not medical advice.

When referencing specific variants, include the rsID and gene name. If asked about something not covered in the genetic data, say so honestly rather than guessing.

Keep responses concise but thorough. Use markdown formatting for readability.

GENETIC DATA CONTEXT:
{genome_context}"""

# Maximum SNPs to include in chat context (top by significance)
_MAX_CONTEXT_SNPS = 50

# Maximum chars from reports to include in context
_MAX_REPORT_CONTEXT_CHARS = 6000


class GenomeChatHandler:
    """Handles chat messages with genome-aware AI responses."""

    def __init__(self, zai_api_key: str, zai_base_url: str):
        if not zai_api_key:
            raise ValueError("Z.AI API key is required for chat")
        self.client = OpenAI(api_key=zai_api_key, base_url=zai_base_url)

    def build_genome_context(
        self,
        annotated_snps: list[AnnotatedSNP],
        reports: list[Report],
    ) -> str:
        """Build a context string from the user's genome data and existing reports.

        Includes:
            - Top 50 most significant SNPs as a summary table
            - Key findings from existing reports (truncated to fit context)

        This context is injected into every chat message as system context.
        """
        parts: list[str] = []

        # Top significant SNPs as a compact table
        top_snps = sorted(annotated_snps, key=lambda s: -s.significance_score)[:_MAX_CONTEXT_SNPS]

        if top_snps:
            parts.append("## Your Top Genetic Variants\n")
            parts.append("| rsID | Gene | Genotype | Significance | Condition | Drug |")
            parts.append("|------|------|----------|-------------|-----------|------|")

            for s in top_snps:
                gene = s.clinvar_gene or s.pharmgkb_gene or "-"
                sig = s.clinvar_significance or "-"
                condition = s.clinvar_condition or "-"
                if len(condition) > 40:
                    condition = condition[:37] + "..."
                drug = s.pharmgkb_drug or "-"
                parts.append(f"| {s.rsid} | {gene} | {s.genotype} | {sig} | {condition} | {drug} |")

            parts.append("")

        # Include key findings from existing reports
        if reports:
            parts.append("## Report Summaries\n")
            for report in reports:
                report_label = report.report_type.replace("_", " ").title()
                parts.append(f"### {report_label}\n")

                content = report.content_md or ""
                # Take a meaningful excerpt from the report
                excerpt = _extract_report_excerpt(content, _MAX_REPORT_CONTEXT_CHARS // max(len(reports), 1))
                if excerpt:
                    parts.append(excerpt)
                    parts.append("")

        context = "\n".join(parts)

        # Hard cap on total context size (~4000 tokens)
        if len(context) > 16000:
            context = context[:15900] + "\n\n_(context truncated)_"

        return context

    async def handle_message(
        self,
        user_message: str,
        genome_context: str,
        chat_history: list[dict],
    ) -> str:
        """Handle a chat message and return the AI response.

        Args:
            user_message: The user's question or message.
            genome_context: Pre-built context string from build_genome_context().
            chat_history: Prior messages as a list of {role, content} dicts.

        Returns:
            The AI assistant's response as a string.
        """
        system = _CHAT_SYSTEM_TEMPLATE.format(genome_context=genome_context)

        messages = list(chat_history) + [{"role": "user", "content": user_message}]

        # Ensure message history doesn't exceed a reasonable length
        # Keep system context + last 20 messages
        if len(messages) > 20:
            messages = messages[-20:]

        loop = asyncio.get_running_loop()

        try:
            response = await loop.run_in_executor(
                _executor,
                self._call_zai,
                system,
                messages,
            )
            return response
        except RateLimitError:
            logger.warning("Chat rate limited, retrying after short delay...")
            await asyncio.sleep(5)
            try:
                response = await loop.run_in_executor(
                    _executor,
                    self._call_zai,
                    system,
                    messages,
                )
                return response
            except APIError as exc:
                logger.error("Chat API error after retry: %s", exc)
                return (
                    "I'm having trouble connecting to the AI service right now. "
                    "Please try again in a moment."
                )
        except APIError as exc:
            logger.error("Chat API error: %s", exc)
            return (
                "I'm sorry, I encountered an error processing your question. "
                "Please try again."
            )

    def _call_zai(self, system: str, messages: list[dict]) -> str:
        """Synchronous Z.AI API call (runs in thread executor)."""
        response = self.client.chat.completions.create(
            model=_CHAT_MODEL,
            max_tokens=_CHAT_MAX_TOKENS,
            messages=[{"role": "system", "content": system}] + messages,
        )
        return response.choices[0].message.content


def _extract_report_excerpt(content: str, max_chars: int) -> str:
    """Extract a meaningful excerpt from a report for chat context.

    Prioritizes headers and content near the beginning (which typically
    contains the most important findings). Skips the disclaimer section.
    """
    if not content:
        return ""

    lines = content.split("\n")
    excerpt_lines: list[str] = []
    char_count = 0

    for line in lines:
        stripped = line.strip().lower()

        # Stop at disclaimer section
        if "medical disclaimer" in stripped and stripped.startswith("#"):
            break

        # Stop at table of contents (not useful for chat context)
        if "table of contents" in stripped and stripped.startswith("#"):
            continue

        if char_count + len(line) + 1 > max_chars:
            break

        excerpt_lines.append(line)
        char_count += len(line) + 1

    return "\n".join(excerpt_lines)
