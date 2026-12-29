"""Chat client for OpenRouter and Gemini, with tool calling. Standard library only."""
import json
import os
import time
import urllib.error
import urllib.request

PROVIDERS = {
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
                   "OPENROUTER_MODELS", "z-ai/glm-5.3:free,openrouter/free"),
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "GEMINI_MODELS", "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite"),
}
MAX_TURNS = 8
used_models = []
exhausted = set()  # providers whose daily quota is over


class ModelError(RuntimeError):
    pass


def load_env(path):
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and value.strip() and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def candidates():
    found = []
    for name, (key, url, models_key, default) in PROVIDERS.items():
        if os.getenv(key):
            found += [(name, os.environ[key], url, m.strip())
                      for m in (os.getenv(models_key) or default).split(",") if m.strip()]
    if not found:
        raise ModelError("Missing key: set OPENROUTER_API_KEY or GEMINI_API_KEY in .env")
    return found


def post(url, key, body):
    request = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        raise ModelError(f"HTTP {error.code}: {error.read().decode('utf-8', 'replace')[:300]}") from None
    except (OSError, ValueError) as error:
        raise ModelError(f"Connection problem: {error}") from None
    choice = (data.get("choices") or [{}])[0]
    problem = data.get("error") or choice.get("error")
    if problem or not choice.get("message"):
        raise ModelError(f"Provider error: {str(problem)[:300]}")
    return choice["message"], data.get("model") or body["model"]


def parse_json(text):
    """The answer must hold one JSON object; a code fence or a short preface is tolerated."""
    text = text or ""
    start, end = text.find("{"), text.rfind("}")
    if start < 0:
        raise ValueError("The model did not return a JSON object")
    return json.loads(text[start:end + 1])


def converse(url, key, model, system, payload, tools):
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    calls = []
    for _ in range(MAX_TURNS):
        body = {"model": model, "messages": messages}
        if tools:
            body["tools"] = [{"type": "function", "function": t["spec"]} for t in tools.values()]
        message, served = post(url, key, body)
        if not message.get("tool_calls"):
            return parse_json(message.get("content")), calls, served
        messages.append(message)
        for call in message["tool_calls"]:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
                if name not in tools:
                    raise ValueError(f"Tool {name} is not available to this agent")
                result = tools[name]["run"](**args)
            except (KeyError, TypeError, ValueError) as error:
                args, result = call["function"].get("arguments"), {"error": str(error)}
            calls.append({"tool": name, "args": args})
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(result, ensure_ascii=False)})
    raise ModelError("Too many tool calls without a final answer")


def ask(system, payload, tools=None):
    """Try every configured model, twice. Returns (answer, tool calls)."""
    last = None
    for attempt in range(2):
        for provider, key, url, model in candidates():
            if provider in exhausted:
                continue
            try:
                answer, calls, served = converse(url, key, model, system, payload, tools or {})
                used_models.append(f"{provider}/{served}")
                return answer, calls
            except (ModelError, ValueError) as error:
                last = error
                if "per-day" in str(error):
                    exhausted.add(provider)
                print(f"    {model}: {str(error)[:160]}")
        time.sleep(0 if attempt else 15)
    raise ModelError(f"No model answered. Last problem: {last}")
