# -*- coding: utf-8 -*-
"""Comparison engine: aligns two documents and marks what changed.

Produces aligned rows (Araxis Merge style): every row holds a left side, a
right side or both, and contiguous changed rows are grouped into blocks so
they can be walked with Previous/Next.
"""

import re
import unicodedata
from difflib import SequenceMatcher

TOKEN_RE = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)

# How similar two paragraphs must be to count as "the same one, edited"
PAIR_THRESHOLD = 0.45
# Cell cap for the fine-grained alignment (keeps a huge block from hanging)
DP_CELL_LIMIT = 12000

WORD_RE = re.compile(r"\w+", re.UNICODE)
_WORDS_CACHE = {}


def _strip_accents(text):
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def norm_key(text, opts):
    """Comparison key for a paragraph, honoring the active options."""
    key = text
    if opts.get("ignoreWhitespace", True):
        key = re.sub(r"\s+", " ", key).strip()
    if opts.get("ignoreCase"):
        key = key.lower()
    if opts.get("ignoreAccents"):
        key = _strip_accents(key)
    if opts.get("ignorePunctuation"):
        key = re.sub(r"[^\w\s]", "", key)
        key = re.sub(r"\s+", " ", key).strip()
    if opts.get("ignoreNumbering"):
        key = re.sub(r"^(\d+[.)]|[a-zA-Z][.)]|[-•·*])\s+", "", key).strip()
    return key


def tokenize(text):
    return TOKEN_RE.findall(text)


def _flat(text):
    """Lowercase and unaccented: used to decide whether two paragraphs match."""
    return _strip_accents(text.lower())


def _words(text):
    """Normalized words of a paragraph, memoized (looked up very often)."""
    cached = _WORDS_CACHE.get(text)
    if cached is None:
        cached = WORD_RE.findall(_flat(text))
        if len(_WORDS_CACHE) > 30000:
            _WORDS_CACHE.clear()
        _WORDS_CACHE[text] = cached
    return cached


def similarity(a, b):
    """How alike two paragraphs are, measured by words rather than characters.

    Word comparison is roughly 40x cheaper than character comparison and gives
    a truer sense of "same paragraph, edited" for prose.
    """
    if a == b:
        return 1.0
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 0.0
    if len(wa) <= 6 and len(wb) <= 6:
        # Headings and short phrases: words would be too coarse a unit.
        return SequenceMatcher(None, _flat(a), _flat(b), autojunk=False).ratio()
    sm = SequenceMatcher(None, wa, wb, autojunk=False)
    if sm.real_quick_ratio() < PAIR_THRESHOLD or sm.quick_ratio() < PAIR_THRESHOLD:
        return 0.0                      # cheap rejection before the costly pass
    return sm.ratio()


def word_diff(left, right, opts):
    """Word-by-word differences inside a pair of matched paragraphs."""
    lt, rt = tokenize(left), tokenize(right)

    def key(tok):
        k = tok
        if opts.get("ignoreCase"):
            k = k.lower()
        if opts.get("ignoreAccents"):
            k = _strip_accents(k)
        if opts.get("ignoreWhitespace", True) and k.strip() == "":
            return " "
        return k

    lk = [key(t) for t in lt]
    rk = [key(t) for t in rt]
    sm = SequenceMatcher(None, lk, rk, autojunk=False)
    lparts, rparts = [], []

    def push(parts, kind, text):
        if not text:
            return
        if parts and parts[-1]["t"] == kind:
            parts[-1]["s"] += text
        else:
            parts.append({"t": kind, "s": text})

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        ltext = "".join(lt[i1:i2])
        rtext = "".join(rt[j1:j2])
        if tag == "equal":
            push(lparts, "eq", ltext)
            push(rparts, "eq", rtext)
        elif tag == "delete":
            push(lparts, "del", ltext)
        elif tag == "insert":
            push(rparts, "ins", rtext)
        else:
            push(lparts, "del", ltext)
            push(rparts, "ins", rtext)
    return lparts, rparts


def _align_block(left, right, opts):
    """Pair up paragraphs inside a replaced block (the ones that resemble).

    Returns a list of pairs (left_index | None, right_index | None).
    """
    n, m = len(left), len(right)
    if n == 0:
        return [(None, j) for j in range(m)]
    if m == 0:
        return [(i, None) for i in range(n)]

    if n * m > DP_CELL_LIMIT:
        pairs = []
        for k in range(max(n, m)):
            li = k if k < n else None
            ri = k if k < m else None
            if li is not None and ri is not None:
                if similarity(left[li], right[ri]) >= PAIR_THRESHOLD:
                    pairs.append((li, ri))
                else:
                    pairs.append((li, None))
                    pairs.append((None, ri))
            else:
                pairs.append((li, ri))
        return _gaps_left_first(pairs)

    # Needleman-Wunsch on similarity: only pairs what genuinely resembles.
    sim = [[similarity(left[i], right[j]) for j in range(m)] for i in range(n)]
    NEG = -1e9
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    back = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        score[i][0] = score[i - 1][0]
        back[i][0] = 1
    for j in range(1, m + 1):
        score[0][j] = score[0][j - 1]
        back[0][j] = 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            s = sim[i - 1][j - 1]
            diag = score[i - 1][j - 1] + (s if s >= PAIR_THRESHOLD else NEG)
            up = score[i - 1][j]
            left_s = score[i][j - 1]
            best = max(diag, up, left_s)
            score[i][j] = best
            back[i][j] = 0 if best == diag else (1 if best == up else 2)

    pairs = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and back[i][j] == 0:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and (j == 0 or back[i][j] == 1):
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    pairs.reverse()
    return _gaps_left_first(pairs)


def _gaps_left_first(pairs):
    """Within a run of unpaired rows, list the removals before the additions.

    The alignment can emit them interleaved; reading order is easier when one
    side is exhausted before the other, the way a diff tool shows it.
    """
    out = []
    run_left, run_right = [], []

    def flush():
        out.extend(run_left)
        out.extend(run_right)
        del run_left[:]
        del run_right[:]

    for pi, pj in pairs:
        if pi is not None and pj is not None:
            flush()
            out.append((pi, pj))
        elif pi is not None:
            run_left.append((pi, None))
        else:
            run_right.append((None, pj))
    flush()
    return out


def _row(kind, left_item, right_item, li, ri, lparts=None, rparts=None):
    def side(it, num, parts):
        if it is None:
            return None
        return {
            "n": num + 1,
            "text": it["text"],
            "kind": it["kind"],
            "section": it.get("section", ""),
            "level": it.get("level", 0),
            "parts": parts,
        }

    return {
        "k": kind,
        "l": side(left_item, li, lparts) if left_item is not None else None,
        "r": side(right_item, ri, rparts) if right_item is not None else None,
    }


def compare(left_items, right_items, opts=None):
    """Compare two item lists and return aligned rows plus statistics."""
    opts = opts or {}
    lkeys = [norm_key(it["text"], opts) for it in left_items]
    rkeys = [norm_key(it["text"], opts) for it in right_items]

    sm = SequenceMatcher(None, lkeys, rkeys, autojunk=False)
    rows = []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for off in range(i2 - i1):
                li, ri = i1 + off, j1 + off
                same_raw = left_items[li]["text"] == right_items[ri]["text"]
                # Equal under the options but not byte for byte = formatting only
                rows.append(
                    _row(
                        "equal" if same_raw else "format",
                        left_items[li],
                        right_items[ri],
                        li,
                        ri,
                    )
                )
        elif tag == "delete":
            for li in range(i1, i2):
                rows.append(_row("del", left_items[li], None, li, 0))
        elif tag == "insert":
            for ri in range(j1, j2):
                rows.append(_row("ins", None, right_items[ri], 0, ri))
        else:
            lblock = [lkeys[i] for i in range(i1, i2)]
            rblock = [rkeys[j] for j in range(j1, j2)]
            for pi, pj in _align_block(lblock, rblock, opts):
                if pi is not None and pj is not None:
                    li, ri = i1 + pi, j1 + pj
                    lp, rp = word_diff(
                        left_items[li]["text"], right_items[ri]["text"], opts
                    )
                    rows.append(
                        _row("chg", left_items[li], right_items[ri], li, ri, lp, rp)
                    )
                elif pi is not None:
                    li = i1 + pi
                    rows.append(_row("del", left_items[li], None, li, 0))
                else:
                    ri = j1 + pj
                    rows.append(_row("ins", None, right_items[ri], 0, ri))

    # Group contiguous changes into navigable blocks
    blocks = []
    current = None
    for idx, row in enumerate(rows):
        if row["k"] == "equal":
            if current is not None:
                blocks.append(current)
                current = None
            row["b"] = -1
            continue
        if current is None:
            current = {"start": idx, "end": idx, "kinds": set()}
        current["end"] = idx
        current["kinds"].add(row["k"])
        row["b"] = len(blocks)
    if current is not None:
        blocks.append(current)

    block_list = []
    for b in blocks:
        kinds = b["kinds"]
        if kinds == {"del"}:
            btype = "del"
        elif kinds == {"ins"}:
            btype = "ins"
        elif kinds == {"format"}:
            btype = "format"
        else:
            btype = "chg"
        block_list.append(
            {
                "start": b["start"],
                "end": b["end"],
                "type": btype,
                "rows": b["end"] - b["start"] + 1,
            }
        )

    # Counted per paragraph (not per block): that is what the reader reviews.
    stats = {
        "removed": sum(1 for r in rows if r["k"] == "del"),
        "added": sum(1 for r in rows if r["k"] == "ins"),
        "rewritten": sum(1 for r in rows if r["k"] == "chg"),
        "formatting": sum(1 for r in rows if r["k"] == "format"),
        "leftLines": len(left_items),
        "rightLines": len(right_items),
        "similarity": round(sm.ratio() * 100, 1),
        "blocks": len(block_list),
    }
    return {"rows": rows, "blocks": block_list, "stats": stats}
