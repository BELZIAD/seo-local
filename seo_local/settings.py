"""Réglages enregistrés localement dans settings.json (modifiables depuis la page « Réglages »)."""
from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "settings.json"
SECRET_PATH = ROOT / ".secret_key"

DEFAULTS = {
    "wc_url": "",          # https://www.maboutique.com
    "wc_key": "",          # ck_...
    "wc_secret": "",       # cs_...
    "seo_plugin": "rankmath",   # "rankmath" ou "yoast"
    "brand": "",
    "currency": "EUR",
    "region": "fr-fr",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "",    # vide = premier modèle installé
    "ollama_temperature": 0.6,
    "opr_key": "",         # clé gratuite Open Page Rank (facultative)
}
REGIONS = ("fr-fr", "be-fr", "ch-fr", "ca-fr", "wt-wt")
PLUGINS = ("rankmath", "yoast")


def _private_write(path: Path, text: str) -> None:
    """Écrit un fichier lisible uniquement par votre compte utilisateur."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load() -> dict:
    data = dict(DEFAULTS)
    if PATH.exists():
        try:
            stored = json.loads(PATH.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        except (json.JSONDecodeError, OSError):
            pass
    return data


def is_local_host(host: str | None) -> bool:
    return (host or "") in ("localhost", "127.0.0.1", "::1")


def validate_store_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        return ""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Adresse de boutique invalide (exemple : https://www.maboutique.com).")
    if p.scheme == "http" and not is_local_host(p.hostname):
        raise ValueError("La boutique doit être en https:// : en http, vos clés API circuleraient en clair.")
    return f"{p.scheme}://{p.netloc}{p.path}".rstrip("/")


def save(values: dict) -> dict:
    data = load()
    v = {k: str(values[k]).strip() for k in DEFAULTS if k in values}
    if "wc_url" in v:
        data["wc_url"] = validate_store_url(v["wc_url"])
    if v.get("wc_key"):
        if not v["wc_key"].startswith("ck_"):
            raise ValueError("La clé client doit commencer par « ck_ ».")
        data["wc_key"] = v["wc_key"]
    if v.get("wc_secret"):  # vide = on garde le secret actuel (il n'est jamais renvoyé dans la page)
        if not v["wc_secret"].startswith("cs_"):
            raise ValueError("Le secret client doit commencer par « cs_ ».")
        data["wc_secret"] = v["wc_secret"]
    if v.get("opr_key"):  # vide = on garde la clé actuelle
        if not re.fullmatch(r"[A-Za-z0-9_\-.]{10,200}", v["opr_key"]):
            raise ValueError("Clé Open Page Rank invalide.")
        data["opr_key"] = v["opr_key"]
    if values.get("opr_key_clear"):
        data["opr_key"] = ""
    if v.get("seo_plugin") in PLUGINS:
        data["seo_plugin"] = v["seo_plugin"]
    if v.get("region") in REGIONS:
        data["region"] = v["region"]
    if "brand" in v:
        data["brand"] = v["brand"][:80]
    if v.get("currency"):
        data["currency"] = v["currency"][:5].upper()
    if v.get("ollama_url"):
        p = urlparse(v["ollama_url"])
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ValueError("Adresse d'Ollama invalide (par défaut : http://localhost:11434).")
        data["ollama_url"] = v["ollama_url"].rstrip("/")
    if "ollama_model" in v:
        data["ollama_model"] = v["ollama_model"][:100]
    if v.get("ollama_temperature"):
        try:
            data["ollama_temperature"] = min(1.0, max(0.0, float(v["ollama_temperature"])))
        except ValueError:
            pass
    _private_write(PATH, json.dumps(data, ensure_ascii=False, indent=2))
    return data


def woo_configured() -> bool:
    s = load()
    return bool(s["wc_url"] and s["wc_key"] and s["wc_secret"])


def secret_key() -> bytes:
    """Clé aléatoire propre à votre installation (signature des sessions / jetons anti-CSRF)."""
    if SECRET_PATH.exists():
        k = SECRET_PATH.read_text(encoding="utf-8").strip()
        if len(k) >= 64:
            return k.encode()
    k = secrets.token_hex(32)
    _private_write(SECRET_PATH, k)
    return k.encode()
