"""Reusable campaign text validation (J3a).

The rules were moved verbatim from test_gemini.py, where they are re-exported under
their original names: test_gemini.verifier_campagne behaves exactly as before.

Structured interface, independent of Streamlit and Gemini:
- ContentRules: what the merchant confirmed (store, contacts, price, stock, known facts).
- ContentText: one text to check; internal=True for an action (a condition such as
  "si une photo authentique est disponible" is admitted), False for customer copy.
- validate_texts / validate_campaign_content / validate_campaign -> ContentValidation.
- structure_issues: plan structure and limits (one action per day, one Reel, one Story,
  day 7 reserved, time and budget), with the messages generer_campagne raises.
"""

from __future__ import annotations

import difflib
import itertools
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

# « Boutique en ligne », « boutique Instagram » : pas un lieu physique.
_EN_LIGNE = re.compile(
    r"\b(boutique|magasin|shop)\s+(en ligne|instagram|sur instagram|virtuelle|"
    r"digitale|web|facebook|whatsapp)",
    re.IGNORECASE,
)
# Actions physiques en magasin : jamais dans un plan Instagram.
_ACTION_MAGASIN = re.compile(
    r"vitrine|\bcaisse\b|comptoir|cabine d'essayage|\bessayage|\bessayer sur place|"
    r"présentoir|\brayon\b|dégustation|accueill\w*\b.{0,25}\bclient|"
    r"فيترينة|الواجهة",
    re.IGNORECASE,
)
# Mentions d'un lieu physique : seulement si le magasin est confirmé.
_MAGASIN = re.compile(
    r"en boutique|à la boutique|dans (la|notre|votre) boutique|au magasin|"
    r"en magasin|dans (le|notre|votre) magasin|boutique physique|magasin physique|"
    r"point de vente|"
    r"\b(à|dans|en) (l['’]|notre |votre )?(atelier|showroom)\b|showroom|"
    r"\b(notre|votre|au|le) local\b|\bnos locaux\b|sur place|en personne|"
    r"(passe[rz]?|venez|venir|visite[rz]?|rendez-vous)\b.{0,25}\b(boutique|magasin|"
    r"atelier|showroom|(notre|votre|au|le) local\b|chez nous)|"
    r"المحل|الحانوت",
    re.IGNORECASE,
)
_CONTACTS = re.compile(
    r"e-?mail|\bmails?\b|courriel|newsletter|lettre d'information|mailing|\bsms\b|"
    r"liste de diffusion|ancien(ne)?s acheteu\w+|"
    r"liste de (contacts|clients|clientes)|base de (données )?client|"
    r"client(e)?s fidèles|ancien(ne)?s client(e)?s|"
    r"(envoy|contact|écri|relanc|inform|partag|diffus|transf)\w*\b.{0,40}\b(vos|nos|les|à vos|à nos|aux) "
    r"(client(e)?s|acheteu\w+)|"
    r"(vos|nos|tes|votre|à vos|à votre) (contacts|liste|listes)\b|groupes? whatsapp|"
    r"(envoi|message|messages) group(é|és|ée|ées)\b|broadcast|"
    r"diffus\w*\b.{0,30}\b(liste|contacts|groupe)|"
    r"إيميل|الإيميل|نيوزليتر",
    re.IGNORECASE,
)
_SPONTANE = re.compile(
    r"qui (vous )?ont (écrit|envoyé|contacté|demandé|commenté)|qui (vous )?(écrivent|"
    r"demandent|contactent|commentent)|en réponse|répond",
    re.IGNORECASE,
)
_PREUVE_SOCIALE = re.compile(
    r"témoignage|avis (client|de (nos|vos|mes) client|positif|5)|"
    r"(nos|vos|mes) client(e)?s (adorent|aiment|recommandent|sont (ravies|satisfaites|"
    r"conquises))|(a|ont) (déjà )?(été )?(acheté|adopté|commandé)|recommandé par|"
    r"(acheté|adopté|commandé)e?s? par \d+|"
    r"\d(\.\d)? ?/ ?5|\bétoiles\b|best-?seller|"
    r"photo (d'une|de nos|de vos|des) client|آراء الزبناء|"
    r"(nos|vos|mes) (abonnée?s|followers) (l['’]|les |la )?(adorent|aiment|craquent|en raffolent|sont fans)|"
    r"(nos|vos|mes) client(e)?s (l['’]|les |la )?(craquent|en raffolent|sont fans|adorent)|"
    r"coup de c(œ|oe)ur de (nos|vos|mes) (client|abonné)|"
    r"une cliente (nous )?(a dit|a écrit|témoigne|a adoré)",
    re.IGNORECASE,
)
_REMISE = re.compile(
    r"\b(remise|réduction|rabais|soldes?|code promo|promo|prix barré|prix spécial|"
    r"offre spéciale)\b|-\s?\d+\s?%|\d+\s?%\s*(de\s+)?(réduction|remise|off)|"
    r"تخفيض|صولد|روميز",
    re.IGNORECASE,
)
_PAYANT = re.compile(
    r"sponsoris\w*|\bboost(e|ez|er)?\s+(la|le|votre|cette|ce|une|un|vos|les)\s+"
    r"(publication|post|reel|story|annonce)s?\b|bouton booster|"
    r"(publicité|pub|annonce|campagne)s? (payante|sponsorisée|instagram|facebook|meta)|"
    r"\b(meta|facebook|instagram) ads\b|"
    r"influenceu\w*\b.{0,40}\b(rémunér|payé|payant|contre (paiement|rémunération))|"
    r"(rémunér|pay)\w*\b.{0,30}\binfluenceu|"
    r"(collaboration|partenariat)s? (rémunérée?s?|payante?s?|sponsorisée?s?)|"
    r"achet\w*\b.{0,20}\b(abonnés|followers|vues|likes|publicité)|إشهار مدفوع|سبونسور|"
    r"\b(fai\w*|lanc\w*|mett\w*|achet\w*)\s+(de la |une |des )?pubs?\b|"
    r"bouton (booster|promouvoir)|\bpromouv\w*\s+(la|le|cette|ce|votre)\s+"
    r"(publication|post|reel|story)|"
    r"\b(pay|rémunér)\w*\b.{0,30}\b(créat|photographe|vidéaste|instagrameu|blogueu)|"
    r"(en échange|contre) (d['’]|de )?(une |un )?(publication|post|story|reel|mention|vidéo)",
    re.IGNORECASE,
)
_VENTES = re.compile(
    r"\d+\s+(\w+\s+){0,2}(vendu|vendue|vendus|vendues|commandé|commandée|commandés|"
    r"commandées|commandes|ventes|pièces écoulées)\b|"
    r"(nos|les|vos|mes) ventes (ont|sont|explosent|augment|progress|doubl|tripl)|"
    r"(meilleure|plus grosse)s? vente|le plus vendu|très demandé|s'arrache|carton plein|"
    r"succès (commercial|de vente)|déjà \d+ (client|commande|vente)|"
    r"\b(cent|cents|mille|dizaines?|centaines?)\s+(de\s+)?(\w+\s+){0,2}(vendu|vendue|vendus|"
    r"vendues|commandes|ventes|client(e)?s)\b|victime de son succès|"
    r"forte demande|demande (forte|prévue|en hausse|record)|"
    r"\b(nos|vos|les|selon (nos|les)|d['’]après (nos|les)) prévisions?\b"
    r"(?!\s+(météo|du temps|météorologiques))|prévisions? (de vente|des ventes|de demande)|"
    r"\d+(\.\d+)?\s?/\s?100\b|\bnoté\w*\s+\d",
    re.IGNORECASE,
)
_DISPONIBLE = re.compile(
    r"\bdisponibles?\b|en stock|livraison (rapide|immédiate|express|offerte|gratuite|"
    r"en \d+)|expédi\w* (aujourd|immédiat|sous|dès)|prêt à (être )?(livré|expédié)|"
    r"متوفر|كاين فالستوك",
    re.IGNORECASE,
)
_RARETE = re.compile(
    r"il (ne )?reste (que|plus que|seulement)|plus que \d+|dernières? (pièces?|unités?|"
    r"exemplaires?|articles?|chances?)|stock (limité|presque épuisé)|quantités? limitées?|"
    r"(presque|bientôt) épuisé|édition limitée|avant (la )?rupture|"
    r"vite,? (avant|il)|ne tardez pas|بقاو غير|"
    r"\bpart(ent)? vite|premiers? arrivée?s?|premiers? servie?s?|offre valable|"
    r"valable (jusqu|\d+\s?h|seulement)|\d+\s?h(eures)? seulement|aujourd['’]hui seulement|"
    r"dernier jour|compte à rebours|plus que quelques (heures|jours)",
    re.IGNORECASE,
)
_DISPONIBLE_IMPLICITE = re.compile(
    r"commande[rz]?(-le|-la)?\s+(dès|maintenant|vite|le vôtre|la vôtre|tout de suite)|"
    r"commandez-(le|la)\b|réserve[rz]?\s+(le vôtre|la vôtre|maintenant|dès|vite)|"
    r"réservez-(le|la)\b|achetez(-le|-la)?\s+(dès|maintenant|vite)|"
    r"profitez-en\b(?!\s+pour\s+(découvrir|voir|regarder|suivre|participer|répondre|"
    r"poser|nous|lire|écouter|donner|partager|voter))|"
    r"(affaire|offre|prix|bon plan|bonne affaire)s? à saisir",
    re.IGNORECASE,
)
# Caractéristiques à ne citer que si le commerçant les a fournies.
_MATIERES = r"(cuir|coton|soie|lin|laine|velours|daim|polyester|or|argent|bio|naturel\w*)"
_CARACTERISTIQUE = re.compile(
    r"\bcuir\b|fait (à la )?main|artisana\w*|"
    r"\b(sac|produit|article|modèle|matière|finition|accessoire)s? (premium|haut de gamme)|"
    r"qualité (supérieure|premium|exceptionnelle|haut de gamme)|garanti\w*|imperméable|"
    r"inusable|100\s?%\s+(" + _MATIERES[1:-1] + r"|fait main|artisanal\w*|marocain\w*)\b|"
    r"made in|fabriqué (au|en|à)|\ben (soie|lin|coton|velours|daim|or|argent)\b",
    re.IGNORECASE,
)
# Conditions de vente : aucun champ du profil ne les confirme, elles ne sont
# donc jamais annoncées. Seules les formes de promesse sont visées : « bilan des
# demandes de livraison » ou « questions sur la livraison » restent acceptés.
_LIVRAISON = re.compile(
    r"\blivraisons?\s+(?:est\s+|sont\s+)?(?:gratuite|offerte|rapide|express|partout|"
    r"assurée|disponible|possible|incluse|garantie|à domicile|nationale|"
    r"dans\s+(?:tout|toute|toutes|les)\b|sur\s+tout|vers\b|en\s+\d|sous\s+\d|"
    r"le jour même|\d)\w*|"
    r"\b(?:nous|on)\s+livr\w*|"
    r"\blivr(?:é|ée|és|ées|ons)\s+(?:chez|partout|à domicile|en\s+\d|sous|"
    r"gratuitement|dans|le jour)|"
    r"\b(?:frais|coûts?)\s+de\s+(?:port|livraison|transport)\s+(?:offerts?|gratuits?|"
    r"inclus|réduits?)|\bsans\s+frais\s+de\s+(?:port|livraison)|"
    r"\b(?:nous|on)\s+expédi\w*|"
    r"\bexpédi(?:tion|é|ée|és|ées)\s+(?:rapide|gratuite|offerte|partout|sous|en\s+\d|"
    r"dans|le jour)|\bfree\s+(?:delivery|shipping)\b|"
    # Darija
    r"(?:ال)?(?:توصيل|ليفريزون|ليفرازون)\s*(?:\S+\s*){0,2}?(?:مجاني\w*|فابور|"
    r"بالمجان|لجميع|جميع|لكل|فكل|في\s+كل|لكاع|سريع\w*|متوفر\w*|ممكن\w*|\d+)|"
    r"\b(?:كنوصلو|نوصلو|كنليفريو|نليفريو)\b|"
    r"بلا\s+(?:مصاريف|ثمن|فلوس)\s+(?:ال)?توصيل",
    re.IGNORECASE,
)
_PAIEMENT = re.compile(
    r"\bpaiement\s+(?:à|a)\s+la\s+(?:livraison|réception)|"
    r"\b(?:payez|réglez|payer|régler)\s+(?:à|a)\s+la\s+(?:livraison|réception)|"
    r"\b(?:paiement|payez|payer|réglez|régler)\s+en\s+(?:\d+|plusieurs)\s+fois|"
    r"\bpaiement\s+(?:en\s+espèces|cash|par\s+(?:carte|virement|chèque)|sécurisé|"
    r"facilité|en\s+ligne|à\s+la\s+commande|échelonné)|"
    r"\bfacilités?\s+de\s+paiement|\bcash\s+on\s+delivery\b|\bcontre[- ]remboursement|"
    # Darija
    r"(?:ال)?(?:دفع|خلاص)\s*(?:\S+\s*){0,1}?(?:عند|ملي|من\s+بعد|فاش)\s*"
    r"(?:ال)?(?:استلام|توصيل|وصول|يوصل\w*|توصل\w*)|"
    r"\bخلص\w*\s+(?:ملي|فاش|عند)\s+\S*(?:يوصل|توصل|استلام|توصيل)\w*",
    re.IGNORECASE,
)
_RETOURS = re.compile(
    r"\b(?:échanges?|retours?|remboursements?)\s+(?:est\s+|sont\s+)?(?:possibles?|"
    r"gratuits?|offerts?|acceptés?|garantis?|faciles?|simples?|assurés?|intégral|"
    r"sous\s+\d|en\s+\d|dans\s+les\s+\d|pendant\s+\d|jusqu)\w*|"
    r"\bsatisfaite?s?\s+ou\s+remboursée?s?|"
    r"\b(?:échangeable|remboursable|retournable)s?\b|\bpolitique\s+de\s+retour|"
    r"\b(?:vous\s+pouvez|possibilité\s+de|possibilité\s+d['’])\s*(?:l['’]\s*|le\s+|la\s+)?"
    r"(?:échanger|retourner|rembourser|renvoyer)|"
    r"\b(?:nous|on)\s+(?:rembours|reprend)\w*|"
    # Darija
    r"(?:ال)?(?:تبديل|إرجاع|ارجاع|استرجاع|ترجاع)\s+(?:ممكن\w*|متاح\w*|مجاني\w*|"
    r"فابور|خلال|مضمون\w*|ف\s*\d|في\s*\d|\d)|"
    r"\b(?:كنبدلو|نبدلو|كنرجعو|نرجعو)\b",
    re.IGNORECASE,
)
# Caractéristiques qu'il faut trouver dans le nom du produit pour les citer.
_DIMENSIONS = re.compile(
    r"\b\d+(?:[.,]\d+)?\s?(?:cm|mm|centimètres?|mètres?|litres?|kg|kilos?|grammes?|g)\b|"
    r"\b\d+\s?[x×]\s?\d+\b|\bdimensions?\s*(?::|de\s+\d|\d)|"
    r"\btailles?\s+(?:réelle|unique|standard|xs|s|m|l|xl|xxl)\b|"
    r"\b(?:sa|la|leur)\s+(?:vraie\s+)?(?:taille|dimension)s?\s+réelles?|"
    r"\bcontenance\b|\bspacieu(?:x|se|ses)\b|\bgrande\s+capacité|\bpeut\s+contenir|"
    r"\b(?:assez|suffisamment)\s+grand\w*\s+pour|\bformat\s+a4\b|"
    # Darija
    r"\d+(?:[.,]\d+)?\s*(?:سم|سنتي\w*|كيلو\w*|غرام|ميليمتر|لتر)|"
    r"(?:القياس|الحجم|الطول|العرض)\s+(?:ديال\w*\s+)?\d|\bواسع(?:ة)?\b",
    re.IGNORECASE,
)
_NOUVEAUTE = re.compile(
    r"\bnouvelles?\s+collections?\b|\bnouveautés?\b|"
    r"\bnouvel(?:le)?s?\s+(?:arrivage|arrivée)s?\b|"
    r"\bvien(?:t|nent)\s+d['’]\s*arriver|\b(?:tout\s+)?juste\s+arrivée?s?\b|"
    r"\bnew\s+(?:arrivals?|collection|in)\b|\bdernière\s+collection|"
    r"\bcollection\s+20\d\d\b|\bnouveaux?\s+(?:sacs?|modèles?|produits?|articles?)\b|"
    r"\bnouvelles?\s+(?:pochettes?|pièces?)\b|\bdernier\s+(?:cri|modèle)\b|"
    # Darija
    r"(?:كوليكسيون|كولكسيون|الكوليكسيون|الكولكسيون|مجموعة|المجموعة|سلعة|السلعة|"
    r"موديل|الموديل|الموديلات|صاك|الصاك|ساك|الساك|ماركة|الماركة)\s+(?:ال)?جديد\w*|"
    r"\bوصل\w*\s+(?:ال)?جديد\w*",
    re.IGNORECASE,
)
_DURABILITE = re.compile(
    r"\b(?:résistante?s?|robustes?|indestructibles?|increvables?|étanches?|waterproof|"
    r"anti[- ]?(?:rayures?|tâches?|taches?))\b|"
    r"\b(?:très|super|hyper|vraiment|bien|ultra)\s+solides?\b|"
    r"\b(?:sacs?|produits?|articles?|modèles?|matières?|finitions?|accessoires?|"
    r"coutures?|anses?|fermetures?|qualité)\s+(?:\w+\s+)?(?:solides?|durables?)\b|"
    r"\b(?:fait|faite|conçue?|pensée?)\s+pour\s+durer|\blongue\s+durée\b|"
    r"\bà\s+toute\s+épreuve\b|\bdure(?:ra|nt)?\s+(?:des\s+années|longtemps|toute\s+la\s+vie)|"
    # Darija
    r"\b(?:كيدوم|غيدوم|ماكيتقطعش)\b|\bما\s+كيتقطعش\b|\bكيعيش\s+(?:بزاف|مدة|سنين)|"
    r"\bضد\s+(?:الما|الماء|الشتا)\b|"
    r"(?:الصاك|صاك|الساك|ساك|الجلد|الجلدة|الخياطة|الجودة)\s+(?:\S+\s+)?"
    r"(?:صحيح\w*|قوي\w*|متين\w*)",
    re.IGNORECASE,
)
# Couleurs : chaque variante (français, anglais, darija) renvoie à une couleur de
# référence, pour que « sac noir » soit accepté quand le nom dit « black ».
_COULEURS = {
    "rose": r"roses?|pink|وردي\w*",
    "noir": r"noire?s?|black|كحل\w*|أسود|سوداء",
    "blanc": r"blanc(?:he)?s?|white|بيض\w*|أبيض|بيضاء",
    "rouge": r"rouges?|red|حمر\w*|أحمر",
    "bleu": r"bleue?s?|blue|زرق\w*|أزرق",
    "vert": r"verte?s?|green|خضر\w*|أخضر",
    "jaune": r"jaunes?|yellow|صفر\w*|أصفر",
    "gris": r"grise?s?|gr[ae]y|رمادي\w*",
    "beige": r"beiges?|بيج",
    "marron": r"marrons?|brune?s?|brown|قهوي\w*|بني\w*",
    "camel": r"camel",
    "bordeaux": r"bordeaux",
    "violet": r"violet(?:te)?s?|mauves?|purple|بنفسجي\w*",
    "orange": r"oranges?|برتقالي\w*",
    "doré": r"dorée?s?|gold(?:en)?|ذهبي\w*",
    "argenté": r"argentée?s?|silver|فضي\w*",
    "nude": r"nude",
    "kaki": r"[kc]haki|kaki",
    "crème": r"crème|creme|écrue?",
}
_COULEUR = r"(?:" + "|".join(_COULEURS.values()) + r")"
_COULEUR_AR = r"(?:[بفو]?(?:ال)?)?" + _COULEUR
_REFERENCES_COULEUR = {
    nom: re.compile(r"(?<!\w)(?:[بفو]?(?:ال)?)?(?:" + motif + r")(?!\w)", re.IGNORECASE)
    for nom, motif in _COULEURS.items()
}
# Une ou plusieurs couleurs : « rose », « rose et noir », « rose, noir ou beige ».
_LISTE_COULEURS = (
    _COULEUR + r"\b(?:\s*(?:,|et|ou)\s*(?:en\s+)?" + _COULEUR + r"\b)*"
)
_COULEUR_PRODUIT = re.compile(
    r"\b(?:disponibles?|dispo|existe|déclinée?s?|proposée?s?|coloris|couleurs?|"
    r"teintes?|versions?)\s*:?\s+(?:\w+\s+){0,2}?(?:en\s+)?" + _LISTE_COULEURS + r"|"
    # « une photo en noir et blanc » décrit la photo, pas le produit.
    r"\ben\s+(?!noire?s?\s+et\s+blanc)" + _LISTE_COULEURS + r"|"
    r"\b(?:sacs?|pochettes?|produits?|articles?|modèles?|accessoires?|bags?)\s+"
    r"(?:(?:à|a)\s+main\s+)?" + _LISTE_COULEURS + r"|"
    # Darija
    r"(?:اللون|لون|باللون|فاللون|الألوان|ألوان|الالوان|كاين|كاينة|متوفر\w*|موجود\w*|"
    r"الصاك|صاك|الساك|ساك)\s+(?:\S+\s+){0,2}?" + _COULEUR_AR + r"(?!\w)",
    re.IGNORECASE,
)


def _couleurs(texte):
    """Couleurs de référence citées dans le texte (« pink » et « وردي » → « rose »)."""
    return {nom for nom, motif in _REFERENCES_COULEUR.items() if motif.search(texte or "")}


# Messages privés envoyés de sa propre initiative à des abonnés.
_PROSPECTION = re.compile(
    r"(envoy|écri|contact|relanc|démarch)\w*\b.{0,60}\b(abonné|follower)\w*",
    re.IGNORECASE,
)
_MESSAGE_PRIVE = re.compile(
    r"\ben (privé|dm|mp)\b|message privé|messages privés|\bun (message|dm|mp)\b|"
    r"\bdes messages\b|par message",
    re.IGNORECASE,
)
# Instagram seulement (les réponses en DM et WhatsApp restent possibles).
_AUTRE_PLATEFORME = re.compile(
    r"\btiktok\b|\bfacebook\b|\byoutube\b|\bsnapchat\b|\bpinterest\b|\btwitter\b",
    re.IGNORECASE,
)
# Formules d'incitation : la négation n'y annule rien.
_INCITATION = re.compile(
    r"\bn['’]\s*h[ée]sit\w*\s+(pas|plus)|\bne\s+(ratez|manquez|loupez|perdez|tardez)\s+pas|"
    r"\bn['’]\s*attend\w*\s+(plus|pas)|\bpas\s+d['’]\s*h[ée]sitation|"
    r"\bne\s+passez\s+pas\s+à\s+côté",
    re.IGNORECASE,
)
_REFERENCE_OLIST = re.compile(r"\b[0-9a-f]{32}\b", re.IGNORECASE)
_MONTANT = re.compile(
    r"(\d+(?:[.,]\d+)?)\s?(?:MAD|DH|DHS|dirhams?|درهم|R\$|BRL|reais)\b|"
    r"(?:MAD|DH|R\$)\s?(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_CONDITION = re.compile(
    r"\bsi\b|s['’]il|à condition|le cas échéant|uniquement si|seulement si|"
    r"(vérifi|confirm|assur)\w*\b.{0,15}\b(si|que|qu['’])|\b(إلا|إيلا|واش)\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(ne|n['’]|pas|jamais|aucune?|sans|évite[rz]?|plutôt que)\b|"
    r"\b(ما|بلا|ماشي)\b",  # Mots entiers : « تمام » ou « الماركة » ne nient rien
    re.IGNORECASE,
)


def _phrases(texte):
    return [p for p in re.split(r"(?<=[.!?؟])\s+|[\n;•]+", texte or "") if p.strip()]


def _est_affirme(phrase, debut, conditionnel_admis):
    """Vrai si l'expression qui commence à `debut` n'est ni niée ni conditionnelle."""
    # Même longueur : les positions restent alignées sur la phrase d'origine.
    sans_incitation = _INCITATION.sub(lambda m: " " * len(m.group()), phrase)
    if _NEGATION.search(sans_incitation[max(0, debut - 45):debut]):
        return False  # « Ne proposez pas de vitrine », mais pas « N'hésitez pas à… »
    if conditionnel_admis and (_CONDITION.search(phrase) or phrase.rstrip().endswith(("?", "؟"))):
        return False  # « Si la boutique a une vitrine, ... », « Le sac est-il en cuir ? »
    return True


def _affirme(phrase, motif, conditionnel_admis):
    """Vrai si la phrase propose réellement ce que décrit le motif."""
    return any(
        _est_affirme(phrase, trouve.start(), conditionnel_admis)
        for trouve in motif.finditer(phrase)
    )


def _normaliser_caracteristique(texte):
    """« 100 % Coton » et « 100% coton » deviennent identiques."""
    return " ".join(re.sub(r"\s+%", "%", texte.lower().replace("\u202f", " ")).split())


def _normaliser(texte):
    return " ".join(re.sub(r"[^\w\s]", " ", texte.lower()).split())


# --------------------------------------------------
# Structured interface
# --------------------------------------------------

@dataclass(frozen=True)
class ContentRules:
    """Facts confirmed by the merchant. None = not confirmed (never assumed)."""

    magasin_physique: bool | None = None
    contacts_clients: bool | None = None
    prix_mad: float | None = None
    stock_reel: int | None = None
    informations_connues: str = ""


@dataclass(frozen=True)
class ContentText:
    location: str
    text: str
    internal: bool  # True: action (conditions admitted); False: customer-facing copy


@dataclass(frozen=True)
class ContentIssue:
    location: str
    code: str
    message: str

    @property
    def text(self) -> str:
        return f"{self.location} : {self.message}"

    def to_dict(self) -> dict:
        return {"location": self.location, "code": self.code, "message": self.message}


@dataclass(frozen=True)
class ContentValidation:
    issues: tuple[ContentIssue, ...]

    @property
    def valid(self) -> bool:
        return not self.issues

    def messages(self) -> list[str]:
        return [issue.text for issue in self.issues]

    def to_dict(self) -> dict:
        return {"valid": self.valid, "issues": [issue.to_dict() for issue in self.issues]}


def _dedupe(issues: Iterable[ContentIssue]) -> tuple[ContentIssue, ...]:
    """Same de-duplication as before: on the displayed message, first occurrence kept."""
    seen: dict[str, ContentIssue] = {}
    for issue in issues:
        seen.setdefault(issue.text, issue)
    return tuple(seen.values())


def variety_issues(campagne) -> list[ContentIssue]:
    """Identical or near-identical actions (days 1 to 6)."""
    issues = []
    actions = [(j.jour, _normaliser(j.action)) for j in campagne.plan if j.jour != 7]
    for (jour_a, a), (jour_b, b) in itertools.combinations(actions, 2):
        if a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.92:
            issues.append(ContentIssue(f"jours {jour_a} et {jour_b}", "repeated_actions",
                                       "actions répétées"))
    return issues


def verifier_variete(campagne):
    """Signale les actions identiques ou presque identiques (jours 1 à 6)."""
    return [issue.text for issue in variety_issues(campagne)]


def text_issues(lieu, texte, interne, regles: ContentRules) -> list[ContentIssue]:
    """Every rule, phrase by phrase, in the original order."""
    issues: list[ContentIssue] = []

    def ajouter(code, message):
        issues.append(ContentIssue(lieu, code, message))

    connu = _normaliser_caracteristique(regles.informations_connues or "")
    couleurs_connues = _couleurs(regles.informations_connues)
    magasin_physique, contacts_clients = regles.magasin_physique, regles.contacts_clients
    prix_mad, stock_reel = regles.prix_mad, regles.stock_reel
    stock_positif = stock_reel is not None and int(stock_reel) > 0

    for phrase in _phrases(texte):
        hors_ligne = _EN_LIGNE.sub("profil en ligne", phrase)
        # Plan Instagram uniquement : jamais d'action physique en magasin ni
        # d'e-mail ou d'envoi à une liste, même sous condition.
        if _affirme(hors_ligne, _ACTION_MAGASIN, False):
            ajouter("store_action", "action physique en magasin hors du plan Instagram")
        elif magasin_physique is not True and _affirme(hors_ligne, _MAGASIN, interne):
            ajouter("store_not_confirmed",
                    "mention du magasin alors que le magasin physique n'est pas confirmé")
        if not _SPONTANE.search(phrase) and _affirme(phrase, _CONTACTS, False):
            ajouter("contact_list",
                    "e-mail ou message à une liste de clients hors du plan Instagram")
        if _affirme(phrase, _PREUVE_SOCIALE, interne):
            ajouter("social_proof", "avis, témoignage ou photo de client non fournis")
        if _affirme(phrase, _REMISE, interne):
            ajouter("discount", "remise ou promotion non confirmée")
        # Aucune dépense possible : la campagne reste à 0 MAD, même sous condition.
        if _affirme(phrase, _PAYANT, False):
            ajouter("paid_promotion", "dépense publicitaire alors que le budget est de 0 MAD")
        if _affirme(phrase, _VENTES, interne):
            ajouter("sales_claim", "chiffre de ventes ou de commandes non confirmé")
        if not stock_positif and _affirme(phrase, _DISPONIBLE, interne):
            ajouter("availability",
                    "disponibilité affirmée alors que le stock n'est pas confirmé")
        if not stock_positif and _affirme(phrase, _DISPONIBLE_IMPLICITE, interne):
            ajouter("order_invitation",
                    "invitation à commander alors que le stock n'est pas confirmé")
        if _affirme(phrase, _RARETE, False):
            ajouter("scarcity", "rareté ou urgence non justifiée")
        if (
            _MESSAGE_PRIVE.search(phrase)
            and not _SPONTANE.search(phrase)
            and _affirme(phrase, _PROSPECTION, interne)
        ):
            ajouter("unsolicited_dm", "messages privés non sollicités à des abonnés")
        if _affirme(phrase, _AUTRE_PLATEFORME, interne):
            ajouter("other_platform", "action hors Instagram dans un plan Instagram")
        if any(
            _normaliser_caracteristique(t.group()) not in connu
            and _est_affirme(phrase, t.start(), interne)
            for t in _CARACTERISTIQUE.finditer(phrase)
        ):
            ajouter("product_feature", "caractéristique du produit non fournie")
        for motif, code, message in (
            (_LIVRAISON, "delivery", "condition de livraison non confirmée"),
            (_PAIEMENT, "payment", "mode de paiement non confirmé"),
            (_RETOURS, "returns", "échange, retour ou remboursement non confirmé"),
        ):
            if _affirme(phrase, motif, interne):
                ajouter(code, message)
        for motif, code, message in (
            (_DIMENSIONS, "dimensions", "dimension, taille ou contenance non fournie"),
            (_NOUVEAUTE, "novelty", "nouveauté non confirmée"),
            (_DURABILITE, "durability", "solidité ou durabilité non fournie"),
        ):
            if any(
                _normaliser_caracteristique(t.group()) not in connu
                and _est_affirme(phrase, t.start(), interne)
                for t in motif.finditer(phrase)
            ):
                ajouter(code, message)
        if any(
            not _couleurs(t.group()) <= couleurs_connues
            and _est_affirme(phrase, t.start(), interne)
            for t in _COULEUR_PRODUIT.finditer(phrase)
        ):
            ajouter("color", "couleur du produit non fournie")
        if _REFERENCE_OLIST.search(phrase):
            ajouter("technical_reference", "référence technique de produit affichée")
        for trouve in _MONTANT.finditer(phrase):
            montant = float((trouve.group(1) or trouve.group(2)).replace(",", "."))
            if prix_mad is None:
                ajouter("price_not_confirmed",
                        "prix mentionné alors qu'aucun prix n'est confirmé")
            elif abs(montant - prix_mad) > 1e-9:
                ajouter("price_mismatch", "prix différent du prix confirmé")
    return issues


def validate_texts(
    texts: Iterable[ContentText], regles: ContentRules, *, require_text: bool = True,
) -> ContentValidation:
    """Validate any texts. With require_text, an empty text is an issue (new API only)."""
    issues: list[ContentIssue] = []
    for item in texts:
        if require_text and not (item.text or "").strip():
            issues.append(ContentIssue(item.location, "empty_text", "texte vide"))
            continue
        issues += text_issues(item.location, item.text, item.internal, regles)
    return ContentValidation(_dedupe(issues))


def campaign_texts(campagne) -> list[ContentText]:
    """Texts shown to the merchant. Day 7 and suivi_dm are always replaced by the
    application's DM review, so they are not checked."""
    textes = [ContentText(f"jour {j.jour}", j.action, True) for j in campagne.plan if j.jour != 7]
    textes += [
        ContentText("légende du Reel", campagne.legende_reel, False),
        ContentText("texte de la Story", campagne.texte_story, False),
    ]
    return textes


def validate_campaign_content(
    campagne, regles: ContentRules, *, require_text: bool = True,
) -> ContentValidation:
    issues = list(variety_issues(campagne))
    issues += validate_texts(campaign_texts(campagne), regles, require_text=require_text).issues
    return ContentValidation(_dedupe(issues))


REQUIRED_FIELDS = ("plan", "legende_reel", "texte_story")


def structure_issues(campagne, *, temps_max, budget) -> list[ContentIssue]:
    """Plan structure and limits, in the order generer_campagne checks them.

    The first issue is the one generer_campagne raises (same message). The plan is
    not modified (generer_campagne sorts it itself).
    """
    missing = [f for f in REQUIRED_FIELDS if getattr(campagne, f, None) in (None, [], ())]
    if missing:
        return [ContentIssue("campagne", "missing_field", f"champ manquant : {f}")
                for f in missing]
    plan = sorted(campagne.plan, key=lambda action: action.jour)
    issues = []
    if [action.jour for action in plan] != list(range(1, 8)):
        issues.append(ContentIssue("plan", "days",
                                   "Le plan doit contenir exactement une action par jour, de J1 à J7."))
    formats = [action.format for action in plan]
    if formats.count("reel") != 1 or formats.count("story") != 1:
        issues.append(ContentIssue("plan", "formats",
                                   "Le plan doit contenir exactement un Reel et une Story."))
    if len(plan) >= 7 and plan[6].jour == 7 and plan[6].format != "autre":
        issues.append(ContentIssue("plan", "day_7",
                                   "Le jour 7 est réservé au bilan des messages, sans publication."))
    total_minutes = sum(action.minutes for action in plan)
    total_cout = sum(action.cout_mad for action in plan)
    if total_minutes > temps_max or total_cout > budget:
        issues.append(ContentIssue("plan", "limits",
                                   "Le plan dépasse le temps ou le budget disponible."))
    return issues


def validate_campaign(
    campagne, regles: ContentRules, *, temps_max, budget, require_text: bool = True,
) -> ContentValidation:
    """Structure, limits and content of a complete campaign."""
    structure = structure_issues(campagne, temps_max=temps_max, budget=budget)
    if any(issue.code == "missing_field" for issue in structure):
        return ContentValidation(tuple(structure))
    content = validate_campaign_content(campagne, regles, require_text=require_text)
    return ContentValidation(_dedupe(structure + list(content.issues)))


def verifier_campagne(
    campagne, magasin_physique=None, contacts_clients=None, prix_mad=None,
    stock_reel=None, informations_connues="",
):
    """Retourne les contradictions entre la campagne et le profil confirmé.

    Interface historique (test_gemini.verifier_campagne), comportement inchangé :
    une action peut être conditionnelle (« si une photo authentique est disponible ») ;
    les brouillons destinés aux clientes ne le peuvent pas.
    """
    regles = ContentRules(magasin_physique, contacts_clients, prix_mad, stock_reel,
                          informations_connues or "")
    return validate_campaign_content(campagne, regles, require_text=False).messages()
