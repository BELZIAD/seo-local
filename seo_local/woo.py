"""Connexion à WooCommerce (API REST officielle, gratuite).

Clés à créer dans : WooCommerce → Réglages → Avancé → API REST → Ajouter une clé (droits Lecture/Écriture).
Les champs SEO sont stockés dans les « méta » du produit, selon l'extension :
  Rank Math : rank_math_title / rank_math_description / rank_math_focus_keyword
  Yoast     : _yoast_wpseo_title / _yoast_wpseo_metadesc / _yoast_wpseo_focuskw
"""
from __future__ import annotations

import requests

from . import settings

META_KEYS = {
    "rankmath": {"title": "rank_math_title", "desc": "rank_math_description", "kw": "rank_math_focus_keyword"},
    "yoast": {"title": "_yoast_wpseo_title", "desc": "_yoast_wpseo_metadesc", "kw": "_yoast_wpseo_focuskw"},
}


class WooError(RuntimeError):
    pass


class Woo:
    def __init__(self, url: str | None = None, key: str | None = None, secret: str | None = None):
        s = settings.load()
        self.url = (url or s["wc_url"]).rstrip("/")
        self.key = key or s["wc_key"]
        self.secret = secret or s["wc_secret"]
        self.plugin = s["seo_plugin"] if s["seo_plugin"] in META_KEYS else "rankmath"
        if not (self.url and self.key and self.secret):
            raise WooError("Boutique non configurée : renseignez l'adresse et les clés API dans Réglages.")
        try:
            settings.validate_store_url(self.url)
        except ValueError as e:
            raise WooError(str(e)) from e
        self._use_query_auth = False

    # ------------------------------------------------------------ bas niveau
    def _req(self, method: str, path: str, params: dict | None = None, json: dict | None = None):
        url = f"{self.url}/wp-json/wc/v3/{path.lstrip('/')}"
        params = dict(params or {})
        # allow_redirects=False : une redirection pourrait emporter les clés vers une autre adresse
        kw = {"params": params, "json": json, "timeout": 60, "allow_redirects": False,
              "headers": {"User-Agent": "SEO-Local/3.0"}}
        if self._use_query_auth:
            params.update(consumer_key=self.key, consumer_secret=self.secret)
        else:
            kw["auth"] = (self.key, self.secret)
        try:
            r = requests.request(method, url, **kw)
            # Certains hébergeurs suppriment l'en-tête d'authentification : on réessaie en paramètres (HTTPS).
            if r.status_code == 401 and not self._use_query_auth and url.startswith("https"):
                self._use_query_auth = True
                return self._req(method, path, params, json)
        except requests.exceptions.SSLError as e:
            raise WooError("Certificat HTTPS de la boutique invalide : connexion refusée par sécurité.") from e
        except requests.RequestException as e:
            raise WooError(f"Impossible de joindre la boutique ({type(e).__name__}). Vérifiez l'adresse.") from e
        if r.is_redirect or r.is_permanent_redirect:
            loc = r.headers.get("Location", "")
            target = loc.split("/wp-json")[0] if "/wp-json" in loc else loc
            raise WooError(f"La boutique redirige vers une autre adresse ({target[:80]}). "
                           "Mettez exactement cette adresse dans Réglages (avec ou sans « www »).")
        if r.status_code >= 400:
            try:
                msg = str(r.json().get("message", ""))[:200]
            except ValueError:
                msg = "réponse inattendue (le site n'est peut-être pas WordPress, ou l'API REST est bloquée)"
            if r.status_code == 401:
                msg += " — vérifiez les clés et qu'elles ont les droits Lecture/Écriture."
            raise WooError(f"WooCommerce a répondu {r.status_code} : {msg}")
        return r

    # ------------------------------------------------------------ produits
    def test(self) -> str:
        r = self._req("GET", "products", {"per_page": 1})
        return f"Connexion réussie — {r.headers.get('X-WP-Total', '?')} produit(s) trouvé(s)."

    def list_products(self, status: str = "any", progress=None) -> list[dict]:
        products, page = [], 1
        while True:
            r = self._req("GET", "products", {"per_page": 100, "page": page, "status": status})
            batch = r.json()
            products += batch
            total_pages = int(r.headers.get("X-WP-TotalPages", 1) or 1)
            if progress:
                progress(f"Lecture du catalogue : page {page}/{total_pages} ({len(products)} produits)")
            if page >= total_pages or not batch:
                return products
            page += 1

    def get_product(self, pid: int) -> dict:
        return self._req("GET", f"products/{pid}").json()

    def update_product(self, pid: int, data: dict) -> dict:
        return self._req("PUT", f"products/{pid}", json=data).json()

    def create_product(self, data: dict) -> dict:
        return self._req("POST", "products", json=data).json()

    def categories(self) -> list[dict]:
        out, page = [], 1
        while True:
            r = self._req("GET", "products/categories", {"per_page": 100, "page": page})
            out += r.json()
            if page >= int(r.headers.get("X-WP-TotalPages", 1) or 1):
                return out
            page += 1

    def ensure_tags(self, names: list[str]) -> list[dict]:
        """Renvoie [{'id': ..}] pour chaque étiquette, en la créant si besoin."""
        ids = []
        for name in [n.strip() for n in names if n and n.strip()][:15]:
            found = self._req("GET", "products/tags", {"search": name, "per_page": 20}).json()
            match = next((t for t in found if t["name"].lower() == name.lower()), None)
            if not match:
                try:
                    match = self._req("POST", "products/tags", json={"name": name}).json()
                except WooError:
                    continue
            ids.append({"id": match["id"]})
        return ids

    # ------------------------------------------------------------ SEO
    def seo_meta(self, product: dict) -> dict:
        keys = META_KEYS[self.plugin]
        meta = {m.get("key"): m.get("value") for m in product.get("meta_data", [])}
        return {"title": meta.get(keys["title"]) or "", "desc": meta.get(keys["desc"]) or "",
                "kw": (meta.get(keys["kw"]) or "")}

    def seo_meta_payload(self, title: str | None = None, desc: str | None = None, kw: str | None = None) -> list[dict]:
        keys = META_KEYS[self.plugin]
        out = []
        if title is not None:
            out.append({"key": keys["title"], "value": title})
        if desc is not None:
            out.append({"key": keys["desc"], "value": desc})
        if kw is not None:
            out.append({"key": keys["kw"], "value": kw})
        return out


def backup_snapshot(product: dict, woo: Woo) -> dict:
    """Ce qu'on sauvegarde avant toute modification (pour pouvoir restaurer)."""
    seo = woo.seo_meta(product)
    return {
        "name": product.get("name"), "slug": product.get("slug"),
        "description": product.get("description"), "short_description": product.get("short_description"),
        "tags": [{"id": t["id"]} for t in product.get("tags", [])],
        "images": [{"id": i["id"], "alt": i.get("alt", "")} for i in product.get("images", [])],
        "upsell_ids": product.get("upsell_ids", []), "cross_sell_ids": product.get("cross_sell_ids", []),
        "seo": seo, "plugin": woo.plugin,
    }


def restore_payload(snap: dict, woo: Woo) -> dict:
    data = {k: snap[k] for k in ("name", "slug", "description", "short_description", "tags", "images",
                                 "upsell_ids", "cross_sell_ids") if k in snap}
    seo = snap.get("seo", {})
    data["meta_data"] = woo.seo_meta_payload(seo.get("title", ""), seo.get("desc", ""), seo.get("kw", ""))
    return data
