"""From Abdullah smartcampus/evaluation/journal.py at c14e512."""

def estimate_cost(usage, rates):
    if not rates or not usage:
        return None
    inputs = usage.get("prompt_tokens", usage.get("input_tokens", usage.get("promptTokenCount")))
    outputs = usage.get("completion_tokens", usage.get("output_tokens"))
    if outputs is None and "candidatesTokenCount" in usage:
        outputs = usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
    if inputs is None or outputs is None:
        return None
    return (inputs*rates[0] + outputs*rates[1])/1_000_000
