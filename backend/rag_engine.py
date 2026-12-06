import re
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_KNOWLEDGE_BASE = Path(__file__).resolve().parent.parent / "knowledge_base"
_HEADING = re.compile(r"^(#{2,6})\s+(.+?)\s*$")


@dataclass(frozen=True)
class PolicyChunk:
    source: str
    header: str
    text: str
    similarity: float = 0.0

    @property
    def citation(self) -> str:
        return f"{self.source} — {self.header}"


def _load_chunks() -> tuple[PolicyChunk, ...]:
    chunks = []
    for path in sorted(_KNOWLEDGE_BASE.glob("*.md")):
        current_header = None
        current_lines = []
        for line in path.read_text(encoding="utf-8").splitlines():
            match = _HEADING.match(line)
            if match:
                if current_header and current_lines:
                    chunks.append(
                        PolicyChunk(path.name, current_header, "\n".join(current_lines).strip())
                    )
                current_header = match.group(2)
                current_lines = []
            elif current_header:
                current_lines.append(line)
        if current_header and current_lines:
            chunks.append(
                PolicyChunk(path.name, current_header, "\n".join(current_lines).strip())
            )
    if not chunks:
        raise RuntimeError(f"No policy sections found in {_KNOWLEDGE_BASE}.")
    return tuple(chunks)


_CHUNKS = _load_chunks()
_VECTORIZER = TfidfVectorizer(
    lowercase=True,
    strip_accents="unicode",
    stop_words="english",
    ngram_range=(1, 2),
    sublinear_tf=True,
)
_DOCUMENT_MATRIX = _VECTORIZER.fit_transform(
    f"{chunk.header}\n{chunk.text}" for chunk in _CHUNKS
)


def retrieve_policy(query: str, top_k: int = 3) -> list[PolicyChunk]:
    if top_k < 1:
        raise ValueError("top_k must be positive.")
    query_vector = _VECTORIZER.transform([query])
    scores = cosine_similarity(query_vector, _DOCUMENT_MATRIX).ravel()
    ranked = sorted(range(len(_CHUNKS)), key=lambda index: (-scores[index], index))
    return [
        PolicyChunk(
            source=_CHUNKS[index].source,
            header=_CHUNKS[index].header,
            text=_CHUNKS[index].text,
            similarity=float(scores[index]),
        )
        for index in ranked[: min(top_k, len(_CHUNKS))]
    ]
