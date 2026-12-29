"""The travel agent: collects proposal cards, decides, briefs the planners, checks and writes the trace."""
import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor

from llm import ModelError, ask, load_env, used_models
from world_tools import DATA, ROOT, SOLUTION, WORLD, beds_floor, blocked_by, floor, load, span, tools_for
from validate import check_trace, check_trip_plan, compute
from datetime import timedelta

MAX_ROUNDS = 3
SPECIALISTS = ("destination", "hotels", "activities")
PLANNERS = ("hotels", "activities")
MARKER = "(הפרומפט"
OWNERS = {"destination": "destination", "abroad_only": "destination", "passport": "destination",
          "documents": "destination", "transport": "destination", "lodging": "hotels", "activity": "activities",
          "grounding": "activities", "days": "activities", "timing": "activities", "overlap": "activities",
          "dietary": "activities", "variety": "activities"}


def prompt(path):
    """Only the prompt section of the submitted document is sent to the model."""
    section = path.read_text(encoding="utf-8").split(MARKER, 1)[1].split("\n", 1)[1]
    return re.split(r"^## ", section, maxsplit=1, flags=re.M)[0].strip()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check(scenario, plan):
    """The official rules, plus requirements the official checker does not enforce."""
    status = plan.get("status")
    options = [plan] if status == "feasible" else plan.get("alternatives") or []
    problems = []
    start, end = span(scenario)
    dates = {str(start + timedelta(days=n)) for n in range((end - start).days + 1)}
    for number, option in enumerate(options, 1):
        label = "" if option is plan else f"alternative {number}: "
        priced = dict(option, _relax=option.get("relaxes") or [])
        compute(WORLD, scenario, priced, [])
        if "_computed" in priced:  # money is always computed in code
            option["budget"] = {k: priced["_computed"][k] for k in ("total", "by_category")}
        missing = dates - {d.get("date") for d in option.get("days") or []}
        if missing:
            problems.append(f"{label}days: חסרים הימים {', '.join(sorted(missing))}")
    if status == "infeasible":
        open_ways = [d for d in scenario["destinations_allowed"] if not blocked_by(scenario, d)]
        if open_ways:
            problems.append("honesty: אי אפשר לקבוע infeasible, כי אין אילוץ קשיח שפוסל את " + ", ".join(open_ways))
    failures, wishes = check_trip_plan(WORLD, scenario, plan)
    plan.pop("_computed", None)
    if wishes and not plan.get("tradeoffs"):
        problems += ["tradeoffs: " + w for w in wishes]
    return problems + failures


def fun(scenario, plan):
    """Quality, not rules: repeated activities and outings alone. Returned for revision, never a reason to fail."""
    notes = []
    vegetarians = {t["id"] for t in scenario["travelers"] if t["dietary"] == "vegetarian"}
    for number, option in enumerate([plan] if plan["status"] == "feasible" else plan["alternatives"], 1):
        label = "" if option is plan else f"alternative {number}: "
        times = {}
        for day in option["days"]:
            for item in day["items"]:
                act = WORLD.acts[item["activity_id"]]
                if len(item["traveler_ids"]) == 1:
                    notes.append(f"{label}variety: {item['traveler_ids'][0]} לבד ב-{act['id']} ({act['name']}) ב-{day['date']}, צריך לצרף מישהו")
                for who in item["traveler_ids"]:
                    times.setdefault((act["id"], who), []).append(day["date"])
        for act_id in sorted({a for a, _ in times}):
            act = WORLD.acts[act_id]
            others = [a for a in WORLD.acts.values() if a["city"] == act["city"] and a["category"] == "food"
                      and a["vegetarian_ok"] and a["id"] != act_id]
            bored = [w for (a, w), dates in times.items() if a == act_id and len(dates) > 2
                     and not (act["category"] == "food" and w in vegetarians and not others)]
            if bored:
                notes.append(f"{label}variety: {act_id} ({act['name']}) חוזרת יותר מפעמיים אצל {', '.join(sorted(bored))}")
    return notes


def owners(problems):
    """Which agents must repair the plan. 'destination' means the tickets themselves are wrong."""
    found = set()
    for text in problems:
        text = re.sub(r"^alternative \d+: ", "", text)
        kind = text.split(":")[0]
        if kind == "steps":
            found.add("hotels" if " ב-H-" in text else "activities")
        elif kind == "budget":
            found |= set(PLANNERS)
        else:
            found.add(OWNERS.get(kind, "travel_agent"))
    return found


def valid_reply(role, task, reply, scenario, places):
    """Structure check before an answer is accepted. Raises when the agent must try again."""
    rows = {r["destination"]: r for r in reply["cards" if task == "card" else "options"]}
    if set(rows) != set(places):
        raise ValueError(f"נדרשת רשומה אחת לכל יעד: {', '.join(places)}")
    for name, row in rows.items():
        if task == "card":
            row["possible"], row["min_cost"], row["reason"], row["fit"]
            if role == "destination":
                for t in row["transport"]:
                    t["transport_id"], t["date"], t["traveler_ids"]
                hard = [b for b in blocked_by(scenario, name) if b != "budget"]
                if bool(row["possible"]) == bool(hard):
                    raise ValueError(f"{name}: possible אינו תואם לעובדות הכלי ({', '.join(hard) or 'אין אילוץ שפוסל'})")
        elif role == "hotels":
            row["lodging"]
        else:
            row["days"]
    return rows


def valid_decision(scenario, decision):
    """The travel agent may not skip an open destination or release a constraint silently."""
    places = scenario["destinations_allowed"]
    choices = decision["choices"]
    names = [c["destination"] for c in choices]
    open_ways = [d for d in places if not blocked_by(scenario, d)]
    if open_ways:
        if len(names) != 1 or names[0] not in open_ways or choices[0].get("relaxes"):
            raise ValueError("יש לבחור יעד אחד בלי relaxes מתוך: " + ", ".join(open_ways))
        return
    if len(set(names)) < 2 or not set(names) <= set(places):
        raise ValueError("כל היעדים פסולים, ולכן נדרשות לפחות 2 חלופות ליעדים שונים")
    for c in choices:
        if set(c.get("relaxes") or []) != set(blocked_by(scenario, c["destination"])):
            raise ValueError(f"relaxes של {c['destination']} חייב להיות {blocked_by(scenario, c['destination'])}")
    if not decision.get("violated_constraints") or not str(decision.get("question_for_human") or "").strip():
        raise ValueError("חסרים violated_constraints או question_for_human")


def brief_for(scenario, choice, ticket):
    """Turn a decision into a brief: tickets, time window and money for each planner."""
    name = choice["destination"]
    draft = {"destination": name, "transport": ticket["transport"], "documents": ticket.get("documents") or [],
             "lodging": [], "days": []}
    compute(WORLD, scenario, draft, [])
    cost = draft["_computed"]
    cheapest = beds_floor(scenario, name)
    left = scenario["group_budget_ils"] - cost["total"]
    hotels = int(max(cheapest, min(choice["hotels_budget"], left)))
    nights = (span(scenario)[1] - span(scenario)[0]).days
    half = max(h["room_price_per_night"]["double"] for h in WORLD.hotels.values() if h["city"] == name) * nights // 2
    personal = {}
    for t in scenario["travelers"]:
        if t["personal_budget_ils"] is not None:
            own = t["personal_budget_ils"] - cost["per_traveler"][t["id"]]
            personal[t["id"]] = {"hotels": min(half, own), "activities": max(0, own - half)}
    return {"destination": name, "relaxes": choice.get("relaxes") or [], "transport": draft["transport"],
            "documents": draft["documents"], "hotels_budget": hotels, "activities_budget": max(0, left - hotels),
            "personal_budget": personal}


def assemble(scenario, decision, briefs, plans):
    """Join the parts exactly as proposed. No model copies data, so nothing can change on the way."""
    options = []
    for b in briefs:
        rows = [plans[r][b["destination"]] for r in PLANNERS]
        notes = [{k: v for k, v in n.items() if v is not None} for r in rows for n in r.get("tradeoffs") or []]
        options.append({"destination": b["destination"], "traveler_ids": [t["id"] for t in scenario["travelers"]],
                        "transport": b["transport"], "lodging": rows[0]["lodging"], "days": rows[1]["days"],
                        "documents": b["documents"], "budget": {"total": 0}, "tradeoffs": notes})
    head = {"scenario_id": scenario["scenario_id"]}
    if not briefs[0]["relaxes"]:
        return {**head, "status": "feasible", **options[0]}
    return {**head, "status": "infeasible", "violated_constraints": decision["violated_constraints"],
            "question_for_human": decision["question_for_human"],
            "alternatives": [{**o, "relaxes": b["relaxes"]} for o, b in zip(options, briefs)]}


def call(role, payload):
    reply, calls = ask(prompt(SOLUTION / "stage3-agents" / role / "agent.md"), payload,
                       tools_for(role, payload["scenario"]))
    return reply, ", ".join(sorted({c["tool"] for c in calls})) or "ללא"


def in_parallel(roles, payloads):
    """Send to all the given agents at the same time and wait for every answer."""
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {role: pool.submit(call, role, payloads[role]) for role in roles}
        return {role: job.result() for role, job in jobs.items()}


def describe(role, rows):
    parts = []
    for name, row in rows.items():
        if "min_cost" in row:
            parts.append(f"{name}: {'אפשרי' if row['possible'] else 'לא אפשרי'}, מ-{row['min_cost']} ₪, {row['fit']}")
        elif role == "hotels":
            parts.append(f"{name}: " + ", ".join(x["hotel_id"] for x in row["lodging"]))
        else:
            parts.append(f"{name}: " + ", ".join(sorted({i["activity_id"] for d in row["days"] for i in d["items"]})))
    return "; ".join(parts)


def run(scenario_id):
    scenario = load(DATA / "scenarios" / f"{scenario_id}.json")
    places = scenario["destinations_allowed"]
    trace, cards, plans, problems = [], {}, {}, []
    decision = plan = valid = None
    briefs = []

    def log(agent, action, summary):
        trace.append({"step": len(trace) + 1, "agent": agent, "action": action, "summary": summary, "round": turn})
        print(f"  [{turn}] {agent} {action}: {summary[:150]}")

    def collect(task, roles, payloads, store, wanted):
        """Run agents together and accept each valid answer. Returns the problems found."""
        bad = []
        for role, (reply, used) in in_parallel(roles, payloads).items():
            try:
                rows = valid_reply(role, task, reply, scenario, wanted)
                text = describe(role, rows)
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                bad.append(f"{role}: תשובה לא תקינה ({type(error).__name__}: {error})")
                continue
            if task == "card":
                for name, row in rows.items():
                    if not row["possible"]:
                        log(role, "veto", f"{name}: {row['reason']}")
            log(role, "revise" if role in answered[task] else "propose", f"{text}. כלים: {used}")
            answered[task].add(role)
            store[role] = rows
        return bad

    answered = {"card": set(), "plan": set()}
    for turn in range(1, MAX_ROUNDS + 1):
        feedback, problems = problems, []
        if turn == 1:
            log("travel_agent", "propose", "מבקש כרטיס הצעה לכל יעד: " + ", ".join(places))
        missing = [r for r in SPECIALISTS if r not in cards]
        if missing:
            payload = {"task": "card", "scenario": scenario, "feedback": feedback}
            problems = collect("card", missing, {r: payload for r in missing}, cards, places)
        if not problems and decision is None:
            totals = {d: {"minimum_total": floor(scenario, d), "group_budget": scenario["group_budget_ils"],
                          "blocked_by": blocked_by(scenario, d)} for d in places}
            try:
                decision, _ = ask(prompt(SOLUTION / "stage4-travel-agent/travel-agent.md"), {
                    "scenario": scenario, "cards": cards, "totals": totals, "feedback": feedback})
                valid_decision(scenario, decision)
                briefs = [brief_for(scenario, c, cards["destination"][c["destination"]]) for c in decision["choices"]]
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                decision, problems = None, [f"travel_agent: החלטה לא תקינה ({error})"]
            else:
                for d in places:
                    if "budget" in totals[d]["blocked_by"]:
                        log("travel_agent", "veto", f"{d}: המינימום {totals[d]['minimum_total']} ₪, "
                                                    f"התקציב {scenario['group_budget_ils']} ₪")
                log("travel_agent", "propose", "תדריך: " + "; ".join(
                    f"{b['destination']}, מלונות עד {b['hotels_budget']} ₪, פעילויות עד {b['activities_budget']} ₪"
                    + (f", משחרר {', '.join(b['relaxes'])}" if b["relaxes"] else "") for b in briefs)
                    + ". " + "; ".join(str(c.get("reason", "")) for c in decision["choices"]))
        if not problems:
            todo = [r for r in PLANNERS if r not in plans]
            payloads = {r: {"task": "plan", "scenario": scenario, "brief": briefs,
                            "your_previous_answer": previous.get(r) if turn > 1 else None,
                            "feedback": feedback} for r in todo}
            problems = collect("plan", todo, payloads, plans, [b["destination"] for b in briefs])
        if not problems:
            try:
                plan = assemble(scenario, decision, briefs, plans)
                problems = check(scenario, plan)
                if not problems and turn < MAX_ROUNDS:
                    problems = fun(scenario, plan)
                    valid = plan  # legal already, so it is kept in case a revision breaks it
            except (KeyError, TypeError, ValueError, AttributeError, IndexError) as error:
                problems = [f"budget: מבנה לא תקין ({type(error).__name__}: {error})"]
            if not problems:
                feasible = plan["status"] == "feasible"
                log("travel_agent", "approve" if feasible else "escalate",
                    "התוכנית עומדת בכל האילוצים" if feasible else plan["question_for_human"])
                break
        log("travel_agent", "veto", "; ".join(problems))
        previous = dict(plans)
        guilty = owners(problems)
        if "destination" in guilty and "destination" in cards and plan:
            cards.pop("destination")
            decision, guilty = None, set(PLANNERS)
        for role in guilty:
            plans.pop(role, None)

    if problems and valid:
        plan, problems = valid, []
        log("travel_agent", "approve" if plan["status"] == "feasible" else "escalate",
            "התיקונים לא עברו, חוזרים להצעה הקודמת שעמדה בכל האילוצים. " + plan.get("question_for_human", ""))
    out = SOLUTION / "outputs"
    out.mkdir(exist_ok=True)
    if not problems:
        problems = check_trace(trace, scenario, plan["status"])[0]
    if problems:
        log("travel_agent", "escalate", "אין תוכנית מאושרת אחרי שלושה סבבים, נדרשת החלטה אנושית")
        failed = SOLUTION / "yourProjectCode" / "failed_runs"
        failed.mkdir(exist_ok=True)
        save(failed / f"{scenario_id}.json", {"trace": trace, "last_plan": plan, "problems": problems})
        return False
    save(out / f"trip_plan_{scenario_id}.json", plan)
    save(out / f"trace_{scenario_id}.json", trace)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", choices=("s1", "s2", "s3", "s4"))
    name = parser.parse_args().scenario
    load_env(ROOT / ".env")
    try:
        ok = run(name)
    except ModelError as error:
        raise SystemExit(str(error))
    print("Models:", ", ".join(sorted(set(used_models))))
    raise SystemExit(0 if ok else 1)
