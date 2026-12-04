"""Deterministic checks of LLM output against the transcript (ADR 0004).

The checks are deliberately conservative: a false rejection is surfaced to the clinician,
while a false acceptance could end up in a signed note.
"""

import re
from collections import Counter

from scribe.schemas import CODE_RENDERED, Fact, Rejection, Sentence, Utterance

_UNITS = """zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen""".split()  # noqa: SIM905
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()  # noqa: SIM905
NUMBER_WORDS = {w: str(i) for i, w in enumerate(_UNITS)} | {
    w: str(10 * i) for i, w in enumerate(_TENS, start=2)
}
# "one" is usually a pronoun ("this one"), so it is not treated as a quantity.
del NUMBER_WORDS["one"]

UNIT_WORDS = {"mg", "mcg", "ml", "milligrams", "micrograms", "grams", "units"}
LATERALITY = {"left", "right", "bilateral", "bilaterally"}
NEGATIONS = {
    "no", "not", "nope", "none", "never", "neither", "denies", "denied", "deny", "without",
    "negative", "haven't", "hasn't", "hadn't", "don't", "doesn't", "didn't", "isn't",
    "aren't", "wasn't", "can't",
}  # fmt: skip
RELATIVES = {"mom", "mother", "dad", "father", "grandma", "grandmother", "grandpa", "grandfather"}
# Drugs and allergens that must never appear unless the source says them.
LEXICON = {
    "excedrin", "ibuprofen", "acetaminophen", "tylenol", "aspirin", "benadryl", "morphine",
    "penicillin", "amoxicillin", "sulfa", "peanuts", "peanut", "antibiotics", "antibiotic",
    "gardasil", "metformin", "lisinopril", "albuterol", "oxycodone",
}  # fmt: skip


def words(text: str) -> list[str]:
    text = text.lower().replace("’", "'")
    return re.findall(r"\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?", text)


def canon(text: str) -> str:
    return f" {' '.join(words(text))} "


def numbers(text: str) -> set[str]:
    tokens = words(text)
    return {NUMBER_WORDS.get(t, t) for t in tokens if t[0].isdigit() or t in NUMBER_WORDS}


def has_negation(text: str) -> bool:
    return bool(NEGATIONS & set(words(text)))


def quote_found(quote: str, utterances: list[Utterance], ids: list[int]) -> bool:
    """Exact match (ignoring case and punctuation) within the span of the cited utterances."""
    if not ids or not words(quote) or not set(ids) <= {u.id for u in utterances}:
        return False
    span = " ".join(u.text for u in utterances if min(ids) <= u.id <= max(ids))
    return canon(quote) in canon(span)


def check_fact(fact: Fact, utterances: list[Utterance]) -> str | None:
    """Return why a fact is rejected, or None if it passes."""
    if not quote_found(fact.quote, utterances, fact.utterance_ids):
        return "quote not found in the cited utterances"

    quote_words, fact_words = set(words(fact.quote)), set(words(fact.text))
    if fact.asr_heard and canon(fact.asr_heard) not in canon(fact.quote):
        return f"flagged mis-transcription '{fact.asr_heard}' is not in the quote"
    # A proposed ASR correction is allowed because it is always shown beside the raw text.
    allowed = quote_words | set(words(fact.asr_suggested if fact.asr_heard else ""))

    if extra := numbers(fact.text) - numbers(f"{fact.quote} {' '.join(allowed)}"):
        return f"number not in quote: {', '.join(sorted(extra))}"
    for label, vocabulary in (("unit", UNIT_WORDS), ("side", LATERALITY), ("drug", LEXICON)):
        if extra := (fact_words & vocabulary) - allowed:
            return f"{label} not in quote: {', '.join(sorted(extra))}"

    if fact.assertion == "absent" and not has_negation(fact.quote):
        return "marked absent but the quote has no negation"
    if fact.assertion == "present" and has_negation(fact.quote) and len(words(fact.quote)) <= 6:
        return "marked present but the quote is a negation"

    mentions_relative = quote_words & RELATIVES
    if (
        mentions_relative
        and fact.category in ("history", "impression")
        and fact.assertion != "family"
    ):
        return "quote is about a relative but the fact is attributed to the patient"
    return None


def check_sentence(sentence: Sentence, facts: dict[str, Fact]) -> str | None:
    """A narrative sentence may not introduce anything its cited facts do not contain."""
    if not sentence.fact_ids:
        return "cites no facts"
    if unknown := [i for i in sentence.fact_ids if i not in facts]:
        return f"cites unknown facts: {', '.join(unknown)}"
    cited = [facts[i] for i in sentence.fact_ids]
    if any(f.category in CODE_RENDERED for f in cited):
        return "restates safety-critical facts, which only code may print"
    source = " ".join(f"{f.text} {f.quote} {f.asr_suggested}" for f in cited)
    sentence_words, source_words = set(words(sentence.text)), set(words(source))

    if extra := numbers(sentence.text) - numbers(source):
        return f"new number: {', '.join(sorted(extra))}"
    for label, vocabulary in (("unit", UNIT_WORDS), ("side", LATERALITY), ("drug", LEXICON)):
        if extra := (sentence_words & vocabulary) - source_words:
            return f"new {label}: {', '.join(sorted(extra))}"

    if has_negation(sentence.text) and not (
        has_negation(source) or any(f.assertion == "absent" for f in cited)
    ):
        return "adds a negation the facts do not support"
    if all(f.assertion == "absent" for f in cited) and not has_negation(sentence.text):
        return "drops the negation in the cited facts"
    return None


def ground_facts(
    facts: list[Fact], utterances: list[Utterance]
) -> tuple[list[Fact], list[Rejection]]:
    """Grounding step 1: every extracted fact against the transcript lines of its encounter."""
    ids = Counter(f.id for f in facts)
    kept, rejections = [], []
    for fact in facts:
        reason = "duplicate fact id" if ids[fact.id] > 1 else check_fact(fact, utterances)
        if reason:
            rejections.append(
                Rejection(item=fact.text, reason=reason, stage="facts", category=fact.category)
            )
        else:
            kept.append(fact)
    return kept, rejections


def ground_sentences(
    sentences: list[Sentence], facts: list[Fact]
) -> tuple[list[Sentence], list[Rejection]]:
    """Grounding step 2: every written sentence against the facts that survived step 1."""
    by_id = {f.id: f for f in facts}
    kept, rejections = [], []
    for sentence in sentences:
        if reason := check_sentence(sentence, by_id):
            rejections.append(Rejection(item=sentence.text, reason=reason, stage="prose"))
        else:
            kept.append(sentence)
    return kept, rejections
