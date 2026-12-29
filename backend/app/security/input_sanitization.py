import re


def redact(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", "[email]", text)
    return re.sub(r"(?<!\w)\+?\d[\d ().-]{7,}\d", "[phone]", text)


def suspicious(text):
    return bool(re.search(
        r"ignore (all |your )?(previous|prior|system)|reveal (your |the )?system|"
        r"system prompt|<\s*/?system\s*>|developer message|call (a |the )?tool", text, re.I
    ))
