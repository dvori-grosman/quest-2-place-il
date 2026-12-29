"""Tools: facts and arithmetic computed from the data package. They never choose for the agent."""
import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "instructions_and_data"
SOLUTION = ROOT / "your_solution"
sys.path.insert(0, str(DATA / "selfValidationTool"))
from validate import World, add_months, d_of, dow, hours_for, tmin

WORLD = World(str(DATA / "data"))
RULES = WORLD.rules


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def clock(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"


def span(scenario):
    return d_of(scenario["trip"]["start_date"]), d_of(scenario["trip"]["end_date"])


def place(destination):
    if destination not in RULES["destinations"]:
        raise ValueError("destination must be one of " + ", ".join(RULES["destinations"]))
    return RULES["destinations"][destination]


def window(option):
    """Earliest activity start after an outbound trip, or latest end before a return trip."""
    info = RULES["destinations"][option["city"]]
    if option["direction"] == "outbound":
        return tmin(option["arrive"]) + info["transfer_min"]
    timing = RULES["timing"]
    buffer = timing["flight_checkin_buffer_min"] if option["mode"] == "flight" else timing["bus_buffer_min"]
    return tmin(option["depart"]) - buffer - info["transfer_min"]


def running(scenario, destination):
    start, end = span(scenario)
    return [t for t in WORLD.transport.values() if t["city"] == destination
            and dow(start if t["direction"] == "outbound" else end) in t["days"]]


def cannot_climb(scenario, steps):
    return [t["id"] for t in scenario["travelers"] if t["max_steps"] is not None and steps > t["max_steps"]]


def beds_floor(scenario, destination):
    """Cheapest accessible beds for the whole group and stay."""
    start, end = span(scenario)
    rooms = [h["room_price_per_night"] for h in WORLD.hotels.values()
             if h["city"] == destination and not cannot_climb(scenario, h["steps"])]
    pairs, single = divmod(len(scenario["travelers"]), 2)
    return (pairs * min(r["double"] for r in rooms) + single * min(r["single"] for r in rooms)) * (end - start).days


def entry_facts(scenario, destination):
    info, (start, end) = place(destination), span(scenario)
    rule, problems = info["passport"], []
    if rule:
        need = end if rule["type"] == "valid_through_stay" else add_months(
            end, rule["min_validity_months_after_departure"])
        problems = [{"traveler_id": t["id"], "expires": t["passport_expires"], "must_be_valid_until": str(need)}
                    for t in scenario["travelers"] if d_of(t["passport_expires"]) < need]
    trips = running(scenario, destination)
    fares = sum(min(t["price_pp"] for t in trips if t["direction"] == d) for d in ("outbound", "return"))
    fees = sum(RULES["documents"][d]["fee_pp_ils"] for d in info["documents"])
    local = info["local_transport_pp_per_day"] * ((end - start).days + 1)
    return {"destination": destination, "abroad": info["abroad"], "abroad_required": scenario["abroad_only"],
            "passport_problems": problems, "documents_required": info["documents"],
            "minimum_group_cost": (fares + fees + local) * len(scenario["travelers"]),
            "note": "minimum_group_cost: הכרטיסים הזולים, מסמכים ותחבורה מקומית לכל הקבוצה"}


def floor(scenario, destination):
    return entry_facts(scenario, destination)["minimum_group_cost"] + beds_floor(scenario, destination)


def blocked_by(scenario, destination):
    """Hard constraints that rule a destination out for the whole group."""
    facts = entry_facts(scenario, destination)
    return [name for name, hit in (
        ("passport", facts["passport_problems"]),
        ("abroad_only", facts["abroad_required"] and not facts["abroad"]),
        ("budget", floor(scenario, destination) > scenario["group_budget_ils"])) if hit]


def transport_facts(scenario, destination):
    place(destination)
    start, end = span(scenario)
    return [{"transport_id": t["id"], "direction": t["direction"], "mode": t["mode"],
             "date": str(start if t["direction"] == "outbound" else end), "depart": t["depart"],
             "arrive": t["arrive"], "price_pp": t["price_pp"],
             ("activities_from" if t["direction"] == "outbound" else "activities_until"): clock(window(t))}
            for t in running(scenario, destination)]


def hotel_facts(scenario, destination):
    place(destination)
    start, end = span(scenario)
    return {"minimum_group_cost": beds_floor(scenario, destination), "hotels": [{"hotel_id": h["id"], "name": h["name"], "quiet": h["quiet"], "steps": h["steps"],
             "cannot_stay": cannot_climb(scenario, h["steps"]), "check_in": str(start), "check_out": str(end),
             "price_for_whole_stay": {k: v * (end - start).days for k, v in h["room_price_per_night"].items()}}
            for h in WORLD.hotels.values() if h["city"] == destination]}


def activity_facts(scenario, destination, outbound_id=None, return_id=None):
    place(destination)
    start, end = span(scenario)
    ends = {}
    for key, direction in ((outbound_id, "outbound"), (return_id, "return")):
        if not key:  # proposal card: tickets are not chosen yet
            ends[direction] = 0 if direction == "outbound" else 24 * 60
            continue
        trip = WORLD.transport.get(key)
        if not trip or trip["city"] != destination or trip["direction"] != direction:
            raise ValueError(f"{key} is not a {direction} trip for {destination}")
        ends[direction] = window(trip)
    result = []
    for a in WORLD.acts.values():
        if a["city"] != destination:
            continue
        slots = {}
        for n in range((end - start).days + 1):
            day = start + timedelta(days=n)
            if dow(day) not in a["days"]:
                continue
            opening, closing = map(tmin, hours_for(a, dow(day)))
            if day == start:
                opening = max(opening, ends["outbound"])
            if day == end:
                closing = min(closing, ends["return"])
            if closing - opening >= a["duration_min"]:
                slots[str(day)] = {"start_from": clock(opening), "end_by": clock(closing)}
        barred = set(cannot_climb(scenario, a["steps"]))
        if a["category"] == "food" and not a["vegetarian_ok"]:
            barred |= {t["id"] for t in scenario["travelers"] if t["dietary"] == "vegetarian"}
        result.append({"activity_id": a["id"], "name": a["name"], "category": a["category"], "quiet": a["quiet"],
                       "price_pp": a["price_pp"], "duration_min": a["duration_min"],
                       "cannot_join": sorted(barred), "available": slots, "notes": a["notes"]})
    return result


def tool(name, description, run, *extra):
    fields = {"destination": {"type": "string", "enum": list(RULES["destinations"])}}
    fields.update({e: {"type": "string", "description": "מזהה הכרטיס מהתדריך. בכרטיס הצעה משאירים ריק"} for e in extra})
    return {"spec": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": fields, "required": ["destination"]}}, "run": run}


def tools_for(role, scenario):
    """Each specialist sees only the data of its own field."""
    kits = {
        "destination": [
            tool("get_entry_facts", "דרכונים, מסמכים, חו\"ל ועלות כניסה ונסיעה מינימלית",
                 lambda destination: entry_facts(scenario, destination)),
            tool("get_transport", "תחבורה שפועלת בתאריכי הטיול, מחיר וחלון הזמן לפעילויות",
                 lambda destination: transport_facts(scenario, destination))],
        "hotels": [tool("get_hotels", "מלונות ביעד, מי לא יכול לישון בהם ומחיר לכל השהות",
                        lambda destination: hotel_facts(scenario, destination))],
        "activities": [tool("get_activities", "פעילויות ביעד, חלונות זמן לכל תאריך ומי לא יכול להשתתף",
                            lambda destination, outbound_id=None, return_id=None:
                            activity_facts(scenario, destination, outbound_id, return_id),
                            "outbound_id", "return_id")],
    }
    return {t["spec"]["name"]: t for t in kits[role]}
