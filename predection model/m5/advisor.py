"""Inventory advice from a local Ollama model, separate from the order calculation."""
import http.client
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

MODEL = "qwen2.5:7b"
LANGUAGES = {"en": "plain English", "fr": "French", "ar": "Modern Standard Arabic",
             "ary": "Moroccan Darija"}
# The small model can rank risks more reliably than it writes Moroccan Arabic.
DARIJA = {
    "stock": "عدّ السلعة اللي عندك وقارنها مع الكمية المسجلة، باش تبني القرار ديالك على الستوك الصحيح.",
    "demand": "راقب شحال كتبِيع كل نهار وقارن المبيعات مع التوقع ديال السيمانة. إلا تبدلات الوتيرة، راجع الخطة.",
    "incoming": "تأكد مع المورّد باللي السلعة اللي فالطريق غادي توصل قبل بداية السيمانة، حيت راه محسوبة فالستوك المتوفر.",
    "delivery": "قبل ما تأكد الطلبية، سول المورّد واش يقدر يوصل السلعة قبل بداية السيمانة. إلا غادي يتأخر، راجع الخطة.",
    "pack": "تأكد من عدد القطع فكل كرتونة ومن البلاصة اللي عندك. الحساب كيدير كراتن كاملين وهادشي يقدر يخلي عندك فائض.",
    "buffer": "ما حددتي حتى احتياط. شوف واش خاصك تخلي شوية ديال السلعة إلا تزاد الطلب فجأة.",
}
_LOCK = threading.Lock()


def _chat(payload):
    # Connect directly to loopback, ignoring system proxy settings and redirects.
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        conn.request("POST", "/api/chat", body=json.dumps(payload),
                     headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status == 404:
            raise RuntimeError("Install the local model with ollama pull qwen2.5:7b.")
        if response.status != 200:
            raise RuntimeError("Ollama could not run Qwen. Check available memory and retry.")
        answer = json.loads(response.read(65536))
        if not answer.get("done") or answer.get("done_reason") == "length":
            raise ValueError("Incomplete answer")
        return json.loads(answer["message"]["content"])
    finally:
        conn.close()


def _start_local():
    binary = shutil.which("ollama")
    if not binary and os.name == "nt":
        installed = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe"
        if installed.is_file():
            binary = str(installed)
    if not binary:
        raise RuntimeError("Start Ollama locally and install qwen2.5:7b to enable AI advice.")
    subprocess.Popen([binary, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                     env=dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1"))


def _generate(payload):
    try:
        return _chat(payload)
    except ConnectionRefusedError:
        _start_local()
    for _ in range(20):
        time.sleep(.4)
        try:
            return _chat(payload)
        except ConnectionRefusedError:
            continue
    raise RuntimeError("Could not start the local Ollama service. Start Ollama and retry.")


def recommend(inputs, plan, language="en", recent=None):
    """Rank relevant checks and explain one. Only approved numeric facts leave Flask."""
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError("Unsupported recommendation language.")
    facts = {key: inputs[key] for key in ("expected", "stock", "incoming", "safety", "pack")}
    facts.update(plan)
    if recent is not None:
        if not isinstance(recent, list) or len(recent) != 4 or any(
                type(v) not in (float, int) or not 0 <= v <= 1e10 for v in recent):
            raise ValueError("Provide four nonnegative weekly sales totals.")
        facts["last_four_weeks_oldest_first"] = recent
    # The model chooses a real review action, never the order quantity.
    actions = {
        "stock": "Verify physical stock against the recorded available count.",
        "demand": "Track sales against the forecast during the week.",
    }
    if inputs["incoming"]:
        actions["incoming"] = "Check that confirmed deliveries will arrive before the week starts."
    if plan["quantity"]:
        actions["delivery"] = "Verify the supplier can deliver before the week starts."
        if inputs["pack"] > 1 and plan["remaining"] > inputs["safety"]:
            actions["pack"] = "Check pack size and space for extra stock from pack rounding."
    if not inputs["safety"]:
        actions["buffer"] = "Review the lack of safety stock against demand uncertainty."
    if plan["available"] < inputs["expected"]:
        status = "Opening stock falls short of forecast sales. Timely replenishment matters."
    elif plan["quantity"]:
        status = "Opening stock covers forecast sales but falls short of the safety target."
    else:
        status = "Opening stock already covers sales and safety stock. No order is needed."
    if inputs["incoming"]:
        status += " Opening stock includes a scheduled delivery. Check its timing."
    else:
        status += " No prior deliveries are scheduled. Do not mention incoming shipments."
    payload = {
        "model": MODEL, "stream": False, "keep_alive": "5m",
        "options": {"temperature": 0, "num_predict": 210, "num_ctx": 2048},
        "format": {"type": "object", "additionalProperties": False,
                   "properties": {"priority": {"type": "string", "enum": list(actions)},
                                  "advice": {"type": "string"}},
                   "required": ["priority", "advice"]},
        "messages": [
            {"role": "system", "content": (
                "You advise a small retailer. Select the most useful review action for this "
                "specific inventory scenario. Return JSON with priority (action key) and advice. "
                "Write advice in " + LANGUAGES[language] + ". Give a brief reason tied to the "
                "stock position and a practical instruction for that action, in two short sentences. "
                "Use the supplied status to prioritize a specific risk over generic advice. "
                "Use no numbers or quantities. Never propose or change an order, invent causes, "
                "or claim any action was performed. Do not repeat field names. The app displays "
                "the calculated order separately. Expected means forecast units for the next week. "
                "Available includes incoming stock. Remaining is AFTER the suggested order and sales. "
                "The plan assumes immediate delivery.")},
            {"role": "user", "content": json.dumps(dict(status=status, facts=facts, actions=actions))},
        ],
    }
    if language == "ary":
        del payload["format"]["properties"]["advice"]
        payload["format"]["required"] = ["priority"]
        payload["messages"][0]["content"] = (
            "You advise a retail shop. Select the most useful action based on the stock position, "
            "safety stock and recent demand. Prefer scenario-specific checks over generic ones. "
            "Return just the chosen priority key as JSON.")
    if not _LOCK.acquire(blocking=False):
        return dict(source="fallback", message="Qwen is busy. Try again shortly.")
    try:
        result = _generate(payload)
        action = result["priority"]
        if action not in actions:
            raise ValueError("Unavailable action")
        text = DARIJA[action] if language == "ary" else result["advice"].strip()
        if (not 8 <= len(text) <= 600
                or any(c.isdigit() for c in text)
                or (language == "ar" and not any("\u0621" <= c <= "\u064a" for c in text))):
            raise ValueError("Invalid advice")
        return dict(source="ollama", model=MODEL, priority=action, advice=text,
                    wording="localized" if language == "ary" else "generated")
    except RuntimeError as exc:
        return dict(source="fallback", message=str(exc))
    except (OSError, http.client.HTTPException):
        return dict(source="fallback", message="Local AI did not respond. Check Ollama and retry.")
    except (ValueError, AttributeError, TypeError, KeyError):
        return dict(source="fallback", message="Qwen returned unusable advice. Try again.")
    finally:
        _LOCK.release()

