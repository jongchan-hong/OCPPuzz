import random

from langcodes import Language
from langcodes.data_dicts import (
    DEFAULT_SCRIPTS,
    ALL_SCRIPTS,
    TERRITORY_REPLACEMENTS,
    LANGUAGE_ALPHA3
)
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException

language_codes = [lang for lang in LANGUAGE_ALPHA3.keys() if len(lang) == 2]
script_codes = sorted(ALL_SCRIPTS | set(DEFAULT_SCRIPTS.values()))
region_codes = list(TERRITORY_REPLACEMENTS.values())

class RFC5646:
    @staticmethod
    def generate_random_language_tag():
        lang = random.choice(language_codes)
        components = {'language': lang}

        if random.random() < 0.5:
            components['script'] = random.choice(script_codes)

        if random.random() < 0.7:
            components['territory'] = random.choice(region_codes)

        tag = Language.make(**components)
        return tag.to_tag()

    @staticmethod
    def generate_random_language_tag_value(min_length, max_length):
        for _ in range(100):
            tag = RFC5646.generate_random_language_tag()
            if min_length <= len(tag) <= max_length and Language.get(tag).is_valid():
                return tag
        # Exact-length bounds can be rare in the random combinations above.
        for tag in ("en", "und", "en-US", "es-419", "zh-Hant", "fil-Latn", "en-Latn-US"):
            if min_length <= len(tag) <= max_length:
                return tag
        raise UncreatableValueException("No language tag fits the character limits")



