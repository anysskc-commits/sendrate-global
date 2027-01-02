"""What each plan includes. There is no payment code: an administrator sets the plan by hand.

Selling the premium plan needs a payment provider, its webhook handler and terms of sale.
FEATURES is the single list that server code and the pricing page can be checked against. "built" says whether it exists today.
"""
PLANS = {
    "free": {"label": "Free", "emailAlerts": 3},
    "premium": {"label": "Premium", "emailAlerts": 25},
}
FEATURES = {
    "comparison": {"plan": "free", "built": True, "data": "live quotes, published-rates.json"},
    "corridor_access": {"plan": "free", "built": True, "data": "coverage.json"},
    "past_prices": {"plan": "free", "built": True, "data": "benchmark-XX.json (World Bank, CC BY 4.0)"},
    "rate_alerts": {"plan": "premium", "built": True, "data": "alerts table; the free plan has a smaller number"},
    "rate_history": {"plan": "premium", "built": False, "data": "history-XX.json, public today"},
    "corridor_analytics": {"plan": "premium", "built": False, "data": "history-XX.json, coverage.json"},
    "corridor_report": {"plan": "b2b", "built": False, "data": "history-XX.json, acquisition.json, source-health.json"},
}


def alert_limit(plan: str) -> int:
    return PLANS.get(plan, PLANS["free"])["emailAlerts"]
