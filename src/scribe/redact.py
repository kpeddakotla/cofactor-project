"""Reversible PHI redaction, applied before any text reaches a model (ADR 0009).

Identifiers become placeholders such as [NAME_A]; the mapping stays in memory and is used to
restore the final note locally. Structured identifiers are found by pattern, names and places by
a local NER model. This lowers exposure but does not guarantee that every identifier is caught.
"""

import re
from collections.abc import Callable

from spacy.lang.en.stop_words import STOP_WORDS

NER_MODEL = "en_core_web_lg"
# (surface text, label) for each entity found in a text.
Ner = Callable[[str], list[tuple[str, str]]]
NER_LABELS = {"PERSON": "NAME", "GPE": "PLACE", "LOC": "PLACE", "FAC": "PLACE"}

_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
PATTERNS = [
    ("EMAIL", r"\b[\w.+-]+@[\w-]+\.[\w.-]+\w"),
    ("URL", r"\b(?:https?://|www\.)\S+\w"),
    ("SSN", r"\b\d{3}-\d{2}-\d{4}\b"),
    ("PHONE", r"(?<!\w)(?:\+?1[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-])\d{3}[ .-]\d{4}\b"),
    ("IP", r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    ("ID", r"(?i:\b(?:mrn|medical record|account|policy|member)(?: (?:number|id))?[ :#]+)"
           r"([A-Za-z-]*\d[\w-]{3,})"),
    ("DATE", r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b"),
    ("DATE", rf"(?i:\b{_MONTH}\.? {_DAY}\b(?:,? \d{{4}})?)"),
    ("DATE", rf"(?i:\b{_DAY} (?:of )?{_MONTH}\b(?:,? \d{{4}})?)"),
    ("ZIP", r"\b[A-Z]{2} (\d{5}(?:-\d{4})?)\b"),
    ("AGE", r"\b(9\d|1[01]\d)(?=[ -](?:years?[ -]old|yo\b|y/o))"),  # Safe Harbor: over 89
]  # fmt: skip
# "doctor" is left to the NER model: as a plain noun it is usually not followed by a name.
HONORIFIC = re.compile(r"\b(?:Dr|DR|dr|Mr|MR|mr|Mrs|mrs|Ms|Miss)\b\.? +([A-Za-z][A-Za-z'-]+)")
HONORIFICS = {"dr", "mr", "mrs", "ms", "miss", "doctor"}
FILLERS = {"um", "uh", "yeah", "okay", "ok"}
PLACEHOLDER = re.compile(r"\[(?:NAME|PLACE|EMAIL|URL|SSN|PHONE|IP|ID|DATE|ZIP|AGE)_[A-Z]+\]")


class RedactionError(RuntimeError):
    pass


def load_ner(model: str = NER_MODEL) -> Ner:
    """Load the local NER model. Fails closed: without it nothing is sent to a model."""
    try:
        import spacy

        nlp = spacy.load(model, disable=["lemmatizer"])
    except OSError as error:
        raise RedactionError(
            f"PHI redaction needs a local model. Run: python -m spacy download {model} "
            "(or pass --no-redact if the data contains no PHI)."
        ) from error
    return lambda text: [(e.text, e.label_) for e in nlp(text).ents]


def _letters(index: int) -> str:
    """0 -> A, 26 -> AA. Letters, so placeholders never look like clinical numbers."""
    text = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        text = chr(ord("A") + remainder) + text
    return text


def _skip(word: str) -> bool:
    lowered = word.lower()
    return len(word) < 3 or lowered in STOP_WORDS or lowered in HONORIFICS | FILLERS


class Redactor:
    """One per transcript file, so placeholders are consistent within it."""

    def __init__(self, ner: Ner):
        self.ner = ner
        self.originals: dict[str, str] = {}  # placeholder -> original text
        self._placeholders: dict[tuple[str, str], str] = {}

    def _placeholder(self, kind: str, original: str) -> str:
        # One placeholder per exact spelling, so restoring reproduces the text exactly.
        if (kind, original) not in self._placeholders:
            count = sum(k == kind for k, _ in self._placeholders)
            token = f"[{kind}_{_letters(count)}]"
            self._placeholders[(kind, original)] = token
            self.originals[token] = original
        return self._placeholders[(kind, original)]

    def _replace(self, kind: str, match: re.Match) -> str:
        """Replace the capture group if the pattern has one, else the whole match."""
        group = 1 if match.re.groups else 0
        whole, start = match.group(), match.start()
        before = whole[: match.start(group) - start]
        after = whole[match.end(group) - start :]
        return before + self._placeholder(kind, match.group(group)) + after

    def _entities(self, text: str) -> list[tuple[str, str]]:
        """Names and places to remove everywhere, longest first."""
        found = {}
        for surface, label in self.ner(text):
            if label not in NER_LABELS or "[" in surface:
                continue
            parts = [p.removesuffix("'s").strip(".,'") for p in surface.split()]
            parts = [p for p in parts if p and p.lower() not in HONORIFICS]
            if not parts:
                continue
            if len(parts) > 1:
                found[" ".join(parts)] = NER_LABELS[label]
            for part in parts if label == "PERSON" else []:
                if not _skip(part):
                    found[part] = NER_LABELS[label]
            if len(parts) == 1 and not _skip(parts[0]):
                found[parts[0]] = NER_LABELS[label]
        return sorted(found.items(), key=lambda item: -len(item[0]))

    def redact(self, texts: list[str]) -> list[str]:
        """Redact several pieces of one document, using entities found anywhere in it."""
        for kind, pattern in PATTERNS:
            texts = [re.sub(pattern, lambda m, k=kind: self._replace(k, m), t) for t in texts]
        entities = self._entities("\n".join(texts))
        redacted = []
        for text in texts:
            for surface, kind in entities:
                # Single words match case-sensitively, so a name like "Will" spares "will".
                flags = re.IGNORECASE if " " in surface else 0
                pattern = rf"(?<![\w\[]){re.escape(surface)}(?![\w\]])"
                text = re.sub(pattern, lambda m, k=kind: self._replace(k, m), text, flags=flags)
            text = HONORIFIC.sub(
                lambda m: m.group() if _skip(m.group(1)) else self._replace("NAME", m), text
            )
            redacted.append(text)
        return redacted

    def restore(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self.originals.get(m.group(), m.group()), text)

    def restore_data(self, value):
        """Restore every string inside nested dicts and lists."""
        if isinstance(value, str):
            return self.restore(value)
        if isinstance(value, list):
            return [self.restore_data(v) for v in value]
        if isinstance(value, dict):
            return {k: self.restore_data(v) for k, v in value.items()}
        return value
