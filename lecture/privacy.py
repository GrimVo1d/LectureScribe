"""Local heuristic redaction. Never use the matched values as labels or log them."""

import re
import unicodedata

from .domain import LectureError

MASK = "[скрыто]"
_RULES = (
    # Credentials take precedence over contact details. Never interpolate matches in errors.
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]{1,24}://[^\s]+"),
    re.compile(
        r"(?i)\b(?:bearer|basic|authorization|api[ _-]?key|access[ _-]?token|"
        r"refresh[ _-]?token|client[ _-]?secret|secret|token|passwd|pwd|password|"
        r"токен|ключ апи|секретный ключ|пароль|код из смс)\b"
        r"""[\s"'=:,-]+[^\s;,]+(?:\s+[^\s;,]+){0,3}"""
    ),
    re.compile(r"(?i)(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|AIza|eyJ)[\w.+/=-]{6,}"),
    re.compile(r"(?<!\w)(?=[A-Za-z0-9_-]{24,})(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]+"),
    re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(
        r"(?i)\b(?:ул(?:ица)?\.?|проспект|переулок|квартира|домашний адрес)\s+[^!?;]{1,100}"
    ),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    # Contact details, links, home directories and identifiers.
    re.compile(r"(?i)(?:https?://|www\.|t\.me/|ftp://)\S+"),
    re.compile(r"(?i)(?:/Users/|/home/|[a-z]:\\Users\\)[^/\\\s]+"),
    re.compile(r"(?i)[\w.+%-]+\s*(?:@| собака )\s*[\w-]+(?:\s*(?:\.| точка )\s*[\w-]+)*"),
    re.compile(r"@[\w.-]+"),
    re.compile(r"(?<!\d)\+?\d(?:[\s()–.—-]{0,5}\d){6,}(?!\d)"),
    re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b"),
    # Prefer hiding a whole clause when the value can be dictated in words.
    re.compile(
        r"(?i)\b(?:меня зовут|его зовут|её зовут|ее зовут|моя фамилия|"
        r"проживаю|живу (?:на|в|по)|по адресу|адрес|телефон\w*|номер карты|"
        r"паспорт\w*|снилс|инн|дата рождения|моя почта|пароль|my name is|"
        r"my address|phone number|password)\b(?:[^.!?;]|\.(?!\s+[А-ЯЁA-Z])){0,160}"
    ),
    re.compile(r"\b[А-ЯЁ][а-яё]+(?:\s+[А-ЯЁ][а-яё]+){1,2}\b"),
    re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}\b"),
    re.compile(r"\b[А-ЯЁ][а-яё]+(?:ович|евич|овна|евна|ична|ский|ская|ов|ова|ев|ева|ин|ина)\b"),
    re.compile(
        r"(?i)\b(?:иван|анна|мария|александр|алексей|дмитрий|сергей|пётр|петр|"
        r"екатерина|андрей|ольга|наталья|максим|михаил|елена|никита|ирина)\b"
    ),
)


def scan(lines: list[str]) -> tuple[list[str], bytearray]:
    """Match across segment boundaries, preserving every original time slot."""
    lines = [
        "".join(
            c
            for c in unicodedata.normalize("NFKC", line)
            if not unicodedata.category(c).startswith("C")
        )
        for line in lines
    ]
    text = "\n".join(lines)
    hidden = bytearray(len(text))
    for rule in _RULES:
        for match in rule.finditer(text):
            hidden[match.start() : match.end()] = b"\x01" * len(match[0])
    return lines, hidden


def redact(lines: list[str]) -> list[str]:
    lines, hidden = scan(lines)
    result = []
    offset = 0
    for line in lines:
        mask = hidden[offset : offset + len(line)]
        pieces = []
        start = 0
        for span in re.finditer(b"\x01+", mask):
            pieces.extend((line[start : span.start()], MASK))
            start = span.end()
        result.append("".join(pieces) + line[start:])
        offset += len(line) + 1
    return result


def filter_text(lines: list[str]) -> list[str]:
    """Re-check the combined result after replacement and stop if it is unstable."""
    for _ in range(4):
        clean = redact(lines)
        if clean == lines:
            return clean
        lines = clean
    raise LectureError("Проверка приватности не пройдена. Результат не записан.")
