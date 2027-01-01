"""Change finished notes: apply the teacher's edits, or have the AI write one section again. Both return a new document."""
import copy

from .generate import GLOSSARY, GenerateError, _question, _write, check_answer, check_sums, hide_solutions, make_chunks, rewrite_prompt

BAD_SUM = "Check this calculation"


def _finish(old, sections, title=None, warnings=(), looked_at=()):
    """New document with fresh sums, coverage and warnings. `looked_at` holds names such as Q3 whose old warnings no longer apply."""
    stale = lambda w: w.startswith(BAD_SUM) or any(f" to {q}. " in w or f" of {q} is missing" in w for q in looked_at)
    now, before = {x for s in sections for x in s["sources"]}, {x for s in old["sections"] for x in s["sources"]}
    c = old["coverage"]
    return {**old, "title": title or old["title"], "sections": sections,
            "warnings": [w for w in old["warnings"] if not stale(w)] + list(warnings) + check_sums(sections),
            "coverage": {**c, "unused": sorted((set(c["unused"]) | before) - now), "partly": [u for u in c["partly"] if u in now]}}


def _asked(section):
    return {q for q in (_question({"label": x}) for x in section["sources"]) if q}


def apply(doc, title, changed):
    """changed: [{"index": place in the current notes, "title", "blocks"}] in the new order. Raises GenerateError if it cannot be used."""
    try:
        old = [doc["sections"][int(s["index"])] for s in changed if int(s["index"]) >= 0]
        raw = {"title": str(title), "sections": [{**s, "source_ids": []} for s in changed]}
        if len(old) != len(changed) or len({int(s["index"]) for s in changed}) != len(old):
            raise ValueError
        title, clean = check_answer(raw, (), doc["images"])
    except (GenerateError, KeyError, TypeError, ValueError, IndexError):
        raise GenerateError("These changes could not be saved. Keep at least one block, and use only numbers in the values of a bar chart.") from None
    out, looked_at = [], set()
    for was, new in zip(old, clean):
        blocks = [b for b in new["blocks"] if b["type"] not in ("paragraph", "subheading") or b["text"].strip()]
        if blocks != was["blocks"]:
            looked_at |= _asked(was)
        if blocks or was["notes"]:
            out.append({**was, "title": GLOSSARY if was["title"] == GLOSSARY else new["title"], "blocks": blocks})
    return _finish(doc, out, title, looked_at=looked_at)


def redo(doc, index, request, provider, progress=lambda message, fraction: None, cancel=None, **kw):
    """Have the AI write section `index` again from the same source text."""
    if not 0 <= index < len(doc["sections"]) or not doc["sections"][index].get("source_ids"):
        raise GenerateError("This section has no source text, so it cannot be written again.")
    was = doc["sections"][index]
    others = [s for i, s in enumerate(doc["sections"]) if i != index]
    units = [u for u in doc["units"] if u["id"] in was["source_ids"]]
    shared = [s for s in others if set(s.get("source_ids", ())) & set(was["source_ids"])]
    # shortcut: a very long unit is sent whole in one call; split it when a model with little room needs that.
    chunk = [pair for part in make_chunks(units) for pair in part]
    elsewhere = {b["image_id"] for s in others for b in s["blocks"] if b["type"] == "image"}
    images = {i: im for i, im in doc["images"].items() if i not in elsewhere}
    _, new = _write(provider, rewrite_prompt(chunk, doc["title"], was["title"], [s["title"] for s in shared], request, doc.get("solve", False)), chunk,
                    {u["id"] for u in units}, images, lambda sec, again: progress(f"Writing the section again with {provider}{again}: {sec} s", 0.3),
                    cancel, whole=not shared and not request.strip(), **kw)  # "shorter" may leave things out
    warnings = hide_solutions([*new, *copy.deepcopy(shared)], units)
    label, out = {u["id"]: u["label"] for u in units}, []
    for s in new:
        blocks = [b for b in s["blocks"] if b["type"] != "glossary"]  # the terms table of the notes stays as it is
        if blocks:
            ids = s["source_ids"] or was["source_ids"]
            out.append({"title": s["title"], "source_ids": ids, "sources": [label[i] for i in ids], "blocks": blocks, "notes": []})
    if not out:
        raise GenerateError("The AI returned nothing for this section, so it was not changed. Try again.")
    out[0]["notes"] = was["notes"]
    shown = {b["image_id"] for s in out for b in s["blocks"] if b["type"] == "image"}
    out[-1]["blocks"] += [b for b in was["blocks"] if b["type"] == "image" and b["image_id"] not in shown]
    return _finish(doc, [*doc["sections"][:index], *out, *doc["sections"][index + 1:]], warnings=warnings, looked_at=_asked(was))
