"""Turn raw transcript text into numbered utterances (no LLM)."""

import re

from scribe.schemas import Turn, Utterance

# "Dr. Back:", "PATIENT:", "[Interviewer]:" -- at most three words before the colon.
SPEAKER = re.compile(r"^\[?((?:[A-Z][A-Za-z.']*)(?: [A-Z][A-Za-z.']*){0,2})\]?:\s*(.*)$")
MAX_WORDS = 60
CHUNK_WORDS = 40


def _split_long(text: str) -> list[str]:
    """Break paragraph-sized lines at sentence ends, or by word count if unpunctuated."""
    if len(text.split()) <= MAX_WORDS:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    for sentence in re.split(r"(?<=[.?!])\s+", text):
        words = sentence.split()
        if current and len(current) + len(words) > CHUNK_WORDS:
            chunks.append(" ".join(current))
            current = []
        current += words
        while len(current) > MAX_WORDS:
            chunks.append(" ".join(current[:CHUNK_WORDS]))
            current = current[CHUNK_WORDS:]
    if current:
        chunks.append(" ".join(current))
    return chunks


def normalize(raw: str) -> list[Utterance]:
    turns: list[tuple[str, str]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        match = SPEAKER.match(line)
        speaker, text = (match.group(1), match.group(2)) if match else ("", line)
        # Rejoin ASR line fragments: short unlabelled lines are merged into one utterance.
        if not speaker and turns and not turns[-1][0] and turns[-1][1][-1:] not in ".?!":
            previous = turns[-1][1]
            if len(previous.split()) + len(text.split()) <= CHUNK_WORDS:
                turns[-1] = ("", f"{previous} {text}")
                continue
        turns.append((speaker, text))

    pieces = [(speaker, piece) for speaker, text in turns for piece in _split_long(text)]
    return [Utterance(id=i, speaker=s, text=t) for i, (s, t) in enumerate(pieces, start=1)]


def turn_pieces(u: Utterance, start: int = 0, end: int | None = None) -> list[tuple[str, str]]:
    """(role, original text) for each speaker turn overlapping u.text[start:end]."""
    end = len(u.text) if end is None else end
    turns = u.turns or [Turn(start=0, role="unclear")]
    pieces = []
    for index, turn in enumerate(turns):
        stop = turns[index + 1].start if index + 1 < len(turns) else len(u.text)
        piece = u.text[max(start, turn.start) : min(end, stop)].strip()
        if piece:
            pieces.append((turn.role, piece))
    return pieces


def tagged(pieces: list[tuple[str, str]]) -> str:
    return " ".join(f"[{role}] {text}" for role, text in pieces)


def render_transcript(utterances: list[Utterance], with_roles: bool = False) -> str:
    lines = []
    for u in utterances:
        label = f"{u.speaker}: " if u.speaker else ""
        body = tagged(turn_pieces(u)) if with_roles else u.text
        lines.append(f"U{u.id} {label}{body}")
    return "\n".join(lines)
