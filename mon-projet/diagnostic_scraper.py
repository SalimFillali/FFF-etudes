import requests

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

def report(label, r):
    print(f"\n=== {label} ===")
    print("status:", r.status_code)
    print("url finale:", r.url)
    print("headers reponse:", dict(r.headers))
    print("taille reponse:", len(r.text), "caracteres")
    print("extrait :", r.text[:300])

# 1) page d'accueil seule, sans session
r1 = requests.get("https://eu-football.info/", headers=UA, timeout=20)
report("Page d'accueil (sans session)", r1)

# 2) page matches sans le parametre year
r2 = requests.get("https://eu-football.info/_matches.php?id=73", headers=UA, timeout=20)
report("_matches.php?id=73 (sans year, sans session)", r2)

# 3) avec une session : on visite d'abord la home, on recupere les cookies,
#    puis on rappelle la page matches avec ces cookies + un Referer
s = requests.Session()
s.headers.update(UA)
home = s.get("https://eu-football.info/", timeout=20)
print("\ncookies recuperes sur la home:", s.cookies.get_dict())

r3 = s.get("https://eu-football.info/_matches.php?id=73&year=2018",
           headers={"Referer": "https://eu-football.info/"}, timeout=20)
report("_matches.php?id=73&year=2018 (avec session + Referer)", r3)

r4 = s.get("https://eu-football.info/_matches.php?id=73",
           headers={"Referer": "https://eu-football.info/"}, timeout=20)
report("_matches.php?id=73 (avec session + Referer, sans year)", r4)
