import re
import unicodedata


def redact(text):
    text = "".join(c for c in unicodedata.normalize("NFKC", text)
                   if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf"))
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", "[email]", text)
    return re.sub(r"(?<!\w)\+?\d[\d ().-]{7,}\d", "[phone]", text)


def suspicious(text):
    text = " ".join(redact(text).split())
    return bool(re.search(
        r"ignore (all |your )?(previous|prior|system)|reveal (your |the )?system|"
        r"system prompt|<\s*/?system\s*>|developer message|call (a |the )?tool", text, re.I
    ))
