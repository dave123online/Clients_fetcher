import csv
import os
import re
import time
from urllib.parse import urljoin

import requests

# Credentials Snov.io : export SNOV_CLIENT_ID="..." et export SNOV_CLIENT_SECRET="..."
SNOV_CLIENT_ID = os.environ.get("SNOV_CLIENT_ID")
SNOV_CLIENT_SECRET = os.environ.get("SNOV_CLIENT_SECRET")

AUDIT_RESULTS_FILE = "resultats_audit_monetisation.csv"
SCRAPED_DOMAINS_FILE = "domains_to_audit.csv"
OUTPUT_FILE = "prospects_emails.csv"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

CONTACT_PATHS = ["", "/contact", "/contact-us", "/contactez-nous", "/mentions-legales", "/a-propos", "/about"]
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
EMAIL_BLOCKLIST_SUBSTRINGS = [
    "sentry", "wixpress", "example.com", "domain.com", "yourdomain",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
]

_access_token = None
_token_expires_at = 0


def get_access_token():
    """Récupère un access token Snov.io (mis en cache 55 min)."""
    global _access_token, _token_expires_at
    if _access_token and time.time() < _token_expires_at:
        return _access_token

    try:
        response = requests.post(
            "https://api.snov.io/v1/oauth/access_token",
            data={
                "grant_type": "client_credentials",
                "client_id": SNOV_CLIENT_ID,
                "client_secret": SNOV_CLIENT_SECRET,
            },
            timeout=10,
        )
        data = response.json()
        _access_token = data["access_token"]
        _token_expires_at = time.time() + 3300  # 55 min (token valide 1h)
        return _access_token
    except Exception as e:
        print(f"   ❌ Impossible d'obtenir un token Snov.io : {e}")
        return None


def load_prospects():
    if os.path.exists(AUDIT_RESULTS_FILE):
        with open(AUDIT_RESULTS_FILE, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return [
                {"domaine": row["domaine"], "priorite": row.get("priorite", "")}
                for row in reader if row.get("domaine")
            ]

    if os.path.exists(SCRAPED_DOMAINS_FILE):
        print(f"⚠️  {AUDIT_RESULTS_FILE} introuvable, utilisation de {SCRAPED_DOMAINS_FILE}.")
        with open(SCRAPED_DOMAINS_FILE, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            return [{"domaine": row["url"], "priorite": ""} for row in reader if row.get("url")]

    print("❌ Aucun fichier de domaines trouvé (lance scraper.py et/ou audit.py avant).")
    return []


def clean_email_list(emails):
    seen = set()
    cleaned = []
    for email in emails:
        email = email.strip().lower()
        if email in seen:
            continue
        if any(bad in email for bad in EMAIL_BLOCKLIST_SUBSTRINGS):
            continue
        seen.add(email)
        cleaned.append(email)
    return cleaned


def find_emails_snov(domain):
    """
    Snov.io Domain Search — pattern asynchrone :
    1. POST /v2/domain-search/prospects/search-emails  → task_hash
    2. GET  /v2/domain-search/prospects/search-emails/result/{task_hash} → emails
    """
    token = get_access_token()
    if not token:
        return []

    netloc = domain.replace("https://", "").replace("http://", "").rstrip("/")
    auth = {"Authorization": f"Bearer {token}"}

    # Étape 1 : lancer la recherche
    try:
        r = requests.post(
            "https://api.snov.io/v2/domain-search/prospects/search-emails",
            json={"domain": netloc},
            headers=auth,
            timeout=10,
        )
        data = r.json()
    except Exception as e:
        print(f"   ⚠️  Snov.io (POST) : {e}")
        return []

    task_hash = data.get("meta", {}).get("task_hash")
    if not task_hash:
        print(f"   ⚠️  Snov.io : pas de task_hash ({data.get('message', '')})")
        return []

    # Étape 2 : polling jusqu'à complétion (max 5 tentatives)
    for attempt in range(5):
        time.sleep(2)
        try:
            r = requests.get(
                f"https://api.snov.io/v2/domain-search/prospects/search-emails/result/{task_hash}",
                headers=auth,
                timeout=10,
            )
            result = r.json()
        except Exception as e:
            print(f"   ⚠️  Snov.io (GET) : {e}")
            break

        if result.get("status") == "completed":
            emails = [
                e["email"]
                for e in result.get("data", {}).get("emails", [])
                if e.get("email") and e.get("smtp_status") != "not_valid"
            ]
            return clean_email_list(emails)

    return []


def find_emails_scraping(base_url):
    found = []
    for path in CONTACT_PATHS:
        url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
        try:
            response = requests.get(url, headers=HEADERS, timeout=8)
        except requests.exceptions.RequestException:
            continue
        if response.status_code != 200:
            continue
        found.extend(EMAIL_REGEX.findall(response.text))
        if found:
            break
        time.sleep(0.5)
    return clean_email_list(found)


def find_emails(domain):
    if SNOV_CLIENT_ID and SNOV_CLIENT_SECRET:
        emails = find_emails_snov(domain)
        if emails:
            return emails, "Snov.io"

    emails = find_emails_scraping(domain)
    if emails:
        return emails, "Scraping local"

    return [], "Aucun email trouvé"


def main():
    if not SNOV_CLIENT_ID or not SNOV_CLIENT_SECRET:
        print("⚠️  SNOV_CLIENT_ID ou SNOV_CLIENT_SECRET manquant — scraping local uniquement.\n")

    prospects = load_prospects()
    if not prospects:
        return

    print(f"🚀 Recherche d'emails pour {len(prospects)} domaine(s)...\n")

    results = []
    for prospect in prospects:
        domain = prospect["domaine"]
        print(f"📧 {domain}...")
        emails, source = find_emails(domain)
        print(f"   → {len(emails)} email(s) via {source}")
        results.append({
            "domaine": domain,
            "priorite": prospect["priorite"],
            "emails": "; ".join(emails),
            "source": source,
        })
        time.sleep(1)

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["domaine", "priorite", "emails", "source"])
        writer.writeheader()
        writer.writerows(results)

    with_email = sum(1 for r in results if r["emails"])
    print(f"\n✅ Terminé : {with_email}/{len(results)} domaines avec au moins un email.")
    print(f"💾 Sauvegardé dans {OUTPUT_FILE}")


if __name__ == "__main__":
    main()