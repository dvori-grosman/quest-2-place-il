"""Render a saved trip-plan JSON as readable text without changing the JSON."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABELS = {
    "scenario_id": "תרחיש", "status": "סטטוס", "destination": "יעד",
    "traveler_ids": "מטיילים", "transport": "תחבורה", "transport_id": "מזהה תחבורה",
    "date": "תאריך", "lodging": "לינה", "hotel_id": "מזהה מלון",
    "check_in": "כניסה", "check_out": "יציאה", "rooms": "חדרים",
    "room_type": "סוג חדר", "days": "ימים", "items": "פעילויות",
    "activity_id": "מזהה פעילות", "start": "התחלה", "end": "סיום",
    "documents": "מסמכים", "doc_id": "מזהה מסמך", "budget": "תקציב",
    "total": "סך הכול", "by_category": "לפי קטגוריה", "tradeoffs": "פשרות",
    "traveler_id": "מטייל", "issue": "נושא", "decision": "החלטה", "reason": "סיבה",
    "violated_constraints": "אילוצים שלא מתקיימים", "question_for_human": "שאלה למארגן",
    "alternatives": "חלופות", "relaxes": "אילוצים שהחלופה משחררת",
}
VALUES = {"feasible": "אפשרי", "infeasible": "לא אפשרי", "single": "יחיד", "double": "זוגי"}


def render(value, indent=0):
    pad = "  " * indent
    lines = []
    if isinstance(value, dict):
        for key, item in value.items():
            label = LABELS.get(key, key)
            if isinstance(item, (dict, list)):
                lines.append(f"{pad}{label}:")
                lines.extend(render(item, indent + 1))
            else:
                lines.append(f"{pad}{label}: {display(item)}")
    elif isinstance(value, list):
        if not value:
            lines.append(f"{pad}אין")
        elif all(not isinstance(item, (dict, list)) for item in value):
            lines.append(f"{pad}{', '.join(display(item) for item in value)}")
        else:
            for index, item in enumerate(value, 1):
                lines.append(f"{pad}{index}.")
                lines.extend(render(item, indent + 1))
    return lines


def display(value):
    if value is None:
        return "לא צוין"
    if isinstance(value, bool):
        return "כן" if value else "לא"
    return VALUES.get(value, value) if isinstance(value, str) else str(value)


def main():
    parser = argparse.ArgumentParser(description="הצגת פלט סוכן כטקסט קריא")
    parser.add_argument("scenario", choices=["s1", "s2", "s3", "s4"])
    args = parser.parse_args()
    folder = ROOT / "your_solution" / "stage1-single-agent" / "runs"
    source = folder / f"trip_plan_{args.scenario}.json"
    try:
        plan = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        parser.exit(1, f"לא ניתן לקרוא את {source}: {error}\n")
    if not isinstance(plan, dict):
        parser.exit(1, "פלט הסוכן חייב להיות אובייקט JSON.\n")
    text = "\n".join(render(plan)) + "\n"
    target = folder / f"trip_plan_{args.scenario}_readable.txt"
    target.write_text(text, encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    print(f"נשמר גם בקובץ: {target}")


if __name__ == "__main__":
    main()
