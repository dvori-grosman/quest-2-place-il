"""Run one specialist alone on its fixed test input and keep the real answer."""
import argparse

from llm import load_env
from team import SPECIALISTS, call, save
from world_tools import ROOT, SOLUTION, load


def run_specialist(role):
    folder = SOLUTION / "stage3-agents" / role
    payload = load(folder / "test_input.json")
    reply, used = call(role, payload)
    save(folder / "test_output.json", reply)
    print(f"  {role}: {payload['task']} saved | tools: {used}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=SPECIALISTS)
    load_env(ROOT / ".env")
    run_specialist(parser.parse_args().role)
