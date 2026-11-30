"""Conversion texte simple <-> HTML.

Vous voyez et éditez du texte français sans balises. Au moment d'envoyer vers WooCommerce,
le texte est converti automatiquement en HTML propre (titres de section -> H2, listes, paragraphes),
car Google lit mieux une page structurée.
"""
from __future__ import annotations

import html
import re

from bs4 import BeautifulSoup


def strip_markup(text: str) -> str:
    """Enlève les balises HTML et le markdown qu'un modèle aurait pu ajouter malgré la consigne."""
    if not text:
        return ""
    if "<" in text and ">" in text:
        text = html_to_text(text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)      # ## Titre
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)                     # **gras**
    text = re.sub(r"(?<!\w)\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\1", text)  # *italique*
    text = re.sub(r"^\s*[\*•]\s+", "- ", text, flags=re.M)           # puces
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def html_to_text(raw: str) -> str:
    """HTML (description WooCommerce existante) -> texte lisible avec lignes vides entre blocs."""
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "lxml")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    blocks = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "div", "td"]):
        if el.find(["p", "li", "div", "h2", "h3", "td"]):
            continue  # on ne garde que les blocs « feuilles »
        t = re.sub(r"[ \t]+", " ", el.get_text(" ", strip=True)).strip()
        if not t:
            continue
        blocks.append(("- " + t) if el.name == "li" else t)
    if not blocks:
        return soup.get_text("\n", strip=True)
    out, prev_li = [], False
    for b in blocks:
        is_li = b.startswith("- ")
        out.append(("\n" if is_li and prev_li else "\n\n") + b)
        prev_li = is_li
    return "".join(out).strip()


def _is_heading(block: str) -> bool:
    lines = block.splitlines()
    return (len(lines) == 1 and len(block) <= 80 and not block.startswith("- ")
            and not re.search(r"[.!;,…]$", block.strip()) and len(block.split()) <= 12)


def text_to_html(text: str, heading_tag: str = "h2") -> str:
    """Texte simple -> HTML. Une ligne courte isolée sans point final devient un titre."""
    text = strip_markup(text)
    parts = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if _is_heading(block):
            tag = "h3" if block.endswith("?") else heading_tag
            parts.append(f"<{tag}>{html.escape(block, quote=False)}</{tag}>")
        elif all(l.startswith("- ") for l in lines):
            items = "".join(f"<li>{html.escape(l[2:].strip(), quote=False)}</li>" for l in lines)
            parts.append(f"<ul>{items}</ul>")
        else:
            body = "<br>".join(html.escape(l, quote=False) for l in lines)
            parts.append(f"<p>{body}</p>")
    return "\n".join(parts)


def word_count(text: str) -> int:
    return len(re.findall(r"\w+", strip_markup(text or "")))
