"""Reading a patient's allergies, which are one line anybody can type.

Only the answers in NONE, said alone, mean there is none. Any other text is an allergy: «لا توجد حساسية إلا البنسلين» is one,
and so is a text nobody understands. An empty line is a patient nobody asked, never one without allergies."""
from __future__ import annotations

import re

NONE = {
    "لا", "مفيش", "لا يوجد", "لا توجد", "مفيش حساسية", "لا يوجد حساسية", "لا توجد حساسية", "لا توجد حساسيات", "لا توجد حساسيات مسجلة",
    "no", "nil", "none", "no allergies", "no known allergies", "nka", "nkda",
}


def allergy(said: str | None) -> str:
    """What the patient is allergic to, as it was written; empty when the text says none, or says nothing."""
    text = (said or "").strip()
    return "" if " ".join(text.lower().split()).strip(" .،,؛;!-") in NONE | {""} else text


def clashes(said: str | None, medicine: str) -> bool:
    """A word of the medicine's name is in the patient's allergy. It only compares words: False never means the medicine is safe."""
    text = allergy(said).lower()
    return any(word.removeprefix("ال") in text for word in re.findall(r"\w+", medicine.lower()) if len(word) > 2)


def refusal(said: str | None) -> dict[str, str]:
    """Why a prescription wasn't saved, and the one thing the window it is written in can do about it."""
    text = allergy(said)
    return {
        "detail": f"الدواء ده مكتوب في حساسية المريض: «{text}». الروشتة ما اتسجّلتش. اكتب دوا تاني عشان تتسجّل.",
        "detail_en": f"This medicine is in the patient's allergies: “{text}”. The prescription wasn't saved. Write another medicine to save it.",
    }
