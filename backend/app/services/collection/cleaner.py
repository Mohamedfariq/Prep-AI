from bs4 import BeautifulSoup
import trafilatura


class TextCleaner:
    """
    Cleans raw web HTML into clean, readable text:
    Strips scripts, stylesheets, ads, navbars, and headers using trafilatura with BeautifulSoup fallback.
    """

    @staticmethod
    def extract_clean_text(raw_html: str) -> str:
        if not raw_html:
            return ""

        # 1. Try trafilatura (primary article & text extractor)
        try:
            extracted = trafilatura.extract(
                raw_html,
                include_comments=False,
                include_tables=True,
                no_fallback=False,
            )
            if extracted and len(extracted.strip()) > 30:
                return extracted.strip()
        except Exception:
            pass

        # 2. Fallback to BeautifulSoup clean text extraction
        try:
            soup = BeautifulSoup(raw_html, "html.parser")
            # Remove scripts, styles, headers, footers, navs
            for element in soup(["script", "style", "nav", "footer", "header", "noscript", "svg"]):
                element.decompose()
            text = soup.get_text(separator="\n")
            # Normalize whitespace
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            return "\n".join(lines)
        except Exception:
            return raw_html.strip()


def clean_raw_text(raw_text_or_html: str) -> str:
    """Helper alias for TextCleaner.extract_clean_text"""
    return TextCleaner.extract_clean_text(raw_text_or_html)
