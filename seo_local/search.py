"""Étape 1 — trouver les pages les mieux classées pour un produit.

Sources gratuites :
  * ddgs (metasearch : Google, Bing, DuckDuckGo, Brave...) — sans clé API
  * URLs collées à la main depuis votre propre recherche Google (le plus fiable)
"""
from __future__ import annotations

from urllib.parse import urlparse

from . import config


def domain_of(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _is_excluded(url: str) -> bool:
    d = domain_of(url)
    return any(d == ex or d.endswith("." + ex) for ex in config.EXCLUDED_DOMAINS)


def search_web(query: str, top_n: int | None = None, region: str | None = None,
               exclude_domains: list[str] | None = None) -> tuple[list[dict], str]:
    """Renvoie (résultats, moteur_utilisé). Chaque résultat : {rank, title, url, snippet}."""
    top_n = top_n or config.TOP_N
    region = region or config.REGION
    extra_excl = [d.lower() for d in (exclude_domains or [])]

    try:
        from ddgs import DDGS
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("Le paquet 'ddgs' n'est pas installé : pip install ddgs") from e

    last_error = None
    for backend in config.SEARCH_BACKENDS:
        backend = backend.strip()
        try:
            raw = DDGS().text(query, region=region, safesearch="off",
                              max_results=top_n * 2, backend=backend)
        except Exception as e:  # moteur bloqué / indisponible -> suivant
            last_error = e
            continue
        results, seen = [], set()
        for r in raw or []:
            url = r.get("href") or r.get("url") or ""
            if not url.startswith("http") or _is_excluded(url):
                continue
            d = domain_of(url)
            if d in seen or any(d.endswith(x) for x in extra_excl):
                continue  # un seul résultat par domaine
            seen.add(d)
            results.append({
                "rank": len(results) + 1,
                "title": r.get("title", ""),
                "url": url,
                "snippet": r.get("body", ""),
            })
            if len(results) >= top_n:
                break
        if results:
            return results, backend
    raise RuntimeError(
        "Aucun résultat de recherche. Moteurs bloqués ou pas d'Internet "
        f"(dernière erreur : {last_error}). Utilisez le mode 'URLs manuelles'."
    )


def from_manual_urls(urls: list[str]) -> list[dict]:
    """Les URLs dans l'ordre où vous les voyez sur Google (1er = position 1)."""
    out = []
    for u in urls:
        u = u.strip()
        if u.startswith("http"):
            out.append({"rank": len(out) + 1, "title": "", "url": u, "snippet": ""})
    return out
