"""Clinical rules and keyword tables.

These are deliberately explicit and boring: the agents stay thin, and a clinician
can review every rule in one place. Multi-word phrases are listed per specialty
so substring matching on normalised text is enough.
"""

from __future__ import annotations

from .models import Urgency

# --- Red flags -------------------------------------------------------------

EMERGENCY_TERMS: frozenset[str] = frozenset(
    {
        "chest pain",
        "crushing chest",
        "shortness of breath",
        "cannot breathe",
        "can't breathe",
        "not breathing",
        "severe bleeding",
        "uncontrolled bleeding",
        "coughing blood",
        "vomiting blood",
        "unconscious",
        "passed out",
        "face drooping",
        "slurred speech",
        "sudden weakness",
        "worst headache",
        "stiff neck with fever",
        "suicidal",
        "kill myself",
        "harm myself",
        "seizure",
        "anaphylaxis",
        "throat swelling",
        "vision loss",
        "severe abdominal pain",
        "sudden confusion",
    }
)

URGENT_TERMS: frozenset[str] = frozenset(
    {
        "high fever",
        "persistent vomiting",
        "cannot keep fluids",
        "dehydration",
        "broken bone",
        "deep cut",
        "moderate bleeding",
        "severe pain",
        "fainting",
        "dizziness",
        "spreading rash",
        "urinary burning",
        "ear pain",
        "back pain",
        "migraine",
        "infected wound",
        "wheezing",
    }
)

ROUTINE_TERMS: frozenset[str] = frozenset(
    {
        "cough",
        "sore throat",
        "runny nose",
        "congestion",
        "headache",
        "nausea",
        "diarrhea",
        "stomach ache",
        "abdominal pain",
        "rash",
        "itching",
        "joint pain",
        "sprain",
        "fatigue",
        "insomnia",
        "heartburn",
        "reflux",
        "sneezing",
        "mild fever",
    }
)

# --- Specialty routing -----------------------------------------------------

DEFAULT_SPECIALTY = "general_practice"

SPECIALTY_RULES: dict[str, frozenset[str]] = {
    "cardiology": frozenset(
        {
            "chest pain",
            "crushing chest",
            "palpitations",
            "heart racing",
            "high blood pressure",
            "swollen ankles",
        }
    ),
    "pulmonology": frozenset(
        {
            "shortness of breath",
            "cannot breathe",
            "can't breathe",
            "cough",
            "wheezing",
            "asthma",
            "coughing blood",
        }
    ),
    "neurology": frozenset(
        {
            "headache",
            "migraine",
            "slurred speech",
            "seizure",
            "numbness",
            "dizziness",
            "fainting",
            "sudden weakness",
            "vision loss",
            "worst headache",
        }
    ),
    "gastroenterology": frozenset(
        {
            "abdominal pain",
            "stomach ache",
            "vomiting blood",
            "persistent vomiting",
            "diarrhea",
            "nausea",
            "heartburn",
            "reflux",
        }
    ),
    "orthopedics": frozenset(
        {
            "back pain",
            "broken bone",
            "fracture",
            "joint pain",
            "sprain",
            "knee pain",
            "ankle pain",
        }
    ),
    "dermatology": frozenset(
        {
            "rash",
            "spreading rash",
            "itching",
            "hives",
            "skin lesion",
            "infected wound",
        }
    ),
    "psychiatry": frozenset(
        {
            "suicidal",
            "kill myself",
            "harm myself",
            "panic attack",
            "anxiety",
            "depression",
            "insomnia",
        }
    ),
    "otolaryngology": frozenset({"ear pain", "sore throat", "sinus", "hearing loss"}),
    "ophthalmology": frozenset({"eye pain", "vision loss", "blurred vision", "red eye"}),
}

# Vulnerable bands get bumped one urgency level when the presentation is mild.
VULNERABLE_AGE_BANDS: tuple[tuple[int, int], ...] = ((0, 1), (75, 130))

# Intake asks for pregnancy status in this age band when gender is female
# and the history does not already say so. It does not change urgency.
REPRODUCTIVE_AGE_BAND: tuple[int, int] = (12, 55)

# Comorbidities that make a seemingly mild presentation worth a human look.
HIGH_RISK_HISTORY: frozenset[str] = frozenset(
    {
        "anticoagulant",
        "blood thinner",
        "diabetes",
        "immunosuppressed",
        "chemotherapy",
        "pregnant",
        "transplant",
        "copd",
        "heart failure",
    }
)


def high_risk_history(history: list[str]) -> list[str]:
    """Return the high-risk history terms mentioned by the patient."""
    text = " ".join(" ".join(history).lower().split())
    return sorted(term for term in HIGH_RISK_HISTORY if term in text)


def all_terms() -> set[str]:
    """Every phrase the intake agent should look for."""
    terms: set[str] = set()
    terms |= EMERGENCY_TERMS
    terms |= URGENT_TERMS
    terms |= ROUTINE_TERMS
    for phrases in SPECIALTY_RULES.values():
        terms |= phrases
    return terms


def is_vulnerable_age(age: int | None) -> bool:
    if age is None:
        return False
    return any(low <= age <= high for low, high in VULNERABLE_AGE_BANDS)


def pregnancy_status_unconfirmed(age: int | None, gender: str | None, history: list[str]) -> bool:
    """True when intake should ask a clinician to confirm pregnancy status.

    The check applies only when gender is female and age is inside
    ``REPRODUCTIVE_AGE_BAND``. History that already mentions pregnancy counts
    as recorded. Any other gender, or a missing age or gender, does not.
    """
    if gender != "female" or age is None:
        return False
    low, high = REPRODUCTIVE_AGE_BAND
    if not (low <= age <= high):
        return False
    text = " ".join(history).lower()
    return "pregnant" not in text and "pregnancy" not in text


def actions_for(urgency: Urgency, specialty: str) -> list[str]:
    """Patient-facing next steps for a given urgency / specialty pair."""
    label = specialty.replace("_", " ")
    if urgency is Urgency.EMERGENCY:
        return [
            "Call your local emergency number (e.g. 112 / 911) now",
            "Do not drive yourself to hospital",
            "Stay with the patient and keep them still until help arrives",
        ]
    if urgency is Urgency.URGENT:
        return [
            f"Get a same-day appointment with a {label} clinician",
            "Monitor symptoms and seek emergency care if they worsen",
        ]
    if urgency is Urgency.STANDARD:
        return [
            f"Book a routine appointment with {label} within two weeks",
            "Keep a symptom diary until the appointment",
        ]
    return [
        "Rest, hydrate, and monitor symptoms at home",
        "Seek care if symptoms persist beyond three days or get worse",
    ]


def escalation_actions(urgency: Urgency) -> list[str]:
    """Steps added by the safety review when a human must be involved."""
    if urgency is Urgency.EMERGENCY:
        return ["A clinician must confirm the emergency disposition immediately"]
    return ["A triage nurse must review this decision before it is sent"]
