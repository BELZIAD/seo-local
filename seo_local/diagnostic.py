"""Diagnostic en conditions réelles : vérifie chaque service externe depuis VOTRE ordinateur."""
from __future__ import annotations

import time

from . import analyzer, authority, config, generator, keywords, settings


def run(progress=print) -> list[tuple[str, bool, str]]:
    res = []

    def check(name, fn):
        t0 = time.time()
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__} : {str(e)[:160]}"
        res.append((name, ok, detail))
        progress(f"{'✔' if ok else '✘'} {name} — {detail} ({time.time() - t0:.1f} s)")

    def suggestions():
        s = keywords.suggest("chaise de bureau")
        return bool(s), (f"{len(s)} suggestions, ex. « {s[1] if len(s) > 1 else s[0]} »" if s else
                         "aucune réponse : Google bloque peut-être votre connexion pour le moment")
    check("Suggestions Google (mots-clés)", suggestions)

    try:
        from ddgs import DDGS
    except ImportError:
        DDGS = None
    if DDGS is None:
        check("Recherche web", lambda: (False, "paquet ddgs absent : relancez lancer.bat ou pip install ddgs"))
    for backend in (config.SEARCH_BACKENDS if DDGS else []):
        backend = backend.strip()

        def search(b=backend):
            r = DDGS().text("chaise de bureau ergonomique", region=settings.load()["region"],
                            max_results=10, backend=b)
            urls = [x.get("href", "") for x in r or []]
            return bool(urls), (f"{len(urls)} résultats, 1er : {urls[0][:70]}" if urls else "aucun résultat")
        check(f"Recherche web — moteur « {backend} »", search)
        time.sleep(1)

    def fetch_page():
        html, meta = analyzer.fetch("https://fr.wikipedia.org/wiki/Chaise_de_bureau")
        return bool(html), (f"page lue ({meta['html_kb']} Ko)" if html else meta["error"])
    check("Lecture d'une page web", fetch_page)

    check("Navigateur de secours (Playwright)",
          lambda: (True, "installé") if analyzer.browser_available()
          else (False, "non installé (facultatif) : pip install playwright && python -m playwright install chromium"))

    def ollama():
        models = generator.ollama_models()
        if not models:
            return False, f"Ollama ne répond pas sur {settings.load()['ollama_url']} : lancez l'application Ollama"
        m = generator.ollama_model()
        out = generator._ollama("Réponds uniquement par le mot : bonjour", False, m)
        return bool(out.strip()), f"modèle {m} : « {out.strip()[:40]} »"
    check("IA locale Ollama", ollama)

    def majestic():
        info = authority.majestic_info()
        if not info:
            return False, "base non téléchargée : bouton « Télécharger la base » ci-dessous"
        a, _ = authority.lookup(["https://www.wikipedia.org"])
        return True, f"{info['count']:,} sites, mise à jour le {info['date']} — wikipedia.org : {a['wikipedia.org']['score']}/100".replace(",", " ")
    check("Base d'autorité Majestic", majestic)

    if settings.load().get("opr_key"):
        def opr():
            a, w = authority.lookup(["https://www.wikipedia.org"])
            if w:
                return False, w[-1]
            return a["wikipedia.org"].get("source") == "Open Page Rank", f"wikipedia.org : {a['wikipedia.org'].get('opr')}/10"
        check("Open Page Rank", opr)

    if settings.woo_configured():
        from .woo import Woo
        check("Boutique WooCommerce", lambda: (True, Woo().test()))

    n_ok = sum(1 for r in res if r[1])
    progress(f"\nRésultat : {n_ok}/{len(res)} vérifications réussies.")
    if not any(r[1] for r in res if r[0].startswith("Recherche web")):
        progress("→ Aucun moteur ne répond : utilisez les « URLs manuelles » (page Nouveau produit → options avancées).")
    return res
