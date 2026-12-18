import re
import tomllib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from .domain import LectureError


@dataclass(frozen=True)
class Glossary:
    terms: tuple[str, ...]
    aliases: dict[str, str]

    @classmethod
    def load(cls, path: Path) -> "Glossary":
        with path.open("rb") as stream:
            config = tomllib.load(stream)
        terms = config.get("terms")
        if not isinstance(terms, dict) or set(config) != {"terms"}:
            raise LectureError("Словарь должен содержать одну таблицу [terms].")
        aliases = {}
        for term, variants in terms.items():
            if not isinstance(variants, list):
                raise LectureError("Ожидается список вариантов.")
            for name in [term, *variants]:
                if not isinstance(name, str) or not name.strip() or not name.isprintable():
                    raise LectureError("Некорректная запись в словаре.")
                key = name.strip().lower()
                if aliases.setdefault(key, term) != term:
                    raise LectureError("Неоднозначная замена в словаре.")
        return cls(tuple(terms), aliases)

    def prompt(self, language: str) -> str:
        if not self.terms:
            return ""
        prefix = "Техническая лекция. Термины: " if language == "ru" else ""
        return prefix + ", ".join(self.terms) + "."

    @cached_property
    def pattern(self) -> re.Pattern[str]:
        names = sorted(self.aliases, key=len, reverse=True)
        pattern = r"(?<![\w+#])(?:" + "|".join(map(re.escape, names)) + r")(?![\w+#])"
        return re.compile(pattern, flags=re.IGNORECASE)

    def normalize(self, text: str) -> str:
        if not self.aliases:
            return text
        return self.pattern.sub(lambda m: self.aliases.get(m[0].lower(), m[0]), text)
