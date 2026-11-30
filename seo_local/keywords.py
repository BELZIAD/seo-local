"""Idées de mots-clés gratuites : suggestions de la barre de recherche Google (autocomplétion)."""
from __future__ import annotations

import json
import string
import time

import requests

from . import config, settings
from .analyzer import normalize

QUESTION_WORDS = ["comment", "quel", "quelle", "pourquoi", "quand", "combien", "est-ce que", "où"]
COMMERCIAL = ["meilleur", "prix", "pas cher", "avis", "promo", "acheter", "comparatif", "pour"]


def _lang_country() -> tuple[str, str]:
    region = settings.load().get("region", "fr-fr")
    country, lang = (region.split("-") + ["fr"])[:2]
    country = {"wt": "fr", "xa": "ma"}.get(country, country)
    return lang if lang in ("fr", "en", "ar") else "fr", country.upper()


def suggest(query: str) -> list[str]:
    lang, country = _lang_country()
    try:
        r = requests.get("https://suggestqueries.google.com/complete/search",
                         params={"client": "firefox", "hl": lang, "gl": country, "q": query},
                         headers={"User-Agent": config.USER_AGENT}, timeout=8)
        r.raise_for_status()
        data = json.loads(r.content.decode(r.encoding or "utf-8", errors="replace"))
        return [s for s in data[1] if isinstance(s, str)]
    except (requests.RequestException, ValueError, IndexError):
        return []


def keyword_ideas(keyword: str, deep: bool = True, progress=None) -> dict:
    """Renvoie {'suggestions', 'questions', 'commercial', 'longue_traine'} (sans doublons)."""
    keyword = keyword.strip().lower()
    seen, base = set(), []

    def collect(q):
        for s in suggest(q):
            k = normalize(s)
            if k not in seen and k != normalize(keyword):
                seen.add(k)
                base.append(s)
        time.sleep(0.15)

    collect(keyword)
    for w in QUESTION_WORDS:
        collect(f"{w} {keyword}")
    for w in COMMERCIAL:
        collect(f"{keyword} {w}")
    if deep:
        for i, letter in enumerate(string.ascii_lowercase):
            if progress and i % 6 == 0:
                progress(f"Suggestions Google : « {keyword} {letter}… »")
            collect(f"{keyword} {letter}")

    questions = [s for s in base if any(normalize(s).startswith(normalize(w)) for w in QUESTION_WORDS)
                 or s.strip().endswith("?")]
    commercial = [s for s in base if s not in questions and any(normalize(w) in normalize(s) for w in COMMERCIAL)]
    longtail = [s for s in base if s not in questions and s not in commercial]
    return {"keyword": keyword, "total": len(base), "suggestions": base[:20],
            "questions": questions, "commercial": commercial, "longue_traine": longtail}
