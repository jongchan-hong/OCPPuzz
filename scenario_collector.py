"""Run the collector through the original repository command."""

from runpy import run_module


if __name__ == "__main__":
    run_module("scripts.collect.scenarios", run_name="__main__")
