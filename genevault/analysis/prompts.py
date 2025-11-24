"""System and user prompt templates for each Claude analysis report type.

Three report types:
    - GENETIC_REPORT: per-category variant explanations
    - DISEASE_RISK: pathogenic/carrier/risk/protective classification
    - HEALTH_PROTOCOL: actionable daily supplement and lifestyle protocol
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# System prompts
# ---------------------------------------------------------------------------

_GENETIC_SYSTEM = (
    "You are a genetics counselor writing a detailed health analysis for a "
    "non-technical person. Explain each genetic variant clearly. For each "
    "variant: what the gene does (1 sentence), what this person's genotype "
    "means, clinical significance, any drug interactions, and practical "
    "implications. Use reassuring but honest tone. Flag Pathogenic variants "
    "clearly. Include rsID and gene name for reference. This is NOT medical "
    "advice - recommend consulting a healthcare provider for significant "
    "findings. Write in markdown with clear headers."
)

_DISEASE_RISK_SYSTEM = (
    "You are a genetic risk assessment specialist writing a disease risk "
    "report for a non-technical person. Classify each variant into: "
    "Pathogenic Variants (confirmed disease-causing), Carrier Status "
    "(recessive conditions), Risk Factors (increased risk), Protective "
    "Variants (beneficial). Explain what being a carrier means vs actually "
    "having a condition. Include population frequency where relevant. Use a "
    "calm, informative tone. Avoid catastrophizing. Flag anything requiring "
    "immediate medical attention. Write in markdown."
)

_HEALTH_PROTOCOL_SYSTEM = (
    "You are a precision health specialist creating an actionable daily "
    "health protocol based on genetic data. Create practical, specific "
    "recommendations. Include: Morning supplements (with dosages), Midday "
    "supplements, Evening supplements, Dietary framework (foods to emphasize "
    "and avoid based on genetic variants), Exercise recommendations (type, "
    "frequency, intensity based on fitness genes), Sleep optimization (based "
    "on circadian/caffeine metabolism genes), and key warnings (drug "
    "interactions to tell your doctor about). Be specific with supplement "
    "names and dosages. Note that this is informational, not medical advice. "
    "Write in markdown with clear daily schedule format."
)

# ---------------------------------------------------------------------------
# User prompt templates
# ---------------------------------------------------------------------------

_GENETIC_USER = """Analyze the following {snp_count} genetic variants in the **{category_name}** category.

For each variant provide:
1. What the gene does (1 sentence)
2. What this person's specific genotype means
3. Clinical significance and any known conditions
4. Drug interactions (if any from PharmGKB data)
5. Practical takeaways

Here are the variants:

{snp_table}
"""

_DISEASE_RISK_USER = """Analyze the following {snp_count} genetic variants for disease risk assessment.

Classify each variant into one of these categories:
- **Pathogenic Variants** - confirmed disease-causing mutations
- **Carrier Status** - heterozygous carriers of recessive conditions
- **Risk Factors** - variants that increase disease risk
- **Protective Variants** - variants that confer health benefits

For each variant, explain the clinical implications in plain language.

Here are the variants:

{snp_table}
"""

_HEALTH_PROTOCOL_USER = """Based on the genetic analysis findings below, create a complete actionable daily health protocol.

**Summary of Genetic Findings:**
{prior_findings}

**Relevant Genetic Variants ({snp_count} total):**
{snp_table}

Create a structured daily protocol covering:
1. Morning supplement stack (specific names, dosages, timing)
2. Midday supplements
3. Evening supplements
4. Dietary framework (foods to emphasize, foods to limit/avoid)
5. Exercise plan (type, frequency, intensity, duration)
6. Sleep optimization strategies
7. Key warnings for healthcare provider (drug interactions, sensitivities)
"""

# ---------------------------------------------------------------------------
# Public lookup dict
# ---------------------------------------------------------------------------

REPORT_PROMPTS: dict[str, dict[str, str]] = {
    "genetic": {
        "system": _GENETIC_SYSTEM,
        "user": _GENETIC_USER,
    },
    "disease_risk": {
        "system": _DISEASE_RISK_SYSTEM,
        "user": _DISEASE_RISK_USER,
    },
    "health_protocol": {
        "system": _HEALTH_PROTOCOL_SYSTEM,
        "user": _HEALTH_PROTOCOL_USER,
    },
}
