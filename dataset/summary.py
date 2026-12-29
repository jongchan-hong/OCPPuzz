"""Print a small, offline preview of the collected OCPP data."""

import json

from dataset.paths import DESCRIPTIVE_RULES, MESSAGE_DIRECTIONS, SCENARIOS


def participants(value: str | list[str]) -> str:
    return value if isinstance(value, str) else ", ".join(value)


def main() -> None:
    messages = json.loads(MESSAGE_DIRECTIONS.read_text(encoding="utf-8"))
    rules = json.loads(DESCRIPTIVE_RULES.read_text(encoding="utf-8"))
    scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))

    print(f"Message directions   {len(messages):>4}")
    print(f"Descriptive rules    {sum(map(len, rules.values())):>4}")
    print(f"Scenarios            {len(scenarios):>4}")
    print(f"Scenario steps       {sum(len(s['scenario_list']) for s in scenarios):>4}")
    print()
    for message in messages:
        name = message["message_name"]
        if name in {"HeartbeatRequest", "HeartbeatResponse"}:
            caller = participants(message["caller"])
            callee = participants(message["callee"])
            print(f"{name:<20} {caller} -> {callee}")


if __name__ == "__main__":
    main()
