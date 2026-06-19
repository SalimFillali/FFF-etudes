"""
Modele predictif - Equipe de France
====================================

Objectif : estimer la probabilite de victoire / nul / defaite d'un futur
match des Bleus a partir de 4 indices :
    - l'adversaire
    - le type de competition
    - le lieu du match (domicile / exterieur)
    - la periode historique (utilisee pour calibrer le modele sur le
      niveau actuel de l'equipe ; toujours "2010+" pour un match futur)

Ce sont les indices presentes sur la slide "Peut-on predire le resultat
d'un futur match ?" du deck. La periode n'est pas un champ que
l'utilisateur choisit dans la demo : elle sert uniquement a l'entrainement,
pour que le modele ne melange pas le niveau de jeu d'aujourd'hui avec
celui d'epoques tres differentes (ex. avant 1950 : 33% de victoires,
depuis 2010 : 60%).

Usage rapide (en bas du fichier) :
    predict_match("Italie")
    predict_match("Angleterre", competition="Qualification Euro", lieu="Exterieur")

Pre-requis :
    pip install pandas scikit-learn openpyxl joblib
"""

import re
import pandas as pd
from pathlib import Path
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score
import joblib

# ---------------------------------------------------------------------
# 1. Chargement des donnees
# ---------------------------------------------------------------------
DATA_PATH = Path(__file__).parent / "df_matches_enrichi_v5.xlsx"
MODEL_PATH = Path(__file__).parent / "modele_fff.joblib"

df = pd.read_excel(DATA_PATH)

# ---------------------------------------------------------------------
# 2. Construction des variables (adversaire / competition / lieu / periode)
# ---------------------------------------------------------------------

def categorize_competition(x6: str) -> str:
    """Regroupe le libelle brut de la competition (colonne X6) en
    grandes categories utilisees dans l'analyse."""
    s = str(x6).replace("\n", " ")
    if re.search(r"Qualifications pour la\s*Coupe du monde", s):
        return "Qualification Coupe du Monde"
    if re.search(r"Qualifications pour l.Euro", s):
        return "Qualification Euro"
    if re.search(r"Ligue des Nations", s):
        return "Ligue des Nations"
    if re.search(r"Coupe du monde \d{4}", s):
        return "Phase finale Coupe du Monde"
    if re.search(r"Euro \d{4}", s):
        return "Phase finale Euro"
    return "Match amical"


def categorize_lieu(x4: str) -> str:
    """Determine si la France jouait a domicile ou a l'exterieur a
    partir de la colonne X4 (ex: 'France - Italie' / 'Italie - France')."""
    premiere_equipe = str(x4).split(" - ")[0].strip()
    return "Domicile" if premiere_equipe == "France" else "Exterieur"


def categoriser_periode(year: int) -> str:
    """Regroupe les annees en grandes periodes historiques, pour que le
    modele distingue le niveau de jeu actuel des epoques passees."""
    if year < 1950:
        return "Avant 1950"
    elif year < 1980:
        return "1950-1979"
    elif year < 2000:
        return "1980-1999"
    elif year < 2010:
        return "2000-2009"
    else:
        return "2010+"


df["competition"] = df["X6"].apply(categorize_competition)
df["lieu"] = df["X4"].apply(categorize_lieu)
df["periode"] = df["year"].apply(categoriser_periode)

FEATURES = ["adversaire", "competition", "lieu", "periode"]
TARGET = "outcome"  # valeurs : 'win' / 'draw' / 'loss'

data = df[FEATURES + [TARGET]].dropna()

LABELS_FR = {"win": "Victoire", "draw": "Nul", "loss": "Defaite"}

# ---------------------------------------------------------------------
# 3. Entrainement du modele
# ---------------------------------------------------------------------
X = data[FEATURES]
y = data[TARGET]

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

preprocess = ColumnTransformer(
    transformers=[
        ("cat", OneHotEncoder(handle_unknown="ignore"), FEATURES),
    ]
)

model = Pipeline(steps=[
    ("preprocess", preprocess),
    ("classifier", RandomForestClassifier(
        n_estimators=300,
        max_depth=8,
        min_samples_leaf=3,
        random_state=42,
    )),
])

model.fit(X_train, y_train)

# Petite verification de la qualite du modele (a usage interne uniquement)
y_pred = model.predict(X_test)
print(f"Accuracy sur le jeu de test : {accuracy_score(y_test, y_pred):.1%}")

# On reentraine ensuite sur l'integralite des donnees pour la prediction finale
model.fit(X, y)
joblib.dump(model, MODEL_PATH)


# ---------------------------------------------------------------------
# 4. Fonction de prediction
# ---------------------------------------------------------------------
def predict_match(
    adversaire: str,
    competition: str = "Match amical",
    lieu: str = "Exterieur",
    periode: str = "2010+",
) -> dict:
    """
    Retourne la probabilite de Victoire / Nul / Defaite pour un match
    donne.

    Parametres
    ----------
    adversaire : str
        Nom de l'equipe adverse, ex: "Italie", "Angleterre", "Bresil"...
    competition : str
        Une des valeurs suivantes :
        "Match amical", "Qualification Coupe du Monde", "Qualification Euro",
        "Phase finale Coupe du Monde", "Phase finale Euro", "Ligue des Nations"
        (valeur par defaut : "Match amical")
    lieu : str
        "Domicile" ou "Exterieur" (valeur par defaut : "Exterieur")
    periode : str
        Periode historique de reference pour calibrer le modele. Pour un
        match futur, on laisse toujours la valeur par defaut "2010+".

    Exemple
    -------
    >>> predict_match("Italie")
    {'Victoire': 0.47, 'Nul': 0.22, 'Defaite': 0.31}
    """
    entree = pd.DataFrame([{
        "adversaire": adversaire,
        "competition": competition,
        "lieu": lieu,
        "periode": periode,
    }])

    probas = model.predict_proba(entree)[0]
    classes = model.named_steps["classifier"].classes_

    resultat = {LABELS_FR[c]: round(p, 3) for c, p in zip(classes, probas)}
    # Tri Victoire / Nul / Defaite pour un affichage coherent
    ordre = ["Victoire", "Nul", "Defaite"]
    resultat = {k: resultat.get(k, 0.0) for k in ordre}
    return resultat


def afficher_prediction(
    adversaire: str,
    competition: str = "Match amical",
    lieu: str = "Exterieur",
    periode: str = "2010+",
) -> None:
    res = predict_match(adversaire, competition, lieu, periode)
    print(f"\nFrance vs {adversaire} | {competition} | {lieu} | {periode}")
    for issue, p in res.items():
        print(f"   {issue:<10} {p:.1%}")


# ---------------------------------------------------------------------
# 5. Exemples d'utilisation
# ---------------------------------------------------------------------
if __name__ == "__main__":
    afficher_prediction("Italie")
    afficher_prediction("Angleterre", competition="Qualification Euro", lieu="Exterieur")
    afficher_prediction("Bresil", competition="Match amical", lieu="Domicile")
    afficher_prediction("Allemagne", competition="Phase finale Coupe du Monde", lieu="Exterieur")
