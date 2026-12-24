# Marketing Copilot (Partie 2), auteur : roumaissaeeljzr-pixel
# Nouveau fichier d'intégration ShopPilot (pas dans feature/chatbot).
"""Profil donné au Copilot, construit en lecture seule depuis Ma boutique.

Il garde les noms de champs du profil d'origine du Copilot (business_name, industry,
location, target_audience, marketing_objective, preferred_language, description) pour
que CopilotService et build_context restent inchangés. Il n'y a qu'une source de
vérité : le profil de Ma boutique (strategy). Le budget n'est jamais transmis à Ollama.

Le champ `catalogue` contient les produits enregistrés par le commerçant dans
`product_inventory` (nom, prix, stock, statistiques Instagram), une ligne par produit.
Les données de la simulation Olist (ventes prévues, prix Olist, catégorie et identifiant
du produit) n'y figurent jamais.
"""

import re
import unicodedata
from math import isfinite
from uuid import UUID, uuid5, NAMESPACE_URL

from pydantic import BaseModel, ConfigDict

from strategy.profile import BUSINESS_TYPE_LABELS, CHANNEL_LABELS, OBJECTIVE_LABELS

LANGUAGES = {"fr": "Français", "ary": "Darija marocaine"}


class CopilotProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID  # Propriétaire des conversations dans la base de cet utilisateur
    business_name: str
    industry: str | None
    location: str | None
    market: str | None
    target_audience: str | None
    marketing_objective: str | None
    available_channels: str | None
    preferred_language: str
    description: str | None
    catalogue: tuple[str, ...] = ()  # Produits enregistrés dans Ma boutique (voir saved_catalogue)


def owner_id(profile_id: str) -> UUID:
    """UUID stable du profil (\"default\" dans chaque base d'utilisateur)."""
    return uuid5(NAMESPACE_URL, f"shoppilot-profile:{profile_id}")


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return None
    return f"{value:g}" if isinstance(value, float) else str(value)


def catalogue_line(row: dict) -> str | None:
    """« Nom : prix 250 MAD, stock 4, Instagram : 120 vues, 9 j'aime » ; seulement les valeurs saisies."""
    name = " ".join(str(row.get("name") or "").split())
    if not name:
        return None
    # A missing value is said explicitly, never guessed (no amount: never quoted as a price).
    price, stock = _number(row.get("price")), _number(row.get("stock_quantity"))
    details = [f"prix {price} MAD" if price is not None else "prix non renseigné",
               f"stock {stock}" if stock is not None else "stock non renseigné"]
    stats = [f"{v} {label}" for key, label in (("instagram_views", "vues"), ("instagram_likes", "j'aime"),
             ("instagram_comments", "commentaires"), ("instagram_shares", "partages"))
             if (v := _number(row.get(key))) is not None]
    if stats:
        details.append("Instagram : " + ", ".join(stats))
    return f"{name} : {', '.join(details)}"


_LIST_REQUEST = re.compile(r"\b(tous|toutes|tout|liste|lister|listez|enumere|ensemble|complet|complete|all|every|list)\b")
_CATALOGUE_WORDS = re.compile(r"\b(produits?|catalogue|catalog|articles?|products?)\b")
# Advice about the products (strategy, ideas…) still goes to the model, with the catalogue in context.
_ADVICE = re.compile(r"\b(strateg\w*|conseils?|conseille\w*|idees?|plan|recommand\w*|avant|campagnes?|marketing|"
                     r"vendre|ameliorer|booster|augmenter|analys\w*|optimis\w*|strategy|advice|ideas?|"
                     r"recommend\w*|improve|increase|boost|"
                     # Comparer, choisir ou prioriser des produits : un conseil, pas un fait à recopier.
                     r"compar\w*|promouv\w*|promot\w*|priorit\w*|privilegi\w*|devrais|devrions|"
                     r"choisir|lequel|laquelle|meilleur\w*|pourquoi|compare|promote|prioriti\w*|should)\b")
# A direct factual question stays one, even with an advice word ("le prix du produit mis en avant").
_DIRECT_FACT = re.compile(r"^\W*(?:(?:et|and)\s+)?(?:quel(?:le)?s?\s+(?:est|sont)\s+(?:le|la|les)\s+(?:prix|tarifs?|stocks?)|"
                          r"combien|what is the price|how much)\b")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()


_COMPARISON = re.compile(r"\bcompar\w*|\bclass(?:e|er|ement)\b|\bcompare\b|\bversus\b|\bvs\b")


def wants_comparison(question: str) -> bool:
    """« Compare mes produits… » : une comparaison de chiffres, faite sur les données (sans modèle)."""
    q = _normalize(question)
    return bool(_COMPARISON.search(q) and _CATALOGUE_WORDS.search(q))


def wants_advice(question: str) -> bool:
    """Stratégie, recommandations, conseils, analyse, plan d'action : une demande de conseil,
    même si elle cite les prix, les stocks ou le catalogue."""
    q = _normalize(question)
    return bool(_ADVICE.search(q)) and not _DIRECT_FACT.search(q)


# « Quels produits… », « leurs prix », « mes produits » : une question sur l'ensemble du catalogue,
# pas sur un produit nommé (« Quel est le prix du lip gloss ? » reste une question sur un produit).
_PLURAL_REQUEST = re.compile(r"\b(quels|quelles|lesquels|which|what)\b.{0,40}\b(produits|articles|products)\b|"
                             r"\b(leurs|their)\s+(prix|stocks?|tarifs|prices)\b|"
                             r"\b(mes|nos|my|our)\s+(produits|articles|products)\b.{0,60}\b(prix|stocks?|tarifs|prices)\b")


def wants_full_catalogue(question: str) -> bool:
    """« tous les produits », « liste de mon catalogue », « quels produits… leurs prix » :
    demande de la liste complète (jamais une demande de conseil)."""
    q = _normalize(question)
    return bool((_LIST_REQUEST.search(q) or _PLURAL_REQUEST.search(q)) and _CATALOGUE_WORDS.search(q)
                and not _ADVICE.search(q))


def catalogue_reply(catalogue: tuple[str, ...]) -> str:
    """Lignes enregistrées recopiées telles quelles : aucune donnée ajoutée ni reformulée."""
    count = len(catalogue)
    head = f"Voici les {count} produits enregistrés dans votre catalogue Ma boutique :" if count > 1 \
        else "Voici le produit enregistré dans votre catalogue Ma boutique :"
    return "\n".join([head, *(f"- {line}" for line in catalogue)])


def saved_catalogue(db_path) -> tuple[str, ...]:
    """Lignes de `product_inventory` de cette base (celle du compte connecté), en lecture seule.
    Ne crée ni la base ni la table, n'écrit rien et ne lance pas la simulation Olist.
    Même source que le Dashboard : strategy.business_service.saved_products."""
    from strategy.business_service import saved_products

    return tuple(line for row in saved_products(db_path) if (line := catalogue_line(row)))


def copilot_profile(profile: dict, profile_id: str, catalogue: tuple[str, ...] = ()) -> CopilotProfile:
    """profile = ProfileData de Ma boutique (dict). Le budget est volontairement ignoré."""
    industry = [BUSINESS_TYPE_LABELS.get(profile.get("business_type"))] if profile.get("business_type") else []
    if profile.get("sector"):
        industry.append(profile["sector"])
    objectives = [OBJECTIVE_LABELS.get(o, o) for o in profile.get("objectives") or ()]
    channels = profile.get("available_channels")
    return CopilotProfile(
        id=owner_id(profile_id),
        business_name=profile["business_name"],
        industry=" — ".join(i for i in industry if i) or None,
        location=profile.get("city"),
        market=profile.get("market"),
        target_audience=profile.get("target_customers"),
        marketing_objective=", ".join(objectives) or None,
        available_channels=(", ".join(CHANNEL_LABELS.get(c, c) for c in channels) or "aucun")
        if channels is not None else None,
        preferred_language=LANGUAGES.get(profile.get("preferred_language"), "Français"),
        description=profile.get("description"),
        catalogue=tuple(catalogue),
    )


# ---------- chiffres d'une réponse de conseil ----------

_AMOUNT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(?:mad|dhs?|dirhams?)\b")
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
_OFF = re.compile(r"\b(?:ten|twenty|half|\d+)\s*(?:off|de moins)\b|%|pourcent|percent")
# Never present an Instagram figure (or any figure) as sales, orders, customers or conversions.
_AS_SALES = re.compile(r"\d+(?:[.,]\d+)?\s*(?:\w+\s+)?(?:ventes?|vendu\w*|commandes?|achats?|acheteurs?|clients?|"
                       r"conversions?|sales|sold|orders?|customers?|buyers?)\b")


_CHANNEL_NAME = re.compile(r"\bpromotions?\s+en\s+boutique\b", re.I)
_GENERIC_PREFIX = re.compile(r"^(?:produit|article|product)\s+")


def _value(text: str) -> str:
    return f"{float(text.replace(',', '.')):g}"


_LABELS = {"vue": "vues", "view": "vues", "j'aime": "j'aime", "jaime": "j'aime", "like": "j'aime",
           "commentaire": "commentaires", "comment": "commentaires", "partage": "partages", "share": "partages"}
_LABELLED = re.compile(r"(\d+(?:[.,]\d+)?)\s*(vues?|views?|j'?aime|likes?|commentaires?|comments?|partages?|shares?)\b")
_STOCK = re.compile(r"\bstock\s*(?::|de|of|=)?\s*(\d+(?:[.,]\d+)?)")


_LABEL_FIRST = re.compile(r"\b(vues?|views?|j'?aime|likes?|commentaires?|comments?|partages?|shares?|stock)"
                          r"\s*\(\s*(\d+(?:[.,]\d+)?)\s*\)")
_SUPERLATIVE = re.compile(r"\b(?:le|la|les)\s+plus\b|\bmeilleur\w*|\bthe most\b|\bhighest\b")


def _pairs(text: str) -> set[tuple[str, str]]:
    """(étiquette, valeur) : « 120 vues » -> ("vues", "120") ; « stock : 9 » ou « stock (9) » -> ("stock", "9") ;
    « j'aime (55) » -> ("j'aime", "55")."""
    pairs = {(_LABELS[label.rstrip("s")], _value(n)) for n, label in _LABELLED.findall(text)}
    pairs |= {("stock", _value(n)) for n in _STOCK.findall(text)}
    return pairs | {("stock" if label == "stock" else _LABELS[label.rstrip("s")], _value(n))
                    for label, n in _LABEL_FIRST.findall(text)}


def catalogue_figures_issue(answer: str, catalogue: tuple[str, ...]) -> str | None:
    """None si les chiffres d'un conseil viennent tous du catalogue enregistré ; sinon la raison
    (sans contenu, pour le journal de diagnostic). Chaque nombre appartient à un produit nommé sur
    la même ligne, avec la bonne étiquette, et chaque montant en MAD est le prix de ce produit.
    Aucun pourcentage ni taux (non calculés par ShopPilot), aucune remise ni offre."""
    from ..services.commercial import has_offer  # Garde-fou d'origine : aucune offre, même chiffrée juste

    if not catalogue:
        return "aucun catalogue enregistré"
    if issue := catalogue_claims_issue(answer, catalogue):
        return issue
    # « Promotion en boutique » est le nom d'un canal de Ma boutique, pas une offre commerciale :
    # le retirer avant has_offer. Remises, codes promo, réductions et offres restent refusés.
    if has_offer(_CHANNEL_NAME.sub(" ", answer)):
        return "offre ou remise"
    text = _normalize(answer)
    if _OFF.search(text):
        return "pourcentage ou remise"
    if _AS_SALES.search(text):
        return "chiffre présenté comme des ventes, commandes ou clients"
    products = {}  # nom normalisé -> (prix, nombres de sa ligne, paires étiquette/valeur)
    aliases = {}  # forme cherchée dans la réponse -> nom du produit
    for line in catalogue:
        name, _, rest = line.partition(" : ")
        price = re.search(r"prix (\d+(?:\.\d+)?) MAD", rest)
        key = _normalize(name)
        pairs = _pairs(_normalize(rest))
        numbers = {_value(n) for n in _NUMBER.findall(_normalize(rest))}
        stats = [float(v) for label, v in pairs if label in ("j'aime", "commentaires", "partages")]
        if stats:  # Total des interactions (j'aime + commentaires + partages) : un calcul exact, permis
            numbers.add(_value(str(sum(stats))))
        products[key] = (_value(price.group(1)) if price else None, numbers, pairs)
        aliases[key] = key
        # « Produit concealer » cité « concealer » : le même produit, si ce nom court est sans ambiguïté.
        short = _GENERIC_PREFIX.sub("", key).strip()
        if short and short != key:
            aliases.setdefault(short, key)
    for alias in [a for a in aliases if aliases[a] != a]:
        if any(alias in other for other in products if other != aliases[alias]):
            del aliases[alias]
    maxima = {}  # étiquette -> plus grande valeur du catalogue (« le plus de vues » doit être vrai)
    for _, _, pairs in products.values():
        for label, value in pairs:
            maxima[label] = max(maxima.get(label, float("-inf")), float(value))
    previous = []  # Produit nommé juste avant : « Il a 300 vues » parle encore de lui
    for raw in text.splitlines():
        line = re.sub(r"^\s*[-*•]?\s*\d+[.)]\s+", "", raw)  # Numéros de liste
        named = list({aliases[alias] for alias in aliases if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", line)})
        if named:
            previous = named
        elif _NUMBER.search(line):
            named = previous
        # « le plus de vues (300) et de j'aime (55) » : chaque chiffre qui suit le superlatif, jusqu'à la
        # fin du membre de phrase, doit être la plus grande valeur du catalogue pour cette statistique.
        for claim in _SUPERLATIVE.finditer(line):
            span = re.split(r"[.;,:!?]", line[claim.end():], maxsplit=1)[0]
            if any(float(value) != maxima.get(label) for label, value in _pairs(span)):
                return "superlatif faux (ce n'est pas la plus grande valeur du catalogue)"
        for amount in _AMOUNT.findall(line):
            if not any(products[name][0] == _value(amount) for name in named):
                return "montant qui n'est pas le prix d'un produit nommé sur la ligne"
        # Each figure belongs to a product named on the same line (never a coincidence elsewhere).
        if any(not any(_value(n) in products[name][1] for name in named) for n in _NUMBER.findall(line)):
            return "nombre absent du catalogue du produit nommé sur la ligne"
        # A labelled figure keeps its label: 300 in stock is never 300 views.
        if any(not any(pair in products[name][2] for name in named) for pair in _pairs(line)):
            return "nombre attribué à la mauvaise statistique"
    return None


def catalogue_figures_supported(answer: str, catalogue: tuple[str, ...]) -> bool:
    return catalogue_figures_issue(answer, catalogue) is None


# ---------- affirmations comparatives d'un conseil ----------

def _product_table(catalogue: tuple[str, ...]) -> tuple[dict[str, dict[str, float]], dict[str, str]]:
    """{nom normalisé: {vues, j'aime, commentaires, partages, stock, prix, interactions, engagement}},
    et les formes sous lesquelles la réponse peut citer chaque produit (nom exact, nom court sans ambiguïté)."""
    table: dict[str, dict[str, float]] = {}
    for line in catalogue:
        name, _, rest = line.partition(" : ")
        values = {label: float(value) for label, value in _pairs(_normalize(rest))}
        price = re.search(r"prix (\d+(?:\.\d+)?) MAD", rest)
        if price:
            values["prix"] = float(price.group(1))
        stats = [values[k] for k in ("j'aime", "commentaires", "partages") if k in values]
        if stats:
            values["interactions"] = sum(stats)
            if values.get("vues"):
                values["engagement"] = values["interactions"] / values["vues"]  # Formule de Ma boutique
        table[_normalize(name)] = values
    aliases = {key: key for key in table}
    for key in table:
        short = _GENERIC_PREFIX.sub("", key).strip()
        if short and short != key and not any(short in other for other in table if other != key):
            aliases.setdefault(short, key)
    return table, aliases


def _named(line: str, aliases: dict[str, str]) -> list[str]:
    return list({aliases[a] for a in aliases if re.search(rf"(?<!\w){re.escape(a)}(?!\w)", line)})


# Ventes, rentabilité ou conversion : jamais déduites du stock, des vues ou des j'aime (aucune donnée de vente).
_BUSINESS_CLAIM = re.compile(
    r"\b(?:plus|mieux|moins|bien|beaucoup)\s+vendu\w*|\bse\s+vend\w*|\bmeilleures?\s+ventes?\b|"
    r"\bbest[- ]?sellers?\b|\bbest[- ]selling\b|\btop\s+ventes?\b|\bventes?\s+(?:elevees?|fortes?|importantes?)\b|"
    r"\brentab\w*|\bprofit\w*|\bbenefice\w*|\bmarges?\b|\bchiffre\s+d.affaires\b|\brevenus?\b|"
    r"\btaux\s+de\s+conversion\b|\bconvert\w*|\bconversions?\b|\bsells?\s+(?:best|most|well)\b|\bmost\s+sold\b")
# Une affirmation « le meilleur produit » sans dire selon quelle donnée.
_UNLABELLED_BEST = re.compile(r"\b(?:meilleur|plus\s+performant)\w*\s+(?:produit|article)\b|"
                              r"\bproduit\s+(?:le\s+)?(?:plus\s+performant|vedette|star)\b|\bmeilleure\s+performance\b")
_ONLY = re.compile(r"\b(?:le|la|les)?\s*seul\w*\b|\bunique\w*\b|\bonly\b")
_MAX = re.compile(r"\b(?:le|la|les)\s+plus\b|\bmeilleur\w*|\bplus\s+(?:eleve|haut|fort|grand)\w*|\bmost\b|\bhighest\b|\blargest\b")
_MIN = re.compile(r"\b(?:le|la|les)\s+moins\b|\bplus\s+(?:bas|faible|petit)\w*|\bleast\b|\blowest\b|\bsmallest\b")
_DIMENSIONS = (  # mot de la réponse -> donnée(s) comparée(s)
    (re.compile(r"\bvue|\bvu\b|\bvus\b|\bvisib\w*|\bview"), ("vues",)),
    (re.compile(r"j.?aime|\blike"), ("j'aime",)),
    (re.compile(r"\bcommentaire|\bcomment"), ("commentaires",)),
    (re.compile(r"\bpartage|\bshare"), ("partages",)),
    (re.compile(r"\bstock|\binventaire|\bunites\b"), ("stock",)),
    (re.compile(r"\bprix\b|\bcher\b|\bchere\b|\bcouteu\w*|\babordable|\bprice|\bexpensive|\bcheap"), ("prix",)),
    (re.compile(r"\bengag\w*|\binteraction\w*"), ("interactions", "engagement")),
)


def _clause(text: str) -> str:
    """Le membre de phrase d'une affirmation : jusqu'à la ponctuation, « mais », « alors que »… ou un nouveau
    sujet (« et le », « et il », « et moins de »). « le plus de vues et de partages » reste un seul membre."""
    return re.split(r"[.;:!?]|,\s|\s(?:mais|cependant|tandis|alors\s+que|contrairement|whereas|but)\b|"
                    r"\set\s+(?:le|la|les|il|elle|son|sa|ses|moins|plus\s+de|un|une)\b", text, maxsplit=1)[0]


def catalogue_claims_issue(answer: str, catalogue: tuple[str, ...]) -> str | None:
    """None si chaque affirmation comparative d'un conseil est vraie pour le catalogue entier ; sinon la
    raison (sans contenu). Vérifie toute la réponse, avec ou sans chiffres :
    - aucune vente, rentabilité ou conversion affirmée (le catalogue n'en contient pas) ;
    - aucun « meilleur produit » sans la donnée qui le justifie ;
    - chaque superlatif (le plus / le moins / le plus cher / le moins cher…) désigne bien, parmi tous les
      produits, celui qui a la plus grande (ou la plus petite) valeur pour la donnée citée."""
    if not catalogue:
        return None
    text = _normalize(answer)
    if _BUSINESS_CLAIM.search(text):
        return "vente, rentabilité ou conversion affirmée sans donnée"
    if _UNLABELLED_BEST.search(text):
        return "meilleur produit affirmé sans préciser la donnée"
    table, aliases = _product_table(catalogue)
    previous: list[str] = []
    for raw in text.splitlines():
        for sentence in re.split(r"(?<=[.;!?])\s+", raw):
            named = _named(sentence, aliases)
            if named:
                previous = named
            subjects = named or previous
            # « le seul produit à avoir des partages » : vrai seulement si aucun autre produit n'en a.
            for only in _ONLY.finditer(sentence):
                span = _clause(sentence[only.end():])[:60]
                without = bool(re.match(r"\s*(?:produit\s+)?(?:sans|a\s+ne\s+pas|qui\s+n.a\s+pas|without)\b", span))
                # « le seul avec 300 vues » : un chiffre dans la phrase ; « (15) » entre parenthèses n'est qu'un rappel.
                amount = re.search(r"(?<![\d(.,])\d+(?:[.,]\d+)?(?![\d.,]*\s*\))", span)
                for pattern, labels in _DIMENSIONS:
                    if not pattern.search(span) or not subjects:
                        continue

                    def holds(label):
                        others = [v.get(label) for k, v in table.items() if k not in subjects]
                        mine = [table[n].get(label) for n in subjects]
                        if amount:  # « le seul avec 300 vues » : valeur que lui seul a
                            target = float(amount.group(0).replace(",", "."))
                            return target in mine and target not in others
                        if without:  # « le seul sans partages »
                            return any((m or 0) == 0 for m in mine) and all((o or 0) > 0 for o in others)
                        return any(m for m in mine) and all((o or 0) == 0 for o in others)

                    if not any(holds(label) for label in labels):
                        return "exclusivité fausse (« seul » produit) vérifiée sur tous les produits"
            for claim in list(_MAX.finditer(sentence)) + list(_MIN.finditer(sentence)):
                lowest = claim.re is _MIN or "moins cher" in sentence[claim.start():claim.end() + 8]
                span = _clause(sentence[claim.start():])
                if "moins cher" in span:
                    lowest = True
                for pattern, labels in _DIMENSIONS:
                    if not pattern.search(span[: 60]):
                        continue
                    if not subjects:
                        return "superlatif sans produit nommé"
                    ok = False
                    for label in labels:
                        values = [v[label] for v in table.values() if label in v]
                        if len(values) < 2:
                            continue
                        target = min(values) if lowest else max(values)
                        if any(table[name].get(label) == target for name in subjects):
                            ok = True
                    if not ok:
                        return "superlatif faux (vérifié sur tous les produits du catalogue)"
    return None


def _extreme(table: dict[str, dict[str, float]], names: dict[str, str], label: str, lowest: bool = False):
    values = [(v[label], k) for k, v in table.items() if label in v]
    if len(values) < 2:
        return None
    target = min(v for v, _ in values) if lowest else max(v for v, _ in values)
    return ", ".join(names[k] for v, k in values if v == target), target


def catalogue_comparisons(catalogue: tuple[str, ...]) -> list[str]:
    """Comparaisons vérifiées sur tous les produits, par dimension (visibilité, engagement, stock actuel,
    prix). Données au modèle pour qu'il ne recalcule pas, et reprises dans la réponse de secours."""
    text = catalogue_insights(catalogue)
    return [line[2:] for line in (text or "").splitlines() if line.startswith("- ")]


def catalogue_insights(catalogue: tuple[str, ...]) -> str | None:
    """Comparaison tirée uniquement du catalogue enregistré, sans modèle, rangée par dimension
    (visibilité, engagement, stock actuel, prix), avec une recommandation selon l'objectif. Affichée quand
    la réponse du modèle n'a pas pu être vérifiée. Aucun chiffre ajouté, aucune vente déduite."""
    table, _ = _product_table(catalogue)
    names = {_normalize(line.partition(" : ")[0]): line.partition(" : ")[0] for line in catalogue}

    def fmt(value: float) -> str:
        return f"{value:g}"

    def pick(label: str, lowest: bool = False):
        return _extreme(table, names, label, lowest)

    lines = []
    views, low_views = pick("vues"), pick("vues", True)
    if views:
        lines.append(f"- Visibilité (vues) : le plus vu est {views[0]} ({fmt(views[1])} vues)"
                     + (f", le moins vu est {low_views[0]} ({fmt(low_views[1])} vues)." if low_views else "."))
    engagement = [f"{title} : {r[0]} ({fmt(r[1])})" for label, title in
                  (("j'aime", "le plus de j'aime"), ("commentaires", "le plus de commentaires"),
                   ("partages", "le plus de partages")) if (r := pick(label))]
    if engagement:
        lines.append("- Engagement : " + " ; ".join(engagement) + ".")
    stock, low_stock = pick("stock"), pick("stock", True)
    if stock:
        lines.append(f"- Stock actuel : le plus grand stock est {stock[0]} (stock : {fmt(stock[1])})"
                     + (f", le plus petit est {low_stock[0]} (stock : {fmt(low_stock[1])})" if low_stock else "")
                     + ". Le stock indique ce qui reste à vendre, pas ce qui s'est vendu.")
    price, high_price = pick("prix", True), pick("prix")
    if price:
        lines.append(f"- Prix : le moins cher est {price[0]} ({fmt(price[1])} MAD)"
                     + (f", le plus cher est {high_price[0]} ({fmt(high_price[1])} MAD)." if high_price else "."))
    if not lines:
        return None
    ideas = []
    if views:
        ideas.append(f"pour la visibilité, appuyez-vous sur {views[0]}, déjà le plus vu")
    likes = pick("j'aime")
    if likes:
        ideas.append(f"pour l'engagement, sur {likes[0]}, qui recueille le plus de j'aime")
    if stock:
        ideas.append(f"pour déstocker, mettez en avant {stock[0]}, qui a le plus grand stock")
    if low_views:
        ideas.append(f"pour faire découvrir un produit peu vu, donnez plus de visibilité à {low_views[0]}")
    leaders = {r[0] for r in (views, likes, pick("commentaires"), pick("partages"), stock) if r}
    return "\n".join([
        "Voici ce que montrent les données enregistrées dans Ma boutique :", *lines,
        (f"{leaders.pop()} est en tête sur toutes ces données. " if len(leaders) == 1
         else "Aucun produit n'est en tête sur tous les critères : le choix dépend de votre objectif. ")
        + ("Par exemple, " + " ; ".join(ideas) + "." if ideas else ""),
        "Les vues et les j'aime ne sont pas des ventes : notez vos ventes par produit pour comparer réellement.",
    ])
