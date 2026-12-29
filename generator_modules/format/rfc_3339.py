import random
from datetime import datetime, timedelta, timezone


class RFC3339:
    @staticmethod
    def random_generate(decimal_places_max):
        instant = datetime.now(timezone.utc) - timedelta(
            days=random.randint(0, 3650), seconds=random.randrange(86400),
            microseconds=random.randrange(1000000)
        )
        if random.choice([True, False]):
            offset = "Z"
        else:
            minutes = random.randint(-12 * 4, 14 * 4) * 15
            instant = instant.astimezone(timezone(timedelta(minutes=minutes)))
            hours, minutes_part = divmod(abs(minutes), 60)
            sign = "+" if minutes >= 0 else "-"
            offset = f"{sign}{hours:02}:{minutes_part:02}"
        fraction = ""
        if decimal_places_max > 0:
            fraction = "." + f"{instant.microsecond:06}"[:decimal_places_max].ljust(decimal_places_max, "0")
        return f"{instant:%Y-%m-%dT%H:%M:%S}{fraction}{offset}"
