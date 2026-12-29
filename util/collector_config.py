"""Read collector settings from the environment or an interactive terminal."""

import os
from getpass import getpass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def required_setting(name: str, *, secret: bool = False) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        prompt = getpass if secret else input
        value = prompt(f"{name}: ").strip()
    if not value:
        raise SystemExit(f"{name} is required")
    return value
