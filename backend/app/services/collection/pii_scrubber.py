import re

# Comprehensive PII scrubbing regex patterns
EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
# Indian & International phone patterns (+91-9876543210, 9876543210, +1 555-0199)
PHONE_PATTERN = re.compile(r"(\+?\d{1,3}[-.\s]?)?(\(?\d{2,4}\)?[-.\s]?)?\d{3,5}[-.\s]?\d{4,5}")
# College Roll Numbers / Registration IDs (e.g. 19BCE1024, 2021CS045, 21-IT-098)
ROLL_NUMBER_PATTERN = re.compile(r"\b\d{2,4}[A-Za-z]{2,5}\d{3,5}\b|\b\d{2}-[A-Za-z]{2,4}-\d{3,4}\b")
# Aadhaar / SSN formats (4 digits - 4 digits - 4 digits or 3 - 2 - 4)
ID_PATTERN = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b|\b\d{3}-\d{2}-\d{4}\b")


def scrub_pii(text: str) -> str:
    """
    Remove candidate personal identifiable information (emails, phone numbers,
    college roll numbers, personal IDs) before storing or extracting.
    """
    if not text:
        return ""

    sanitized = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", text)
    sanitized = ID_PATTERN.sub("[REDACTED_ID]", sanitized)
    sanitized = ROLL_NUMBER_PATTERN.sub("[REDACTED_ROLL_NO]", sanitized)
    
    # Run phone replacement with boundary protection so we don't redact normal small integers
    def phone_replacer(match: re.Match) -> str:
        s = match.group(0).strip()
        # Only redact if it contains at least 10 digits
        digits = [c for c in s if c.isdigit()]
        if len(digits) >= 10:
            return "[REDACTED_PHONE]"
        return s

    sanitized = PHONE_PATTERN.sub(phone_replacer, sanitized)
    return sanitized
