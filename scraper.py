import os
import csv
import time
from urllib.parse import urlparse

import requests

# La clé API n'est JAMAIS codée en dur : elle doit être exportée dans l'environnement
# avant de lancer le script, par exemple :
#   export VALUESERP_API_KEY="ta_cle_ici"
VALUESERP_API_KEY = os.environ.get("VALUESERP_API_KEY")

# Tes Google Dorks ciblés (sites FR non monétisés)
DORKS = [
    'intitle:"calculateur de" site:*',
    'inurl:blog "tutoriel" site:*',
    'intitle:"forum" "aquariophilie" site:*',
    'intitle:"outil gratuit" site:*',
    'inurl:forum site:* -pub -publicite',
]

OUTPUT_FILE = "domains_to_audit.csv"


def root_domain(url):
    """Extrait le domaine racine (scheme + netloc) d'une URL complète."""
    parsed = urlparse(url)
    if not parsed.scheme:
        parsed = urlparse(f"https://{url}")
    return f"{parsed.scheme}://{parsed.netloc}"


def scrape_serp(query, num_results=100, max_retries=2):
    """Interroge ValueSerp et retourne la liste des liens trouvés pour une requête."""
    params = {
        "api_key": VALUESERP_API_KEY,
        "q": query,
        "engine": "google",
        "num": num_results,
        "hl": "fr",
        "gl": "fr",
        "google_domain": "google.com",
    }

    for attempt in range(1, max_retries + 1):
        try:
            response = requests.get(
                "https://api.valueserp.com/search", params=params, timeout=30
            )
        except requests.exceptions.RequestException as e:
            print(f"   ⚠️  Tentative {attempt}/{max_retries} échouée : {type(e).__name__}")
            time.sleep(2)
            continue

        if response.status_code != 200:
            print(f"   ⚠️  Code HTTP {response.status_code} pour la requête : {query}")
            return []

        try:
            data = response.json()
        except ValueError:
            print("   ⚠️  Réponse non-JSON reçue, requête ignorée.")
            return []

        if "error" in data:
            print(f"   ⚠️  Erreur API : {data['error']}")
            return []

        links = []
        for result in data.get("organic_results", []):
            link = result.get("link", "")
            if link:
                links.append(link)
        return links

    return []


def main():
    if not VALUESERP_API_KEY:
        print("❌ Variable d'environnement VALUESERP_API_KEY manquante.")
        print('   Lance : export VALUESERP_API_KEY="ta_cle_ici"')
        return

    all_domains = set()

    for dork in DORKS:
        print(f"🔍 Scraping: {dork}")
        links = scrape_serp(dork)
        # On déduplique par domaine racine, pas par URL complète,
        # sinon deux pages d'un même site comptent comme deux prospects.
        domains = {root_domain(link) for link in links}
        all_domains.update(domains)
        print(f"   → {len(domains)} domaines uniques trouvés")
        time.sleep(1)  # Évite le rate limiting

    print(f"\n✅ Total unique: {len(all_domains)} domaines")

    if not all_domains:
        print("⚠️  Aucun domaine trouvé, fichier CSV non créé.")
        return

    with open(OUTPUT_FILE, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["url"])
        for d in sorted(all_domains):
            writer.writerow([d])

    print(f"💾 Sauvegardé dans {OUTPUT_FILE}")


if __name__ == "__main__":
    main()