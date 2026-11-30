"""Réglages. Modifiables ici ou via variables d'environnement."""
import os

# Région de recherche (ddgs) : fr-fr, be-fr, ch-fr, ca-fr, wt-wt (monde) ...
REGION = os.getenv("SEO_REGION", "fr-fr")

# Moteurs essayés dans l'ordre. "google" en premier pour coller au classement Google.
SEARCH_BACKENDS = os.getenv("SEO_BACKENDS", "google,startpage,bing,brave,duckduckgo,auto").split(",")

# Nombre de concurrents à analyser
TOP_N = int(os.getenv("SEO_TOP_N", "10"))

# Domaines ignorés (marketplaces géantes, réseaux sociaux...) : leur classement vient
# surtout de leur autorité, pas de l'optimisation de la page. Videz la liste si vous voulez les garder.
EXCLUDED_DOMAINS = [
    d.strip() for d in os.getenv(
        "SEO_EXCLUDE",
        "youtube.com,facebook.com,instagram.com,pinterest.com,tiktok.com,"
        "twitter.com,x.com,reddit.com,wikipedia.org,linkedin.com",
    ).split(",") if d.strip()
]

# Récupération des pages
HTTP_TIMEOUT = 15
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
DELAY_BETWEEN_REQUESTS = 1.0  # secondes, pour rester poli avec les sites

# Sécurité : l'outil refuse de télécharger des adresses du réseau local (box, NAS, localhost…).
# Ne mettez SEO_ALLOW_PRIVATE=1 que pour des tests sur votre propre machine.
ALLOW_PRIVATE_FETCH = os.getenv("SEO_ALLOW_PRIVATE", "") == "1"

# Ollama, boutique WooCommerce, marque… : voir settings.py (page « Réglages » de l'interface)

# Limites recommandées (Yoast / Rank Math)
SEO_TITLE_MAX = 60
META_DESC_MIN = 120
META_DESC_MAX = 155
