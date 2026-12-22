
import os
import sqlite3
import sys
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from google import genai

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "olist_simulation"))

from test_inference import predict_week
from test_gemini import (
    generer_campagne,
    message_erreur_gemini,
    nom_commercial,
    prix_confirme_mad,
)

from strategy.adapters import predictions_to_candidates
from strategy_lab_ui import (
    confidence_line, prepare_strategy_lab, render_insights, render_strategy_campaign,
    render_strategy_lab,
)
from strategy.diagnosis import confidence_level
from strategy.campaign_service import (
    campaign_context, display_campaign, failure_message, generate_strategy_campaign,
)
from strategy.insights import GeminiStructuredLLM, InsightsOutcome, generate_insights
from strategy.pipeline import run_strategy
from strategy.channels import select_channels
from strategy.inventory import (
    apply_inventory,
    apply_saved_inventory,
    parse_inventory_rows,
)
from strategy.models import (
    BUSINESS_TYPES,
    CHANNELS,
    LANGUAGES,
    TEXT_LIMITS,
    BusinessProfile,
    ProfileFieldError,
)
from strategy.profile import (
    BUSINESS_TYPE_LABELS,
    CHANNEL_LABELS,
    YES_NO_LABELS,
    missing_profile_information,
    profile_context,
    profile_error_message,
    profile_from_dict,
    OBJECTIVE_LABELS,
    profile_to_dict,
)
from strategy.scoring import rank_products
from strategy.storage import (
    init_db,
    load_inventory,
    load_profile,
    save_inventory,
    save_profile,
)


# ==================================================
# CONFIGURATION
# ==================================================

# Les campagnes Gemini restent organiques : le budget du commerçant est enregistré
# dans son profil, mais aucune dépense n'est confiée à Gemini.
BUDGET_CAMPAGNE = 0
CATEGORIE = "fashion_bags_accessories"
# Base de données. La base de démonstration n'est utilisée que si le mode
# démonstration est activé explicitement au lancement (SHOPPILOT_DEMO=1). Si sa
# configuration est incorrecte, l'application s'arrête : elle ne revient jamais
# en silence vers la base principale et ne crée aucune base de démonstration.
DB_PRINCIPALE = ROOT / "data" / "shoppilot.db"
DB_DEMO = ROOT / "data" / "shoppilot_demo.db"
DOSSIER_SAUVEGARDES = ROOT / "backups"
TABLES_DEMO = ("product_inventory", "business_profile")


class ConfigurationBase(Exception):
    """Configuration de la base incorrecte : l'application ne doit pas démarrer."""


def verifier_base_demo(chemin):
    """Vérifie, sans rien créer ni modifier, que la base de démonstration est utilisable."""
    resolu = chemin.resolve()
    if resolu == DB_PRINCIPALE.resolve():
        raise ConfigurationBase(
            "la base de démonstration ne peut pas être la base principale "
            f"({DB_PRINCIPALE.name})."
        )
    if DOSSIER_SAUVEGARDES.resolve() in resolu.parents:
        raise ConfigurationBase(
            "la base de démonstration ne peut pas être une sauvegarde du dossier backups."
        )
    if not resolu.is_file():
        raise ConfigurationBase(
            f"base de démonstration introuvable : {resolu}. Aucune base n'a été créée."
        )
    with open(resolu, "rb") as fichier:
        if fichier.read(16) != b"SQLite format 3\x00":
            raise ConfigurationBase(
                f"le fichier {resolu.name} n'est pas une base SQLite."
            )
    try:
        # mode=rw : ouvre le fichier existant, sans jamais le créer.
        connexion = sqlite3.connect(f"{resolu.as_uri()}?mode=rw", uri=True)
        try:
            tables = {
                ligne[0] for ligne in connexion.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'")
            }
        finally:
            connexion.close()
    except sqlite3.Error as erreur:
        raise ConfigurationBase(
            f"impossible de lire la base {resolu.name} : {erreur}."
        ) from erreur
    manquantes = [table for table in TABLES_DEMO if table not in tables]
    if manquantes:
        raise ConfigurationBase(
            f"tables absentes de {resolu.name} : {', '.join(manquantes)}."
        )
    return resolu


def choisir_base(environnement):
    """Renvoie (chemin de la base, mode démonstration) ou lève ConfigurationBase."""
    valeur = environnement.get("SHOPPILOT_DEMO", "").strip()
    chemin_demo = environnement.get("SHOPPILOT_DEMO_DB", "").strip()
    if valeur in ("", "0"):
        if chemin_demo:
            raise ConfigurationBase(
                "SHOPPILOT_DEMO_DB est défini, mais le mode démonstration n'est pas "
                "activé (SHOPPILOT_DEMO=1)."
            )
        return DB_PRINCIPALE, False
    if valeur != "1":
        raise ConfigurationBase(
            f"valeur de SHOPPILOT_DEMO non reconnue : « {valeur} ». Utilisez 1 pour "
            "activer le mode démonstration, ou 0 pour le désactiver."
        )
    chemin = Path(chemin_demo) if chemin_demo else DB_DEMO
    if not chemin.is_absolute():
        chemin = ROOT / chemin
    return verifier_base_demo(chemin), True


def nom_base(chemin):
    """Chemin affiché : relatif au projet quand c'est possible."""
    try:
        return chemin.relative_to(ROOT).as_posix()
    except ValueError:
        return str(chemin)


try:
    DB_PATH, MODE_DEMO = choisir_base(os.environ)
    ERREUR_BASE = None
except ConfigurationBase as erreur:
    DB_PATH, MODE_DEMO, ERREUR_BASE = None, False, str(erreur)
DARIJA = "الدارجة المغربية"
LANGUES = {"fr": "Français", "ary": DARIJA}

OBJECTIVES = {
    "Augmenter les ventes": "increase_sales",
    "Déstocker": "clear_stock",
    "Améliorer l'engagement Instagram": "increase_engagement",
}


# ==================================================
# FONCTIONS UTILITAIRES
# ==================================================

def afficher_texte(texte, en_darija):
    if not en_darija:
        st.write(texte)
        return

    texte_html = escape(str(texte)).replace(
        "INFO", '<bdi dir="ltr">INFO</bdi>'
    )

    st.markdown(
        '<div dir="rtl" lang="ary" '
        'style="text-align: right; font-family: Tahoma, Arial, sans-serif; '
        f'line-height: 1.8; white-space: pre-wrap;">{texte_html}</div>',
        unsafe_allow_html=True,
    )


def effacer_campagne():
    for cle_session in (
        "campagne", "campagne_empreinte", "campagne_temps_max", "campagne_erreur",
        "campagne_strategique",
    ):
        st.session_state.pop(cle_session, None)


def demander_campagne():
    st.session_state["campagne_demandee"] = True


def cle_gemini():
    load_dotenv(ROOT / ".env")
    return os.getenv("GEMINI_API_KEY", "").strip()


def expliquer_strategie(run):
    """J5 : une seule demande d'explications ; le diagnostic calculé reste la référence."""
    cle = cle_gemini()
    if not cle:
        return InsightsOutcome(
            status="unavailable", report_id=run.report().report_id,
            error_type="not_configured",
            message="Ajoute GEMINI_API_KEY dans le fichier .env pour obtenir les explications.")
    with genai.Client(api_key=cle) as client:
        return generate_insights(run, GeminiStructuredLLM(client))


def changer_langue_profil():
    # La langue du profil redevient la langue par défaut de la campagne.
    st.session_state.pop("campagne_langue", None)
    effacer_campagne()


def afficher_canal(canal):
    """Affiche une recommandation de canal calculée par le Strategy Agent."""
    with st.container(border=True):
        st.markdown(f"**{canal.name}** · {canal.level_label}")
        st.markdown(
            f"Faisabilité : {canal.feasibility_label} — {canal.feasibility_detail}"
        )
        st.progress(
            canal.suitability_score / 100,
            text=f"{canal.score_label} : {canal.suitability_score}/100",
        )
        objectifs_soutenus = ", ".join(
            OBJECTIVE_LABELS[o] for o in canal.supported_objectives
        ) or "aucun objectif sélectionné"
        minimum, habituel = canal.weekly_minutes_estimate
        st.caption(
            f"{canal.usage_label} · Objectifs soutenus : {objectifs_soutenus} · "
            f"Temps estimé : {minimum} à {habituel} min par semaine"
        )
        st.markdown(f"Première action : {canal.first_action}")

        with st.expander("Pourquoi ce score ?"):
            criteres = {
                "objectives": "Objectifs",
                "business_type": "Type d'activité",
                "time": "Temps disponible",
            }
            st.markdown(" · ".join(
                f"{libelle} : non renseigné"
                if canal.criterion_scores[cle] is None
                else f"{libelle} : {canal.criterion_scores[cle]:.0f}/100 "
                     f"(poids {canal.weights_used[cle]:.0%})"
                for cle, libelle in criteres.items()
            ))
            for titre, lignes in (
                ("Points favorables", canal.reasons),
                ("Points neutres", canal.neutral_points),
                ("Limites", canal.limitations),
                ("Informations manquantes", canal.missing_information),
                ("Ressources nécessaires", canal.resources),
            ):
                if lignes:
                    st.markdown(f"*{titre}*\n" + "\n".join(f"- {l}" for l in lignes))


def charger_profil():
    """Retourne le profil enregistré, ou le profil par défaut et un avertissement."""
    par_defaut = BusinessProfile(
        "ShopPilot Boutique",
        objective_weights={objectif: 5 for objectif in OBJECTIVES.values()},
    )
    try:
        donnees = load_profile(DB_PATH)
        if donnees is not None:
            return profile_from_dict(donnees), None
    except (ValueError, sqlite3.Error):
        return par_defaut, (
            "Le profil enregistré est illisible et n'a pas été utilisé. "
            "Vérifiez les informations ci-dessous, puis enregistrez-les."
        )
    return par_defaut, None


# Début des explications de strategy/scoring.py déjà affichées, avec leur
# source Olist, dans chaque carte du classement.
RAISONS_DEJA_AFFICHEES = ("Potentiel de demande :", "Tendance récente :")


def date_affichee(date_iso):
    """« 2018-06-16 » devient « 16/06/2018 »."""
    annee, mois, jour = date_iso.split("-")
    return f"{jour}/{mois}/{annee}"


def nom_affiche(nom, reference):
    """Nom saisi, ou désignation courte à la place du nom technique « Produit <référence> »."""
    nom = (nom or "").strip()
    if not nom or nom == f"Produit {reference}":
        return f"Produit sans nom commercial · réf. {str(reference)[:8]}"
    return nom


def construire_contexte(strategie, meilleur, candidat):
    """Contexte transmis à Gemini : uniquement des informations de la boutique.

    Logique déplacée dans strategy.campaign_service.campaign_context (sans Streamlit,
    même texte) ; les scores et les prévisions Olist ne sont jamais transmis.
    """
    return campaign_context(profil, strategie, meilleur, candidat)


# ==================================================
# CONFIGURATION STREAMLIT
# ==================================================

st.set_page_config(
    page_title="ShopPilot AI",
    layout="wide",
)

st.title("ShopPilot AI")

st.caption(
    "Assistant stratégique et campagnes Instagram · Simulation historique Olist"
)

if ERREUR_BASE is not None:
    st.error(
        f"Base de données non configurée : {ERREUR_BASE} L'application s'arrête "
        "sans utiliser d'autre base."
    )
    st.stop()

# La base est fixée pour toute la session : une configuration modifiée en cours
# de route (variable d'environnement, fichier .env) ne change jamais de base.
base_session = st.session_state.setdefault("base_utilisee", str(DB_PATH))
if base_session != str(DB_PATH):
    st.error(
        "La base de données a changé pendant la session "
        f"({nom_base(Path(base_session))} → {nom_base(DB_PATH)}). "
        "Relancez l'application pour choisir la base."
    )
    st.stop()

if MODE_DEMO:
    st.info(
        f"Mode démonstration · base utilisée : {nom_base(DB_PATH)}. "
        "La base principale n'est ni lue ni modifiée."
    )
else:
    # Base principale uniquement : créée au premier lancement, comme auparavant.
    # La base de démonstration, elle, doit déjà exister et n'est jamais créée.
    # Après les contrôles ci-dessus : aucune base n'est touchée en cas d'erreur.
    init_db(DB_PATH)
    st.caption(f"Base utilisée : {nom_base(DB_PATH)}")

st.divider()


# ==================================================
# 1. PROFIL DE LA BOUTIQUE
# ==================================================

st.subheader("Profil de la boutique")

if "profil_initial" not in st.session_state:
    st.session_state["profil_initial"], st.session_state["profil_probleme"] = charger_profil()

initial = st.session_state["profil_initial"]
if st.session_state["profil_probleme"]:
    st.warning(st.session_state["profil_probleme"])

# Toutes les saisies sont affichées avant la validation, pour ne rien perdre
# lorsqu'une valeur doit être corrigée.
gauche, droite = st.columns(2)

with gauche:
    nom_boutique = st.text_input(
        "Nom de la boutique",
        value=initial.business_name,
        max_chars=TEXT_LIMITS["business_name"],
        key="profil_nom",
    )

with droite:
    ville_boutique = st.text_input(
        "Ville de la boutique",
        value=initial.city or "",
        max_chars=TEXT_LIMITS["city"],
        placeholder="Ex. : Fès, Rabat, Casablanca...",
        help="Cette information personnalise les actions locales. "
             "Laissez vide si vous ne souhaitez pas préciser la ville.",
        key="profil_ville",
    )

with gauche:
    types_activite = [None, *BUSINESS_TYPES]
    type_activite = st.selectbox(
        "Type d'activité",
        types_activite,
        index=types_activite.index(initial.business_type),
        format_func=lambda t: BUSINESS_TYPE_LABELS.get(t, "Non renseigné"),
        key="profil_type",
    )

with droite:
    secteur = st.text_input(
        "Secteur ou spécialité (facultatif)",
        value=initial.sector or "",
        max_chars=TEXT_LIMITS["sector"],
        placeholder="Ex. : sacs à main, cosmétiques naturels...",
        key="profil_secteur",
    )

libelles_objectifs = {valeur: libelle for libelle, valeur in OBJECTIVES.items()}
objectifs_selectionnes = st.multiselect(
    "Quels sont vos objectifs commerciaux ?",
    options=list(OBJECTIVES.keys()),
    default=[libelles_objectifs[o] for o in initial.objectives],
    placeholder="Choisir une ou plusieurs options",
    key="profil_objectifs",
)

# Importance égale par défaut, ajustable par le commerçant.
with st.expander("Ajuster l'importance des objectifs"):
    importances = {}
    for o in objectifs_selectionnes:
        objectif = OBJECTIVES[o]
        enregistree = initial.objective_weights.get(objectif)
        importances[objectif] = st.slider(
            o, 1, 10,
            int(enregistree) if enregistree in range(1, 11) else 5,
            key=f"importance_{objectif}",
        )

gauche, droite = st.columns(2)

with gauche:
    budget = st.number_input(
        "Budget marketing disponible (MAD)",
        min_value=0.0,
        value=float(initial.budget_mad),
        step=50.0,
        help="Enregistré dans votre profil. Les campagnes générées pour le moment "
             "restent gratuites et n'utilisent pas ce budget.",
        key="profil_budget",
    )

with droite:
    temps = st.number_input(
        "Temps disponible par semaine (minutes)",
        min_value=0,
        value=int(initial.available_minutes),
        step=15,
        key="profil_temps",
    )

# Conditions nécessaires à certains canaux (e-mail, promotion en boutique).
gauche, droite = st.columns(2)
reponses = [None, True, False]

with gauche:
    magasin_physique = st.selectbox(
        "La boutique a-t-elle un magasin physique ?",
        reponses,
        index=reponses.index(initial.has_physical_store),
        format_func=YES_NO_LABELS.get,
        key="profil_magasin",
    )

with droite:
    contacts_clients = st.selectbox(
        "Disposez-vous d'une liste de contacts clients ?",
        reponses,
        index=reponses.index(initial.has_customer_contacts),
        format_func=YES_NO_LABELS.get,
        help="Numéros WhatsApp ou adresses e-mail de clients ayant accepté "
             "d'être contactés par la boutique.",
        key="profil_contacts",
    )

with st.expander("Informations complémentaires (facultatif)"):
    st.caption(
        "Ces textes sont transmis à Google Gemini lors de la génération d'une "
        "campagne. N'y inscrivez aucune donnée personnelle de vos clients."
    )

    description = st.text_area(
        "Description de la boutique",
        value=initial.description or "",
        max_chars=TEXT_LIMITS["description"],
        key="profil_description",
    )

    langue_profil = st.selectbox(
        "Langue préférée",
        LANGUAGES,
        index=LANGUAGES.index(initial.preferred_language),
        format_func=LANGUES.get,
        on_change=changer_langue_profil,
        key="profil_langue",
    )

    aucun_canal = st.checkbox(
        "Je n'utilise aucun canal marketing pour le moment",
        value=initial.available_channels == (),
        key="profil_aucun_canal",
    )
    canaux = st.multiselect(
        "Canaux marketing déjà utilisés",
        CHANNELS,
        default=list(initial.available_channels or ()),
        format_func=CHANNEL_LABELS.get,
        disabled=aucun_canal,
        placeholder="Choisir une ou plusieurs options",
        key="profil_canaux",
    )

    clientele = st.text_area(
        "Clientèle visée",
        value=initial.target_customers or "",
        max_chars=TEXT_LIMITS["target_customers"],
        key="profil_clientele",
    )
    clientele_reelle = st.checkbox(
        "Cette description vient de données réelles sur mes clients",
        value=initial.target_customers_basis == "customer_data",
        key="profil_clientele_reelle",
    )
    if clientele.strip() and not clientele_reelle:
        st.caption("Clientèle visée : hypothèse, non vérifiée.")

if not objectifs_selectionnes:
    st.warning("Sélectionnez au moins un objectif.")
    st.stop()

objectifs = tuple(
    OBJECTIVES[o] for o in objectifs_selectionnes
)

try:
    profil = BusinessProfile(
        business_name=nom_boutique,
        objectives=objectifs,
        objective_weights=importances,
        budget_mad=budget,
        available_minutes=temps,
        city=ville_boutique,
        business_type=type_activite,
        sector=secteur,
        description=description,
        preferred_language=langue_profil,
        # Aucune sélection = non renseigné, sauf si le commerçant le confirme.
        available_channels=() if aucun_canal else (tuple(canaux) or None),
        target_customers=clientele,
        target_customers_basis="customer_data" if clientele_reelle else "assumption",
        has_physical_store=magasin_physique,
        has_customer_contacts=contacts_clients,
    )
except ProfileFieldError as erreur:
    st.error(profile_error_message(erreur))
    st.stop()

poids = {
    objectif: importance / sum(importances.values())
    for objectif, importance in importances.items()
}

st.caption("Importance : " + " · ".join(
    f"{o} {poids[OBJECTIVES[o]]:.0%}" for o in objectifs_selectionnes
))

# Une campagne générée pour d'autres objectifs n'est plus à jour.
if st.session_state.get("poids_analyses", poids) != poids:
    effacer_campagne()
st.session_state["poids_analyses"] = poids

st.caption(
    f"Budget : {profil.budget_mad:g} MAD · "
    f"Temps disponible : {profil.available_minutes} minutes par semaine"
)

informations_manquantes = missing_profile_information(profil)
if informations_manquantes:
    st.caption("Non renseigné : " + ", ".join(informations_manquantes) + ".")

if profil.business_type not in (None, "fashion"):
    st.info(
        "Les produits analysés viennent encore du catalogue de démonstration "
        "(sacs et accessoires). Ils ne correspondent pas à votre activité."
    )

if st.button("Enregistrer le profil", key="bouton_profil"):
    try:
        save_profile(profile_to_dict(profil), DB_PATH)
    except sqlite3.Error:
        st.error("Le profil n'a pas pu être enregistré. Réessayez.")
    else:
        st.session_state["profil_probleme"] = None
        st.success("Profil enregistré.")

st.divider()


# ==================================================
# 1 bis. SÉLECTION DES CANAUX MARKETING
# ==================================================

st.subheader("Sélection intelligente des canaux marketing")

# Calcul déterministe à partir du profil uniquement (ni produits, ni Gemini).
selection_canaux = select_channels(profil)

for note in selection_canaux.notes:
    st.caption(note)

principaux = selection_canaux.by_level("prioritaire") + selection_canaux.by_level("recommande")
a_verifier = selection_canaux.by_level("a_verifier")
autres = selection_canaux.by_level("secondaire") + selection_canaux.by_level("non_adapte")

for canal in principaux:
    afficher_canal(canal)

if a_verifier:
    st.markdown(
        "**Canaux à vérifier avant de les choisir**  \n"
        "Une condition nécessaire n'est pas renseignée dans le profil."
    )
    for canal in a_verifier:
        afficher_canal(canal)

if not principaux:
    st.markdown(
        "Aucun canal n'atteint le niveau recommandé avec ce profil. "
        "Vérifiez le temps disponible et les objectifs."
    )

if autres:
    with st.expander(f"Canaux secondaires ou non adaptés ({len(autres)})"):
        for canal in autres:
            afficher_canal(canal)

st.divider()


# ==================================================
# 2. PRÉDICTIONS ET STRATEGY ENGINE
# ==================================================

st.subheader("Analyse stratégique des produits")

st.caption(
    "Simulation historique Olist : ventes brésiliennes passées (2016-2018) et "
    "projection d'un modèle LightGBM entraîné sur ces données. Ce ne sont ni vos "
    "ventes, ni une prévision pour votre boutique. Le stock, le prix et les "
    "statistiques Instagram viennent en revanche de vos saisies."
)

semaine, commande = st.columns(
    [2, 1],
    vertical_alignment="bottom",
)

with semaine:
    date = st.selectbox(
        "Semaine de simulation Olist",
        ["2018-06-16", "2018-06-23"],
        format_func=lambda d: f"Simulation Olist — semaine du {date_affichee(d)}",
    )

with commande:
    calculer = st.button(
        "Analyser les produits",
        type="primary",
    )


if calculer:
    st.session_state.pop("candidats", None)
    st.session_state.pop("inventory_problems", None)
    st.session_state.pop("prevision", None)
    st.session_state.pop("inventory_data", None)
    st.session_state.pop("inventory_editor", None)
    st.session_state.pop("produits_exclus", None)
    st.session_state.pop("candidats_olist", None)

    effacer_campagne()
    lab_sans_produit = None

    try:
        with st.spinner(
            "LightGBM et Strategy Agent analysent les produits..."
        ):
            resultats = predict_week(date)

            candidats = predictions_to_candidates(
                resultats,
                category=CATEGORIE,
                positive_only=True,
            )

            # Produits du catalogue enregistré sans vente prévue cette semaine :
            # ils ne sont pas classés, mais restent intacts dans SQLite.
            # Affichage seulement : les candidats et les scores ne changent pas.
            sans_prevision = [
                p.product_id for p in predictions_to_candidates(
                    resultats, category=CATEGORIE, positive_only=False)
                if p.predicted_units_7d is None or p.predicted_units_7d <= 0
            ]
            st.session_state["produits_exclus"] = load_inventory(sans_prevision, DB_PATH)

            if not candidats:
                lab_sans_produit = date
                st.warning(
                    "Aucun produit n'a de vente prévue dans la simulation Olist "
                    "pour cette semaine : il n'y a rien à classer. Les produits de "
                    "votre catalogue ne sont ni supprimés ni modifiés."
                )
            else:
                # Appliquer le stock et les métriques déjà enregistrés.
                candidats, problemes = apply_saved_inventory(
                    candidats,
                    load_inventory([p.product_id for p in candidats], DB_PATH),
                )

                st.session_state["candidats"] = candidats
                # Candidats de la simulation avant fusion : le Strategy Lab refait
                # la fusion avec le catalogue enregistré (request_from_snapshot).
                st.session_state["candidats_olist"] = predictions_to_candidates(
                    resultats, category=CATEGORIE, positive_only=True)
                st.session_state["inventory_problems"] = problemes
                # Prix historiques Olist (en réais) : jamais présentés comme des prix MAD.
                st.session_state["prix_historiques"] = {
                    p.product_id: p.price for p in predictions_to_candidates(
                        resultats, category=CATEGORIE, positive_only=True)
                }
                st.session_state["prevision"] = {"date": date}

    except Exception as erreur:
        st.error(f"Erreur pendant l'analyse : {erreur}")
        st.stop()

    if lab_sans_produit is not None:
        # Aucun produit à classer : le diagnostic l'explique quand même.
        st.subheader("Strategy Lab : diagnostic et plan d'action")
        render_strategy_lab(st, prepare_strategy_lab(
            DB_PATH, (), profile=profil, simulation_week=lab_sans_produit,
            historical_prices={},
        ))


prediction = st.session_state.get("prevision")
candidats = st.session_state.get("candidats", [])

if (
    not candidats
    or prediction is None
    or prediction["date"] != date
):
    st.info("Cliquez sur « Analyser les produits » pour commencer.")
    st.stop()

# Recalculé à chaque affichage : le classement suit toujours le profil actuel.
strategie = rank_products(candidats, profil)

for probleme in st.session_state.get("inventory_problems", ()):
    st.warning(f"Données enregistrées ignorées, à corriger : {probleme}")


# ==================================================
# 3. GESTION DU CATALOGUE ET DU STOCK
# ==================================================

st.divider()
st.subheader("Gestion du catalogue et du stock")

st.caption(
    "Renseignez les informations réelles de votre boutique. "
    "Les champs de stock vides restent inconnus. "
    "Les modifications enregistrées sont conservées localement dans SQLite."
)

# Afficher le message de confirmation après le rerun.
if st.session_state.pop("inventory_saved", False):
    st.success("Stock enregistré et classement actualisé.")

# Initialisation du catalogue dans la session.
if "inventory_data" not in st.session_state:
    # Recharger les informations déjà enregistrées dans SQLite.
    saved_inventory = load_inventory(
        [p.product_id for p in candidats],
        DB_PATH,
    )

    inventory_rows = []
    for p in candidats:
        row = {
            "product_id": p.product_id,
            "name": p.name,
            "stock_quantity": None,
            # Jamais le prix Olist (en réais) : vide tant que le commerçant
            # n'a pas saisi un prix en MAD.
            "price": None,
            "category": p.category,
            "instagram_views": None,
            "instagram_likes": None,
            "instagram_comments": None,
            "instagram_shares": None,
        }
        row.update(saved_inventory.get(p.product_id, {}))
        # Les références et catégories viennent toujours du catalogue analysé.
        row["product_id"] = p.product_id
        row["category"] = p.category
        inventory_rows.append(row)

    st.session_state["inventory_data"] = inventory_rows

# Le formulaire garantit que les modifications de la grille
# sont envoyées ensemble au clic sur le bouton Enregistrer.
with st.form("inventory_form", clear_on_submit=False):
    inventory_df = pd.DataFrame(st.session_state["inventory_data"])

    edited_inventory = st.data_editor(
        inventory_df,
        width="stretch",
        hide_index=True,
        disabled=["product_id", "category"],
        column_config={
            "product_id": st.column_config.TextColumn(
                "Référence (Olist)"
            ),
            "name": st.column_config.TextColumn(
                "Nom du produit"
            ),
            "stock_quantity": st.column_config.NumberColumn(
                "Stock réel",
                min_value=0,
                step=1,
                format="%d",
            ),
            "price": st.column_config.NumberColumn(
                "Prix (MAD)",
                help="Prix confirmé par vous, en dirhams. Laissez vide s'il n'est pas connu.",
                min_value=0.0,
                format="%.2f",
            ),
            "category": st.column_config.TextColumn(
                "Catégorie"
            ),
            "instagram_views": st.column_config.NumberColumn(
                "Vues Instagram",
                min_value=0,
                step=1,
                format="%d",
            ),
            "instagram_likes": st.column_config.NumberColumn(
                "J'aime",
                min_value=0,
                step=1,
                format="%d",
            ),
            "instagram_comments": st.column_config.NumberColumn(
                "Commentaires",
                min_value=0,
                step=1,
                format="%d",
            ),
            "instagram_shares": st.column_config.NumberColumn(
                "Partages",
                min_value=0,
                step=1,
                format="%d",
            ),
        },
        key="inventory_editor",
    )

    enregistrer_stock = st.form_submit_button(
        "Enregistrer le stock et actualiser le classement",
        type="primary",
        width="stretch",
    )

if enregistrer_stock:
    try:
        rows = edited_inventory.to_dict("records")

        # Tout valider avant d'écrire dans la base.
        records = parse_inventory_rows(rows)

        # Persister les données avant de recalculer le classement.
        # Elles seront restaurées même après fermeture de Streamlit.
        save_inventory(rows, DB_PATH)

        # Enrichir les produits ; le classement est recalculé après le rerun.
        nouveaux_candidats = apply_inventory(candidats, records)

        # Sauvegarder les nouvelles valeurs dans la session Streamlit.
        st.session_state["candidats"] = nouveaux_candidats
        st.session_state["inventory_data"] = rows
        st.session_state["inventory_saved"] = True
        st.session_state["inventory_problems"] = ()

        # Une campagne générée avant la modification du stock
        # ne doit plus être considérée comme à jour.
        effacer_campagne()

        st.rerun()

    except (ValueError, TypeError, KeyError) as erreur:
        st.error(f"Erreur dans les données du catalogue : {erreur}")


# ==================================================
# 4. CLASSEMENT STRATÉGIQUE
# ==================================================

st.divider()
st.subheader("Classement stratégique")

st.caption(
    "Le score est un indicateur multicritère "
    "et non une probabilité de vente."
)

st.info(
    "Ce classement ne retient que les produits dont la projection simulée Olist est "
    "strictement supérieure à zéro pour la semaine analysée. Un produit de votre "
    "catalogue peut donc ne pas y figurer : il n'est ni supprimé ni modifié, et ses "
    "informations enregistrées sont conservées."
)

st.caption(
    "La tendance récente compare les produits de cette liste entre eux, pendant la "
    "semaine de simulation Olist. Un score élevé, même 100/100, veut dire « meilleure "
    "tendance de la liste » : il ne signifie pas forcément beaucoup de ventes, ni une "
    "forte croissance."
)

produits_exclus = st.session_state.get("produits_exclus") or {}
if produits_exclus:
    lignes = []
    for reference, ligne in produits_exclus.items():
        nom_exclu = (
            nom_commercial(ligne.get("name"), reference)
            or "Produit sans nom commercial"
        )
        stock_exclu = ligne.get("stock_quantity")
        if stock_exclu is None:
            etat_exclu = "stock non renseigné"
        elif stock_exclu == 0:
            etat_exclu = "en rupture"
        else:
            etat_exclu = f"stock : {stock_exclu}"
        lignes.append(f"- {nom_exclu} ({etat_exclu})")
    st.warning(
        "Produits de votre catalogue non classés cette semaine, faute de vente "
        "prévue dans la simulation Olist :\n\n" + "\n".join(lignes) + "\n\n"
        "Ils ne peuvent pas être recommandés pour cette semaine, mais restent "
        "enregistrés et réapparaîtront lors d'une semaine où une vente est prévue."
    )

for rang, produit in enumerate(
    strategie.ranked_products[:5],
    start=1,
):
    with st.container(border=True):

        gauche, droite = st.columns([3, 1])

        with gauche:
            st.markdown(
                f"**#{rang} · {nom_affiche(produit.name, produit.product_id)}**"
            )

        with droite:
            st.metric(
                "Score stratégique",
                f"{produit.total_score:.1f}/100",
            )

        st.progress(
            max(
                0.0,
                min(1.0, produit.total_score / 100),
            )
        )

        st.write(
            "Potentiel de demande (simulation Olist) : indisponible"
            if produit.demand_score is None
            else f"Potentiel de demande (simulation Olist) : {produit.demand_score:.1f}/100"
        )

        st.write(
            f"Tendance récente (données Olist) : {produit.trend_score:.1f}/100"
        )

        # Les deux lignes ci-dessus reprennent déjà ces explications du scoring.
        for raison in produit.reasons:
            if raison.startswith(RAISONS_DEJA_AFFICHEES):
                continue
            st.success(raison)

        for avertissement in produit.warnings:
            st.warning(avertissement)


# ==================================================
# 5. ÉTAT DES DONNÉES
# ==================================================

st.markdown("### État des données")

col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        "Produits analysés",
        len(strategie.ranked_products),
    )

with col2:
    st.metric(
        "Objectifs évaluables",
        len(strategie.evaluable_objectives),
    )

with col3:
    st.metric(
        "Objectifs indisponibles",
        len(strategie.unavailable_objectives),
    )

if strategie.data_gaps:
    for gap in strategie.data_gaps:
        st.warning(gap)

with st.expander(
    "Détails des objectifs et des pondérations"
):
    st.write(
        "Objectifs sélectionnés :",
        strategie.selected_objectives,
    )

    st.write(
        "Objectifs évaluables :",
        strategie.evaluable_objectives,
    )

    st.write(
        "Objectifs indisponibles :",
        strategie.unavailable_objectives,
    )

    st.json(strategie.objective_weights_used)


# ==================================================
# STRATEGY LAB : DIAGNOSTIC ET PLAN D'ACTION
# ==================================================
# Pipeline déterministe : BusinessSnapshot → StrategyRequest → run_strategy().
# Aucun appel Gemini ; la campagne ci-dessous reste inchangée.

st.divider()
st.subheader("Strategy Lab : diagnostic et plan d'action")

lab_resultat = prepare_strategy_lab(
    DB_PATH,
    st.session_state.get("candidats_olist", candidats),
    profile=profil,
    simulation_week=prediction["date"],
    historical_prices=st.session_state.get("prix_historiques", {}),
    displayed_candidates=candidats,
)
render_strategy_lab(st, lab_resultat)

run_lab = lab_resultat.run
explications = None
if run_lab is not None and run_lab.presented_product_id is not None:
    id_rapport = run_lab.report().report_id
    if st.button("Expliquer la stratégie avec l'IA", key="bouton_insights"):
        with st.spinner("L'IA rédige les explications du diagnostic..."):
            st.session_state["insights"] = expliquer_strategie(run_lab)
    explications = st.session_state.get("insights")
    # Des explications ne valent que pour le diagnostic exact qu'elles expliquent.
    if explications is not None and explications.report_id != id_rapport:
        explications = None
    if explications is not None:
        render_insights(st, explications)


# ==================================================
# 6. PRODUIT RECOMMANDÉ
# ==================================================

st.divider()
st.subheader("Produit recommandé")

meilleur = strategie.recommended_product

if meilleur is None:
    st.error(
        "Aucun produit à promouvoir : tous les produits analysés sont en "
        "rupture. Réapprovisionnez ou mettez le stock à jour. Le produit "
        "ci-dessous sert uniquement au suivi des demandes existantes."
    )
    meilleur = strategie.ranked_products[0]

candidat_recommande = next(
    p for p in candidats
    if p.product_id == meilleur.product_id
)

st.markdown(f"**{nom_affiche(meilleur.name, meilleur.product_id)}**")

semaine_simulee = date_affichee(prediction["date"])

historique, prevision_col, score_col = st.columns(3)

with historique:
    st.metric(
        f"Unités commandées dans les données Olist · 7 jours avant le {semaine_simulee}",
        int(candidat_recommande.units_sold_7d),
    )

with prevision_col:
    st.metric(
        f"Projection simulée sur les données Olist · 7 jours après le {semaine_simulee}",
        f"{candidat_recommande.predicted_units_7d:.2f}",
    )

with score_col:
    st.metric(
        "Score stratégique",
        f"{meilleur.total_score:.1f}/100",
    )

# Le score et sa fiabilité sont distincts : un score sur données incomplètes
# n'est pas présenté comme aussi sûr qu'un score sur données complètes.
fiabilite = confidence_level(meilleur.data_coverage)
(st.caption if fiabilite == "high" else st.warning)(
    confidence_line(fiabilite, meilleur.data_coverage)
)

st.caption(
    "Les deux premières valeurs proviennent de la simulation historique Olist "
    "(ventes brésiliennes de 2018) : elles ne décrivent pas les ventes de votre boutique."
)

with st.expander("Détails techniques"):
    st.caption(f"Référence du produit dans les données Olist : {meilleur.product_id}")


# ==================================================
# 7. CAMPAGNE INSTAGRAM AVEC GEMINI
# ==================================================

st.divider()
st.subheader("Campagne Instagram")

st.caption(
    f"Campagne organique · {BUDGET_CAMPAGNE} MAD · "
    f"{profil.available_minutes} minutes maximum"
)
st.caption(
    "Ce planning concerne uniquement Instagram : il ne contient ni e-mail, ni action "
    "physique en magasin. Les autres canaux recommandés plus haut ne sont pas "
    "encore intégrés à la campagne."
)

choix_langue, commande = st.columns(
    [2, 1],
    vertical_alignment="bottom",
)

with choix_langue:
    langue = st.selectbox(
        "Langue de la campagne",
        list(LANGUES.values()),
        index=LANGUAGES.index(profil.preferred_language),
        key="campagne_langue",
        on_change=effacer_campagne,
    )

en_darija = langue == DARIJA

campagne_guidee = st.checkbox(
    "Guider la campagne avec le diagnostic du Strategy Agent (nouveau)",
    key="campagne_guidee",
    on_change=effacer_campagne,
    help="Ajoute le concept, le message clé et l'angle de contenu, tous vérifiés.",
)
# Diagnostic utilisé par la campagne guidée, dans la langue choisie ici.
run_campagne = None
if campagne_guidee and run_lab is not None:
    from dataclasses import replace as _remplacer
    run_campagne = run_strategy(_remplacer(run_lab.request, language="ary" if en_darija else "fr"))

contexte = construire_contexte(
    strategie,
    meilleur,
    candidat_recommande,
)

# Identifie les informations utilisées pour générer la campagne.
contexte_profil = profile_context(profil)
prix_mad = prix_confirme_mad(
    candidat_recommande.price,
    st.session_state.get("prix_historiques", {}).get(
        candidat_recommande.product_id, candidat_recommande.price),
)
# La référence du produit distingue deux produits sans nom ; elle n'est pas
# transmise à Gemini.
empreinte = (
    date, candidat_recommande.product_id, langue, contexte, contexte_profil,
    profil.available_minutes, prix_mad,
    profil.has_physical_store, profil.has_customer_contacts,
)
if campagne_guidee:
    empreinte += ("guidee", run_campagne.report().report_id if run_campagne else None)
campagne_a_jour = (
    "campagne" in st.session_state
    and st.session_state.get("campagne_empreinte") == empreinte
)

# Le bouton est désactivé pendant la génération : un double clic
# ne peut pas lancer une seconde campagne.
generer = st.session_state.pop("campagne_demandee", False)

temps_disponible = profil.available_minutes > 0
if not temps_disponible:
    generer = False
    st.warning(
        "Indiquez un temps disponible supérieur à 0 minute dans le profil "
        "pour générer une campagne."
    )

with commande:
    st.button(
        "Régénérer la campagne" if campagne_a_jour else "Générer la campagne",
        type="primary",
        key="bouton_campagne",
        on_click=demander_campagne,
        disabled=generer or not temps_disponible,
    )


if generer:
    st.session_state.pop("campagne_erreur", None)
    message_erreur = None

    load_dotenv(ROOT / ".env")

    cle = os.getenv(
        "GEMINI_API_KEY",
        "",
    ).strip()

    if not cle:
        message_erreur = "Ajoute GEMINI_API_KEY dans le fichier .env."

    elif campagne_guidee:
        # J7 : campagne guidée par le diagnostic, sans repli silencieux sur l'ancienne
        # génération en cas d'échec.
        if run_campagne is None or run_campagne.presented_product_id != candidat_recommande.product_id:
            message_erreur = (
                "Le diagnostic du Strategy Agent ne correspond pas au produit affiché. "
                "Enregistrez le profil et le catalogue, puis relancez l'analyse."
            )
        else:
            utilisables = (explications.insights if explications is not None
                           and explications.report_id == run_campagne.report().report_id
                           else None)
            try:
                with st.spinner("Gemini prépare une campagne guidée par la stratégie..."):
                    with genai.Client(api_key=cle) as client:
                        resultat = generate_strategy_campaign(
                            run_campagne, client, insights=utilisables)
            except Exception as erreur:
                message_erreur = message_erreur_gemini(erreur)
            else:
                if resultat.status == "generated":
                    st.session_state["campagne"] = display_campaign(resultat)
                    st.session_state["campagne_strategique"] = resultat
                    st.session_state["campagne_empreinte"] = empreinte
                    st.session_state["campagne_temps_max"] = profil.available_minutes
                else:
                    message_erreur = failure_message(resultat)

    else:
        langue_gemini = (
            "darija marocaine naturelle, en alphabet arabe"
            if en_darija
            else "français"
        )

        try:
            with st.spinner(
                "Gemini prépare votre stratégie et campagne..."
            ):
                with genai.Client(api_key=cle) as client:
                    nouvelle_campagne = generer_campagne(
                        client,
                        date,
                        int(candidat_recommande.units_sold_7d),
                        candidat_recommande.predicted_units_7d,
                        budget=BUDGET_CAMPAGNE,
                        temps_max=profil.available_minutes,
                        langue=langue_gemini,
                        contexte_strategique=contexte,
                        ville_boutique=profil.city,
                        stock_reel=candidat_recommande.stock_quantity,
                        nom_produit=nom_commercial(
                            candidat_recommande.name, candidat_recommande.product_id),
                        profil_boutique=contexte_profil,
                        magasin_physique=profil.has_physical_store,
                        contacts_clients=profil.has_customer_contacts,
                        prix_mad=prix_mad,
                    )

            # Une seule campagne est conservée, et seulement si elle est valide.
            st.session_state["campagne"] = nouvelle_campagne
            st.session_state["campagne_empreinte"] = empreinte
            st.session_state["campagne_temps_max"] = profil.available_minutes

        except Exception as erreur:
            message_erreur = message_erreur_gemini(erreur)

    if message_erreur:
        st.session_state["campagne_erreur"] = message_erreur

    # Réactive le bouton et affiche le résultat.
    st.rerun()

erreur_generation = st.session_state.get("campagne_erreur")
if erreur_generation:
    st.error(erreur_generation)


# ==================================================
# 8. AFFICHAGE DE LA CAMPAGNE
# ==================================================

generation = st.session_state.get("campagne")

if generation is None:
    st.info(
        "Générez une campagne pour afficher le calendrier Instagram."
    )
    st.stop()

campagne, minutes, cout = generation

campagne_strategique = st.session_state.get("campagne_strategique")
if campagne_strategique is not None:
    render_strategy_campaign(st, campagne_strategique)

if erreur_generation:
    st.warning(
        "Campagne précédente : la nouvelle génération a échoué. "
        "Le contenu ci-dessous n'a pas été mis à jour."
    )
elif not campagne_a_jour:
    st.warning(
        "Campagne précédente : les informations ont changé depuis sa création. "
        "Générez une nouvelle campagne pour la mettre à jour."
    )


# ==================================================
# 9. ÉTAT DU STOCK POUR LA CAMPAGNE
# ==================================================

# Le statut de la campagne est désormais déterminé automatiquement
# à partir du stock réellement enregistré dans le catalogue.
stock_reel = candidat_recommande.stock_quantity

if stock_reel is None:
    stock = "Inconnu"
elif stock_reel <= 0:
    stock = "En rupture"
else:
    stock = "Positif"

en_rupture = stock == "En rupture"

st.markdown(
    "### Disponibilité réelle du produit recommandé"
    if meilleur.eligible_for_promotion
    else "### Disponibilité réelle du produit suivi"
)

if stock == "Inconnu":
    st.warning(
        "Stock non renseigné : vérifiez physiquement la disponibilité "
        "avant toute publication."
    )
elif stock == "En rupture":
    st.error(
        "Produit en rupture de stock : la promotion est suspendue."
    )
else:
    st.success(f"Stock disponible : {int(stock_reel)} unité(s).")

if en_rupture:
    statut = (
        "وقفنا الترويج. غادي نتابعو الميساجات اللي وصلات."
        if en_darija
        else "Promotion suspendue · suivi des demandes existantes."
    )

    with st.container(border=True):
        afficher_texte(statut, en_darija)

else:
    st.caption(
        f"Plan généré · {minutes}/{st.session_state['campagne_temps_max']} min · {cout} MAD"
    )


# ==================================================
# 10. SUIVI DES DM
# ==================================================

bilan_dm = (
    "حسبي غير مرة وحدة كل حساب صيفط INFO فالخاص هاد السيمانة."
    if en_darija
    else "Compter une seule fois chaque compte qui envoie INFO en DM "
         "pendant les sept jours de campagne."
)

bilan_rupture = (
    "حسبي غير مرة وحدة كل حساب سول على هاد الأكسسوار فالخاص "
    "فالفترة اللي كان فيها سالا من الستوك."
    if en_darija
    else "Compter une seule fois chaque compte qui demande des informations "
         "sur cet accessoire pendant la rupture."
)


# ==================================================
# 11. CALENDRIER ET BROUILLONS
# ==================================================

if en_rupture:
    onglet_calendrier, onglet_suivi = st.tabs(
        ["Calendrier", "Suivi des DM"]
    )

else:
    onglet_calendrier, onglet_brouillons, onglet_suivi = st.tabs(
        [
            "Calendrier",
            "Brouillons Instagram",
            "Suivi des DM",
        ]
    )


with onglet_calendrier:

    for jour in campagne.plan:

        with st.container(border=True):

            if en_rupture:

                titre = (
                    f"النهار {jour.jour}"
                    if en_darija
                    else f"Jour {jour.jour}"
                )

                afficher_texte(titre, en_darija)

                if jour.jour == 1:
                    action = (
                        "تأكدي باللي الأكسسوار سالا من الستوك "
                        "ووقفي الترويج ديالو."
                        if en_darija
                        else "Confirmer la rupture et suspendre la promotion."
                    )

                elif jour.jour == 7:
                    action = bilan_rupture

                else:
                    action = (
                        "جاوبي على الميساجات اللي وصلوك فالخاص، "
                        "بلا ما تقترحي الحجز."
                        if en_darija
                        else "Répondre aux DM existants, "
                             "sans proposer de réservation."
                    )

                afficher_texte(action, en_darija)
                continue

            est_publication = jour.format in (
                "reel",
                "story",
            )

            titre = (
                f"Jour {jour.jour} · {jour.minutes} min"
            )

            # Le jour 7 est toujours le bilan des DM (vérifié à la génération).
            if jour.jour == 7:
                titre += " · Bilan des DM"

            if est_publication:
                titre += f" · {jour.format.title()}"

            st.markdown(f"**{titre}**")

            if est_publication:

                if en_darija:
                    rappel = (
                        "هاد النص مسودة. تأكدي من الستوك نهار النشر."
                        if stock != "Positif"
                        else "تأكدي من الستوك نهار النشر."
                    )
                else:
                    rappel = (
                        "Brouillon · vérifier le stock le jour de la publication."
                        if stock != "Positif"
                        else "Confirmer le stock le jour de la publication."
                    )

                afficher_texte(rappel, en_darija)

            action = (
                bilan_dm
                if jour.jour == 7
                else jour.action
            )

            afficher_texte(action, en_darija)


# ==================================================
# 12. BROUILLONS INSTAGRAM
# ==================================================

if not en_rupture:

    with onglet_brouillons:

        reel, story = st.columns(2)

        with reel.container(border=True):
            st.markdown("**Légende du Reel**")
            afficher_texte(
                campagne.legende_reel,
                en_darija,
            )

        with story.container(border=True):
            st.markdown("**Texte de la Story**")
            afficher_texte(
                campagne.texte_story,
                en_darija,
            )


# ==================================================
# 13. SUIVI DES DM
# ==================================================

with onglet_suivi:

    with st.container(border=True):

        st.markdown(
            "**متابعة الميساجات فالخاص**"
            if en_darija
            else "**Indicateur de campagne**"
        )

        afficher_texte(
            bilan_rupture if en_rupture else bilan_dm,
            en_darija,
        )
