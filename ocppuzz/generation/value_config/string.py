import random
from typing import Optional

from ocppuzz.constants.charset import Charset
from ocppuzz.constants.format import Format
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.generation.constraints.format_constraint import FormatConstraint
from ocppuzz.generation.constraints.length_constraint import MinLengthConstraint, MaxLengthConstraint
from ocppuzz.generation.constraints.population_constraint import PopulationConstraint


class StringValueConfig:
    DEFAULT_MIN_LENGTH = 0
    DEFAULT_MAX_LENGTH = 12000

    def __init__(self, printable):
        self.max_decimal_places: Optional[int] = None
        self.active_enum = True
        self.required = False
        self.enum_list = []
        self.equal_value = None
        self.signature = None
        self.except_string_list = []
        self.is_determine_property = False
        self.charset: Charset = None
        self.not_allow_prefix_set = set()
        self.allow_prefix_set = set()
        self.population_constraint: PopulationConstraint = PopulationConstraint(printable)
        self.format_constraint: FormatConstraint = None
        self.format: Optional[Format] = None
        self.exclude_base64 = False
        self.allowed_characters: Optional[set[str]] = None
        self.not_allowed_characters = []
        self.min_length_constraint: MinLengthConstraint = None
        self.max_length_constraint: MaxLengthConstraint = None
        self.base64_encoding = False
        self.exclude_pem = False
        self.required_characters = []
        self.citrine_token_save = False
        self.citrine_token_delete = False
        self.empty_string = False
        self.remove = False
        self.characters_per_byte = 1
        self.allowed_byte_lengths: Optional[set[int]] = None
        self.excluded_byte_lengths: set[int] = set()

    def set_format_constraint(self, format:Format, force:bool = False):
        if self.format_constraint is None:
            self.format_constraint = FormatConstraint(format, force)
        else:
            self.format_constraint.set(format, force)

    def is_random_empty_value_status(self):
        return self.required == False and bool(random.getrandbits(1)) == False and self.is_determine_property == False

    def is_enum_string(self):
        return self.enum_list and self.active_enum == True

    def restrict_characters(self, characters, active):
        current = self.population_constraint.value
        allowed = set(characters)
        population = [c for c in current if (c in allowed) == active]
        if not population:
            raise UncreatableValueException("No common characters satisfy the active constraints")
        self.allowed_characters = set(population)
        self.population_constraint.set(population, level=2)
        if not active:
            self.min_length_constraint = MinLengthConstraint.update(self.min_length_constraint, 1, False)

    def restrict_enum(self, values):
        if self.enum_list:
            values = [value for value in self.enum_list if value in values]
        if not values:
            raise UncreatableValueException("No common value in string enumerations")
        self.enum_list = list(values)

    def require_value(self, value):
        if self.equal_value is not None and value != self.equal_value:
            raise UncreatableValueException("Conflicting fixed string values")
        self.equal_value = value

    def accepts(self, value):
        if self.empty_string and value != "":
            return False
        if self.allow_prefix_set and not any(value.startswith(p) for p in self.allow_prefix_set):
            return False
        if self.min_length_constraint and len(value) < self.min_length_constraint.length:
            return False
        if self.max_length_constraint and len(value) > self.max_length_constraint.length:
            return False
        if self.allowed_byte_lengths is not None or self.excluded_byte_lengths:
            count, remainder = divmod(len(value), self.characters_per_byte)
            if remainder or count in self.excluded_byte_lengths:
                return False
            if self.allowed_byte_lengths is not None and count not in self.allowed_byte_lengths:
                return False
        if self.allowed_characters is not None and not self.allowed_characters.issuperset(value):
            return False
        return (value not in self.except_string_list
                and not any(c in value for c in self.not_allowed_characters)
                and not any(value.startswith(prefix) for prefix in self.not_allow_prefix_set))

    def get_equal_value(self):
        if not self.active_enum or self.equal_value is None:
            return None
        if not self.accepts(self.equal_value) or (self.enum_list and self.equal_value not in self.enum_list):
            raise UncreatableValueException("Fixed value conflicts with string constraints")
        return self.equal_value

    def get_random_enum_value(self):
        candidates = [value for value in self.enum_list if self.accepts(value)]
        if not candidates:
            raise UncreatableValueException("No enum value satisfies the string constraints")
        return random.choice(candidates)

    def _choose_length_for_bytes(self, min_length, max_length):
        # Resolve byte counts after all conditional format and length rules have been read.
        width = self.characters_per_byte
        counts = self.allowed_byte_lengths
        if counts is None:
            counts = range(max_length // width + 1)
        lengths = [
            count * width for count in counts
            if count not in self.excluded_byte_lengths and min_length <= count * width <= max_length
        ]
        if not lengths:
            raise UncreatableValueException("No byte count satisfies the string length constraints")
        return random.choice(lengths)

    def get_generate_value_random_length(self):
        min_value = self.DEFAULT_MIN_LENGTH if self.min_length_constraint is None else self.min_length_constraint.length
        max_value = max(self.DEFAULT_MAX_LENGTH, min_value) if self.max_length_constraint is None else self.max_length_constraint.length

        if max_value < min_value:
            raise UncreatableValueException(f"Invalid string length range {min_value}..{max_value}")
        if self.allowed_byte_lengths is not None or self.excluded_byte_lengths:
            return self._choose_length_for_bytes(min_value, max_value)
        if self.base64_encoding:
            # Padded Base64 occupies a whole number of four-character blocks.
            lower, upper = (min_value + 3) // 4, max_value // 4
            if lower > upper:
                raise UncreatableValueException("No Base64 length fits the character limits")
            return 4 * random.randint(max(1, lower) if upper else lower, upper)
        return random.randint(min_value, max_value)
