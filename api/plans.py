"""What each plan includes. There is no payment code: an administrator sets the plan by hand.

Selling the premium plan needs a payment provider, its webhook handler and terms of sale.
"""
PLANS = {
    "free": {"label": "Free", "emailAlerts": 3},
    "premium": {"label": "Premium", "emailAlerts": 25},
}


def alert_limit(plan: str) -> int:
    return PLANS.get(plan, PLANS["free"])["emailAlerts"]
