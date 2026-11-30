"""Suivi de positions : à quelle place apparaît votre site pour un mot-clé (approximatif mais gratuit)."""
from __future__ import annotations

import time

from . import config, db, settings
from .search import domain_of


def check_position(keyword: str, my_url: str, depth: int = 30) -> tuple[int | None, str, str]:
    """Renvoie (position ou None si au-delà de `depth`, URL trouvée, moteur utilisé)."""
    try:
        from ddgs import DDGS
    except ImportError as e:
        raise RuntimeError("Le paquet 'ddgs' n'est pas installé : pip install ddgs") from e
    my_domain = domain_of(my_url)
    region = settings.load().get("region", config.REGION)
    last_err = None
    for backend in config.SEARCH_BACKENDS:
        try:
            raw = DDGS().text(keyword, region=region, safesearch="off", max_results=depth, backend=backend.strip())
        except Exception as e:  # noqa: BLE001
            last_err = e
            continue
        if not raw:
            continue
        for i, r in enumerate(raw, 1):
            url = r.get("href") or r.get("url") or ""
            d = domain_of(url)
            if d == my_domain or d.endswith("." + my_domain):
                return i, url, backend
        return None, "", backend
    raise RuntimeError(f"Recherche impossible ({last_err})")


def check_all(progress=None) -> int:
    items = db.tracked()
    shop = settings.load()["wc_url"]
    for n, t in enumerate(items, 1):
        if progress:
            progress(f"Position {n}/{len(items)} : « {t['keyword']} »")
        try:
            pos, found, engine = check_position(t["keyword"], t["url"] or shop)
            db.add_position(t["id"], pos, found, engine)
        except RuntimeError as e:
            if progress:
                progress(f"  ⚠ {e}")
        time.sleep(2)
    return len(items)
