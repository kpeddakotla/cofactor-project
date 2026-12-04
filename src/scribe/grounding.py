"""Deterministic grounding (ADR 0007). Only checks that hold for any transcript live here:
the quote really exists, numbers match, citations are valid. Whether a fact or sentence means
what its quote says (negation, who it is about, side, drug) is judged by the validator."""

import re
from collections import Counter

from scribe.schemas import CODE_RENDERED, Fact, Rejection, Sentence, Utterance

# Spelled-out numbers, so "three days" in a quote supports "3 days" in a fact.
_SMALL = """zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen""".split()  # noqa: SIM905
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()  # noqa: SIM905
NUMBER_WORDS = {w: str(i) for i, w in enumerate(_SMALL)} | {
    w: str(10 * i) for i, w in enumerate(_TENS, start=2)
}


def words(text: str) -> list[str]:
    text = text.lower().replace("’", "'")
    return re.findall(r"\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?", text)


def canon(text: str) -> str:
    return f" {' '.join(words(text))} "


def numbers(text: str) -> set[str]:
    return {NUMBER_WORDS.get(w, w) for w in words(text) if w[0].isdigit() or w in NUMBER_WORDS}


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
    if fact.asr_heard and canon(fact.asr_heard) not in canon(fact.quote):
        return f"flagged mis-transcription '{fact.asr_heard}' is not in the quote"
    # A proposed ASR correction may carry a number; it is always shown beside the raw text.
    source = f"{fact.quote} {fact.asr_suggested if fact.asr_heard else ''}"
    if extra := numbers(fact.text) - numbers(source):
        return f"number not in quote: {', '.join(sorted(extra))}"
    return None


def check_sentence(sentence: Sentence, facts: dict[str, Fact]) -> str | None:
    """A narrative sentence must cite known facts and may not introduce numbers."""
    if not sentence.fact_ids:
        return "cites no facts"
    if unknown := [i for i in sentence.fact_ids if i not in facts]:
        return f"cites unknown facts: {', '.join(unknown)}"
    cited = [facts[i] for i in sentence.fact_ids]
    if any(f.category in CODE_RENDERED for f in cited):
        return "restates safety-critical facts, which only code may print"
    source = " ".join(f"{f.text} {f.quote} {f.asr_suggested}" for f in cited)
    if extra := numbers(sentence.text) - numbers(source):
        return f"new number: {', '.join(sorted(extra))}"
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
