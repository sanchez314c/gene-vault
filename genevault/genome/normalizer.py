"""Genotype normalization and complementation utilities."""

from __future__ import annotations

_COMPLEMENT_MAP: dict[str, str] = {
    "A": "T",
    "T": "A",
    "C": "G",
    "G": "C",
    "a": "t",
    "t": "a",
    "c": "g",
    "g": "c",
}

# Special genotypes that should not be sorted or complemented
_SPECIAL_GENOTYPES = frozenset({"--", "DD", "II", "DI", "ID"})


def normalize_genotype(genotype: str) -> str:
    """Normalize a genotype string.

    - Strips whitespace
    - Removes dashes between alleles (A-G -> AG)
    - Uppercases
    - Sorts alleles alphabetically (GA -> AG, TC -> CT)
    - Preserves special genotypes: --, DD, II, DI

    Single-character genotypes (hemizygous X/Y/MT) are returned as-is (uppercased).
    """
    gt = genotype.strip().upper()

    if not gt or gt in _SPECIAL_GENOTYPES:
        return gt

    # Handle dash-separated alleles like "A-G"
    if len(gt) == 3 and gt[1] == "-":
        gt = gt[0] + gt[2]

    # Remove any remaining dashes that aren't the "--" no-call
    if gt == "-":
        return "-"

    gt = gt.replace("-", "")

    if len(gt) == 0:
        return "--"

    if len(gt) == 1:
        return gt

    if len(gt) == 2:
        # Sort alleles alphabetically
        return "".join(sorted(gt))

    # Longer than 2 chars is unusual but return sorted
    return "".join(sorted(gt))


def complement_base(base: str) -> str:
    """Return the complement of a single nucleotide base.

    A <-> T, C <-> G. Non-nucleotide characters (D, I, -) are returned as-is.
    """
    return _COMPLEMENT_MAP.get(base, base)


def complement_genotype(genotype: str) -> str:
    """Complement each base in a genotype string.

    Special genotypes (--, DD, II, DI) are returned unchanged.
    The result is normalized (sorted alphabetically) after complementation.
    """
    gt = genotype.strip().upper()

    if not gt or gt in _SPECIAL_GENOTYPES:
        return gt

    complemented = "".join(complement_base(b) for b in gt)
    return normalize_genotype(complemented)
