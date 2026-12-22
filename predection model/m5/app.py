"""Local-only ShopPilot dashboard. Run with py -3.11 app.py."""
import io
import json
import math
import sys
from pathlib import Path
from threading import Timer
import webbrowser

import pandas as pd
from flask import Flask, jsonify, request, send_file
from werkzeug.serving import make_server

from advisor import recommend
from merchant import DEST, KEY, forecast
from portable import DAYS

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, static_folder="web", static_url_path="/web")
app.config.update(MAX_CONTENT_LENGTH=12 * 1024 * 1024,
                  TRUSTED_HOSTS=["127.0.0.1", "localhost"])


@app.after_request
def protect(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.errorhandler(413)
def too_large(_):
    return jsonify(error="Select a CSV under 12 MB."), 413


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/template")
def template():
    return send_file(ROOT / "merchant_template.csv", as_attachment=True)


def analyze(data, date=None):
    if data.empty or not {*KEY, "date", "units"}.issubset(data):
        raise ValueError("Provide store_id, item_id, date and units for 84 days.")
    data["date"] = pd.to_datetime(data.date, format="%Y-%m-%d")
    if data.date.isna().any():
        raise ValueError("Every row needs a date in YYYY-MM-DD format.")
    if date:
        start = pd.to_datetime(date, format="%Y-%m-%d")
    else:
        end = data.date.max()
        start = end - pd.Timedelta(days=end.weekday())
        if end.weekday() == 6:
            start += pd.Timedelta(days=7)
    if pd.isna(start) or start.weekday() != 0:
        raise ValueError("Choose a Monday as the start of the forecast.")
    first = start - pd.Timedelta(days=DAYS)
    history = data.loc[(data.date >= first) & (data.date < start)].copy()
    if history.date.nunique() != DAYS:
        raise ValueError(f"Include every date from {first.date()} through {(start-pd.Timedelta(days=1)).date()} for this forecast.")
    if len(history) > 2000 * DAYS:
        raise ValueError("Use at most 2,000 store and item pairs per import.")
    history["units"] = pd.to_numeric(history.units)
    if "price" in history:
        history["price"] = pd.to_numeric(history.price)
    history = history.sort_values(KEY + ["date"])
    result = forecast(history, start, explain_predictions=True)
    groups = history.groupby(KEY, sort=False)
    rows = []
    for record in result.to_dict("records"):
        series = groups.get_group((record["store_id"], record["item_id"]))
        record["daily"] = series.units.tolist()
        record["prices"] = ([None if pd.isna(v) else float(v) for v in series.price]
                            if "price" in series else [None] * DAYS)
        if pd.isna(record.get("region_id")):
            record["region_id"] = None
        record["drivers"] = json.loads(record.pop("contributions_json"))
        rows.append(record)
    return rows


def order_plan(expected, stock, incoming, safety, pack):
    """Quantities available at opening. Round only the shortfall to a full pack."""
    if type(expected) not in (int, float) or not 0 <= expected <= 1e10:
        raise ValueError("Expected demand must be a finite nonnegative quantity.")
    if any(type(n) is not int or not 0 <= n <= 10**9 for n in (stock, incoming, safety, pack)) or not pack:
        raise ValueError("Use whole nonnegative quantities and a pack size of at least 1.")
    gap = max(0, expected + safety - stock - incoming)
    quantity = math.ceil(gap / pack) * pack
    return dict(quantity=quantity, packs=quantity // pack, available=stock+incoming,
                remaining=stock + incoming + quantity - expected)


@app.get("/api/demo")
def demo():
    history = pd.read_csv(DEST / "example_m5_history.csv")
    return jsonify(analyze(history, "2016-05-23"))


@app.post("/api/<action>")
def process(action):
    if not request.is_json or request.headers.get("Sec-Fetch-Site") == "cross-site":
        return jsonify(error="Use the local dashboard."), 400
    try:
        body = request.get_json()
        if not isinstance(body, dict):
            raise ValueError("Invalid input.")
        if action in ("plan", "recommend"):
            inputs = {k: body[k] for k in ("expected", "stock", "incoming", "safety", "pack")}
            plan = order_plan(**inputs)
            if action == "plan":
                return jsonify(plan)
            advice = recommend(inputs, plan, body.get("language", "en"), body.get("recent"))
            return jsonify(plan=plan, **advice)
        if action == "upload":
            frame = pd.read_csv(io.StringIO(body["csv"]), dtype={k: str for k in KEY + ["region_id"]},
                                keep_default_na=False, na_values=[""])
            return jsonify(analyze(frame, body.get("start")))
        if action == "edit":
            start = pd.to_datetime(body["start"], format="%Y-%m-%d")
            frame = pd.DataFrame(dict(store_id=body["store_id"], item_id=body["item_id"],
                                      region_id=body.get("region_id"), units=body["daily"],
                                      price=body["prices"], date=pd.date_range(end=start-pd.Timedelta(days=1), periods=DAYS)))
            return jsonify(analyze(frame, str(start.date()))[0])
        return jsonify(error="Unknown operation"), 404
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        return jsonify(error=str(exc)[:250] or "Please check your inputs."), 400


if __name__ == "__main__":
    # A cold model load must not block inventory edits or normal forecasts.
    server = make_server("127.0.0.1", 5187, app, threaded=True)
    url = "http://127.0.0.1:5187"
    print(f"ShopPilot AI is running at {url}. Press Ctrl+C to stop.", flush=True)
    if "--open" in sys.argv:
        Timer(0.5, webbrowser.open, args=(url,)).start()
    server.serve_forever()

