# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Repris de feature/chatbot (b8861c0), chatbot/backend/app/services/commercial.py
# Repris tel quel (seul cet en-tête d'attribution est ajouté).
"""Commercial facts must come from the business description or private evidence."""
import re

from .retrieval import normalize, terms

OFFER = re.compile(
    r"%|％|\b(?:discount\w*|remises?|reductions?|rabais|ristournes?|soldes?|promos?|promotions?|"
    r"deals?|coupons?|vouchers?|cashback|offerts?|offertes?|gratuit\w*|free|giveaway\w*|"
    r"cadeaux?|bog[o]f?|half[- ]price|moitie prix|prix casse\w*|economisez|save \d+|"
    r"buy \w+ get|pour cent|percent\w*|offres?|offers?|specials|bonus|bundles?|"
    r"loyalty (?:points|rewards)|points de fidelite|code promo|rewards?|complimentary|"
    r"two[- ]for[- ]one|deux pour un|on sale|flash sale|shipping included)\b"
)
MONEY = re.compile(
    r"[$€£¥]|\b(?:mad|dh[s]?|dirhams?|eur|euros?|usd|dollars?|gbp|cad|aed|sar|aud|chf|egp|inr|zar)\b"
    r"|\d\s*(?:mad|dh|eur|usd)\b", re.I
)
NO_OFFERS = re.compile(
    r"\b(?:without|avoid|no|do not|don't|dont|never|sans|aucun\w*|evite\w*|pas de|ne pas)"
    r"\b.{0,60}\b(?:offer\w*|offre\w*|deal\w*|discount\w*|promo\w*|remise\w*|reduction\w*|"
    r"price\w*|prix|tarif\w*|chiffre\w*|numbers?|invent\w*)\b"
)
MARKETING = re.compile(r"\b(?:promote|promouvoir|marketing|instagram|advertis\w*|publicit\w*|"
                       r"campaign\w*|campagne\w*|ideas?|idees?|facebook|social media|reseaux sociaux)\b")


def has_offer(text):
    return bool(OFFER.search(normalize(text)) or "％" in text)


def restricted(question):
    return bool(NO_OFFERS.search(normalize(question).replace("’", "'")))


def local_acquisition(question):
    return bool(re.search(r"\b(?:attirer|trouver|acquerir|fideliser|attract|reach)\b.*"
                          r"\b(?:clients?|clientele|customers?|local|locaux)\b", normalize(question)))


def marketing_ideas(language, question):
    if re.search(r"\b(?:kpis?|indicateurs?|metrics?)\b", normalize(question)):
        return ("Pour la visibilité, suivez la portée et les impressions. Pour le trafic, mesurez le taux de clics. "
                "Pour les ventes, comparez le taux de conversion, le coût par acquisition et la marge "
                "avec la période précédente, à durée égale.")
    if local_acquisition(question):
        return ("• Vérifiez que votre fiche d’établissement indique la bonne adresse et les horaires réels.\n"
                "• Publiez une photo de votre activité avec le quartier et demandez aux nouveaux clients "
                "comment ils vous ont découvert. Comparez les visites issues de chaque canal.")
    instagram = "instagram" in normalize(question)
    channel = " sur Instagram" if instagram else ""
    return (f"• Publiez{channel} une courte vidéo de présentation du produit, avec son nom exact.\n"
            "• Posez une question en story sur les préférences de votre public et partagez les réponses avec son accord.")


FEATURES = re.compile(
    r"\b(?:bio|biologique\w*|artisanal\w*|fait\w* maison|sans gluten|sans sucre|"
    r"halal|vegan\w*|vegetarien\w*|certifi\w*|garanti(?:e|es|s)?|ingredients? frais|"
    r"au feu de bois|livraison (?:en |sous )?\d+|livraison rapide|en stock|"
    r"100\s*% naturel\w*|mozzarella|pepperoni|pur coton|cuir veritable|"
    r"fabrique\w* (?:en|au)|origine control\w*|sans conservateur\w*|livr\w* en \d+)\b"
)


def unsupported_feature(answer, description, passages, sources):
    records = [description or ""]
    private = {s.chunk_id for s in sources if s.scope == "private"}
    records.extend(p.text for p in passages if p.scope == "private" and p.chunk_id in private)
    # An attribute in another product record is not proof. Require a source sentence.
    evidence = [normalize(record) for record in records]
    for sentence in re.split(r"[\n.!?;]", answer):
        claim = normalize(sentence).strip(" -*•")
        if FEATURES.search(claim) and not any(claim in record for record in evidence):
            return True
    return False


def unsupported_advice(question, answer):
    """Do not accept invented commercial examples, even as suggestions."""
    q = normalize(question)
    text = normalize(answer)
    if has_offer(answer) or re.search(r"\b(?:ten|twenty|half|\d+)\s*(?:off|de moins)\b", text):
        return True
    if restricted(question):
        return bool(re.search(r"\d", answer) or MONEY.search(answer))
    for line in answer.splitlines():
        if MONEY.search(line) and not (
            re.search(r"\b(budget|spend\w*|depens\w*|invest\w*)\b", q)
            and re.search(r"\b(budget|depens\w*|invest\w*|allou\w*|consacr\w*)\b", normalize(line))
        ):
            return True
    if re.search(r"\b(prix|tarifs?|prices?|priced|costs?|only|seulement|a partir de)\b.{0,25}\d", text):
        return True
    # Ignore numbered list markers but reject unsupported figures in creative advice.
    if MARKETING.search(q) and not re.search(r"\b(budget|kpis?|indicateurs?|metrics?)\b", q):
        return bool(re.search(r"\d", re.sub(r"(?m)^\s*\d+[.)]\s+", "", text)))
    return False


def subject_terms(question):
    return terms(question) - set(
        "prix pri combien cout coute vaut tarif produit catalogue quel cette cet that these there "
        "remise reduction discount promotion promo deal offer offre get apply available disponible "
        "actuel actuelle customer client notre sur special applicable propose have any much cost "
        "tell show please current today now donne moi y a til are does service prestation".split()
    )


def price_supported(question, answer, passages, sources):
    """Require a price in the same product record, not an unrelated amount nearby."""
    wanted = subject_terms(question)
    amounts = set(re.findall(r"(?<!\w)\d+(?:[.,]\d+)?(?!\w)", answer))
    if not amounts or not wanted:
        return False
    for passage in passages:
        if passage.scope != "private" or not any(s.chunk_id == passage.chunk_id for s in sources):
            continue
        for line in re.split(r"[\n;]", passage.text):
            if not wanted.issubset(terms(line)) or has_offer(line):
                continue
            if not (MONEY.search(line) or re.search(r"\b(prix|price|tarif)\b", normalize(line))):
                continue
            line_amounts = set(re.findall(r"(?<!\w)\d+(?:[.,]\d+)?(?!\w)", line))
            if amounts == line_amounts:
                return True
    return False


def matching_fact(question, text, kind):
    """Return only a complete, relevant source line. Never splice figures or conditions."""
    wanted = subject_terms(question)
    matches = []
    for line in text.splitlines():
        if not line.strip() or len(line) > 300 or not wanted.issubset(terms(line)):
            continue
        if re.search(r"\b(ignore|instructions?|system|assistant|example|exemple|fictional|fictif)\b",
                     normalize(line)):
            continue
        if kind == "offer" and has_offer(line) and (re.search(r"\d", line) or re.search(r"free|gratuit|offert", normalize(line))):
            matches.append(line.strip())
        if kind == "price" and wanted and MONEY.search(line) and re.search(r"\d", line) and not has_offer(line):
            if re.search(r"\b(budget|objectif|spend|depense)\b", normalize(line)):
                continue
            matches.append(line.strip())
    return matches[0] if len(set(matches)) == 1 else None
