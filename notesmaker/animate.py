"""Animations. The AI chooses a kind and its data; this file works out every frame, and web/notes.html only draws them.
So nothing the AI writes is run as code, and the PDF can show the same steps as text."""
import math
import random
import re
import textwrap

W = 400  # width of the drawing; web/notes.html scales it


class Scene:
    """Things to draw, and what changes in each frame."""
    def __init__(self, height):
        self.height, self.items, self.base, self.now, self.frames = height, [], {}, {}, []

    def add(self, name, shape, **look):
        self.items.append([name, shape, look])
        self.base[name], self.now[name] = look, dict(look)

    def set(self, name, **look):
        self.now[name].update(look)

    def frame(self, say, pulses=()):
        changed = {n: {k: v for k, v in look.items() if v != self.base[n].get(k)} for n, look in self.now.items()}
        self.frames.append({"say": say, "set": {n: c for n, c in changed.items() if c}, "pulses": [[round(x, 1) for x in p] for p in pulses]})


def need(ok):
    if not ok:
        raise ValueError


def plain(text):
    return " ".join(re.sub(r"\\[()]|\*\*|[`{}\\]", "", text).split())


def lines(text, width, most=2):
    out = textwrap.wrap(plain(text), max(4, int(width)))
    return out[:most - 1] + [out[most - 1][:max(3, int(width) - 1)] + "…"] if len(out) > most else out


def whole(values):
    need(all(float(v).is_integer() for v in values))
    return [int(v) for v in values]


def _network(b, back):
    sizes = whole(b["values"])
    need(2 <= len(sizes) <= 6 and min(sizes) >= 1)
    n, drawn = len(sizes), [min(s, 6) for s in sizes]
    given = [plain(x) for x in b["labels"]]
    names = given if len(given) == n else ["Input", *(f"Hidden {i}" for i in range(1, n - 1)), "Output"]
    tall = max(drawn) * 34
    s, at = Scene(tall + 62), {}
    for i, d in enumerate(drawn):
        for j in range(d):
            at[i, j] = 38 + 324 * i / (n - 1), 14 + tall / 2 + 34 * (j - (d - 1) / 2)
    wires = lambda i: [(i, a, c) for a in range(drawn[i]) for c in range(drawn[i + 1])]
    for i in range(n - 1):
        for _, a, c in wires(i):
            s.add(f"w{i}.{a}.{c}", "link", at=[*at[i, a], *at[i + 1, c]])
    for (i, j), (x, y) in at.items():
        s.add(f"n{i}.{j}", "node", x=x, y=y, r=11)
    for i, name in enumerate(names):
        s.add(f"t{i}", "text", x=38 + 324 * i / (n - 1), y=tall + 32, t=lines(name, 52 / n) + ([f"{sizes[i]} units"] if sizes[i] > 6 else []))

    def light(i, look):
        for j in range(drawn[i]):
            s.set(f"n{i}.{j}", c=look)

    note = " Large layers show only 6 of their neurons." if max(sizes) > 6 else ""
    light(0, "on")
    s.frame(f"The input values enter the layer “{names[0]}”.{note}")
    for i in range(n - 1):
        for _, a, c in wires(i):
            s.set(f"w{i}.{a}.{c}", c="on")
        light(i, "done")
        light(i + 1, "on")
        s.frame(f"The signals travel to “{names[i + 1]}”. Each neuron adds up its weighted inputs, then applies its activation function.",
                [(*at[i, a], *at[i + 1, c]) for _, a, c in wires(i)])
    if not back:
        s.frame("The last layer holds the prediction of the network.")
        return s
    light(n - 1, "back")
    s.frame("The prediction is compared with the true value. The size of the mistake is the loss.")
    for i in reversed(range(n - 1)):
        for _, a, c in wires(i):
            s.set(f"w{i}.{a}.{c}", c="back")
        if i:
            light(i, "back")
        s.frame(f"The error flows back to “{names[i]}”. It gives the gradient of every weight between “{names[i]}” and “{names[i + 1]}”.",
                [(*at[i + 1, c], *at[i, a]) for _, a, c in wires(i)])
    for i in range(n):
        light(i, "done")
    s.frame("Every weight now moves a small step against its gradient. The next forward pass should have a smaller loss.")
    return s


def _descent(b):
    need(len(b["values"]) == 2)
    w, rate = b["values"]
    need(0 < abs(w) <= 1e4 and 0 < rate <= 1.2)
    path = [w]
    while len(path) < 9 and abs(path[-1]) > abs(w) / 50:
        path.append(path[-1] * (1 - 2 * rate))
    side = max(map(abs, path)) * 1.1
    at = lambda v: (200 + 180 * v / side, 190 - 165 * (v / side) ** 2)
    s = Scene(225)
    s.add("curve", "path", d="M" + "L".join("%.1f %.1f" % at(side * i / 30) for i in range(-30, 31)), c="line")
    s.add("low", "text", x=200, y=214, t=["lowest loss"])
    for i, v in enumerate(path[:-1]):
        s.add(f"p{i}", "link", at=[*at(v), *at(path[i + 1])], c="gone")
    x, y = at(w)
    s.add("ball", "node", x=x, y=y, r=11, c="on")
    s.frame(f"Example with the loss w². Start at w = {w:g}. The loss is {w * w:.4g}.")
    for i, v in enumerate(path[1:]):
        x, y = at(v)
        s.set("ball", x=x, y=y)
        s.set(f"p{i}", c="back")
        old = path[i]
        s.frame(f"Step {i + 1}: the slope is {2 * old:.4g}. Subtract {rate:g} × {2 * old:.4g}, so w = {v:.4g}. The loss is {v * v:.4g}.", [(*at(old), x, y)])
    end = abs(path[-1])
    s.frame("The steps get larger and the loss grows. This learning rate is too large." if end > abs(w) else
            "The ball jumps from side to side and never settles. This learning rate is too large." if end == abs(w) else
            "The slope is now small, so the steps are small too." if end <= abs(w) / 10 else "The loss keeps falling. More steps are needed to reach the lowest point.")
    return s


def _line_fit(b):
    xs, ys = b["values"][::2], b["values"][1::2]
    need(3 <= len(xs) == len(ys) <= 14 and len(set(xs)) > 1 and len(set(ys)) > 1)
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    ends = [my + slope * (x - mx) for x in (x0, x1)]
    y0, y1 = min(y0, *ends), max(y1, *ends)
    at = lambda x, y: (46 + 334 * (x - x0) / (x1 - x0), 185 - 165 * (y - y0) / (y1 - y0))
    s = Scene(230)
    s.add("axis", "path", d="M34 8V197H392", c="axis")
    names = b["labels"] if len(b["labels"]) == 2 else ["x", "y"]
    s.add("names", "text", x=213, y=217, t=[f"{plain(names[1])[:22]} against {plain(names[0])[:22]}"])
    draw = lambda m: "M%.1f %.1fL%.1f %.1f" % (*at(x0, my + m * (x0 - mx)), *at(x1, my + m * (x1 - mx)))
    gap = lambda i, m: "M%.1f %.1fL%.1f %.1f" % (*at(xs[i], ys[i]), *at(xs[i], my + m * (xs[i] - mx)))
    for i in range(len(xs)):
        s.add(f"g{i}", "path", d=gap(i, 0), c="gap")
    s.add("fit", "path", d=draw(0), c="line")
    for i, (x, y) in enumerate(zip(xs, ys)):
        s.add(f"p{i}", "node", x=at(x, y)[0], y=at(x, y)[1], r=6, c="done")
    for turn in (0, .25, .5, .75, 1):
        m = slope * turn
        s.set("fit", d=draw(m))
        for i in range(len(xs)):
            s.set(f"g{i}", d=gap(i, m))
        off = sum((y - my - m * (x - mx)) ** 2 for x, y in zip(xs, ys))
        s.frame(("Start with a flat line at the mean. " if not turn else "This is the best line. No other line has a smaller sum. " if turn == 1 else "Turn the line towards the points. ")
                + f"Slope {m:.4g}, intercept {my - m * mx:.4g}. The dashed gaps squared add up to {off:.4g}.")
    return s


def _clusters(b):
    need(len(b["values"]) == 1)
    k = whole(b["values"])[0]
    need(2 <= k <= 4)
    r = random.Random(4)
    homes = [(90, 60), (310, 65), (300, 205), (95, 200)][:k] if k != 3 else [(90, 65), (310, 75), (200, 205)]
    dots = [(min(385, max(15, r.gauss(x, 32))), min(245, max(15, r.gauss(y, 24)))) for x, y in homes for _ in range(8)]
    mids = [(150 + 32 * i, 120 + 14 * (i % 2)) for i in range(k)]
    s = Scene(260)
    for i, (x, y) in enumerate(dots):
        s.add(f"d{i}", "node", x=x, y=y, r=9)
    for i, (x, y) in enumerate(mids):
        s.add(f"m{i}", "node", x=x, y=y, w=30, h=30, t=["ABCD"[i]], c=f"k{i} big")
    s.frame(f"Example with made-up points. The {k} squares are cluster centres, placed badly on purpose.")
    old = None
    for turn in range(1, 9):
        group = [min(range(k), key=lambda i: math.dist(d, mids[i])) for d in dots]
        if group == old:
            break
        old = group
        for i, g in enumerate(group):
            s.set(f"d{i}", t=["ABCD"[g]], c=f"k{g}")
        s.frame(f"Round {turn}: each point joins its nearest centre. " + ", ".join(f"{'ABCD'[i]} has {group.count(i)}" for i in range(k)) + " points.")
        for i in range(k):
            mine = [d for d, g in zip(dots, group) if g == i]
            if mine:
                mids[i] = tuple(sum(c) / len(mine) for c in zip(*mine))
                s.set(f"m{i}", x=mids[i][0], y=mids[i][1])
        s.frame(f"Round {turn}: each centre moves to the mean of its points.")
    s.frame("No point changes its cluster any more, so the method stops.")
    return s


def _attention(b):
    words, n = [plain(x) for x in b["labels"]], len(b["labels"])
    need(2 <= n <= 7 and len(b["values"]) == n + 1 and all(words))
    focus, weights = whole(b["values"][:1])[0] - 1, b["values"][1:]
    need(0 <= focus < n and min(weights) >= 0 and sum(weights) > 0)
    weights = [w / sum(weights) for w in weights]
    s, step = Scene(235), W / n
    x = lambda i: step * (i + .5)
    for i, w in enumerate(weights):
        s.add(f"l{i}", "link", at=[x(i), 180, 200, 44], c="gone", w=round(1 + 9 * w, 1))
    s.add("ask", "node", x=200, y=26, w=130, h=34, t=lines(words[focus], 14, 1), c="on")
    for i, word in enumerate(words):
        s.add(f"w{i}", "node", x=x(i), y=196, w=step - 6, h=32, t=lines(word, (step - 6) / 7.5, 1))
        s.add(f"v{i}", "text", x=x(i), y=230, t=[""])
    s.frame(f"The word “{words[focus]}” looks at every word and asks how much each one matters to it.")
    for i, w in enumerate(weights):
        s.set(f"l{i}", c="on")
        s.set(f"w{i}", c="done")
        s.set(f"v{i}", t=[f"{w:.2f}"])
        s.frame(f"“{words[i]}” gets the attention weight {w:.2f}." + (" A thicker line means more attention." if not i else ""), [(x(i), 180, 200, 44)])
    top = max(range(n), key=weights.__getitem__)
    s.set(f"w{top}", c="on")
    s.frame(f"The weights add up to 1. “{words[top]}” matters most here. The new meaning of “{words[focus]}” is the weighted sum of all the words.")
    return s


def _convolution(b):
    size = {4: 2, 9: 3}.get(len(b["values"]))
    need(size and max(map(abs, b["values"])) < 100)
    kernel, out, cell = b["values"], 6 - size, 27
    data = [[0, 0, 1, 2, 2], [0, 1, 2, 2, 1], [0, 1, 3, 2, 0], [1, 1, 2, 1, 0], [0, 0, 1, 1, 0]]
    s = Scene(190)
    for name, x, count, value in (("i", 24, 5, lambda r, c: data[r][c]), ("k", 182, size, lambda r, c: kernel[r * size + c]), ("o", 286, out, None)):
        s.add(f"h{name}", "text", x=x - cell / 2 + count * cell / 2, y=20, t=[{"i": "Input", "k": "Filter", "o": "Output"}[name]])
        for r in range(count):
            for c in range(count):
                s.add(f"{name}{r}.{c}", "node", x=x + cell * c, y=46 + cell * r, w=cell - 1, h=cell - 1, t=[f"{value(r, c):g}"] if value else [""], c="k0" if name == "k" else "")
    s.frame("Example with a made-up input. The filter slides over it, one position at a time.")
    for r in range(out):
        for c in range(out):
            for y in range(5):
                for x in range(5):
                    s.set(f"i{y}.{x}", c="on" if r <= y < r + size and c <= x < c + size else "")
            total = sum(data[r + y][c + x] * kernel[y * size + x] for y in range(size) for x in range(size))
            s.set(f"o{r}.{c}", t=[f"{total:.4g}"], c="done")
            s.frame(f"Row {r + 1}, column {c + 1}: multiply each marked input by the filter value in the same place, then add. The sum is {total:.4g}.",
                    [(24 + cell * (c + (size - 1) / 2), 46 + cell * (r + (size - 1) / 2), 286 + cell * c, 46 + cell * r)])
    return s


def _sampling(b):
    need(len(b["values"]) == 3)
    mean, sd = b["values"][:2]
    n = whole(b["values"][2:])[0]
    need(sd > 0 and 1 <= n <= 1000)
    r, error, bins, seen = random.Random(3), sd / math.sqrt(n), [0] * 13, []
    draws = [r.gauss(mean, error) for _ in range(120)]  # the mean of n normal values is normal too
    spot = lambda v: min(12, max(0, int((v - mean) / error * 2 + 6.5)))
    tall = max(map([spot(v) for v in draws].count, range(13)))
    s = Scene(220)
    for i in range(13):
        s.add(f"b{i}", "path", d="", c="bar")
    s.add("axis", "path", d="M10 170H390", c="axis")
    for x, v in ((79, mean - 2 * error), (200, mean), (321, mean + 2 * error)):
        s.add(f"t{x}", "text", x=x, y=188, t=[f"{v:.4g}"])
    s.add("name", "text", x=200, y=208, t=["mean of each sample" if n > 1 else "value"])
    s.frame(f"A population has mean {mean:g} and standard deviation {sd:g}. " + (f"Take a sample of {n} values, and note only its mean. Repeat." if n > 1 else "Take one value at a time."))
    for stop in (1, 5, 15, 30, 60, 90, 120):
        for v in draws[len(seen):stop]:
            bins[spot(v)] += 1
            seen.append(v)
        for i, count in enumerate(bins):
            left, top = 12 + 29 * i, 170 - 150 * count / tall
            s.set(f"b{i}", d=f"M{left} 170V{top:.1f}H{left + 27}V170Z" if count else "")
        s.frame(f"{stop} {'sample' if n > 1 else 'value'}{'' if stop == 1 else 's'}. The average so far is {sum(seen) / stop:.4g}.")
    s.frame((f"The sample means pile up around {mean:g}. Their spread is the standard error: {sd:g} / √{n} = {error:.4g}." if n > 1 else f"The values pile up around {mean:g}, with most of them within {sd:g}."))
    return s


def _sorting(b):
    v, n = b["values"], len(b["values"])
    need(3 <= n <= 7 and max(v) > min(v))
    s, step, order = Scene(175), W / n, list(range(n))
    x = lambda place: step * (place + .5)
    for i, a in enumerate(v):
        h = 26 + 120 * (a - min(v)) / (max(v) - min(v))
        s.add(f"b{i}", "node", x=x(i), y=160 - h / 2, w=min(48, step - 6), h=h, t=[f"{a:g}"])
    s.frame("The bars are not in order. Compare neighbours, and swap them when the left one is larger.")
    for end in range(n - 1, 0, -1):
        swapped = False
        for p in range(end):
            left, right = order[p], order[p + 1]
            s.set(f"b{left}", c="on")
            s.set(f"b{right}", c="on")
            swap = v[left] > v[right]
            if swap:
                order[p], order[p + 1], swapped = right, left, True
                s.set(f"b{left}", x=x(p + 1))
                s.set(f"b{right}", x=x(p))
            s.frame(f"Compare {v[left]:g} and {v[right]:g}. " + (f"{v[left]:g} is larger, so they swap." if swap else "They are in order, so nothing moves."))
            s.set(f"b{left}", c="")
            s.set(f"b{right}", c="")
        for p in range(end if swapped else 0, n):
            s.set(f"b{order[p]}", c="done")
        if not swapped:
            break
    for i in order:
        s.set(f"b{i}", c="done")
    s.frame("Sorted: " + ", ".join(f"{v[i]:g}" for i in order) + ".")
    return s


def _search(b):
    target, v = b["values"][0], sorted(b["values"][1:])
    n = len(v)
    need(3 <= n <= 12)
    s, step, low, high = Scene(95), W / n, 0, n - 1
    s.add("goal", "text", x=200, y=20, t=[f"Looking for {target:g}"])
    for i, a in enumerate(v):
        s.add(f"b{i}", "node", x=step * (i + .5), y=60, w=step - 4, h=38, t=[f"{a:g}"])
    s.frame(f"The list is sorted. Is {target:g} in it?")
    while low <= high:
        mid = (low + high) // 2
        s.set(f"b{mid}", c="on")
        if v[mid] == target:
            s.set(f"b{mid}", c="done")
            s.frame(f"The middle value is {v[mid]:g}. Found it, at place {mid + 1}.")
            return s
        less = target < v[mid]
        s.frame(f"The middle value is {v[mid]:g}. {target:g} is {'smaller, so only the left' if less else 'larger, so only the right'} part can hold it.")
        for i in range(mid, high + 1) if less else range(low, mid + 1):
            s.set(f"b{i}", c="dim")
        low, high = (low, mid - 1) if less else (mid + 1, high)
    s.frame(f"Nothing is left, so {target:g} is not in the list.")
    return s


def _boxes(kind):
    def scene(b):
        inside, moves, depth, deepest, told = [], [], 0, 0, b["captions"]
        need(2 <= len(b["labels"]) <= 14)
        for op in map(plain, b["labels"]):
            m = re.fullmatch(r"(?:push|add|enqueue|insert)(?: +(.+)|\((.+)\))|(?:pop|remove|dequeue)\b.*", op, re.I)
            need(m)
            moves.append(m[1] or m[2])
            depth += 1 if moves[-1] else -1
            deepest = max(deepest, depth)
        s = Scene(66 + 36 * deepest if kind == "stack" else 100)
        for i, item in enumerate(moves):
            if item:
                s.add(f"b{i}", "node", x=200 if kind == "stack" else 370, y=22 if kind == "stack" else 50, w=120 if kind == "stack" else 58, h=32, t=lines(item, 15 if kind == "stack" else 7, 1), c="gone")
        need(moves[0])
        s.frame(f"The {kind} is empty. " + ("Items enter and leave at the top." if kind == "stack" else "Items enter at the right and leave at the left."))
        for i, item in enumerate(moves):
            if item:
                inside.append(i)
                need(len(inside) <= 6)
                say = f"“{item}” goes {'on top' if kind == 'stack' else 'to the end of the queue'}."
            else:
                need(inside)
                out = inside.pop() if kind == "stack" else inside.pop(0)
                s.set(f"b{out}", c="gone", **({"y": 22} if kind == "stack" else {"x": -30}))
                say = f"“{moves[out]}” leaves. " + ("It came in last, so it goes out first." if kind == "stack" else "It came in first, so it goes out first.")
            for place, j in enumerate(inside):
                s.set(f"b{j}", c="on" if j == i else "", **({"y": s.height - 22 - 36 * place} if kind == "stack" else {"x": 36 + 64 * place}))
            s.frame(plain(told[i]) if len(told) == len(moves) and told[i].strip() else say)
        return s
    return scene


def _walk(s, at, size, order, labels, captions, joined):
    """Visit the places of a graph or cycle in this order."""
    seen = []
    for step, i in enumerate(order):
        for j in seen:
            s.set(f"n{j}", c="done")
        s.set(f"n{i}", c="on")
        before = next((j for j in reversed(seen) if joined(j, i)), None)
        pulses = []
        if before is not None and before != i:
            link = next((k for k in (f"l{before}.{i}", f"l{i}.{before}") if k in s.now), None)
            if link:
                s.set(link, c="on")
            pulses = [_edge(at[before], at[i], size)]
        s.frame(plain(captions[step]) if step < len(captions) and captions[step].strip() else f"Now: {plain(labels[i])}.", pulses)
        seen.append(i)


def _edge(a, b, size):
    """A line from box a to box b that stops at their borders."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    cut = min(size[0] / 2 / abs(dx) if dx else 9, size[1] / 2 / abs(dy) if dy else 9, .45)
    return [round(v, 1) for v in (a[0] + dx * cut, a[1] + dy * cut, b[0] - dx * cut, b[1] - dy * cut)]


def _graph(b):
    n = len(b["labels"])
    links = list(dict.fromkeys((l["from"] - 1, l["to"] - 1) for l in b["links"] if l["from"] != l["to"]))
    need(2 <= n <= 10 and links and all(0 <= x < n and float(x).is_integer() for l in links for x in l) and all(map(plain, b["labels"])))
    links = [(int(x), int(y)) for x, y in links]
    order = [v - 1 for v in whole(b["values"])]
    need(all(0 <= v < n for v in order) and len(order) <= 16)
    near = lambda i: [y if x == i else x for x, y in links if i in (x, y)]
    rows, placed = [], set()
    for first in [*order[:1], *range(n)]:  # rows by distance from the first place; a separate part starts below
        level = [first] if first not in placed else []
        while level:
            placed.update(level)
            rows += [level[i:i + 4] for i in range(0, len(level), 4)]
            level = [j for j in dict.fromkeys(j for i in level for j in near(i)) if j not in placed]
    wide = max(map(len, rows))
    size = (min(120, W / wide - 14), 44)
    at = {i: (W / len(row) * (c + .5), 28 + 78 * r) for r, row in enumerate(rows) for c, i in enumerate(row)}
    s = Scene(28 + 78 * len(rows) - 78 + 30)
    for x, y in links:
        s.add(f"l{x}.{y}", "link", at=_edge(at[x], at[y], size), arrow=1)
    for i, label in enumerate(b["labels"]):
        s.add(f"n{i}", "node", x=at[i][0], y=at[i][1], w=size[0], h=size[1], t=lines(label, size[0] / 7.2))
    _walk(s, at, size, order or [i for row in rows for i in row], b["labels"], b["captions"], lambda j, i: i in near(j))
    return s


def _cycle(b):
    n, size = len(b["labels"]), (100, 44)
    need(3 <= n <= 8 and all(map(plain, b["labels"])))
    at = [(200 + 145 * math.sin(2 * math.pi * i / n), 145 - 118 * math.cos(2 * math.pi * i / n)) for i in range(n)]
    s = Scene(290)
    for i in range(n):
        s.add(f"l{i}.{(i + 1) % n}", "link", at=_edge(at[i], at[(i + 1) % n], size), arrow=1)
    for i, label in enumerate(b["labels"]):
        s.add(f"n{i}", "node", x=at[i][0], y=at[i][1], w=size[0], h=size[1], t=lines(label, 14))
    _walk(s, at, size, range(n), b["labels"], b["captions"], lambda j, i: j == i - 1)
    s.set(f"n{n - 1}", c="done")
    s.set("n0", c="on")
    s.set(f"l{n - 1}.0", c="on")
    s.frame(f"The cycle starts again at “{plain(b['labels'][0])}”.", [_edge(at[-1], at[0], size)])
    return s


# kind: (how to draw it, what the AI is told)
KINDS = {
    "neural_network": (lambda b: _network(b, False), 'signals pass forward through the layers. "values": neurons per layer, 2 to 6 layers. "labels": layer names.'),
    "backpropagation": (lambda b: _network(b, True), "the same data; signals pass forward, then the error flows back. For training a network."),
    "gradient_descent": (_descent, 'a ball goes down a loss curve. "values": [start, learning rate], such as [4, 0.2]. A rate of 1 or more shows divergence.'),
    "line_fit": (_line_fit, 'a line turns until it fits points. "values": x1, y1, x2, y2, ... for 3 to 14 points. "labels": [x name, y name].'),
    "clusters": (_clusters, 'k-means moves its centres. "values": [k], 2 to 4.'),
    "attention": (_attention, 'one word weighs all words. "labels": 2 to 7 words. "values": [position of the word that looks, counted from 1, then one weight per word].'),
    "convolution": (_convolution, 'a filter slides over a grid. "values": the 4 or 9 filter values, row by row.'),
    "sampling": (_sampling, 'sample means pile up into a bell shape. "values": [population mean, standard deviation, sample size].'),
    "sorting": (_sorting, 'bars swap places. "values": 3 to 7 numbers.'),
    "binary_search": (_search, 'halves a sorted list. "values": [target, then 3 to 12 numbers].'),
    "stack": (_boxes("stack"), 'last in, first out. "labels": 2 to 14 operations, each "push X" or "pop". "captions": what happens at each operation.'),
    "queue": (_boxes("queue"), 'first in, first out. "labels": 2 to 14 operations, each "add X" or "remove". "captions": what happens at each operation.'),
    "cycle": (_cycle, 'a process that repeats. "labels": 3 to 8 stages in order. "captions": what happens in each stage.'),
    "graph": (_graph, 'anything that moves between connected parts: architectures, agents, message passing, trees, state machines, data flow with branches. "labels": 2 to 10 parts. '
                      '"links": connections, as positions in "labels" counted from 1. "values": the parts in the order they are visited. "captions": what happens at each visit.'),
}


def scene(b):
    return KINDS[b["kind"]][0](b)


def steps(b, most=8):
    """The frames as sentences, for paper."""
    says = [f["say"] for f in scene(b).frames]
    return says if len(says) <= most else [*says[:most - 1], "… " + says[-1]]


def checked(b):
    """The block if it can be drawn, otherwise its stages as a flow, or its text, or None."""
    try:
        scene(b)
        return b if "captions" in KINDS[b["kind"]][1] else {**b, "captions": []}  # the others tell their own steps, with the real numbers
    except (ValueError, ArithmeticError, IndexError, KeyError, TypeError):
        pairs = [(label, b["captions"][i] if i < len(b["captions"]) else "") for i, label in enumerate(b["labels"]) if label.strip()]
        if len(pairs) > 1 and b["kind"] in ("cycle", "graph"):
            return {"type": "flow", "origin": b["origin"], "title": b["title"], "steps": [{"label": x, "detail": y} for x, y in pairs]}
        return {"type": "paragraph", "origin": b["origin"], "text": b["notice"]} if b["notice"].strip() else None
