"""Course concept extraction and question tagging.

The adaptive diagnostic only becomes meaningful when questions carry stable
concept IDs: without them, every question falls back to a Bloom-level bucket and
the learner profile cannot distinguish "weak at recursion" from "weak at
binary search".

This module keeps the first version deliberately explainable:

* extraction is deterministic and based on repeated n-grams, not an opaque
  model call;
* every concept gets an ID derived from the course and the normalised name, so
  re-indexing the same material maps to the same concept;
* tagging scores the question stem, correct option, explanation and evidence
  quote against concept names/aliases, and guarantees that requested concepts
  are represented when the pool allows it.

A future LLM-assisted extractor can replace ``extract_concepts`` without
changing the catalogue or the generation route.
"""

from __future__ import annotations

import hashlib
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Iterable, Sequence

from backend.schemas import DocumentChunk, RetrievedChunk, TargetMCQuestion

DEFAULT_MAX_CONCEPTS = 12
DEFAULT_MIN_FREQUENCY = 2
MIN_SINGLE_TOKEN_FREQUENCY = 3
MAX_NGRAM_TOKENS = 7
MIN_CONCEPT_CHARS = 4
MAX_CONCEPT_CHARS = 80
TAG_THRESHOLD = 0.34
COVERAGE_THRESHOLD = 0.20
MAX_CONCEPTS_PER_QUESTION = 2

_TOKEN_RE = re.compile(r"\d+(?:\.\d+)+|[^\W_]+", re.UNICODE)
_SENTENCE_RE = re.compile(r"[!?;:\n\r]+|\.(?=\s|$)")
_PARAGRAPH_RE = re.compile(r"\n[ \t]*\n+")
_PAREN_RE = re.compile(r"[()\[\]{}]")

class ConceptNotFoundError(KeyError):
    """No concept with the requested ID exists."""

    def __str__(self) -> str:  # KeyError renders quotes around the message
        return str(self.args[0]) if self.args else "concept not found"


class ConceptConflictError(ValueError):
    """A rename would collide with another concept in the same course."""


@dataclass(frozen=True)
class ConceptRecord:
    concept_id: str
    course_id: str
    name: str
    aliases: tuple[str, ...] = ()
    importance: float = 0.0
    source_doc_ids: tuple[str, ...] = ()


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    # Keep đ/Đ: it is a distinct Vietnamese letter, not an accent. Folding it
    # to "d" would make "dây" (wire) collide with the stopword "đây" (this).
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def fold_text(text: str) -> str:
    """Case- and accent-insensitive key used for matching, never for display."""
    return _strip_accents(unicodedata.normalize("NFC", text).casefold())


def normalize_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


# Function words and generic instruction verbs. Content words such as "bài",
# "hình" or "trang" stay out on purpose: they are common in technical phrases
# ("bài toán", "hình cây"). Stored folded so matching is accent-insensitive.
_STOPWORDS = frozenset(
    fold_text(word)
    for word in """
    và của là có cho trong một những các được với để khi này đó từ theo trên dưới
    ra vào như thì mà nếu vì nên cũng sẽ đã đang bị bởi tại qua sau trước giữa
    mỗi mọi cả rằng thể cần phải chỉ còn rất nhiều ít hơn kém nhưng hoặc
    vì do nếu thì hay về bằng tới lui lại nữa đây kia ấy nào sao vậy thế
    tôi bạn anh chị em chúng ta họ nó mình ai gì đâu đấy
    ở đến gồm bao dựa xem đoán biết hiểu dùng từng dành
    the a an of to in for on with and or is are was were be been being this that
    these those as by from at it its we you they he she not no can may will would
    should could has have had do does did but if then than so such into over under
    between about after before during while more most less least other another
    """.split()
)


def make_concept_id(course_id: str, name: str) -> str:
    key = f"{course_id}\x1f{fold_text(normalize_text(name))}"
    return "concept_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _tokens(text: str) -> list[str]:
    return [token for token in _TOKEN_RE.findall(text) if token]


def _phrase_key(tokens: Sequence[str]) -> str:
    return " ".join(fold_text(token) for token in tokens)


def _display_phrase(tokens: Sequence[str]) -> str:
    if not tokens:
        return ""
    cleaned_tokens: list[str] = []
    for token in tokens:
        stripped = token.strip()
        if not stripped:
            continue
        # Keep acronyms and mixed-case units (IEEE, RREQ, WiFi, 4G) readable;
        # only normalise ordinary words to sentence case.
        if (
            (stripped.isupper() and len(stripped) >= 2)
            or any(char.isupper() for char in stripped[1:])
        ):
            cleaned_tokens.append(stripped)
        else:
            cleaned_tokens.append(stripped.lower())
    cleaned = " ".join(cleaned_tokens)
    return cleaned[:1].upper() + cleaned[1:] if cleaned else ""


def _is_stopword(token: str) -> bool:
    return fold_text(token) in _STOPWORDS


# "không" is allowed inside technical compounds ("không dây" = wireless) but
# must not become a concept on its own.
_STANDALONE_BLOCKLIST = frozenset({fold_text("không")})


def _is_candidate(tokens: Sequence[str]) -> bool:
    if not tokens or len(tokens) > MAX_NGRAM_TOKENS:
        return False
    if any(not token.strip() for token in tokens):
        return False
    if any(_is_stopword(token) for token in tokens):
        return False
    if (
        fold_text(tokens[0]) in _STANDALONE_BLOCKLIST
        or fold_text(tokens[-1]) in _STANDALONE_BLOCKLIST
    ):
        # Edge negation usually marks a truncated fragment ("dự trữ hiện không").
        return False
    if any(token.isdigit() for token in tokens):
        # Page numbers, list indices and table columns are not concepts.
        return False
    if sum(1 for token in tokens if len(token) == 1) >= 2:
        # Fragments of formulas such as "d u min d z" are not concepts;
        # a single short symbol ("log n") is still allowed.
        return False
    phrase = " ".join(tokens)
    if not (MIN_CONCEPT_CHARS <= len(phrase) <= MAX_CONCEPT_CHARS):
        return False
    if len(tokens) == 1 and len(tokens[0]) < 4:
        return False
    return True


def _phrase_contains(longer: str, shorter: str) -> bool:
    return f" {shorter} " in f" {longer} "


def _sentences(content: str) -> list[str]:
    """Join PDF soft line wraps before splitting into sentences.

    pypdf keeps a newline at every visual line, so a phrase such as
    "Kỹ thuật truyền năng\\nlượng" would otherwise be cut into two n-grams.
    Blank lines still separate paragraphs; single newlines become spaces.
    """
    sentences: list[str] = []
    for paragraph in _PARAGRAPH_RE.split(content):
        paragraph = _PAREN_RE.sub(". ", paragraph)
        joined = " ".join(paragraph.split())
        if not joined:
            continue
        sentences.extend(
            part for part in _SENTENCE_RE.split(joined) if part.strip()
        )
    return sentences


@dataclass
class _Candidate:
    key: str
    name: str
    token_count: int
    frequency: int = 0
    first_chunk_bonus: bool = False
    doc_ids: set[str] = field(default_factory=set)
    score: float = 0.0


def _chunk_content(chunk: object) -> str:
    return str(getattr(chunk, "content", "") or "")


def _chunk_doc_id(chunk: object) -> str:
    return str(getattr(chunk, "doc_id", "") or "")


def _chunk_order(chunk: object) -> tuple[str, int, str]:
    return (
        _chunk_doc_id(chunk),
        int(getattr(chunk, "chunk_index", 0) or 0),
        str(getattr(chunk, "chunk_id", "") or ""),
    )


def extract_concepts(
    course_id: str,
    chunks: Sequence[DocumentChunk | RetrievedChunk],
    *,
    max_concepts: int = DEFAULT_MAX_CONCEPTS,
    min_frequency: int = DEFAULT_MIN_FREQUENCY,
) -> list[ConceptRecord]:
    """Extract up to ``max_concepts`` repeated phrases from course chunks.

    The function is pure with respect to the catalogue: callers decide whether
    to replace or merge the result. IDs are deterministic, so the same material
    produces the same records even if chunk order changes.
    """
    if not course_id.strip():
        raise ValueError("course_id must not be empty")
    if max_concepts < 1:
        raise ValueError("max_concepts must be positive")
    if min_frequency < 1:
        raise ValueError("min_frequency must be positive")

    ordered = sorted(
        (chunk for chunk in chunks if _chunk_content(chunk).strip()),
        key=_chunk_order,
    )
    if not ordered:
        return []

    first_chunk_by_doc: dict[str, str] = {}
    for chunk in ordered:
        doc_id = _chunk_doc_id(chunk)
        first_chunk_by_doc.setdefault(doc_id, _chunk_content(chunk))

    candidates: dict[str, _Candidate] = {}

    def record(window: Sequence[str], *, doc_id: str, is_first: bool) -> None:
        if not _is_candidate(window):
            return
        key = _phrase_key(window)
        candidate = candidates.get(key)
        if candidate is None:
            candidate = _Candidate(
                key=key,
                name=_display_phrase(window),
                token_count=len(window),
            )
            candidates[key] = candidate
        candidate.frequency += 1
        if doc_id:
            candidate.doc_ids.add(doc_id)
        if is_first:
            candidate.first_chunk_bonus = True

    for chunk in ordered:
        doc_id = _chunk_doc_id(chunk)
        content = _chunk_content(chunk)
        is_first = first_chunk_by_doc.get(doc_id) == content
        for sentence in _sentences(content):
            tokens = _tokens(sentence)
            if not tokens:
                continue
            for size in range(1, MAX_NGRAM_TOKENS + 1):
                for start in range(0, len(tokens) - size + 1):
                    record(tokens[start : start + size], doc_id=doc_id, is_first=is_first)

    usable: list[_Candidate] = []
    for candidate in candidates.values():
        if candidate.token_count == 1:
            if candidate.frequency < max(MIN_SINGLE_TOKEN_FREQUENCY, min_frequency):
                continue
        elif candidate.frequency < min_frequency:
            continue
        specificity = 1.0 + 0.5 * (candidate.token_count - 1)
        title_bonus = 1.3 if candidate.first_chunk_bonus else 1.0
        candidate.score = candidate.frequency * specificity * title_bonus
        usable.append(candidate)

    if not usable:
        return []

    # Prefer the most specific phrase first. A common 2-gram such as "nhị phân"
    # must not hide the 3-gram "cây nhị phân" just because it occurs more often.
    usable.sort(key=lambda item: (-item.token_count, -item.score, item.key))
    max_score = max(item.score for item in usable) or 1.0

    selected: list[_Candidate] = []
    for candidate in usable:
        if any(
            _phrase_contains(candidate.key, existing.key)
            or _phrase_contains(existing.key, candidate.key)
            for existing in selected
        ):
            continue
        selected.append(candidate)
        if len(selected) >= max_concepts:
            break

    return [
        ConceptRecord(
            concept_id=make_concept_id(course_id, candidate.name),
            course_id=course_id.strip(),
            name=candidate.name,
            importance=round(candidate.score / max_score, 4),
            source_doc_ids=tuple(sorted(candidate.doc_ids)),
        )
        for candidate in selected
    ]


class ConceptCatalog:
    """Thread-safe in-memory concept store, replaceable by a SQL repository."""

    def __init__(self, existing: Iterable[ConceptRecord] = ()) -> None:
        self._lock = threading.RLock()
        self._by_course: dict[str, dict[str, ConceptRecord]] = {}
        for record in existing:
            self._by_course.setdefault(record.course_id, {})[record.concept_id] = record

    def extract(
        self,
        course_id: str,
        chunks: Sequence[DocumentChunk | RetrievedChunk],
        *,
        max_concepts: int = DEFAULT_MAX_CONCEPTS,
        min_frequency: int = DEFAULT_MIN_FREQUENCY,
    ) -> list[ConceptRecord]:
        """Replace the course concepts with a fresh extraction."""
        records = extract_concepts(
            course_id,
            chunks,
            max_concepts=max_concepts,
            min_frequency=min_frequency,
        )
        with self._lock:
            self._by_course[course_id] = {record.concept_id: record for record in records}
        return self.list(course_id)

    def add_extracted(
        self,
        course_id: str,
        chunks: Sequence[DocumentChunk | RetrievedChunk],
        *,
        max_concepts: int = DEFAULT_MAX_CONCEPTS,
        min_frequency: int = DEFAULT_MIN_FREQUENCY,
    ) -> list[ConceptRecord]:
        """Merge concepts from a newly uploaded document into the course."""
        records = extract_concepts(
            course_id,
            chunks,
            max_concepts=max_concepts,
            min_frequency=min_frequency,
        )
        with self._lock:
            current = dict(self._by_course.get(course_id, {}))
            for record in records:
                existing = current.get(record.concept_id)
                if existing is None:
                    current[record.concept_id] = record
                    continue
                current[record.concept_id] = replace(
                    existing,
                    aliases=tuple(sorted(set(existing.aliases) | set(record.aliases))),
                    importance=max(existing.importance, record.importance),
                    source_doc_ids=tuple(
                        sorted(set(existing.source_doc_ids) | set(record.source_doc_ids))
                    ),
                )
            self._by_course[course_id] = current
        return self.list(course_id)

    def list(self, course_id: str) -> list[ConceptRecord]:
        with self._lock:
            records = list(self._by_course.get(course_id, {}).values())
        records.sort(key=lambda record: (-record.importance, record.name.casefold()))
        return records

    def get(self, concept_id: str) -> ConceptRecord:
        with self._lock:
            for records in self._by_course.values():
                if concept_id in records:
                    return records[concept_id]
        raise ConceptNotFoundError(concept_id)

    def update(
        self,
        concept_id: str,
        *,
        name: str | None = None,
        aliases: Sequence[str] | None = None,
    ) -> ConceptRecord:
        with self._lock:
            course_id = None
            current = None
            for candidate_course, records in self._by_course.items():
                if concept_id in records:
                    course_id = candidate_course
                    current = records[concept_id]
                    break
            if current is None or course_id is None:
                raise ConceptNotFoundError(concept_id)

            new_name = current.name if name is None else " ".join(name.split())
            if not new_name:
                raise ValueError("concept name must not be empty")
            if name is not None and name != current.name:
                wanted = fold_text(new_name)
                for other_id, other in self._by_course[course_id].items():
                    if other_id != concept_id and fold_text(other.name) == wanted:
                        raise ConceptConflictError(
                            f"concept name already exists: {new_name}"
                        )

            cleaned_aliases = tuple(
                sorted(
                    {
                        " ".join(alias.split())
                        for alias in (aliases if aliases is not None else current.aliases)
                        if alias and alias.strip()
                    }
                )
            )
            updated = replace(
                current,
                name=new_name,
                aliases=cleaned_aliases,
            )
            self._by_course[course_id][concept_id] = updated
            return updated

    def clear(self, course_id: str) -> None:
        with self._lock:
            self._by_course.pop(course_id, None)

    def remove_document(self, course_id: str, doc_id: str) -> None:
        """Forget a deleted document as a concept source.

        Concepts that only appeared in that document disappear; concepts that
        still have other sources keep their name, aliases and importance.
        """
        with self._lock:
            records = self._by_course.get(course_id)
            if not records:
                return
            kept: dict[str, ConceptRecord] = {}
            for concept_id, record in records.items():
                if doc_id not in record.source_doc_ids:
                    kept[concept_id] = record
                    continue
                remaining = tuple(
                    source for source in record.source_doc_ids if source != doc_id
                )
                if remaining:
                    kept[concept_id] = replace(record, source_doc_ids=remaining)
            self._by_course[course_id] = kept

    def count(self, course_id: str) -> int:
        with self._lock:
            return len(self._by_course.get(course_id, {}))


def _question_text(question: TargetMCQuestion) -> str:
    correct_option = next(
        (
            option.text
            for option in question.options
            if str(option.id) == str(question.correct_option_id)
        ),
        "",
    )
    parts = [
        question.question,
        correct_option,
        question.explanation,
        question.evidence_quote or "",
    ]
    return " ".join(part for part in parts if part)


def _concept_terms(concept: ConceptRecord) -> set[str]:
    terms: set[str] = set()
    for phrase in (concept.name, *concept.aliases):
        terms.update(fold_text(token) for token in _tokens(phrase))
    return {term for term in terms if term}


def _match_score(question_text: str, concept: ConceptRecord) -> float:
    terms = _concept_terms(concept)
    if not terms:
        return 0.0
    question_terms = {fold_text(token) for token in _tokens(question_text)}
    matched = len(terms & question_terms)
    if not matched:
        return 0.0
    coverage = matched / len(terms)
    folded_text = fold_text(question_text)
    phrase_bonus = 1.0 if fold_text(concept.name) in folded_text else 0.0
    specificity = 1.0 + 0.1 * (len(terms) - 1)
    score = (0.75 * coverage + 0.25 * phrase_bonus) * specificity
    if len(terms) >= 2 and matched < 2 and not phrase_bonus:
        score *= 0.5
    return score


def assign_concept_ids(
    question: TargetMCQuestion,
    concepts: Sequence[ConceptRecord],
    *,
    requested_ids: Sequence[str] = (),
    threshold: float = TAG_THRESHOLD,
) -> list[str]:
    """Return the best concept IDs for one question, or a requested fallback."""
    if not concepts:
        return list(requested_ids[:1])

    text = _question_text(question)
    scored = [
        (score, len(_concept_terms(concept)), concept)
        for concept in concepts
        if (score := _match_score(text, concept)) >= threshold
    ]
    if not scored:
        return list(requested_ids[:1])

    scored.sort(
        key=lambda item: (-item[0], -item[1], item[2].name.casefold(), item[2].concept_id)
    )
    ids = [scored[0][2].concept_id]
    if len(scored) > 1 and scored[0][0] - scored[1][0] <= 0.02:
        ids.append(scored[1][2].concept_id)
    return ids[:MAX_CONCEPTS_PER_QUESTION]


def tag_questions(
    questions: Sequence[TargetMCQuestion],
    concepts: Sequence[ConceptRecord],
    *,
    requested_ids: Sequence[str] = (),
    threshold: float = TAG_THRESHOLD,
) -> None:
    """Assign concept IDs in place and balance requested coverage."""
    if not questions:
        return

    if not concepts:
        fallback = list(requested_ids[:1])
        for question in questions:
            question.concept_ids = list(fallback)
        return

    by_id = {concept.concept_id: concept for concept in concepts}
    for question in questions:
        question.concept_ids = assign_concept_ids(
            question, concepts, requested_ids=requested_ids, threshold=threshold
        )

    tagged = {
        concept_id
        for question in questions
        for concept_id in question.concept_ids
    }
    for concept_id in requested_ids:
        if concept_id in tagged or concept_id not in by_id:
            continue
        candidates: list[tuple[float, TargetMCQuestion]] = []
        for question in questions:
            if len(question.concept_ids) >= MAX_CONCEPTS_PER_QUESTION:
                continue
            if concept_id in question.concept_ids:
                continue
            score = _match_score(_question_text(question), by_id[concept_id])
            candidates.append((score, question))
        if not candidates:
            continue
        score, question = max(candidates, key=lambda item: item[0])
        if score < COVERAGE_THRESHOLD:
            continue
        question.concept_ids = [*question.concept_ids, concept_id]
        tagged.add(concept_id)
