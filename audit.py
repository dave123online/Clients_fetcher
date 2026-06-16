import csv
import os
import time
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

# Fichier produit par scraper.py. Si absent, on retombe sur une petite liste de test.
INPUT_FILE = "domains_to_audit.csv"
FALLBACK_DOMAINS = [
    "example.com",
    "https://html.sammy-codes.com",
]

# Headers pour simuler un vrai navigateur et éviter d'être bloqué
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}


def load_domains():
    """Charge les domaines depuis le CSV du scraper, sinon utilise la liste de fallback."""
    if os.path.exists(INPUT_FILE):
        with open(INPUT_FILE, newline="") as f:
            reader = csv.DictReader(f)
            return [row["url"] for row in reader if row.get("url")]
    print(f"⚠️  {INPUT_FILE} introuvable, utilisation de la liste de test.")
    return FALLBACK_DOMAINS


def clean_domain(url):
    """Nettoie l'URL pour n'obtenir que le scheme + domaine (sans chemin/page)."""
    url = url.strip().lower()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def check_ads_txt(base_url):
    """
    Vérifie le fichier ads.txt du domaine.
    Retourne : (status_code, lines_count, comment)
    """
    ads_url = f"{base_url}/ads.txt"
    try:
        response = requests.get(ads_url, headers=HEADERS, timeout=8, allow_redirects=True)
        if response.status_code == 200:
            # Compte le nombre de lignes actives (sans les commentaires et lignes vides)
            lines = [
                line for line in response.text.split("\n")
                if line.strip() and not line.strip().startswith("#")
            ]
            return 200, len(lines), "Fichier trouvé"
        elif response.status_code == 404:
            return 404, 0, "Aucun fichier ads.txt (Prospect Chaud !)"
        else:
            return response.status_code, 0, f"Code HTTP {response.status_code}"
    except requests.exceptions.RequestException as e:
        return "ERROR", 0, f"Erreur de connexion : {type(e).__name__}"


def scan_homepage_for_ads(base_url):
    """
    Scanne le code HTML de la page d'accueil pour détecter des signatures publicitaires.
    """
    try:
        response = requests.get(base_url, headers=HEADERS, timeout=8)
        if response.status_code != 200:
            return "Inaccessible"

        soup = BeautifulSoup(response.text, "html.parser")
        html_content = str(soup).lower()

        # Signatures de scripts publicitaires connus
        ad_signatures = {
            "Google AdSense": ["googlesyndication.com", "adsbygoogle", "ca-pub-"],
            "Ezoic": ["ezoic.com", "ezodn.com"],
            "The Moneytizer": ["themoneytizer.com", "banniere_"],
            "Criteo": ["criteo.com", "crtg"],
        }

        detected = []
        for network, keywords in ad_signatures.items():
            if any(keyword in html_content for keyword in keywords):
                detected.append(network)

        if detected:
            return f"Détecté : {', '.join(detected)}"
        return "Aucune pub détectée visuellement"

    except requests.exceptions.RequestException:
        return "Impossible d'analyser le HTML"


def main():
    print("🚀 Démarrage de l'audit automatique des domaines...\n")
    domains = load_domains()

    if not domains:
        print("❌ Aucun domaine à auditer.")
        return

    results = []

    for domain in domains:
        base_url = clean_domain(domain)
        print(f"🔍 Analyse de : {base_url}...")

        # 1. Vérification du fichier ads.txt
        ads_status, line_count, ads_comment = check_ads_txt(base_url)

        # 2. Vérification de la page d'accueil
        html_audit = scan_homepage_for_ads(base_url)

        # 3. Établir une note de priorité de prospection
        priority = "BASSE"
        if ads_status == 404 and "Aucune" in html_audit:
            priority = "TRÈS HAUTE (Vierge de pub)"
        elif ads_status == 200 and line_count <= 3:
            priority = "MOYENNE (AdSense basique mal optimisé)"

        results.append({
            "domaine": base_url,
            "status_ads_txt": ads_status,
            "lignes_ads_txt": line_count,
            "commentaire_ads": ads_comment,
            "scan_html": html_audit,
            "priorite": priority,
        })

        time.sleep(1)  # Évite de marteler les serveurs trop vite

    if not results:
        print("❌ Aucun résultat à sauvegarder.")
        return

    # Sauvegarde des résultats dans un fichier CSV
    output_filename = "resultats_audit_monetisation.csv"
    with open(output_filename, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)

    print(f"\n✅ Audit terminé ! Résultats sauvegardés dans '{output_filename}'")


if __name__ == "__main__":
    main()