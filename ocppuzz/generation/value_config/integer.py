import random
import sys

from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.generation.constraints.size_constraint import MinSizeConstraint, MaxSizeConstraint


class IntegerValueConfig:
    def __init__(self):
        self.required = False
        self.remove = False
        self.is_determine_property = False
        self.allowed_values = None
        self.excluded_ranges = []
        self.min_size_constraint = MinSizeConstraint(-sys.maxsize - 1)
        self.max_size_constraint = MaxSizeConstraint(sys.maxsize)
        self.stand_by_raise_exception = None

    def is_random_empty_value_status(self):
        return not self.required and not self.is_determine_property and not random.getrandbits(1)

    def restrict_values(self, values):
        values = set(map(int, values))
        self.allowed_values = values if self.allowed_values is None else self.allowed_values & values

    def restrict_range(self, low, high, active):
        if active:
            self.min_size_constraint.set(low)
            self.max_size_constraint.set(high)
        else:
            self.excluded_ranges.append((low, high))

    def choose(self):
        low, high = self.min_size_constraint.size, self.max_size_constraint.size
        if self.allowed_values is not None:
            choices = [v for v in sorted(self.allowed_values)
                       if low <= v <= high and not any(a <= v <= b for a, b in self.excluded_ranges)]
            if not choices:
                raise UncreatableValueException("No allowed integer satisfies the other rules")
            return random.choice(choices)

        # Subtract whole intervals without expanding them or retrying indefinitely.
        intervals = []
        for start, end in sorted(self.excluded_ranges):
            if start > high:
                break
            if start > low:
                intervals.append((low, start - 1))
            low = max(low, end + 1)
        if low <= high:
            intervals.append((low, high))
        if not intervals:
            raise UncreatableValueException("No integer satisfies the combined bounds")
        return random.randint(*random.choice(intervals))
