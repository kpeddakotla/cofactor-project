# Assignment: Cofactor AI MLE take-home

The source PDF is not committed, because it is marked "Confidential: Not for Publication". This page restates the requirements as a checklist.

- **Expected effort:** about 4 hours, within a 48-hour window.
- **Inputs:** 9 transcripts in `data/raw/transcripts/` (the prompt says 10, but `encounter_8` was not provided), plus 3 example notes that are kept locally and not committed.
- **Deliverables:**
  1. A git repository with the Section 1 response.
  2. A markdown document with the Sections 2 and 3 responses: [docs/design/sections_2_3.md](../design/sections_2_3.md).
- **Cite sources throughout.** Links are enough.

## Section 1: Idealized SOAP note (implement)
- [x] A pipeline that takes a transcript and outputs a SOAP note, using one LLM or a chain of LLMs
- [x] Extract and organize the relevant information into the four sections: Subjective, Objective, Assessment and Plan
- [x] Format the notes like `example_notes/Medical Visit SOAP Note.pdf`
- [x] Document the code and design decisions "as if convincing a skeptical engineer", with comments, docstrings and a README
- [x] Describe the prompt engineering, the chain design and the post-processing
- [x] Say which parts are better done without an LLM, and justify each
- [x] Discuss limitations and future improvements briefly
- [ ] Make it reproducible and easy to run for someone with basic Python and LLM experience (instructions done; pending the first live run and committed outputs)

## Section 2: Basic EMR (design a RAG system; no implementation)
The target is `example_notes/Simple EMR Note.pdf`. A suggested reference is Gao et al. 2023, a survey of RAG.
- [ ] **Data sources:** identify and justify the external sources, such as ontologies, guidelines and patient history
- [ ] **System architecture:** retrieval, generation, pre- and post-processing, with a diagram. Justify the non-LLM parts, such as rules, regex, NER and section segmentation
- [ ] **Evaluation and optimization:** metrics, human-in-the-loop review, and how to improve the system iteratively

## Section 3: Modern EMR (design an agentic system; no implementation)
The target is `example_notes/Complex EMR Note.pdf`. A suggested reference is Singh et al. 2025, on agentic RAG.
- [ ] **Tool selection:** knowledge bases, code execution, search, calculators and extractors, each justified
- [ ] **Architecture:** LLM roles (orchestrator, retriever, summarizer, validator), where fine-tuning or distillation fits (Chen et al. 2024), and the split between LLMs and traditional software
- [ ] **Evaluation and optimization:** automatic and human-in-the-loop evaluation, and how feedback is used
