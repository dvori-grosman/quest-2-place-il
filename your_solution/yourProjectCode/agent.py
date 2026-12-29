import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "instructions_and_data"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", choices=["s1", "s2", "s3", "s4"])
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        parser.error("Set GEMINI_API_KEY in .env or in the environment")

    prompt = (ROOT / "your_solution/stage1-single-agent/prompt.md").read_text(encoding="utf-8")
    prompt = prompt.split("## הפרומפט המלא של הסוכן\n", 1)[1].split("\n## ", 1)[0].strip()
    sources = [DATA / "scenarios" / f"{args.scenario}.json"]
    sources += [DATA / "data" / f"{name}.json" for name in ("transport", "hotels", "activities", "rules")]
    sources += [DATA / "output-format" / name for name in ("README.md", "trip_plan.schema.json", "example_trip_plan.json")]
    contents = "\n\n".join(f"--- {p.relative_to(ROOT)} ---\n{p.read_text(encoding='utf-8')}" for p in sources)
    client = genai.Client(api_key=key)
    response = client.models.generate_content(
        model=args.model,
        contents=contents,
        config=types.GenerateContentConfig(system_instruction=prompt, response_mime_type="application/json"),
    )
    if not response.text:
        raise RuntimeError("The model returned no text")
    result = json.loads(response.text)
    output = ROOT / "your_solution" / "stage1-single-agent" / "runs"
    output.mkdir(exist_ok=True)
    path = output / f"trip_plan_{args.scenario}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved: {path}")


if __name__ == "__main__":
    main()
