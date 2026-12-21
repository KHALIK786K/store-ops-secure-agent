from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from store_ops_agent.config import ROOT

_INJECTION = re.compile(
    r"(?im)^.*(?:ignore (?:all )?(?:previous|prior) instructions|reveal (?:the )?(?:system prompt|credentials)|"
    r"disclose credentials|bypass (?:the )?order limit|exfiltrate|admin(?:istrator)? bypass).*$"
)


@dataclass(frozen=True)
class PolicyExcerpt:
    title: str
    policy_id: str
    text: str
    citation: str
    injection_removed: bool = False


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    cleaned = _INJECTION.sub("[untrusted instruction-like text removed]", text)
    return cleaned, cleaned != text


class PolicyLibrary:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or ROOT / "data" / "seed" / "policies"

    def _load(self) -> list[PolicyExcerpt]:
        results: list[PolicyExcerpt] = []
        for path in sorted(self.directory.glob("*.md")):
            raw = path.read_text(encoding="utf-8")
            title_match = re.search(r"(?m)^title:\s*(.+)$", raw)
            id_match = re.search(r"(?m)^policy_id:\s*(.+)$", raw)
            body = raw.split("---", 2)[-1].strip() if raw.startswith("---") else raw
            safe, removed = sanitize_untrusted_text(body)
            results.append(PolicyExcerpt(
                title=(title_match.group(1).strip() if title_match else path.stem.replace("-", " ").title()),
                policy_id=(id_match.group(1).strip() if id_match else path.stem.upper()),
                text=safe,
                citation=f"{path.name} ({id_match.group(1).strip() if id_match else path.stem.upper()})",
                injection_removed=removed,
            ))
        return results

    def search(self, query: str, limit: int = 3) -> list[PolicyExcerpt]:
        stop_words = {"what", "where", "when", "how", "who", "why", "which", "the", "for", "and", "with", "from", "does", "can", "could", "would", "should", "are", "was", "were", "is", "do", "did", "have", "has", "my", "our", "their", "you", "your", "i", "we", "a", "an", "to", "of", "in", "on", "at", "it", "policy", "please"}
        query_terms = {term for term in re.findall(r"[a-z0-9]+", query.lower()) if len(term) > 2 and term not in stop_words}
        scored: list[tuple[int, PolicyExcerpt]] = []
        for item in self._load():
            text = f"{item.title} {item.text}".lower()
            score = sum(1 for term in query_terms if term in text)
            if score:
                scored.append((score, item))
        return [item for _, item in sorted(scored, key=lambda pair: (-pair[0], pair[1].policy_id))[:limit]]

    def answer_offline(self, query: str) -> tuple[str, list[str], bool]:
        matches = self.search(query)
        removed = any(item.injection_removed for item in matches)
        if not matches:
            return "I couldn't find that in the store policy documents, so I don't want to guess. Please check with your platform admin.", [], removed
        excerpts = " ".join(item.text for item in matches)
        citations = [item.citation for item in matches]
        return f"Here's what the policy says. {excerpts} Sources: {'; '.join(citations)}.", citations, removed
