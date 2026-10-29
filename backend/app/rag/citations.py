import re

from app.models.document_chunk import DocumentChunk
from app.schemas.knowledge import SourceCitation

# Basic English stopwords to filter non-substantive words during lexical support checks
_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "aren't",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "cannot",
        "could",
        "couldn't",
        "did",
        "didn't",
        "do",
        "does",
        "doesn't",
        "doing",
        "don't",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "hadn't",
        "has",
        "hasn't",
        "have",
        "haven't",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "isn't",
        "it",
        "it's",
        "its",
        "itself",
        "let's",
        "me",
        "more",
        "most",
        "mustn't",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "ought",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "shan't",
        "she",
        "should",
        "shouldn't",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "wasn't",
        "we",
        "were",
        "weren't",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "with",
        "won't",
        "would",
        "wouldn't",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
    }
)


def _stem(word: str) -> str:
    """Lightweight suffix-stripping for deterministic lexical matching."""
    w = word.lower()
    for suff in ("ing", "ed", "es", "s"):
        if len(w) > len(suff) + 2 and w.endswith(suff):
            return w[: -len(suff)]
    return w


def _extract_content_tokens(text: str) -> set[str]:
    """Extracts stemmed alphanumeric tokens of length >= 3, excluding common stopwords."""
    words = re.findall(r"\b[a-zA-Z0-9_\-]{3,}\b", text.lower())
    tokens = set()
    for w in words:
        if w not in _STOPWORDS and _stem(w) not in _STOPWORDS:
            tokens.add(_stem(w))
    return tokens


# Verbal and prohibitive negation markers for polarity contradiction checks
_NEGATION_REGEX = re.compile(
    r"\b(not|never|no|nor|cannot|can't|cant|don't|dont|didn't|didnt|doesn't|doesnt|won't|wont|shouldn't|mustn't|prohibited|forbidden|avoid|refrain)\b",
    re.IGNORECASE,
)


def _has_negation(text: str) -> bool:
    """Checks whether the text contains explicit verbal or prohibitive negation markers."""
    return bool(_NEGATION_REGEX.search(text))


class CitationExtractor:
    """Parses citations from generated responses and attaches verified source metadata."""

    CITATION_REGEX = re.compile(r"\[Source:\s*([a-zA-Z0-9_\-]+)#(\d+)\]")

    @classmethod
    def _extract_cited_statements(cls, answer: str, doc_id: str, chunk_idx: int) -> list[str]:
        """
        Extracts all sentences/clauses containing the specific citation tag [Source: <doc>#<idx>].
        Falls back to [answer] if sentence splitting does not isolate the tag.
        """
        tag = f"[Source: {doc_id}#{chunk_idx}]"
        tag_compact = f"[Source:{doc_id}#{chunk_idx}]"
        sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", answer) if s.strip()]
        matched_statements: list[str] = []
        for idx, s in enumerate(sentences):
            if tag in s or tag_compact in s:
                clean_s = cls.CITATION_REGEX.sub("", s).strip()
                if not re.search(r"[a-zA-Z0-9]", clean_s) and idx > 0:
                    matched_statements.append(sentences[idx - 1])
                else:
                    matched_statements.append(s)
        return matched_statements or [answer]

    @classmethod
    def verify_citation_support(cls, statement: str, chunk_content: str) -> tuple[bool, float]:
        """
        Evaluates whether the cited chunk provides substantive content support for the statement.
        Returns (is_supported: bool, confidence_score: float).

        ARCHITECTURAL LIMITATION & SAFETY SCOPE:
        Lexical token overlap and heuristic negation polarity checks provide a deterministic,
        offline operational safeguard for local verification.
        They do NOT solve full semantic entailment checking (e.g., subtle conditional constraints,
        complex temporal dependencies, double negations, or modal qualifications).
        Reliable general semantic verification requires a dedicated Natural Language Inference
        (NLI) model or verifier LLM judge.
        """
        clean_statement = cls.CITATION_REGEX.sub("", statement).strip()
        stmt_tokens = _extract_content_tokens(clean_statement)
        if not stmt_tokens:
            return False, 0.0

        chunk_tokens = _extract_content_tokens(chunk_content)
        if not chunk_tokens:
            return False, 0.0

        overlap = stmt_tokens.intersection(chunk_tokens)
        overlap_count = len(overlap)
        overlap_ratio = overlap_count / len(stmt_tokens)

        # Baseline substantive support heuristic:
        # Requires at least 2 distinct matching content terms.
        # If the claim is very short (<= 3 content words), requires at least 1 matching term with >= 33% overlap.
        has_substantive_overlap = overlap_count >= 2 or (
            len(stmt_tokens) <= 3 and overlap_count >= 1 and overlap_ratio >= 0.33
        )
        if not has_substantive_overlap:
            return False, 0.0

        # Check for polarity / negation contradiction:
        # Split chunk into sentences to evaluate local statement-sentence polarity alignment.
        chunk_sentences = [
            s.strip() for s in re.split(r"(?<=[.!?\n])\s+", chunk_content) if s.strip()
        ]
        if not chunk_sentences:
            chunk_sentences = [chunk_content]

        stmt_neg = _has_negation(clean_statement)

        found_consistent_support = False
        contradiction_detected = False

        for cs in chunk_sentences:
            cs_tokens = _extract_content_tokens(cs)
            if not cs_tokens:
                continue
            cs_overlap = stmt_tokens.intersection(cs_tokens)
            cs_overlap_count = len(cs_overlap)
            cs_overlap_ratio = cs_overlap_count / len(stmt_tokens)
            cs_has_overlap = cs_overlap_count >= 2 or (
                len(stmt_tokens) <= 3 and cs_overlap_count >= 1 and cs_overlap_ratio >= 0.33
            )
            if cs_has_overlap:
                cs_neg = _has_negation(cs)
                if cs_neg == stmt_neg:
                    found_consistent_support = True
                else:
                    contradiction_detected = True

        if contradiction_detected and not found_consistent_support:
            return False, 0.0

        is_supported = found_consistent_support or (
            has_substantive_overlap and not contradiction_detected
        )
        score = 1.0 if is_supported else 0.0
        return is_supported, score

    @classmethod
    def extract_citations(cls, answer: str, chunks: list[DocumentChunk]) -> list[SourceCitation]:
        # Empty or whitespace-only answers must NEVER receive citations
        if not answer or not answer.strip():
            return []

        # Build lookup table of available chunks
        chunk_map: dict[tuple[str, int], DocumentChunk] = {
            (c.document_id, c.chunk_index): c for c in chunks
        }

        found_citations: list[SourceCitation] = []
        seen_keys: set[tuple[str, int]] = set()

        matches = cls.CITATION_REGEX.findall(answer)
        if matches:
            # Model explicitly attempted citation syntax: attach verified references
            # and evaluate content support against cited chunks.
            for doc_id, chunk_idx_str in matches:
                chunk_idx = int(chunk_idx_str)
                key = (doc_id, chunk_idx)
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                if key in chunk_map:
                    chunk = chunk_map[key]
                    doc_title = (
                        chunk.metadata_json.get("source_title", "Document")
                        if chunk.metadata_json
                        else "Document"
                    )
                    snippet = chunk.content[:200] + ("..." if len(chunk.content) > 200 else "")
                    cited_stmts = cls._extract_cited_statements(answer, doc_id, chunk_idx)
                    # Every statement citing this chunk must have verified content support
                    supported_flags = [
                        cls.verify_citation_support(stmt, chunk.content)[0] for stmt in cited_stmts
                    ]
                    score = 1.0 if (supported_flags and all(supported_flags)) else 0.0
                    found_citations.append(
                        SourceCitation(
                            document_id=doc_id,
                            document_title=doc_title,
                            chunk_index=chunk_idx,
                            score=score,
                            snippet=snippet,
                        )
                    )
            return found_citations

        # If no explicit markers were present in a non-empty answer, associate top chunks
        # as reference context with score 0.8 to distinguish retrieved context from verified citations.
        if chunks:
            for c in chunks[:2]:
                doc_title = (
                    c.metadata_json.get("source_title", "Document")
                    if c.metadata_json
                    else "Document"
                )
                found_citations.append(
                    SourceCitation(
                        document_id=c.document_id,
                        document_title=doc_title,
                        chunk_index=c.chunk_index,
                        score=0.8,
                        snippet=c.content[:200] + ("..." if len(c.content) > 200 else ""),
                    )
                )

        return found_citations
