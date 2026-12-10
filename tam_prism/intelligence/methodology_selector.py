"""Rule + (optional) AI recommendation of the calculation method. The user always decides."""
from __future__ import annotations

from domain import config


def recommend(service_name: str) -> tuple[str, str]:
    for s in config.industries()["services"]:
        if s["name"] == service_name:
            m = s["default_method"]
            reason = {"bottom_up": "B2B account-based market: eligible customers × spend.",
                      "volume": "Transaction / capacity market: volume × revenue per unit.",
                      "top_down": "Expenditure-led market: relevant expenditure × category share × geography share."}[m]
            return m, reason
    return "bottom_up", "Default for service markets with countable customers."


def resolve(market: dict) -> tuple[str, str]:
    choice = market.get("method_choice", "auto")
    if choice != "auto" and choice in config.methods():
        return choice, "Method chosen by the user."
    return recommend(market.get("service", ""))
