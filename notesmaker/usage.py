"""What the AI used for one run: calls, tokens, credits and cost, as each provider reports them."""
COUNTS = ("input", "output", "cached", "thinking", "cost", "credits", "seconds")


class Usage:
    def __init__(self):
        self.calls = []

    def add(self, **call):
        """One finished AI call. `input` includes the cached tokens. A field that the provider does not report stays out."""
        self.calls.append({k: v for k, v in call.items() if v or (v == 0 and k in COUNTS)})

    def total(self):
        calls = list(self.calls)  # other threads can add while this runs
        sums = {k: sum(c[k] for c in calls if k in c) if any(k in c for c in calls) else None for k in COUNTS}
        return {**sums, "calls": len(calls), "models": list(dict.fromkeys(c["model"] for c in calls if "model" in c)),
                "silent": sum("input" not in c for c in calls), "estimated": any(c.get("estimated") for c in calls)}

    def line(self):
        t = self.total()
        parts = [f"{t['calls']} AI call(s)", ", ".join(t["models"])]
        parts.append(f"{t['input']:,} tokens in, {t['output'] or 0:,} out" if t["input"] is not None else "tokens not reported")
        parts.append(f"{t['credits']:.2f} AI credits" if t["credits"] is not None else f"about ${t['cost']:.4f} at list price" if t["cost"] else "")
        return "; ".join(p for p in parts if p)


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def _fields(**values):
    return {k: _number(v) for k, v in values.items() if _number(v) is not None}


def _part(data, *path):
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def claude(reply):
    u = _part(reply, "usage")
    if not isinstance(u, dict):
        return {}
    tokens = [_number(u.get(k)) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    models = _part(reply, "modelUsage")
    return {"model": ", ".join(models) if isinstance(models, dict) else "",
            **_fields(input=sum(tokens), cached=tokens[1], output=u.get("output_tokens"), thinking=_part(u, "output_tokens_details", "thinking_tokens"), cost=reply.get("total_cost_usd"))}


def codex(events, model=""):
    """Codex does not name its model here, so this is the one that was asked for. Its input already includes the cached tokens."""
    done = [e["usage"] for e in events if e.get("type") == "turn.completed" and isinstance(e.get("usage"), dict)]
    u = done[-1] if done else {}
    return {"model": model or "Codex default model", **_fields(input=u.get("input_tokens"), cached=u.get("cached_input_tokens"), output=u.get("output_tokens"), thinking=u.get("reasoning_output_tokens"))}


def copilot(report):
    """The input already includes the cached tokens. One AI credit is 1,000,000,000 "nano AIU"."""
    models = _part(report, "modelMetrics")
    if not isinstance(models, dict) or not models:
        return {}
    add = lambda key: sum(_number(_part(m, "usage", key)) or 0 for m in models.values())
    nano = _number(report.get("totalNanoAiu"))
    return {"model": ", ".join(models), **_fields(input=add("inputTokens"), cached=add("cacheReadTokens"), output=add("outputTokens"), thinking=add("reasoningTokens"),
                                                 credits=None if nano is None else nano / 1e9)}


def web(data):
    """The last usage report in a streamed answer, in the OpenAI or the Ollama form. Returns {} when this piece has none."""
    u = data.get("usage")
    if isinstance(u, dict):
        return _fields(input=u.get("prompt_tokens"), output=u.get("completion_tokens"), cached=_part(u, "prompt_tokens_details", "cached_tokens"),
                       thinking=_part(u, "completion_tokens_details", "reasoning_tokens"), cost=u.get("cost"))
    return _fields(input=data.get("prompt_eval_count"), output=data.get("eval_count"))
