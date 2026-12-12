"""Standard API-equivalent text token prices in USD per million tokens.

Source: https://developers.openai.com/api/docs/pricing (2026-12-02).
"""
import re

# Input, cached input, output. Long-context models use the published multipliers
# above 272,000 input tokens (including cached input) for the whole request.
LONG_CONTEXT = {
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
    "gpt-5.5": (5, .50, 30),
    "gpt-5.4": (2.50, .25, 15),
}
FLAT = {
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


def estimate(model, usage):
    name = re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model or "")
    rates = LONG_CONTEXT.get(name) or FLAT.get(name)
    inputs, cached, outputs, total = (usage.get(k) for k in
        ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"))
    if not rates or any(type(v) is not int or v < 0 for v in (inputs, cached, outputs, total)):
        return None
    if cached > inputs or usage.get("cache_write_input_tokens"):
        # A combined cache-write counter does not identify the purchased retention tier.
        return None
    if total != inputs + outputs:
        reasoning = usage.get("reasoning_output_tokens")
        if type(reasoning) is not int or reasoning < 0 or total != inputs + outputs + reasoning:
            return None
        outputs += reasoning
    ir, cr, outr = rates
    if name in LONG_CONTEXT and inputs > 272_000:
        ir, cr, outr = ir * 2, cr * 2, outr * 1.5
    return ((inputs - cached) * ir + cached * cr + outputs * outr) / 1_000_000
