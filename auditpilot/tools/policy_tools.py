"""Policy retrieval. TF-IDF today; swap `search` for embeddings later."""
import re
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .common import data_dir, result

WORD = re.compile(r"[a-z0-9]+")
SUFFIXES = ("ing", "ed", "es", "s", "d")


def tokenize(text: str) -> list[str]:
    """Lowercase words with simple suffix stripping, so 'approves' matches 'approved'."""
    words = []
    for word in WORD.findall(text.lower()):
        for suffix in SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                word = word[: -len(suffix)]
                break
        words.append(word)
    return words


HEADING = re.compile(r"^## Clause (\d+\.\d+)\s+(.+)$", re.MULTILINE)


def split_clauses(text: str) -> list[dict]:
    """Split policy text into clauses by '## Clause N.N Title' headings."""
    marks = list(HEADING.finditer(text))
    clauses = []
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        clauses.append({"clause_id": mark.group(1), "title": mark.group(2).strip(),
                        "quote": text[mark.end():end].strip()})
    return clauses


@lru_cache(maxsize=4)
def _index(path: str):
    clauses = split_clauses(open(path, encoding="utf-8").read())
    docs = [f"{c['title']} {c['quote']}" for c in clauses]
    vectorizer = TfidfVectorizer(tokenizer=tokenize, token_pattern=None, lowercase=False,
                                 stop_words=None, sublinear_tf=True)
    return clauses, vectorizer, vectorizer.fit_transform(docs)


def search(query: str, k: int = 3) -> list[dict]:
    """Return the k best clauses with scores. Replace this body to use embeddings."""
    clauses, vectorizer, matrix = _index(str(data_dir() / "policy.md"))
    scores = cosine_similarity(vectorizer.transform([query]), matrix)[0]
    best = sorted(range(len(clauses)), key=lambda i: (-scores[i], i))[:k]
    return [{**clauses[i], "score": round(float(scores[i]), 4)} for i in best if scores[i] > 0]


def retrieve_policy(query: str, k: int = 3) -> dict:
    """Find the policy clauses that best match a question. Cite clause_id and quote in any finding.

    Args:
        query: plain-language question, e.g. 'who approves a payment above Rs 50,000'.
        k: number of clauses to return (default 3).
    """
    hits = search(query, int(k))
    return result("retrieve_policy", [], {"clauses": hits},
                  "No clause returned means no policy finding may be raised.")
