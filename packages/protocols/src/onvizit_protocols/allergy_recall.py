"""Help with recalling allergies: a short list of exposures people often forget, shown as tap-to-add
chips with the allergy list question ("Neye alerjiniz var?") in the departments where a contact,
airway or skin allergy matters most.

Signed text (content/packs/SIGNOFF.md, "Allergen lexicon and allergy recall (2026-12-12)"), in the four
session languages. A chip only adds its words to the patient's own answer, which the patient still sends,
corrects or clears; it never answers for the patient and never changes triage (P2). The Turkish chips are
names of the allergen and medicine lexicons, so each one reads as exactly one entry there.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["RECALL_DEPARTMENTS", "RECALL_HINT", "RECALL_ITEM", "RECALL_WORDS", "recall_for"]

#: The free-text allergy list of ``common.yaml`` / ``common_cocuk.yaml``.
RECALL_ITEM = "allergy_list"
#: Departments whose allergy question gets the recall chips: dermatology (contact allergies), chest
#: diseases (asthma) and ENT (rhinitis). There is no immunology pack; add its code here when there is.
RECALL_DEPARTMENTS = frozenset({"dermatoloji", "gogus_hastaliklari", "kulak_burun_bogaz"})

#: The line above the chips.
RECALL_HINT: Mapping[str, str] = {
    "tr": "Çoğu kişinin aklına gelmeyenler. Dokunursanız cevabınıza eklenir.",
    "en": "Things people often forget. Tap one to add it to your answer.",
    "ar": "أشياء يغفل عنها كثيرون. اضغطوا على أحدها لإضافته إلى إجابتكم.",
    "ru": "То, о чём часто забывают. Нажмите, чтобы добавить к ответу.",
}

#: The chips, in the same order in every language.
RECALL_WORDS: Mapping[str, tuple[str, ...]] = {
    "tr": (
        "Çamaşır deterjanı",
        "Yumuşatıcı",
        "Parfüm",
        "Krem ve makyaj",
        "Saç boyası",
        "Nikel (takı, kemer tokası)",
        "Lateks eldiven",
        "Flaster",
        "Ev tozu",
        "Polen",
        "Yer fıstığı",
        "Penisilin",
        "Ağrı kesici",
    ),
    "en": (
        "Laundry detergent",
        "Fabric softener",
        "Perfume",
        "Creams and make-up",
        "Hair dye",
        "Nickel (jewellery, belt buckles)",
        "Latex gloves",
        "Sticking plaster",
        "House dust",
        "Pollen",
        "Peanuts",
        "Penicillin",
        "Painkillers",
    ),
    "ar": (
        "منظّف الغسيل",
        "منعّم الأقمشة",
        "العطر",
        "الكريمات ومستحضرات التجميل",
        "صبغة الشعر",
        "النيكل (الحُليّ، إبزيم الحزام)",
        "قفازات اللاتكس",
        "اللاصق الطبي",
        "غبار المنزل",
        "حبوب اللقاح",
        "الفول السوداني",
        "البنسلين",
        "المسكّنات",
    ),
    "ru": (
        "Стиральный порошок",
        "Кондиционер для белья",
        "Духи",
        "Кремы и косметика",
        "Краска для волос",
        "Никель (украшения, пряжка ремня)",
        "Латексные перчатки",
        "Пластырь",
        "Домашняя пыль",
        "Пыльца",
        "Арахис",
        "Пенициллин",
        "Обезболивающие",
    ),
}


def recall_for(item_id: str | None, department: str | None, language: str) -> dict[str, Any] | None:
    """``{"hint", "words"}`` for the allergy list question in a recall department, in the session
    language (Turkish for a language without signed text), else None."""
    if item_id != RECALL_ITEM or department not in RECALL_DEPARTMENTS:
        return None
    lang = language if language in RECALL_WORDS else "tr"
    return {"hint": RECALL_HINT[lang], "words": list(RECALL_WORDS[lang])}
