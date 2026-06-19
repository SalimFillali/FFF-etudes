"""
Scraper de compositions de l'Equipe de France depuis eu-football.info
A executer en local (connexion internet necessaire).
Etape 1 : recupere la liste des matchs (par annee) pour l'equipe id=73 (France)
Etape 2 : pour chaque match, recupere la composition detaillee
Etape 3 : fusionne le tout avec df_matches.csv (ajoute la composition aux matchs
          existants, et ajoute les matchs manquants entre 2018 et la date limite)
"""
import re
import time
import csv
from datetime import datetime
import requests
from bs4 import BeautifulSoup

BASE = "https://eu-football.info"
TEAM_ID = 73  # France
YEAR_START = 1950
YEAR_END = 2025
MAX_DATE = "2025-08-31"   # on n'integre rien apres cette date
DELAY = 5.0               # secondes entre chaque requete, pour ne pas surcharger le site
REWARMUP_EVERY = 40       # on relance une nouvelle session toutes les N requetes
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Le site exige une session active (cookie PHPSESSID + Referer) pour repondre
# aux pages filtrees par annee (sinon il renvoie une reponse vide). On reutilise
# donc une session pour toutes les requetes au lieu de requests.get() brut.
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

def warmup_session():
    """Premiere visite sur la page d'accueil pour obtenir un cookie de session
    valide avant d'attaquer les pages filtrees."""
    SESSION.get(f"{BASE}/", timeout=20)

MATCHES_CSV = "df_matches.csv"
COMPOSITIONS_CSV = "compositions_eu_football.csv"
MERGED_CSV = "df_matches_enrichi.csv"

MONTHS = {
    "January":1,"February":2,"March":3,"April":4,"May":5,"June":6,
    "July":7,"August":8,"September":9,"October":10,"November":11,"December":12
}

FR_MONTHS = ["janvier","février","mars","avril","mai","juin",
             "juillet","août","septembre","octobre","novembre","décembre"]

# Traduction des noms d'adversaires (anglais -> francais), a completer si besoin
EN_TO_FR = {
    "Senegal":"Sénégal","Northern Ireland":"Irlande du Nord","Republic of Ireland":"Irlande",
    "Netherlands":"Pays-Bas","Germany":"Allemagne","Spain":"Espagne","England":"Angleterre",
    "Scotland":"Écosse","Wales":"Pays de Galles","Belgium":"Belgique","Italy":"Italie",
    "Switzerland":"Suisse","Portugal":"Portugal","Sweden":"Suède","Norway":"Norvège",
    "Denmark":"Danemark","Finland":"Finlande","Iceland":"Islande","Poland":"Pologne",
    "Romania":"Roumanie","Hungary":"Hongrie","Austria":"Autriche","Croatia":"Croatie",
    "Serbia/Yugoslavia":"Yougoslavie","Bulgaria":"Bulgarie","Greece":"Grèce","Turkey":"Turquie",
    "Ukraine":"Ukraine","Russia/Soviet Union":"URSS","Luxembourg":"Luxembourg","Cyprus":"Chypre",
    "Faroe Islands":"Îles Féroé","Armenia":"Arménie","Argentina":"Argentine","Uruguay":"Uruguay",
    "Brazil":"Brésil","East Germany":"RDA",
}

def fetch(url, retries=4):
    """Recupere une page. Le site renvoie parfois une reponse vide quand la
    session est expiree OU quand il decide de freiner un scraping trop
    rapide. Dans les deux cas on reauthentifie et on retente, avec une pause
    qui augmente a chaque tentative pour laisser le site se calmer."""
    for attempt in range(retries):
        r = SESSION.get(url, headers={"Referer": f"{BASE}/"}, timeout=20)
        r.raise_for_status()
        if r.text:
            return r.text
        if attempt < retries - 1:
            wait = DELAY * (attempt + 2)
            print(f"    [reponse vide, tentative {attempt + 1}/{retries}, pause {wait:.1f}s avant reauthentification]")
            time.sleep(wait)
            warmup_session()
    return ""  # abandon apres plusieurs tentatives : le match sera signale comme tel

def get_match_ids_for_year(year):
    url = f"{BASE}/_matches.php?id={TEAM_ID}&year={year}"
    try:
        html = fetch(url)
    except Exception as e:
        print(f"  [annee {year}] erreur de connexion : {e}")
        return set()
    return set(re.findall(r"_match\.php\?id=(\d+)", html))

def parse_date(text):
    # ex: "Tuesday, 16 June 2026, 15:00 (UTC-4:00)"
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text)
    if not m:
        return None
    day, month_name, year = m.groups()
    month = MONTHS.get(month_name)
    if not month:
        return None
    return f"{int(year):04d}-{month:02d}-{int(day):02d}"

def parse_meta(soup):
    meta = {}
    for row in soup.select("div.dtrm"):
        cells = row.find_all("div", recursive=False)
        if len(cells) >= 2:
            label = cells[0].get_text(strip=True).rstrip(":")
            value = cells[1].get_text(" ", strip=True)
            meta[label] = value
    return meta

def parse_lineup(soup):
    heading = None
    for div in soup.find_all("div", class_="t"):
        txt = div.get_text()
        if "national team" in txt and "line-up" in txt:
            heading = div
            break
    if heading is None:
        return None, []
    manager = None
    manager_div = heading.find_next_sibling("div")
    if manager_div and "Managed by" in manager_div.get_text():
        a = manager_div.find("a")
        if a:
            manager = a.get_text(strip=True)
    kn = heading.find_next("div", class_="kn")
    if kn is None:
        return manager, []
    players = []
    for row in kn.select("div.kr"):
        if row.find("div", class_="kh"):
            continue  # ligne d'en-tete
        cells = row.find_all("div", recursive=False)
        if len(cells) < 4:
            continue
        name_cell, caps_cell, age_cell, club_cell = cells[0], cells[1], cells[2], cells[3]
        name_html = str(name_cell)
        link = name_cell.find("a")
        name = link.get_text(strip=True) if link else name_cell.get_text(strip=True)
        captain = "captain.gif" in name_html
        out_m = re.search(r"out\.gif'/>\s*(\d+\+?\d*)'", name_html)
        in_m = re.search(r"in\.gif'/>\s*(\d+\+?\d*)'", name_html)
        players.append({
            "player": name,
            "captain": captain,
            "sub_in_min": in_m.group(1) if in_m else "",
            "sub_out_min": out_m.group(1) if out_m else "",
            "caps": caps_cell.get_text(strip=True),
            "age": age_cell.get_text(strip=True),
            "club": club_cell.get_text(strip=True),
        })
    return manager, players

def parse_match(match_id):
    url = f"{BASE}/_match.php?id={match_id}"
    html = fetch(url)
    soup = BeautifulSoup(html, "html.parser")
    meta = parse_meta(soup)
    date_iso = parse_date(meta.get("Date, kick-off time", ""))
    score_line = meta.get("National teams, score", "")
    competition = meta.get("Competition", "")
    manager, players = parse_lineup(soup)
    titulaires = [p["player"] for p in players if not p["sub_in_min"]]
    remplacants = [f"{p['player']} ({p['sub_in_min']}')" for p in players if p["sub_in_min"]]
    capitaine = next((p["player"] for p in players if p["captain"]), "")
    caps_vals = [int(p["caps"]) for p in players if p["caps"].isdigit()]
    age_vals = [int(p["age"]) for p in players if p["age"].isdigit()]
    return {
        "match_id": match_id,
        "date": date_iso,
        "score_line": score_line,
        "competition": competition,
        "selectionneur": manager or "",
        "capitaine": capitaine,
        "titulaires": " | ".join(titulaires),
        "remplacants_entres": " | ".join(remplacants),
        "age_moyen_compo": round(sum(age_vals)/len(age_vals), 1) if age_vals else "",
        "caps_moyen_compo": round(sum(caps_vals)/len(caps_vals), 1) if caps_vals else "",
    }

def format_fr_date(date_iso):
    # "1904-05-01" -> "1er mai 1904"
    y, m, d = date_iso.split("-")
    d, m = int(d), int(m)
    day_str = "1er" if d == 1 else str(d)
    return f"{day_str} {FR_MONTHS[m - 1]} {y}"

def parse_score_line(score_line):
    """
    Essaie d'extraire (equipe1, equipe2, score1, score2) depuis le texte brut
    du site, qui peut se presenter sous plusieurs formes selon les pages.
    Renvoie None si le format n'est pas reconnu (a corriger a la main).
    """
    s = (score_line or "").strip()
    if not s:
        return None
    # Forme "Equipe1 - Equipe2 3-1" ou "Equipe1 - Equipe2, 3:1"
    m = re.match(r"^(.+?)\s*-\s*(.+?),?\s+(\d+)\s*[:\-]\s*(\d+)\s*$", s)
    if m:
        t1, t2, s1, s2 = m.groups()
        return t1.strip(), t2.strip(), int(s1), int(s2)
    # Forme "Equipe1 3 - 1 Equipe2"
    m = re.match(r"^(.+?)\s+(\d+)\s*-\s*(\d+)\s+(.+?)$", s)
    if m:
        t1, s1, s2, t2 = m.groups()
        return t1.strip(), t2.strip(), int(s1), int(s2)
    return None

def to_france_perspective(t1, t2, s1, s2):
    """Renvoie (adversaire, score_france, score_adversaire) ou None si on ne
    reconnait pas 'France' dans l'un des deux noms d'equipe."""
    if t1.strip().lower() == "france":
        return t2, s1, s2
    if t2.strip().lower() == "france":
        return t1, s2, s1
    return None

def merge_with_df_matches(matches_path=MATCHES_CSV, compositions_path=COMPOSITIONS_CSV,
                           output_path=MERGED_CSV):
    """
    Etape 3 : fusionne compositions_eu_football.csv avec df_matches.csv.
    - Ajoute les colonnes de composition aux matchs deja presents (jointure sur 'date').
    - Ajoute les matchs posterieurs au dernier match du dataset, jusqu'a MAX_DATE,
      en reconstruisant les colonnes manquantes a partir des donnees scrapees.
    N'ecrit jamais dans df_matches.csv : le resultat va dans un nouveau fichier
    (MERGED_CSV) a relire avant de remplacer l'original.
    """
    print(f"\nEtape 3 : fusion avec {matches_path}...")
    try:
        with open(matches_path, encoding="utf-8") as f:
            matches = list(csv.DictReader(f))
    except FileNotFoundError:
        print(f"  {matches_path} introuvable, fusion ignoree.")
        return
    with open(compositions_path, encoding="utf-8") as f:
        compositions = list(csv.DictReader(f))

    comp_cols = ["match_id", "selectionneur", "capitaine", "titulaires",
                 "remplacants_entres", "age_moyen_compo", "caps_moyen_compo", "score_line"]
    comp_by_date = {c["date"]: c for c in compositions if c.get("date")}

    existing_dates = {m["date"] for m in matches if m.get("date")}
    last_existing_date = max(existing_dates) if existing_dates else "0000-00-00"

    matched = 0
    for m in matches:
        c = comp_by_date.get(m.get("date"))
        for col in comp_cols:
            m[col] = c.get(col, "") if c else ""
        if c:
            matched += 1

    added, skipped = 0, []
    for date, c in comp_by_date.items():
        if date in existing_dates:
            continue
        if not (date > last_existing_date and date <= MAX_DATE):
            continue
        parsed = parse_score_line(c.get("score_line", ""))
        persp = to_france_perspective(*parsed) if parsed else None
        if not parsed or not persp:
            skipped.append((date, c.get("score_line", "")))
            continue
        t1, t2, s1, s2 = parsed
        adversaire_en, score_france, score_adversaire = persp
        adversaire = EN_TO_FR.get(adversaire_en, adversaire_en)
        outcome = ("win" if score_france > score_adversaire
                   else "draw" if score_france == score_adversaire else "loss")
        t1_fr = "France" if t1.strip().lower() == "france" else EN_TO_FR.get(t1.strip(), t1.strip())
        t2_fr = "France" if t2.strip().lower() == "france" else EN_TO_FR.get(t2.strip(), t2.strip())
        new_row = {
            "X2": format_fr_date(date), "X4": f"{t1_fr} - {t2_fr}", "X5": f"{s1}-{s2}",
            "X6": c.get("competition", ""), "adversaire": adversaire,
            "score_france": score_france, "score_adversaire": score_adversaire,
            "penalty_france": "NA", "penalty_adversaire": "NA",
            "date": date, "year": date[:4], "outcome": outcome, "no": "",
        }
        for col in comp_cols:
            new_row[col] = c.get(col, "")
        matches.append(new_row)
        added += 1

    # tri chronologique et renumerotation de "no" par annee (comme dans le fichier d'origine)
    matches.sort(key=lambda r: r.get("date") or "")
    year_counter = {}
    for r in matches:
        y = r.get("year") or (r.get("date", "")[:4])
        year_counter[y] = year_counter.get(y, 0) + 1
        r["no"] = year_counter[y]
        r["year"] = y

    fieldnames = ["X2", "X4", "X5", "X6", "adversaire", "score_france", "score_adversaire",
                  "penalty_france", "penalty_adversaire", "date", "year", "outcome", "no"] + comp_cols
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in matches:
            writer.writerow({k: r.get(k, "") for k in fieldnames})

    print(f"  Matchs existants enrichis avec une composition : {matched}/{len(existing_dates)}")
    print(f"  Nouveaux matchs ajoutes ({last_existing_date} -> {MAX_DATE}) : {added}")
    if skipped:
        print(f"  Matchs ignores car le score n'a pas pu etre lu automatiquement ({len(skipped)}) :")
        for date, raw in skipped[:20]:
            print(f"    - {date} : {raw!r}")
        print("  A corriger a la main dans le fichier de sortie si besoin.")
    print(f"  Fichier genere : {output_path}")

def load_existing_compositions():
    """Permet de reprendre un scraping interrompu : on relit les matchs deja
    enregistres dans COMPOSITIONS_CSV pour ne pas les redemander au site."""
    try:
        with open(COMPOSITIONS_CSV, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        return rows, {r["match_id"] for r in rows}
    except FileNotFoundError:
        return [], set()

def main():
    print("Initialisation de la session...")
    warmup_session()

    print("Etape 1 : collecte des identifiants de match par annee...")
    all_ids = set()
    for year in range(YEAR_START, YEAR_END + 1):
        ids = get_match_ids_for_year(year)
        print(f"  {year} : {len(ids)} matchs trouves")
        all_ids |= ids
        time.sleep(DELAY)

    print(f"\nTotal de matchs uniques a recuperer : {len(all_ids)}")

    existing_rows, existing_ids = load_existing_compositions()
    ids_to_fetch = sorted(all_ids - existing_ids, key=int)
    if existing_ids:
        print(f"Reprise detectee : {len(existing_ids)} matchs deja recuperes dans {COMPOSITIONS_CSV}, on continue avec les manquants.")
    print(f"Etape 2 : recuperation des compositions pour {len(ids_to_fetch)} matchs restants (ca va prendre un moment)...\n")

    fieldnames = ["match_id","date","score_line","competition","selectionneur",
                  "capitaine","titulaires","remplacants_entres",
                  "age_moyen_compo","caps_moyen_compo"]

    with open(COMPOSITIONS_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in existing_rows:
            writer.writerow(r)
        f.flush()
        for i, mid in enumerate(ids_to_fetch, 1):
            try:
                data = parse_match(mid)
                if data["date"] and data["date"] <= MAX_DATE:
                    writer.writerow(data)
                    f.flush()
                    print(f"  [{i}/{len(ids_to_fetch)}] match {mid} -> {data['date']} OK")
                elif not data["date"]:
                    print(f"  [{i}/{len(ids_to_fetch)}] match {mid} -> ECHEC (page non recuperee ou date illisible apres plusieurs tentatives)")
                else:
                    print(f"  [{i}/{len(ids_to_fetch)}] match {mid} -> hors periode (date {data['date']} > {MAX_DATE}), ignore")
            except Exception as e:
                print(f"  [{i}/{len(ids_to_fetch)}] match {mid} -> ERREUR : {e}")
            time.sleep(DELAY)
            if i % REWARMUP_EVERY == 0:
                print(f"    [pause longue ({DELAY * 3:.1f}s) + reauthentification preventive]")
                time.sleep(DELAY * 3)
                warmup_session()

    print(f"\nFichier genere : {COMPOSITIONS_CSV}")

    merge_with_df_matches()

    print("\nTermine.")

if __name__ == "__main__":
    main()
