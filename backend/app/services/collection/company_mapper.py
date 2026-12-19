"""
Module 20: Company Mapping and Canonical Name Normalization.
Uses exact lookup, comprehensive alias table, and rapidfuzz string matching.
"""

import re
from typing import Any
from rapidfuzz import fuzz

from app.services.collection.curated_companies_data import ALL_100_COMPANIES


# Canonical company map from curated bank: company_id -> Canonical Name
CANONICAL_COMPANIES = {c["company_id"]: c["name"] for c in ALL_100_COMPANIES}

# Comprehensive alias mappings to canonical company_id
COMPANY_ALIASES: dict[str, str] = {
    # Amazon
    "amazon": "amazon",
    "amzn": "amazon",
    "aws": "amazon",
    "amazon web services": "amazon",
    "amazon development center": "amazon",
    "amazon india": "amazon",
    "amazon.com": "amazon",

    # Microsoft
    "microsoft": "microsoft",
    "msft": "microsoft",
    "microsoft idc": "microsoft",
    "microsoft india": "microsoft",
    "microsoft corporation": "microsoft",

    # Google / Alphabet
    "google": "google",
    "goog": "google",
    "googl": "google",
    "alphabet": "google",
    "google llc": "google",
    "google india": "google",

    # Adobe
    "adobe": "adobe",
    "adobe systems": "adobe",
    "adbe": "adobe",

    # Atlassian
    "atlassian": "atlassian",
    "jira": "atlassian",
    "team": "atlassian",

    # Walmart
    "walmart": "walmart",
    "walmart global tech": "walmart",
    "walmart labs": "walmart",
    "walmart india": "walmart",

    # Flipkart
    "flipkart": "flipkart",
    "flipkart internet": "flipkart",

    # Goldman Sachs
    "goldman sachs": "goldman_sachs",
    "goldman": "goldman_sachs",
    "gs": "goldman_sachs",

    # JPMorgan Chase
    "jpmorgan chase": "jpmorgan_chase",
    "jp morgan chase": "jpmorgan_chase",
    "jpmorgan": "jpmorgan_chase",
    "jp morgan": "jpmorgan_chase",
    "jpmc": "jpmorgan_chase",
    "jpm": "jpmorgan_chase",

    # Uber
    "uber": "uber",
    "uber technologies": "uber",
    "uber india": "uber",

    # Oracle
    "oracle": "oracle",
    "orcl": "oracle",
    "oracle cloud": "oracle",
    "oracle financial services": "oracle",

    # Samsung
    "samsung": "samsung",
    "samsung r&d": "samsung",
    "sri-b": "samsung",
    "samsung electronics": "samsung",

    # PayPal
    "paypal": "paypal",
    "pypl": "paypal",

    # Salesforce
    "salesforce": "salesforce",
    "sfdc": "salesforce",
    "crm": "salesforce",

    # Cisco
    "cisco": "cisco",
    "cisco systems": "cisco",
    "csco": "cisco",

    # ServiceNow
    "servicenow": "servicenow",
    "now": "servicenow",

    # Visa
    "visa": "visa",
    "visa inc": "visa",

    # Morgan Stanley
    "morgan stanley": "morgan_stanley",
    "ms": "morgan_stanley",

    # American Express
    "american express": "american_express",
    "amex": "american_express",

    # DE Shaw
    "de shaw": "de_shaw",
    "d e shaw": "de_shaw",
    "d. e. shaw": "de_shaw",
    "d. e. shaw & co.": "de_shaw",
    "deshaw": "de_shaw",

    # NVIDIA
    "nvidia": "nvidia",
    "nvda": "nvidia",

    # Qualcomm
    "qualcomm": "qualcomm",
    "qcom": "qualcomm",

    # Intuit
    "intuit": "intuit",
    "intu": "intuit",

    # PhonePe
    "phonepe": "phonepe",
    "phone pe": "phonepe",

    # Razorpay
    "razorpay": "razorpay",

    # Meta
    "meta": "meta",
    "facebook": "meta",
    "fb": "meta",
    "meta platforms": "meta",

    # Apple
    "apple": "apple",
    "aapl": "apple",
    "apple inc": "apple",

    # Netflix
    "netflix": "netflix",
    "nflx": "netflix",

    # ByteDance
    "bytedance": "bytedance",
    "tiktok": "bytedance",

    # Twitter
    "twitter": "twitter",
    "x": "twitter",
    "twitter (x)": "twitter",

    # Jane Street
    "jane street": "jane_street",
    "janestreet": "jane_street",

    # Tower Research
    "tower research": "tower_research",
    "tower research capital": "tower_research",
    "trc": "tower_research",

    # Swiggy
    "swiggy": "swiggy",
    "bundl technologies": "swiggy",

    # Zomato
    "zomato": "zomato",
    "blinkit": "zomato",

    # CRED
    "cred": "cred",
    "dreamplug": "cred",

    # TCS
    "tcs": "tcs_digital",
    "tcs digital": "tcs_digital",
    "tata consultancy services": "tcs_digital",

    # Infosys
    "infosys": "infosys_sp",
    "infosys sp": "infosys_sp",
    "infosys specialist programmer": "infosys_sp",

    # Wipro
    "wipro": "wipro_turbo",
    "wipro turbo": "wipro_turbo",

    # Cognizant
    "cognizant": "cognizant_genc",
    "cognizant genc": "cognizant_genc",
    "cognizant genc next": "cognizant_genc",
    "cts": "cognizant_genc",

    # Accenture
    "accenture": "accenture_ase",
    "accenture ase": "accenture_ase",

    # Texas Instruments
    "texas instruments": "texas_instruments",
    "ti": "texas_instruments",

    # Broadcom
    "broadcom": "broadcom",
    "avago": "broadcom",
}


class CompanyMapper:
    """Normalizes noisy candidate or web scraped company names into canonical IDs and display names."""

    @staticmethod
    def _clean_input(name: str) -> str:
        cleaned = name.lower().strip()
        cleaned = re.sub(r"[^\w\s\.\&\-]", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned

    @classmethod
    def normalize_company(cls, raw_name: str) -> dict[str, Any]:
        """
        Takes raw company text (e.g. "Amazon India SDE", "AMZN", "DE Shaw & Co")
        and matches it using exact alias lookup or rapidfuzz token similarity.
        """
        if not raw_name or not raw_name.strip():
            return {
                "company_id": "unknown_company",
                "canonical_name": "Unknown Company",
                "confidence": 0.0,
                "match_type": "none",
            }

        cleaned = cls._clean_input(raw_name)

        # 1. Exact match in canonical keys
        if cleaned in CANONICAL_COMPANIES:
            return {
                "company_id": cleaned,
                "canonical_name": CANONICAL_COMPANIES[cleaned],
                "confidence": 1.0,
                "match_type": "exact_canonical",
            }

        # 2. Exact match in alias table
        if cleaned in COMPANY_ALIASES:
            cid = COMPANY_ALIASES[cleaned]
            return {
                "company_id": cid,
                "canonical_name": CANONICAL_COMPANIES.get(cid, cid.replace("_", " ").title()),
                "confidence": 1.0,
                "match_type": "alias_lookup",
            }

        # 3. Check if any alias is a substring of the cleaned input (e.g. "Amazon India Development Center")
        for alias, cid in sorted(COMPANY_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
            if len(alias) >= 4 and alias in cleaned:
                return {
                    "company_id": cid,
                    "canonical_name": CANONICAL_COMPANIES.get(cid, cid.replace("_", " ").title()),
                    "confidence": 0.92,
                    "match_type": "substring_alias",
                }

        # 4. Rapidfuzz token sort ratio against all canonical company names and aliases
        best_score = 0.0
        best_cid = None

        candidates_pool = []
        for cid, cname in CANONICAL_COMPANIES.items():
            candidates_pool.append((cname.lower(), cid))
        for alias, cid in COMPANY_ALIASES.items():
            candidates_pool.append((alias, cid))

        for candidate_text, cid in candidates_pool:
            score = fuzz.token_sort_ratio(cleaned, candidate_text)
            if score > best_score:
                best_score = score
                best_cid = cid

        if best_cid and best_score >= 78.0:
            return {
                "company_id": best_cid,
                "canonical_name": CANONICAL_COMPANIES.get(best_cid, best_cid.replace("_", " ").title()),
                "confidence": round(best_score / 100.0, 2),
                "match_type": "fuzzy_rapidfuzz",
            }

        # 5. Fallback slugify
        fallback_slug = re.sub(r"[^\w]+", "_", cleaned).strip("_")
        return {
            "company_id": fallback_slug,
            "canonical_name": raw_name.strip().title(),
            "confidence": 0.40,
            "match_type": "slug_fallback",
        }

    @classmethod
    def map_company_name(cls, raw_name: str) -> tuple[str, str]:
        """Convenience method returning (canonical_name, company_id) tuple."""
        res = cls.normalize_company(raw_name)
        return res["canonical_name"], res["company_id"]
