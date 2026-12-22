"""Standard API-equivalent text token prices in USD per million tokens.

Checked 2026-12-13 against https://developers.openai.com/api/docs/pricing
and https://developers.openai.com/api/docs/guides/prompt-caching.
"""
import math
import re


USAGE_PERIODS = (7, 14, 30)


def period_costs(daily, through):
    """Combine oldest-first daily summaries for instant, independent display changes."""
    result = {}
    for days in USAGE_PERIODS:
        window = daily[-days:]
        result[str(days)] = {
            "usd": math.fsum(row["usd"] for row in window),
            "priced": sum(row["priced"] for row in window),
            "freeReviews": sum(row.get("freeReviews", 0) for row in window),
            "skipped": sum(row["skipped"] for row in window),
            "missingModels": sorted({name for row in window for name in row["missingModels"]}),
            "through": through.isoformat(),
        }
    return result

# Input, cached input, output. Long-context models use the published multipliers
# above 272,000 input tokens (including cached input) for the whole request.
WRITE_PRICING = {
    "gpt-6.3-astra": (8, .40, 40),
    "gpt-6.2-astra": (8, .40, 40),
    "gpt-6.2-sol": (2, .10, 10),
    "gpt-6.1-terra": (1, .05, 5),
    "gpt-6.1-sol": (2, .10, 10),
    "gpt-6-astra": (10, 1, 50),
    "gpt-6-sol": (2, .20, 10),
    "gpt-6-luna": (.10, .01, .50),
    "gpt-5.6-sol": (5, .50, 30),
    "gpt-5.6-terra": (2, .20, 12),
    "gpt-5.6-luna": (.20, .02, 1.20),
    "gpt-6-cyber": (20, 2, 100),
    "gpt-5.6-cyber": (12.50, 1.25, 75),
    "gpt-6-rosalind": (10, 1, 50),
    "gpt-6.2-astra-law": (8, .40, 40),
    "gpt-6.3-astra-healthcare": (8, .40, 40),
    "gpt-6.2-astra-healthcare": (8, .40, 40),
    "gpt-6.2-sol-healthcare": (2, .10, 10),
    "gpt-6.1-terra-healthcare": (1, .05, 5),
    "gpt-6-luna-healthcare": (.10, .01, .50),
}
LONG_CONTEXT = {
    **WRITE_PRICING,
    "gpt-6-astra-law": (10, 1, 50),
    "gpt-6-astra-healthcare": (10, 1, 50),
    "gpt-6.1-sol-healthcare": (2, .10, 10),
    "gpt-5.5-pro": (30, None, 180),
    "gpt-5.4-pro": (30, None, 180),
    "gpt-5.5": (5, .50, 30),
    "gpt-5.4": (2.50, .25, 15),
}
FLAT = {
    "gpt-5.5-cyber-preview": (12.50, 1.25, 75),
    "gpt-rosalind-research": (5, .50, 25),
    "gpt-rosalind-discovery": (5, .50, 25),
    "gpt-5.2-pro": (21, None, 168),
    "gpt-5.3-codex": (1.75, .175, 14),
    "gpt-5.2-codex": (1.75, .175, 14),
    "gpt-5.1-codex-max": (1.25, .125, 10),
    "gpt-5.1-codex": (1.25, .125, 10),
    "gpt-5-codex": (1.25, .125, 10),
    "gpt-5.1-codex-mini": (.25, .025, 2),
    "gpt-5.4-mini": (.75, .075, 4.50),
    "gpt-5.4-nano": (.20, .02, 1.25),
    "gpt-5.2": (1.75, .175, 14),
    "gpt-5.1": (1.25, .125, 10),
    "gpt-5": (1.25, .125, 10),
    "gpt-5-mini": (.25, .025, 2),
    "gpt-5-nano": (.05, .005, .40),
}


def valid_counts(*counts):
    return all(type(value) is int and value >= 0 for value in counts)


def cache_writes(usage, details):
    # Codex can provide only an aggregate. Never guess a nonzero write's lifetime.
    breakdown = details.get("cache_write_tokens_details")
    short = long = 0
    if breakdown is not None:
        if not isinstance(breakdown, dict):
            return None
        short = breakdown.get("ttl_30m_tokens")
        long = breakdown.get("ttl_12h_tokens")
        if not valid_counts(short, long):
            return None
    for count in (usage.get("cache_write_input_tokens", short + long),
                  details.get("cache_write_tokens", short + long)):
        if not valid_counts(count) or count != short + long:
            return None
    return short, long


def estimate(model, usage):
    if not isinstance(model, str) or not isinstance(usage, dict):
        return None
    name = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model)
    rates = LONG_CONTEXT.get(name) or FLAT.get(name)
    details = usage.get("input_tokens_details", {})
    if not rates or not isinstance(details, dict):
        return None
    inputs, outputs, total = (usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens"))
    cached = usage.get("cached_input_tokens", details.get("cached_tokens"))
    writes = cache_writes(usage, details)
    if not valid_counts(inputs, cached, outputs, total) or writes is None:
        return None
    if details.get("cached_tokens", cached) != cached or (cached and rates[1] is None):
        return None
    short, long = writes
    ordinary = inputs - cached - short - long
    if ordinary < 0 or (short + long > 0 and name not in WRITE_PRICING):
        return None
    if total != inputs + outputs:
        reasoning = usage.get("reasoning_output_tokens")
        if type(reasoning) is not int or reasoning < 0 or total != inputs + outputs + reasoning:
            return None
        outputs += reasoning
    input_rate, cache_rate, output_rate = rates
    input_cost = (ordinary + 1.25 * short + 2.5 * long) * input_rate + cached * (cache_rate or 0)
    if name in LONG_CONTEXT and inputs > 272_000:
        input_cost *= 2
        output_rate *= 1.5
    return (input_cost + outputs * output_rate) / 1_000_000
