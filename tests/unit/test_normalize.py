from scribe.normalize import MAX_WORDS, normalize


def test_speaker_labels_are_separated():
    utterances = normalize("Dr. Back: Hello.\n\n[Subject]: Hi.\nPATIENT: [Indicates yes]")
    assert [u.speaker for u in utterances] == ["Dr. Back", "Subject", "PATIENT"]
    assert utterances[2].text == "[Indicates yes]"
    assert [u.id for u in utterances] == [1, 2, 3]


def test_unlabelled_fragments_are_rejoined():
    utterances = normalize("so what happened\nfrom there then\n")
    assert [u.text for u in utterances] == ["so what happened from there then"]


def test_finished_sentences_are_not_merged():
    assert len(normalize("Nice to meet you.\nCome in.")) == 2


def test_unpunctuated_paragraph_is_split_without_losing_words():
    raw = " ".join(f"w{i}" for i in range(200))
    utterances = normalize(raw)
    assert all(len(u.text.split()) <= MAX_WORDS for u in utterances)
    assert " ".join(u.text for u in utterances) == raw
