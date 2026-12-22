"""Explain a Poisson LightGBM forecast locally using native TreeSHAP."""
import json

import numpy as np
import pandas as pd


def describe(name, value):
    if not np.isfinite(value):
        return f"Missing {name.replace('_', ' ')} information"
    quantity = "1 unit" if value == 1 else f"{value:g} units"
    if name.startswith("lag_"):
        week = int(name.split("_")[1])
        period = "last week" if week == 1 else f"{week} weeks ago"
        return f"Sales {period} ({quantity})"
    if name.startswith("mean_"):
        return f"The {name[5:]}-week average ({value:.2f} units per week)"
    if name.startswith("std_"):
        return f"Weekly sales variability over {name[4:]} weeks (standard deviation {value:.2f} units)"
    if name.startswith("active_weeks_"):
        return f"Sales in {value:g} of the last {name[13:]} weeks"
    if name == "days_since_sale":
        if value > 84:
            return "No sales in the last 84 days"
        return "A sale yesterday" if value == 1 else f"The last sale {value:g} days ago"
    return {
        "active_days_28": f"Sales on {value:g} of the last 28 days",
        "change_4": f"The change in weekly sales between four-week periods ({value:+.2f} units)",
        "peak_day_28": f"The highest daily sales in 28 days ({quantity})",
        "recent_3_days": f"Sales in the past three days ({quantity})",
        "relative_price": f"The latest price relative to the eight-week average ({value:.2f} times)",
        "price_change": f"The latest weekly price change ({value:+.1%})",
    }[name]


def explain(model, features, forecasts):
    """Return merchant text plus all feature attributions, in input row order."""
    if model.params.get("objective") != "poisson":
        raise ValueError("The multiplier explanation requires a Poisson model")
    contributions = model.predict(features, pred_contrib=True, validate_features=True,
                                  num_threads=8)
    # LightGBM returns a raw baseline in the final column. Poisson uses a log link.
    predictions = np.asarray(forecasts, dtype=float)
    if (predictions.shape != (len(features),) or not np.isfinite(contributions).all()
            or not np.isfinite(predictions).all()
            or not np.allclose(np.exp(contributions.sum(axis=1)), predictions,
                               rtol=1e-8, atol=1e-10)):
        raise ValueError("Explanation does not reproduce the forecast")
    names = list(features.columns)
    rows = []
    for data, phi, units in zip(features.to_numpy(), contributions, predictions):
        baseline = float(np.exp(phi[-1]))
        parts = []
        for j in np.argsort(-np.abs(phi[:-1]), kind="stable"):
            value = float(data[j])
            parts.append(dict(feature=names[j], value=value if np.isfinite(value) else None,
                              log_contribution=float(phi[j]), multiplier=float(np.exp(phi[j]))))
        signals = {"up": [], "down": []}
        for part in parts[:3]:
            effect = part["log_contribution"]
            if abs(effect) < 1e-10:
                continue
            label = describe(part["feature"], part["value"] if part["value"] is not None else np.nan)
            direction = "up" if effect > 0 else "down"
            signals[direction].append(label[0].lower() + label[1:])
        sentences = []
        for direction, labels in signals.items():
            if not labels:
                continue
            combined = " and ".join(labels) if len(labels) < 3 else ", ".join(labels[:-1]) + ", and " + labels[-1]
            sentences.append(f"The estimate moved {direction} based on {combined}.")
        rows.append(dict(
            reference_units=baseline,
            explanation=(f"The model forecasts {units:.2f} units for the next seven days, "
                         f"compared with its reference of {baseline:.2f} units. " + " ".join(sentences)).strip(),
            contributions_json=json.dumps(parts, allow_nan=False, separators=(",", ":"))))
    return pd.DataFrame(rows, index=features.index)

