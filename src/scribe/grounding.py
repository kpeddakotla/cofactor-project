"""Deterministic grounding (ADR 0007). Only checks that hold for any transcript live here:
the quote really exists, numbers match, citations are valid. Whether a fact or sentence means
what its quote says (negation, who it is about, side, drug) is judged by the validator."""

import re
from collections import Counter

from scribe.normalize import tagged, turn_pieces
from scribe.schemas import CODE_RENDERED, ExtractedFact, Fact, Rejection, Sentence, Utterance

# Spelled-out numbers, so "three days" in a quote supports "3 days" in a fact.
_SMALL = """zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen""".split()  # noqa: SIM905
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()  # noqa: SIM905
NUMBER_WORDS = {w: str(i) for i, w in enumerate(_SMALL)} | {
    w: str(10 * i) for i, w in enumerate(_TENS, start=2)
}


WORD = re.compile(r"\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?")
# The model is shown "[patient]"-style tags and may copy one into a quote.
ROLE_TAG = re.compile(r"\[(?:patient|clinician|relative|other|unclear)\]")


def word_spans(text: str) -> list[tuple[str, int, int]]:
    """(word, start, end) for every word, with offsets into the original text."""
    lowered = text.lower().replace("’", "'")
    return [(m.group(), m.start(), m.end()) for m in WORD.finditer(lowered)]


def words(text: str) -> list[str]:
    return [word for word, _, _ in word_spans(text)]


def find_words(haystack: list[str], needle: list[str], begin: int = 0) -> int:
    """Index of the first occurrence of needle in haystack at or after begin, else -1."""
    for i in range(begin, len(haystack) - len(needle) + 1):
        if needle and haystack[i : i + len(needle)] == needle:
            return i
    return -1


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


def attribute(quote: str, utterances: list[Utterance], ids: list[int]) -> tuple[str, str]:
    """Who said a (found) quote, from the speaker turns: ("clinician then patient", tagged text)."""
    span = [u for u in utterances if min(ids) <= u.id <= max(ids)]
    positions = [(u, start, end, word) for u in span for word, start, end in word_spans(u.text)]
    needle = words(quote)
    first = find_words([p[3] for p in positions], needle)
    matched = positions[first : first + len(needle)]
    pieces = []
    for u in span:
        if offsets := [(start, end) for owner, start, end, _ in matched if owner.id == u.id]:
            pieces += turn_pieces(u, offsets[0][0], offsets[-1][1])
    roles = [role for i, (role, _) in enumerate(pieces) if i == 0 or role != pieces[i - 1][0]]
    return " then ".join(roles) or "unclear", tagged(pieces)


def check_fact(fact: ExtractedFact, utterances: list[Utterance]) -> str | None:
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
    facts: list[ExtractedFact], utterances: list[Utterance]
) -> tuple[list[Fact], list[Rejection]]:
    """Grounding step 1: every extracted fact against the transcript lines of its encounter.
    Facts that pass are given their speaker from the turns."""
    ids = Counter(f.id for f in facts)
    kept, rejections = [], []
    for raw in facts:
        fact = raw.model_copy(update={"quote": ROLE_TAG.sub("", raw.quote).strip()})
        reason = "duplicate fact id" if ids[fact.id] > 1 else check_fact(fact, utterances)
        if reason:
            rejections.append(
                Rejection(item=fact.text, reason=reason, stage="facts", category=fact.category)
            )
            continue
        speaker, tagged_quote = attribute(fact.quote, utterances, fact.utterance_ids)
        kept.append(Fact(**fact.model_dump() | {"speaker": speaker, "tagged_quote": tagged_quote}))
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
