"""Deterministic checks. The LLM never has the last word on numbers, phones or ages."""
import re
from typing import Optional

# Native digits -> ASCII (Devanagari, Bengali, Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam)
_DIGITS = {}
for _base in (0x0966, 0x09E6, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66):
    for _i in range(10):
        _DIGITS[_base + _i] = ord("0") + _i


def ascii_digits(s: str) -> str:
    return s.translate(_DIGITS)


def digit_runs(s: str) -> list[str]:
    return re.findall(r"\d+", ascii_digits(s))


def _norm_name(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def validate_field(ftype: str, value: Optional[str]) -> tuple[Optional[str], list[str], list[str]]:
    """Return (normalised value, hard issues, soft notes)."""
    v = (value or "").strip()
    issues: list[str] = []
    notes: list[str] = []
    if not v:
        return None, issues, notes

    if ftype == "number":  # age
        d = re.sub(r"\D", "", ascii_digits(v))
        if not d or not (1 <= int(d) <= 120):
            issues.append("Age should be a number between 1 and 120")
            return (d or v), issues, notes
        return str(int(d)), issues, notes

    if ftype == "phone":
        d = re.sub(r"\D", "", ascii_digits(v))
        if len(d) == 12 and d.startswith("91"):
            d = d[2:]
        if len(d) == 11 and d.startswith("0"):
            d = d[1:]
        if len(d) != 10 or d[0] not in "6789":
            issues.append("Mobile number should be 10 digits starting with 6, 7, 8 or 9")
        return (d or v), issues, notes

    if ftype == "choice":  # relation
        key = v.lower().replace(" ", "").replace(".", "")
        norm = {"s/o": "S/o", "d/o": "D/o", "w/o": "W/o", "so": "S/o", "do": "D/o", "wo": "W/o"}.get(key)
        if not norm:
            issues.append("Relation should be S/o (son), D/o (daughter) or W/o (wife)")
            return v, issues, notes
        return norm, issues, notes

    if ftype == "address":
        v = ascii_digits(v)
        if not re.search(r"(?<!\d)\d{6}(?!\d)", v):
            notes.append("No 6-digit PIN code found in the address")
        return v, issues, notes

    if ftype == "name":
        if len(v) < 2:
            issues.append("Name looks too short")
        return v, issues, notes

    return v, issues, notes


def cross_validate(doc_type: str, fields: dict) -> None:
    """Checks that involve more than one field. Mutates the FieldState objects."""
    if doc_type == "name_mismatch":
        a, b = fields.get("name_variant_a"), fields.get("name_variant_b")
        if a and b and a.value and b.value and _norm_name(a.value) == _norm_name(b.value):
            msg = "Both names are identical, so there is no mismatch to explain. Check the two documents"
            if msg not in b.issues:
                b.issues.append(msg)
