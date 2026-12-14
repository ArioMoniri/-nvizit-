"""ICD-10 diagnosis codes the patient types or says ("E11", "e on bir", "ı on") → the conditions lexicon.

A small, fixed code-prefix table maps a three-character ICD-10 category (or a range of them) to a
condition code of ``content/lexicon/conditions_tr.yaml`` where the lexicon has that condition: E10–E14 →
``diabetes``, I10–I15 → ``hypertension``, J45 → ``asthma``, and so on. The categories were checked against
the ICD-10-CM FY2027 code set (category titles). A code the table does not map is never guessed into a
condition: the reader keeps the patient's words and the code for staff.

Code here, not lexicon content: the table only routes a code to a signed lexicon entry; it adds no
condition of its own. Pure and deterministic (P15). Nothing here logs.
"""

from __future__ import annotations

import re

__all__ = ["ICD_RANGES", "condition_of", "normalise_code", "valid_code"]

#: (first category, last category, lexicon condition code), inclusive, three-character categories.
ICD_RANGES: tuple[tuple[str, str, str], ...] = (
    ("A15", "A19", "tuberculosis"),
    ("B15", "B19", "hepatitis"),  # viral hepatitis
    ("B20", "B24", "hiv"),
    ("C00", "C97", "cancer"),  # malignant neoplasms
    ("D50", "D64", "anaemia"),
    ("E03", "E03", "hypothyroidism"),  # other hypothyroidism
    ("E04", "E04", "goitre"),  # other nontoxic goitre
    ("E05", "E05", "hyperthyroidism"),  # thyrotoxicosis
    ("E07", "E07", "thyroid"),
    ("E10", "E14", "diabetes"),
    ("E66", "E66", "obesity"),
    ("E78", "E78", "cholesterol"),  # disorders of lipoprotein metabolism
    ("F20", "F20", "schizophrenia"),
    ("F31", "F31", "bipolar"),
    ("F32", "F33", "depression"),
    ("F41", "F41", "anxiety"),
    ("G20", "G20", "parkinson"),
    ("G30", "G30", "dementia"),  # Alzheimer's disease
    ("G35", "G35", "ms"),
    ("G40", "G40", "epilepsy"),
    ("G43", "G43", "migraine"),
    ("H40", "H40", "glaucoma"),
    ("I05", "I08", "valve"),  # chronic rheumatic heart diseases (revision 14)
    ("I10", "I15", "hypertension"),
    ("I20", "I25", "coronary"),  # ischaemic heart diseases
    ("I47", "I49", "arrhythmia"),  # I48 atrial fibrillation and flutter
    ("I34", "I37", "valve"),  # non-rheumatic valve disorders (revision 14)
    ("I50", "I50", "heart_failure"),
    ("I61", "I64", "stroke"),
    ("I83", "I83", "varicose"),
    ("I95", "I95", "hypotension"),
    ("J30", "J30", "allergy"),  # allergic rhinitis
    ("J41", "J44", "copd"),  # chronic bronchitis, emphysema, other COPD
    ("J45", "J46", "asthma"),
    ("J47", "J47", "bronchiectasis"),  # revision 14
    ("K21", "K21", "gastritis"),  # reflux (the lexicon's gastritis entry holds reflü)
    ("K25", "K29", "gastritis"),  # ulcers, gastritis
    ("K50", "K51", "ibd"),
    ("K74", "K74", "cirrhosis"),  # fibrosis and cirrhosis of liver (revision 14; before the liver range)
    ("K70", "K76", "liver"),
    ("L20", "L20", "eczema"),  # atopic dermatitis
    ("L40", "L40", "psoriasis"),
    ("M05", "M06", "rheumatoid"),
    ("M10", "M10", "gout"),
    ("M15", "M19", "osteoarthritis"),
    ("M32", "M32", "lupus"),
    ("M45", "M45", "ankylosing_spondylitis"),  # revision 14
    ("M80", "M81", "osteoporosis"),
    ("N18", "N19", "ckd"),  # chronic kidney disease (revision 14: its own lexicon entry)
    ("N20", "N20", "kidney_stone"),
    ("N40", "N40", "prostate"),
)

_CODE = re.compile(r"^([A-TV-Z])(\d{2})(?:\.(\d{1,2}))?$")


def normalise_code(code: str) -> str:
    """ "e11.9" → "E11.9", "ı10" → "I10" (Turkish dotless and dotted i are the letter I)."""
    c = code.strip().replace("ı", "I").replace("İ", "I").replace(",", ".").replace(" ", "")
    return c.upper()


def valid_code(code: str) -> bool:
    """An ICD-10 code by form: a letter (not U), two digits, optionally a dot and one or two digits.
    The form only: whether the category exists is not checked here."""
    return bool(_CODE.match(normalise_code(code)))


def condition_of(code: str) -> str | None:
    """The lexicon condition code of an ICD-10 code (its three-character category in
    :data:`ICD_RANGES`), or None: an unmapped code is never guessed into a condition."""
    m = _CODE.match(normalise_code(code))
    if not m:
        return None
    cat = m.group(1) + m.group(2)
    for lo, hi, condition in ICD_RANGES:
        if lo <= cat <= hi:
            return condition
    return None
