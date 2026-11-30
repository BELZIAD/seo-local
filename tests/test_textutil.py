from seo_local.textutil import html_to_text, strip_markup, text_to_html, word_count


def test_strip_markup_enleve_markdown():
    assert strip_markup("## Titre\n**gras** et *italique*") == "Titre\ngras et italique"


def test_strip_markup_puces_normalisees():
    assert strip_markup("* un\n• deux") == "- un\n- deux"


def test_html_to_text_garde_les_blocs():
    txt = html_to_text("<h2>Points forts</h2><ul><li>Rapide</li><li>Silencieux</li></ul><p>Fin.</p>")
    assert txt == "Points forts\n\n- Rapide\n- Silencieux\n\nFin."


def test_text_to_html_titres_listes_paragraphes():
    out = text_to_html("Caractéristiques\n\n- Wi-Fi\n- Recto verso\n\nUne imprimante fiable.")
    assert out == "<h2>Caractéristiques</h2>\n<ul><li>Wi-Fi</li><li>Recto verso</li></ul>\n<p>Une imprimante fiable.</p>"


def test_text_to_html_question_en_h3():
    assert text_to_html("Est-elle compatible Mac ?").startswith("<h3>")


def test_text_to_html_supprime_les_scripts():
    out = text_to_html("Texte avec <script>alert(1)</script> dedans.")
    assert "<script" not in out and "alert" not in out


def test_text_to_html_echappe_les_caracteres_speciaux():
    assert text_to_html("Prix < 100 € & livraison offerte.") == "<p>Prix &lt; 100 € &amp; livraison offerte.</p>"


def test_word_count_ignore_les_balises():
    assert word_count("<p>trois mots ici</p>") == 3
    assert word_count("") == 0
