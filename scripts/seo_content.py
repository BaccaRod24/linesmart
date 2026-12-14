"""SEO body blocks for the Sunday build: trends, preview facts, recap, box score, methodology, alerts.

Imported by scripts/seo_pages.py. No network and no Odds API calls. Missing data skips a block.
"""
from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

import ats
import line_moves as LM
import previews as pv
from previews import am, esc, et, isnum, line, num, parse_dt

BOX_LEAGUES = ("nfl", "nba", "nhl", "ncaaf")
FINISHED_SITEMAP_DAYS = 14
NOLINE_PROP_DAYS = 21
UPCOMING_SITEMAP_H = 72
BOOK_ORDER = ("draftkings", "fanduel", "hardrockbet")
BOOK_WORD = re.compile(r"DraftKings|FanDuel|\bDK\b|\bFD\b")
BANNED = re.compile(
    r"\b(locks?|picks?(?!['’]em)|best bet|sharp|value|edge|guaranteed|can't lose|cannot lose|free money|bonus|promo|"
    r"sure thing|should bet|take the|free bets?)\b",
    re.I,
)

PAGE_NOTE = (
    'Odds change; confirm with the sportsbook. Facts and past results, not predictions or betting advice. '
    'For adults 21+. '
    '<a href="methodology/">How LineSmart gets its data</a>. '
    '<a href="alerts/">Get line alerts</a>.'
)


def page_note(when_html):
    """One page-level note. `when_html` is the stamped refresh sentence, already escaped."""
    return f'<p class="note pv-upd">{when_html} {PAGE_NOTE}</p>'


def refreshed_note(generated_html):
    return page_note(generated_html)


def _clean(text):
    text = " ".join((text or "").split())
    if not text or pv.FORBIDDEN.search(text) or BANNED.search(text):
        return ""
    return text


def _ord(n):
    n = int(n)
    if 10 <= n % 100 <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _rec(triple):
    if not isinstance(triple, (list, tuple)) or len(triple) < 2:
        return ""
    w, l = triple[0], triple[1]
    p = triple[2] if len(triple) > 2 else 0
    if not any(isnum(x) for x in (w, l, p)):
        return ""
    w, l, p = int(w or 0), int(l or 0), int(p or 0)
    if w == 0 and l == 0 and p == 0:
        return ""
    return f"{w}-{l}-{p}" if p else f"{w}-{l}"


def _pct(rate):
    if not isnum(rate):
        return ""
    return f"{round(float(rate) * 100):.0f}%"


def _epa(v):
    if not isnum(v):
        return ""
    n = float(v)
    sign = "−" if n < 0 else ""
    return f"{sign}{abs(n):.3f}"


def _short(t):
    t = t or {}
    return t.get("short") or t.get("abbr") or t.get("name") or ""


def tname(t):
    return (t or {}).get("name") or (t or {}).get("short") or (t or {}).get("abbr") or ""


def _day_label(iso):
    dt = parse_dt(iso)
    if not dt:
        return ""
    d = et(dt)
    return f"{d.strftime('%b')} {d.day}"


def _weekday_mon(iso):
    dt = parse_dt(iso)
    if not dt:
        return ""
    d = et(dt)
    return f"{d.strftime('%a')} {d.strftime('%b')} {d.day}"


def noline_prop_old(now, seen_iso, live):
    """True when a no-line prop's last recorded line is older than 21 days. No date → not old."""
    if live:
        return False
    seen = parse_dt(seen_iso)
    if not seen or not now:
        return False
    return now - seen > timedelta(days=NOLINE_PROP_DAYS)


def finished_sitemap_old(now, game_iso, final):
    """True when a finished game's kickoff is more than 14 days ago."""
    if not final:
        return False
    dt = parse_dt(game_iso)
    if not dt or not now:
        return False
    return dt < now - timedelta(days=FINISHED_SITEMAP_DAYS)


def upcoming_soon(now, game_iso, final, abnormal_game):
    """True when a game that is not final kicks off within the next 72 hours."""
    if final or abnormal_game:
        return False
    dt = parse_dt(game_iso)
    if not dt or not now:
        return False
    return now <= dt <= now + timedelta(hours=UPCOMING_SITEMAP_H)


def meetings(store, g, limit=3):
    """Earlier meetings of these two teams. A row needs both scores and a date before this kickoff.

    The store can already hold a closing spread for an upcoming game. That row is not a meeting.
    """
    games = (store or {}).get("games") if isinstance(store, dict) else None
    if not isinstance(games, dict):
        return []
    gid = str((g or {}).get("id") or "")
    h = str(((g or {}).get("home") or {}).get("id") or "")
    a = str(((g or {}).get("away") or {}).get("id") or "")
    kick = (g or {}).get("date") or ""
    if not h or not a or not kick:
        return []
    pair = {h, a}
    rows = []
    for eid, row in games.items():
        if not isinstance(row, dict) or str(eid) == gid:
            continue
        if row.get("hs") is None or row.get("as") is None:
            continue
        d = row.get("d") or ""
        if not d or d >= kick:
            continue
        if {str(row.get("h") or ""), str(row.get("a") or "")} != pair:
            continue
        rows.append(row)
    rows.sort(key=lambda r: r.get("d") or "", reverse=True)
    return rows[:limit]


def _ats_row(adv, tid):
    teams = ((adv or {}).get("ats") or {}).get("teams") or {}
    row = teams.get(str(tid))
    return row if isinstance(row, dict) else None


def trends_html(g, adv, ats_store):
    """ATS / O-U table plus up to three earlier meetings. Empty when a team has no ATS row."""
    if not isinstance(adv, dict) or not adv:
        return ""
    away, home = g.get("away") or {}, g.get("home") or {}
    ra, rh = _ats_row(adv, away.get("id")), _ats_row(adv, home.get("id"))
    if not ra or not rh:
        return ""
    sa, sh = _short(away), _short(home)

    def cells(side_name, row, side):
        ats, ou = row.get("ats") or {}, row.get("ou") or {}
        split = _rec((ats.get(side) or []))
        where = "away" if side == "away" else "home"
        split_bit = f"{where} {split}" if split else ""
        return (
            f'<tr><th scope="row">{esc(side_name)}</th>'
            f'<td>{esc(_rec(ats.get("all")) or "—")}</td>'
            f'<td>{esc(split_bit or "—")}</td>'
            f'<td>{esc(_rec(ats.get("l10")) or "—")}</td>'
            f'<td>{esc(_rec((ou or {}).get("all")) or "—")}</td></tr>'
        )

    body = cells(sa, ra, "away") + cells(sh, rh, "home")
    meet = _meeting_sentences(g, meetings(ats_store, g))
    note = (
        '<p class="note">Records use the closing line we recorded for each game this season (W-L-Push). '
        'Past results, not predictions. <a href="methodology/">How we grade</a>.</p>'
    )
    table = (
        '<div class="card"><div class="tbl-wrap"><table class="books pv-trends"><thead><tr><th></th><th>ATS (all)</th>'
        '<th>Home/Away</th><th>Last 10</th><th>Over/Under</th></tr></thead><tbody>'
        + body + "</tbody></table></div>" + meet + note + "</div>"
    )
    return table


def _meeting_sentences(g, rows):
    if not rows:
        return ""
    away, home = g.get("away") or {}, g.get("home") or {}
    bits = []
    for row in rows:
        hid = str(row.get("h") or "")
        hs, as_ = row.get("hs"), row.get("as")
        if not isnum(hs) or not isnum(as_):
            continue
        home_name = tname(home) if hid == str(home.get("id")) else tname(away)
        away_name = tname(away) if hid == str(home.get("id")) else tname(home)
        # row hs is the store's home score
        if hid == str(home.get("id")):
            h_score, a_score = hs, as_
            h_label, a_label = tname(home), tname(away)
        elif hid == str(away.get("id")):
            h_score, a_score = hs, as_
            h_label, a_label = tname(away), tname(home)
        else:
            continue
        bit = f"{_day_label(row.get('d'))}, {h_label} {num(h_score)}, {a_label} {num(a_score)}"
        extra = []
        if isnum(row.get("sp")):
            sp = float(row["sp"])
            if sp < 0:
                extra.append(f"Closing spread {h_label} {line(sp)}")
            elif sp > 0:
                extra.append(f"Closing spread {a_label} {line(-sp)}")
            else:
                extra.append("Closing spread pick'em")
        if isnum(row.get("tot")):
            pts = float(hs) + float(as_)
            tot = float(row["tot"])
            word = "over" if pts > tot else "under" if pts < tot else "a push against"
            extra.append(f"the {num(pts)} points went {word} the {num(tot)} closing total")
        if extra:
            bit += ". " + "; ".join(extra)
        bits.append(_clean(bit))
    bits = [b for b in bits if b]
    if not bits:
        return ""
    return "<p>Earlier meeting: " + esc(". ".join(bits)) + ".</p>"


def efficiency_html(lg, g, adv):
    """NFL EPA table or NBA ratings. Empty for other leagues and when a team is missing."""
    if lg == "nfl":
        return _nfl_eff(g, (adv or {}).get("nfl") or {})
    if lg == "nba":
        return _nba_eff(g, (adv or {}).get("nba") or {})
    return ""


def _nfl_eff(g, nfl):
    teams = nfl.get("teams") or {}
    away, home = g.get("away") or {}, g.get("home") or {}
    ra, rh = teams.get(str(away.get("id"))), teams.get(str(home.get("id")))
    if not isinstance(ra, dict) or not isinstance(rh, dict):
        return ""

    def cell(block, key, pct=False):
        if not isinstance(block, dict):
            return "—"
        val = _pct(block.get(key)) if pct else _epa(block.get(key))
        rk = (block.get("rk") or {}).get(key)
        if not val:
            return "—"
        return f"{val} ({_ord(rk)})" if rk else val

    def row(name, team):
        off, dfn = team.get("off") or {}, team.get("dfn") or {}
        return (
            f'<tr><th scope="row">{esc(name)}</th><td>{esc(cell(off, "epa"))}</td>'
            f'<td>{esc(cell(dfn, "epa"))}</td><td>{esc(cell(off, "rz", True))}</td></tr>'
        )

    weeks = nfl.get("weeks")
    week_bit = f"Weeks 1–{int(weeks)}. " if isnum(weeks) else ""
    note = f'<p class="note">{esc(week_bit)}Source: nflverse play-by-play (CC-BY 4.0).</p>'
    table = (
        '<div class="card"><div class="tbl-wrap"><table class="books"><thead><tr><th></th><th>Off. EPA/play (rank)</th>'
        '<th>Def. EPA/play (rank)</th><th>Red zone TD % (rank)</th></tr></thead><tbody>'
        + row(_short(away), ra) + row(_short(home), rh) + "</tbody></table></div>" + note + "</div>"
    )
    return table


def _nba_eff(g, nba):
    teams = nba.get("teams") or {}
    away, home = g.get("away") or {}, g.get("home") or {}
    ra, rh = teams.get(str(away.get("id"))), teams.get(str(home.get("id")))
    if not isinstance(ra, dict) or not isinstance(rh, dict):
        return ""
    gid = str(g.get("id") or "")
    ctx = (nba.get("games") or {}).get(gid) or {}

    def cell(team, key):
        val = team.get(key)
        if not isnum(val):
            return "—"
        rk = (team.get("rk") or {}).get(key)
        shown = num(val)
        return f"{shown} ({_ord(rk)})" if rk else shown

    def row(name, team):
        return (
            f'<tr><th scope="row">{esc(name)}</th><td>{esc(cell(team, "ortg"))}</td>'
            f'<td>{esc(cell(team, "drtg"))}</td><td>{esc(cell(team, "net"))}</td>'
            f'<td>{esc(cell(team, "pace"))}</td></tr>'
        )

    rest = _rest_line(away, home, ctx)
    table = (
        '<div class="card"><div class="tbl-wrap"><table class="books"><thead><tr><th></th><th>ORtg (rank)</th><th>DRtg (rank)</th>'
        '<th>Net (rank)</th><th>Pace (rank)</th></tr></thead><tbody>'
        + row(_short(away), ra) + row(_short(home), rh) + "</tbody></table></div>"
        + (f"<p>{esc(rest)}</p>" if rest else "") + "</div>"
    )
    return table


def _rest_line(away, home, ctx):
    if not isinstance(ctx, dict):
        return ""
    bits = []
    for label, side in ((_short(away), ctx.get("a")), (_short(home), ctx.get("h"))):
        if not isinstance(side, dict) or not isnum(side.get("rest")):
            continue
        days = int(side["rest"])
        if side.get("b2b"):
            bits.append(f"{label} second night of a back-to-back")
        else:
            bits.append(f"{label} {days} day" if days == 1 else f"{label} {days} days")
    if not bits:
        return ""
    return "Rest: " + ", ".join(bits) + "."


def _scope_books(g, scope):
    books = pv.live_books(g)
    if scope:
        allow = set(scope)
        books = {k: v for k, v in books.items() if k in allow}
    return books


def _first_point(history_game, book):
    pts = ((history_game or {}).get("books") or {}).get(book) or []
    if not pts or not isinstance(pts[0], (list, tuple)) or len(pts[0]) < 2:
        return None
    payload = pts[0][1]
    if not isinstance(payload, dict):
        return None
    return {"t": pts[0][0], **payload}


def _spread_move(kind, open_v, cur_v):
    if not isnum(open_v) or not isnum(cur_v):
        return None
    floor = 0.5 if kind in ("hockey", "baseball") else LM.SPREAD_MIN
    delta = float(cur_v) - float(open_v)
    if abs(delta) < floor:
        return None
    return delta


def _total_move(open_v, cur_v):
    if not isnum(open_v) or not isnum(cur_v):
        return None
    delta = float(cur_v) - float(open_v)
    if abs(delta) < LM.TOTAL_MIN:
        return None
    return delta


def _book_label(key):
    return pv.BOOK_NAME.get(key) or ""


def game_facts(lg, kind, g, teams, detail, history_game=None, adv=None, ats_store=None, books=None):
    """(national_text, florida_text). Florida text uses Hard Rock Bet only and names no other book.

    Fewer than two facts besides when/where returns empty strings (no filler preview).
    """
    scope = tuple(books) if books else None
    national = _facts(lg, kind, g, teams, detail, history_game, adv, ats_store, scope)
    if scope == ("hardrockbet",):
        fl = national
    else:
        fl = _facts(lg, kind, g, teams, detail, history_game, adv, ats_store, ("hardrockbet",))
    if BOOK_WORD.search(fl or ""):
        fl = ""
    return national, fl


def _facts(lg, kind, g, teams, detail, history_game, adv, ats_store, scope):
    books = _scope_books(g, scope)
    fl_only = scope == ("hardrockbet",)
    f1 = _fact_when(lg, g)
    scored = []

    def add(score, order, text):
        text = _clean(text)
        if text:
            scored.append((score, order, text))

    if not fl_only and len(books) >= 2:
        add(*_fact_agreement(g, books))
    add(*_fact_moves(kind, g, books, history_game, fl_only))
    if not fl_only:
        add(*_fact_price(g, books))
    add(*_fact_standings(lg, g, teams))
    add(*_fact_form(lg, g, teams))
    add(*_fact_meeting_ats(g, adv, ats_store))
    add(*_fact_out(lg, g, detail))
    if lg == "nba":
        add(*_fact_rest(g, adv))
    add(*_fact_weather(g))
    add(*_fact_rank(g))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if len(scored) < 2:
        return ""
    sentences = [f1] + [t for _, _, t in scored[:5]]
    return " ".join(sentences)


def _fact_when(lg, g):
    away, home = g.get("away") or {}, g.get("home") or {}
    dt = parse_dt(g.get("date"))
    when = pv.fmt_et(dt) if dt else ""
    place = []
    if g.get("venue"):
        place.append(f"at {g['venue']}")
    if g.get("indoor") or (g.get("weather") or {}).get("roof") in ("dome", "closed", "indoor"):
        roof = "indoor"
    elif g.get("venue"):
        roof = "outdoor"
    else:
        roof = ""
    where = " ".join(place)
    if roof and where:
        where += f" ({roof})"
    elif roof:
        where = roof
    verb = "meet" if g.get("neutral") or lg == "ufc" else "visit"
    a, h = tname(away), tname(home)
    bit = f"{a} {verb} {h}"
    if where:
        bit += f" {where}"
    if when:
        bit += f" on {when}"
    if g.get("neutral"):
        bit += " (neutral site)"
    return bit + "."


def _fact_agreement(g, books):
    spreads = {}
    for k, b in books.items():
        if isnum(b.get("homeSpread")):
            spreads[k] = float(b["homeSpread"])
    if len(spreads) < 2:
        return 0, 2, ""
    home = g.get("home") or {}
    vals = list(spreads.values())
    if len(set(vals)) == 1:
        hs = vals[0]
        if hs < 0:
            who, n = _short(home), abs(hs)
        elif hs > 0:
            who, n = _short(g.get("away") or {}), abs(hs)
        else:
            return 1, 2, "All listed books have the spread as a pick'em."
        return 1, 2, f"All listed books have {_short(home) if hs < 0 else _short(g.get('away') or {})} {line(-hs) if hs > 0 else line(hs)}."
    parts = []
    for k, hs in spreads.items():
        name = _book_label(k)
        if not name:
            continue
        if hs < 0:
            parts.append(f"{_short(home)} {line(hs)} at {name}")
        elif hs > 0:
            parts.append(f"{_short(g.get('away') or {})} {line(-hs)} at {name}")
        else:
            parts.append(f"pick'em at {name}")
    if len(parts) < 2:
        return 0, 2, ""
    return 3, 2, "Books disagree on the spread: " + ", ".join(parts) + "."


def _fact_moves(kind, g, books, history_game, fl_only):
    moves = []
    for key in BOOK_ORDER:
        if key not in books:
            continue
        cur = books[key]
        if key == "draftkings" and isnum(cur.get("homeSpreadOpen")):
            op = cur.get("homeSpreadOpen")
        else:
            first = _first_point(history_game, key)
            op = (first or {}).get("hs")
        delta = _spread_move(kind, op, cur.get("homeSpread"))
        if delta is None:
            continue
        moves.append((key, float(op), float(cur["homeSpread"]), abs(delta)))
    if not moves:
        return 0, 3, ""
    home = _short(g.get("home") or {})
    bits = []
    for key, op, cur, mag in moves:
        name = _book_label(key)
        if name:
            bits.append(f"{line(op)} to {line(cur)} at {name}")
    if not bits:
        return 0, 3, ""
    score = max(m[3] for m in moves) * 2
    if kind == "football":
        for _, op, cur, _ in moves:
            for key_n in (3, 7):
                if min(op, cur) < -key_n < max(op, cur) or min(op, cur) < key_n < max(op, cur):
                    score += 2
                    break
    text = f"The {home} spread has moved " + ", ".join(bits) + "."
    if fl_only and BOOK_WORD.search(text):
        return 0, 3, ""
    return score, 3, text


def _fact_price(g, books):
    best = None
    for key, b in books.items():
        for side, field in (("home", "homeML"), ("away", "awayML")):
            if not isnum(b.get(field)):
                continue
            price = float(b[field])
            if best is None or price > best[0]:
                best = (price, side, key)
    if not best:
        return 0, 4, ""
    prices = []
    field = "homeML" if best[1] == "home" else "awayML"
    for b in books.values():
        if isnum(b.get(field)):
            prices.append(float(b[field]))
    if len(prices) < 2 or max(prices) - min(prices) < 10:
        return 0, 4, ""
    who = _short((g.get("home") if best[1] == "home" else g.get("away")) or {})
    name = _book_label(best[2])
    if not name:
        return 0, 4, ""
    gap = max(prices) - min(prices)
    return gap / 10, 4, f"The highest {who} moneyline price is {am(best[0])} at {name}."


def _fact_standings(lg, g, teams):
    bits = []
    same = False
    divs = []
    for side in ("away", "home"):
        t = g.get(side) or {}
        ts = (teams or {}).get(str(t.get("id"))) or {}
        summary = ts.get("standingSummary")
        if summary:
            bits.append(f"{tname(t)} {summary}")
        div = ts.get("division") or ts.get("div")
        if div:
            divs.append(div)
    if len(divs) == 2 and divs[0] == divs[1]:
        same = True
    if not bits:
        return 0, 5, ""
    return (4 if same else 2), 5, ". ".join(bits) + "."


def _fact_form(lg, g, teams):
    bits = []
    score = 0
    for side in ("away", "home"):
        t = g.get(side) or {}
        ts = (teams or {}).get(str(t.get("id"))) or {}
        streak = ts.get("streak") or ""
        if isinstance(streak, str) and re.match(r"^[WL]\d+$", streak) and int(streak[1:]) >= 3:
            word = "won" if streak[0] == "W" else "lost"
            bits.append(f"{tname(t)} have {word} {int(streak[1:])} straight")
            score = max(score, int(streak[1:]))
    if not bits:
        return 0, 6, ""
    return score, 6, ". ".join(bits) + "."


def _fact_meeting_ats(g, adv, ats_store):
    rows = meetings(ats_store, g, 1)
    if rows:
        sentence = _meeting_sentences(g, rows)
        text = re.sub(r"<[^>]+>", "", sentence)
        text = text.replace("Earlier meeting: ", "").strip()
        if text:
            return 3, 7, text if text.endswith(".") else text + "."
    hot = []
    for side in ("away", "home"):
        t = g.get(side) or {}
        row = _ats_row(adv, t.get("id"))
        rec = _rec(((row or {}).get("ats") or {}).get("l10"))
        if rec in ("7-3", "8-2", "9-1", "10-0", "3-7", "2-8", "1-9", "0-10"):
            hot.append(f"{_short(t)} are {rec} ATS over the last 10")
    if not hot:
        return 0, 7, ""
    return 3, 7, ". ".join(hot) + ". Past results, not predictions."


def _fact_out(lg, g, detail):
    inj = (detail or {}).get("injuries") or {}
    n = 0
    for side in ("away", "home"):
        tid = str((g.get(side) or {}).get("id") or "")
        n += sum(1 for p in inj.get(tid) or [] if str((p or {}).get("status") or "").lower() == "out")
    if not n:
        return 0, 8, ""
    return n, 8, f"{n} player{'s' if n != 1 else ''} listed as out."


def _fact_rest(g, adv):
    nba = (adv or {}).get("nba") or {}
    ctx = (nba.get("games") or {}).get(str(g.get("id") or "")) or {}
    text = _rest_line(g.get("away") or {}, g.get("home") or {}, ctx)
    if not text:
        return 0, 9, ""
    b2b = any(isinstance(ctx.get(s), dict) and ctx[s].get("b2b") for s in ("a", "h"))
    return (3 if b2b else 2), 9, text


def _fact_weather(g):
    wx = g.get("weather") or {}
    if wx.get("roof") in ("dome", "closed", "indoor"):
        return 0, 10, ""
    reasons = []
    if isnum(wx.get("wind")) and float(wx["wind"]) >= 15:
        reasons.append(f"wind {num(wx['wind'])} mph")
    if isnum(wx.get("temp")) and float(wx["temp"]) <= 32:
        reasons.append(f"{num(wx['temp'])}°F")
    if isnum(wx.get("pop")) and float(wx["pop"]) >= 50:
        reasons.append(f"{num(wx['pop'])}% chance of {wx.get('precipType') or 'precipitation'}")
    if not reasons:
        return 0, 10, ""
    return 2, 10, "Forecast near kickoff: " + ", ".join(reasons) + "."


def _fact_rank(g):
    bits = []
    for side in ("away", "home"):
        t = g.get(side) or {}
        if t.get("rank"):
            bits.append(f"No. {t['rank']} {tname(t)}")
    if not bits:
        return 0, 11, ""
    return 3, 11, "Ranked: " + " and ".join(bits) + "."


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=\.)\s+", text or "") if s.strip()]


def preview_html(national, florida):
    """Game preview. Sentences that name DraftKings or FanDuel hide in Florida.

    Hard Rock Bet sentences stay. With no Hard Rock line, Florida gets the sentences that name no book.
    """
    if not national:
        return ""
    nat = _sentences(national)
    if not any(BOOK_WORD.search(s) for s in nat):
        return f'<div class="card pv-summary"><p>{esc(national)}</p></div>'
    fls = [s for s in _sentences(florida) if s and not BOOK_WORD.search(s)]
    seen = set()
    parts = []
    visible = []
    for s in nat:
        seen.add(s)
        if BOOK_WORD.search(s):
            parts.append(f'<span data-fl="national">{esc(s)}</span>')
        else:
            parts.append(esc(s))
            visible.append(s)
    for s in fls:
        if s not in seen:
            parts.append(f'<span data-fl="only">{esc(s)}</span>')
            visible.append(s)
    if not visible:
        parts.append('<span data-fl="only">Odds are posted. Confirm the line with the sportsbook.</span>')
    return f'<div class="card pv-summary"><p>{" ".join(parts)}</p></div>'


def _closing_books(g):
    closing = g.get("closing") if isinstance(g.get("closing"), dict) else {}
    books = closing.get("books") if isinstance(closing.get("books"), dict) else None
    if not books:
        books = g.get("books") if isinstance(g.get("books"), dict) else {}
    return books, closing


def _on_or_before(d, kick):
    """True when a store row is dated on or before this game."""
    left, right = parse_dt(d), parse_dt(kick)
    if left and right:
        return left <= right
    return bool(d) and bool(kick) and str(d) <= str(kick)


def _records_through(ats_store, kick):
    """ATS records from store rows dated on or before this kickoff. Later games are not in the record."""
    games = (ats_store or {}).get("games") if isinstance(ats_store, dict) else None
    if not isinstance(games, dict) or not kick:
        return {}
    kept = {}
    for eid, row in games.items():
        if isinstance(row, dict) and _on_or_before(row.get("d") or "", kick):
            kept[str(eid)] = row
    return ats.team_records(kept) if kept else {}


def _rec_for(recs, tid):
    if not recs or tid in (None, ""):
        return None
    if tid in recs:
        return recs[tid]
    s = str(tid)
    if s in recs:
        return recs[s]
    for key, row in recs.items():
        if str(key) == s:
            return row
    return None


def _spread_clause(home_name, op, cur, name):
    if op is not None:
        return f"The {home_name} spread opened {line(op)} and closed {line(cur)} at {name}."
    return f"The {home_name} spread closed {line(cur)} at {name}."


def recap_html(lg, kind, g, adv=None, history_game=None, ats_store=None):
    """Open to close to result. Hard Rock Bet is its own sentence so Florida can keep it."""
    if g.get("state") != "post":
        return ""
    away, home = g.get("away") or {}, g.get("home") or {}
    if not isnum(home.get("score")) or not isnum(away.get("score")):
        return ""
    books, closing = _closing_books(g)
    opens = closing.get("opens") if isinstance(closing.get("opens"), dict) else {}
    home_name = _short(home)
    other, hr_sentence = [], ""
    for key in ("draftkings", "fanduel", "hardrockbet"):
        b = books.get(key) or {}
        if not isnum(b.get("homeSpread")):
            continue
        name = _book_label(key)
        if not name:
            continue
        cur = float(b["homeSpread"])
        op = None
        if key == "draftkings" and isnum(b.get("homeSpreadOpen")):
            op = float(b["homeSpreadOpen"])
        stored = opens.get(key) if isinstance(opens.get(key), dict) else None
        if op is None and stored and isnum(stored.get("hs")):
            op = float(stored["hs"])
        if op is None:
            first = _first_point(history_game, key)
            if first and isnum(first.get("hs")):
                op = float(first["hs"])
        clause = _clean(_spread_clause(home_name, op, cur, name))
        if not clause:
            continue
        if key == "hardrockbet":
            hr_sentence = clause
        else:
            other.append(clause.rstrip("."))
    parts = []
    if other:
        first, tails = other[0], []
        for extra in other[1:]:
            tails.append(extra.split(" spread ", 1)[-1] if " spread " in extra else extra)
        text = first + (("; " + "; ".join(tails)) if tails else "") + "."
        parts.append(f'<span data-fl="national">{esc(text)}</span>')
    if hr_sentence:
        parts.append(esc(hr_sentence))
    totals = []
    for key in ("draftkings", "fanduel", "hardrockbet"):
        b = books.get(key) or {}
        if isnum(b.get("total")):
            totals.append((key, float(b["total"])))
    hr_total = next((v for k, v in totals if k == "hardrockbet"), None)
    other_totals = [(k, v) for k, v in totals if k != "hardrockbet"]
    if other_totals and (len({v for _, v in totals}) > 1 or hr_total is None):
        bits = [f"{num(v)} at {_book_label(k)}" for k, v in other_totals if _book_label(k)]
        if bits:
            parts.append(f'<span data-fl="national">{esc("Closing totals differed: " + ", ".join(bits) + ".")}</span>')
    if hr_total is not None:
        parts.append(esc(f"Hard Rock Bet closed {num(hr_total)}."))
    elif totals:
        tot = totals[0][1]
        pts = float(home["score"]) + float(away["score"])
        word = "over" if pts > tot else "under" if pts < tot else "a push against"
        parts.append(f'<span data-fl="national">{esc(f"The {num(pts)} points went {word} the {num(tot)} closing total.")}</span>')
        parts.append('<span data-fl="only">Confirm the closing total with the sportsbook.</span>')
    if hr_total is not None:
        pts = float(home["score"]) + float(away["score"])
        word = "over" if pts > hr_total else "under" if pts < hr_total else "a push against"
        parts.append(esc(f"The {num(pts)} points went {word} the {num(hr_total)} closing total."))
    recs = _records_through(ats_store, g.get("date") or "")
    ats_bits = []
    for team in (home, away):
        row = _rec_for(recs, team.get("id"))
        rec = _rec(((row or {}).get("ats") or {}).get("all"))
        if rec:
            ats_bits.append(f"{_short(team)} {rec} ATS")
    if ats_bits:
        parts.append(esc("After this game: " + ", ".join(ats_bits) + "."))
    if not parts:
        return ""
    note = (
        '<p class="note">Open = first line we recorded; close = last line before the start. '
        '<a href="methodology/">How we record lines</a>.</p>'
    )
    return '<div class="card"><p>' + " ".join(parts) + "</p>" + note + "</div>"


def box_html(box, away, home):
    """Static box from boxscore.compact(). Empty when there is nothing to show."""
    if not isinstance(box, dict):
        return ""
    aw, ho = box.get("away") or {}, box.get("home") or {}
    a_abbr = aw.get("abbr") or (away or {}).get("abbr") or "Away"
    h_abbr = ho.get("abbr") or (home or {}).get("abbr") or "Home"
    parts = []
    stats_a = {s.get("label"): s.get("value") for s in (aw.get("stats") or []) if isinstance(s, dict)}
    stats_h = {s.get("label"): s.get("value") for s in (ho.get("stats") or []) if isinstance(s, dict)}
    labels = [lab for lab in list(stats_a) + list(stats_h) if lab and lab not in stats_a or lab in stats_a]
    # preserve away order, then home-only labels
    ordered = []
    for lab in list(stats_a) + list(stats_h):
        if lab and lab not in ordered:
            ordered.append(lab)
    if ordered:
        rows = "".join(
            f"<tr><td>{esc(lab)}</td><td>{esc(stats_a.get(lab) or '—')}</td><td>{esc(stats_h.get(lab) or '—')}</td></tr>"
            for lab in ordered
        )
        parts.append(
            f'<div class="tbl-wrap"><table class="books"><thead><tr><th>Team stats</th><th>{esc(a_abbr)}</th><th>{esc(h_abbr)}</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>"
        )
    groups = []
    for side in (aw, ho):
        for grp in side.get("players") or []:
            if isinstance(grp, dict) and grp.get("name") and grp["name"] not in [g0.get("name") for g0 in groups]:
                groups.append(grp)
    # render each group name once, preferring the away side's rows plus home if the group is shared by title
    seen = set()
    for side_box, abbr in ((aw, a_abbr), (ho, h_abbr)):
        for grp in side_box.get("players") or []:
            if not isinstance(grp, dict):
                continue
            title = grp.get("title") or grp.get("name") or "Players"
            key = (title, abbr)
            if key in seen:
                continue
            seen.add(key)
            labels = grp.get("labels") or []
            rows = grp.get("rows") or []
            if not rows:
                continue
            head = "<th>Player</th>" + "".join(f"<th>{esc(l)}</th>" for l in labels)
            body = ""
            for row in rows:
                if not isinstance(row, dict):
                    continue
                stats = row.get("stats") or []
                body += "<tr><td>" + esc(row.get("name") or "") + "</td>" + "".join(
                    f"<td>{esc(stats[i] if i < len(stats) else '')}</td>" for i in range(len(labels))
                ) + "</tr>"
            if body:
                parts.append(f'<h3 class="section-title">{esc(title)} · {esc(abbr)}</h3><div class="tbl-wrap"><table class="books"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
    if not parts:
        return ""
    return '<div class="card">' + "".join(parts) + "</div>"


def load_stored_box(cache_dir, lg, gid, g):
    if lg not in BOX_LEAGUES or not cache_dir:
        return None
    dt = parse_dt((g or {}).get("date"))
    ym = et(dt).strftime("%Y-%m") if dt else ""
    if not ym:
        return None
    doc = _read_json(Path(cache_dir) / f"{lg}-{ym}.json")
    box = doc.get(str(gid)) if isinstance(doc, dict) else None
    return box if isinstance(box, dict) else None


def store_box(cache_dir, lg, gid, g, box):
    """Write one compact box. Never overwrite a box already stored for that game. NCAAB is not stored."""
    if lg not in BOX_LEAGUES or not cache_dir or not isinstance(box, dict) or not gid:
        return False
    dt = parse_dt((g or {}).get("date"))
    ym = et(dt).strftime("%Y-%m") if dt else ""
    if not ym:
        return False
    path = Path(cache_dir) / f"{lg}-{ym}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _read_json(path)
    if not isinstance(doc, dict):
        doc = {}
    if str(gid) in doc:
        return False
    doc[str(gid)] = box
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True))
    tmp.replace(path)
    return True


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def team_ats_table(name, row):
    """One team's ATS / O-U line. Empty when the row has no record."""
    if not isinstance(row, dict):
        return ""
    ats, ou = row.get("ats") or {}, row.get("ou") or {}
    all_ = _rec(ats.get("all"))
    if not all_:
        return ""
    bits = [f"ATS {all_}"]
    home, away = _rec(ats.get("home")), _rec(ats.get("away"))
    if home:
        bits.append(f"home {home}")
    if away:
        bits.append(f"away {away}")
    last = _rec(ats.get("l10"))
    if last:
        bits.append(f"last 10 {last}")
    ou_all = _rec(ou.get("all"))
    if ou_all:
        bits.append(f"over/under {ou_all}")
    return (
        f'<div class="card"><p>{esc(name)}: {esc(", ".join(bits))}.</p>'
        '<p class="note">W-L-Push against the closing line. Past results, not predictions. '
        '<a href="methodology/">How we grade</a>.</p></div>'
    )


def _team_closes(g, tid):
    """book key -> (shown line, label) for this team's closing spread."""
    books, _closing = _closing_books(g)
    home_id = str((g.get("home") or {}).get("id") or "")
    out = {}
    for key in ("draftkings", "hardrockbet", "fanduel"):
        b = books.get(key) or {}
        if not isnum(b.get("homeSpread")):
            continue
        name = _book_label(key)
        if not name:
            continue
        hs = float(b["homeSpread"])
        team_line = hs if str(tid) == home_id else -hs
        out[key] = ("PK" if team_line == 0 else line(team_line), name)
    return out


def closing_phrase(g, tid):
    """Closing spread for this team, from the stored closing books. Empty when none was recorded."""
    found = _team_closes(g, tid)
    for key in ("draftkings", "hardrockbet", "fanduel"):
        if key in found:
            shown, name = found[key]
            return f"closing spread {shown} ({name})"
    return ""


def closing_phrase_html(g, tid):
    """Same note, with the book marked so Florida can hide DraftKings and FanDuel before paint.

    A different Hard Rock Bet number is its own phrase. The same number only adds the book name.
    """
    found = _team_closes(g, tid)
    if not found:
        return ""
    key = next(k for k in ("draftkings", "hardrockbet", "fanduel") if k in found)
    shown, name = found[key]
    hr = found.get("hardrockbet")
    if hr and key != "hardrockbet" and hr[0] != shown:
        hr_shown, hr_name = hr
        return (
            f'<span data-fl="national">closing spread {esc(shown)} ({esc(name)}).</span> '
            f'<span data-fl="only">closing spread {esc(hr_shown)} ({esc(hr_name)})</span>'
        )
    html = f'closing spread {esc(shown)}<span data-book="{esc(key)}"> ({esc(name)})</span>'
    if hr and key != "hardrockbet":
        html += f'<span data-fl="only"> ({esc(hr[1])})</span>'
    return html


def game_anchor(team_name, opp_name, at_vs, when_iso):
    """'{Team} at {Opponent} odds, Sun Dec 13'."""
    when = _weekday_mon(when_iso)
    base = f"{team_name} {at_vs} {opp_name} odds"
    return f"{base}, {when}" if when else base


METHODOLOGY_TITLE = "How LineSmart Gets Its Odds and Stats | LineSmart"
METHODOLOGY_H1 = "How LineSmart gets its odds and stats"
METHODOLOGY_DESC = (
    "Where LineSmart's odds, line movement, against-the-spread records and player prop results come from, "
    "and how often they update."
)


def methodology_article():
    """Florida methodology text for every visitor, plus the nflverse closing-line clause. Footer comes from the shell."""
    return """<article class="pv sx-page">
<p class="crumbs"><a href="./">LineSmart</a></p>
<h1 class="pv-h1">How LineSmart gets its odds and stats</h1>
<p>LineSmart shows sports betting odds and stats. We don't take bets, and nothing on this site is a prediction or betting advice.</p>
<h2 class="section-title">Where the numbers come from</h2>
<ul>
<li><strong>Game lines</strong> (spread, moneyline and total) come from odds feeds from the sportsbooks we track, including Hard Rock Bet.</li>
<li><strong>Player prop lines</strong> for the NFL and NBA come from the same odds feeds.</li>
<li><strong>Schedules, scores, records, standings, injuries, team leaders and box scores</strong> come from ESPN.</li>
<li><strong>Weather</strong> forecasts for outdoor games come from Open-Meteo.</li>
<li><strong>NFL efficiency stats</strong> come from nflverse play-by-play data (CC-BY 4.0).</li>
</ul>
<p>Odds change often, so always confirm a line with the sportsbook.</p>
<h2 class="section-title">How often the data updates</h2>
<ul>
<li><strong>Game odds:</strong> we check game lines about every 30 minutes, every day, including game days.</li>
<li><strong>Player props:</strong> Hard Rock Bet prop lines are checked about every 2 hours for games starting within 36 hours. Some other prop markets are checked about every 6 hours, and NFL props for games more than 36 hours away about every 18 hours.</li>
<li>Each page shows when its data was last refreshed. If a data source doesn't load, a page can show the last good copy with a "Delayed data" notice.</li>
</ul>
<h2 class="section-title">Opening, current and closing lines</h2>
<ul>
<li><strong>Opening line:</strong> the first line we recorded for that game at that book. It may not be the first number the book ever posted.</li>
<li><strong>Current line:</strong> the latest line from our most recent check.</li>
<li><strong>Closing line:</strong> the last line we recorded before the game started.</li>
</ul>
<h2 class="section-title">Line movement</h2>
<p>Line movement compares the opening line we recorded with the current line. On the weekly line-moves pages, a game is listed when its spread moved at least 1 point or its total moved at least 1.5 points. A move shows how the number changed, not why.</p>
<h2 class="section-title">Against the spread and over/under records</h2>
<ul>
<li>A team <strong>covers</strong> when its final margin plus its closing spread is above zero. If it comes out exactly zero, it's a <strong>push</strong>. Records read wins-losses-pushes.</li>
<li>A game goes <strong>over</strong> when the combined score is above the closing total, <strong>under</strong> when it's below, and is a push when they're equal.</li>
<li>Only finished games with a final score, using the closing line we recorded for that game (NFL: consensus closing line from nflverse), are counted. <strong>Past results, not predictions.</strong></li>
</ul>
<h2 class="section-title">Player prop results</h2>
<p>For each prop, we compare the player's past games with <strong>the current line</strong>: over, under or push. "Last 5" and "last 10" are the player's most recent team games, and the season count covers every graded game this season. Games with no stat line for the player aren't counted. <strong>Past results, not predictions.</strong></p>
<h2 class="section-title">Corrections</h2>
<p>If a number looks wrong, tell us on our <a href="contact.html">Contact</a> page.</p>
</article>"""


ALERTS_TITLE = "Get Line Alerts on Your Phone | LineSmart"
ALERTS_H1 = "Get line alerts on your phone"
ALERTS_DESC = "Email alerts work today. Phone and browser notifications are offered after you set an alert. 21+."


def _alert_svg(label, paths):
    body = "".join(paths)
    return (
        f'<svg role="img" aria-label="{esc(label)}" viewBox="0 0 48 48" width="48" height="48">'
        f'<rect x="1" y="1" width="46" height="46" rx="10" fill="none" stroke="currentColor" stroke-width="1.5"/>'
        f'{body}</svg>'
    )


def alerts_article():
    """Indexable how-to. No sportsbook names, so the same HTML is safe in Florida."""
    share = _alert_svg("Share", '<path d="M24 30V16M24 16l-5 5M24 16l5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M16 28v6h16v-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>')
    add = _alert_svg("Add to Home Screen", '<rect x="16" y="16" width="16" height="16" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M24 20v8M20 24h8" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>')
    home = _alert_svg("Home screen icon", '<rect x="17" y="12" width="14" height="24" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><rect x="21" y="28" width="6" height="2" rx="1" fill="currentColor"/>')
    bell = _alert_svg("Set an alert", '<path d="M24 14a6 6 0 0 0-6 6c0 5-2 6-2 6h16s-2-1-2-6a6 6 0 0 0-6-6z" fill="none" stroke="currentColor" stroke-width="2"/><path d="M22 32a2 2 0 0 0 4 0" fill="none" stroke="currentColor" stroke-width="2"/>')
    allow = _alert_svg("Allow notifications", '<rect x="14" y="20" width="20" height="10" rx="5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="28" cy="25" r="3" fill="currentColor"/>')
    return f"""<article class="pv sx-page">
<p class="crumbs"><a href="./">LineSmart</a></p>
<h1 class="pv-h1">{ALERTS_H1}</h1>
<p>Email alerts work today. Set one on a game or a player prop and LineSmart emails you once if it happens before the game starts, then the alert turns off. Free account, up to 5 alerts a day. Phone and browser notifications are offered after you set an alert.</p>
<p class="al-go"><a class="pv-live" href="nfl/">Today's games</a></p>
<h2 class="section-title">On iPhone</h2>
<ol class="al-steps">
<li>{share}<span>Tap Share.</span></li>
<li>{add}<span>Tap Add to Home Screen.</span></li>
<li>{home}<span>Open LineSmart from the home-screen icon.</span></li>
<li>{bell}<span>Set an alert on a game or a player prop.</span></li>
<li>{allow}<span>Allow notifications.</span></li>
</ol>
<h2 class="section-title">On Android</h2>
<ol class="al-steps">
<li>{home}<span>Open LineSmart in Chrome.</span></li>
<li>{bell}<span>Set an alert on a game or a player prop.</span></li>
<li>{allow}<span>Allow notifications when Chrome asks.</span></li>
</ol>
<h2 class="section-title">On a computer</h2>
<ol class="al-steps">
<li>{home}<span>Open LineSmart in Chrome, Edge, or Firefox.</span></li>
<li>{bell}<span>Set an alert on a game or a player prop.</span></li>
<li>{allow}<span>Allow notifications when the browser asks.</span></li>
</ol>
<h2 class="section-title">Turn notifications off</h2>
<ul>
<li>Email: delete the alert in Account. Each alert sends one email, then it turns off.</li>
<li>iPhone: open Settings, then Notifications, then LineSmart, and turn Allow Notifications off. You can also remove the home-screen icon.</li>
<li>Android and desktop: open the browser's site settings for linesmart.app and block notifications.</li>
</ul>
<p>LineSmart does not take bets. Past results, not predictions. For adults 21+.</p>
</article>"""


def fbs_ids(standings_doc):
    """Team ids on the NCAAF standings file (ESPN FBS). None when the file has no teams."""
    if not isinstance(standings_doc, dict):
        return None
    ids = []
    for group in standings_doc.get("groups") or []:
        if not isinstance(group, dict):
            continue
        for div in group.get("divisions") or []:
            if not isinstance(div, dict):
                continue
            for team in div.get("teams") or []:
                if isinstance(team, dict) and team.get("id") is not None:
                    ids.append(str(team["id"]))
    return set(ids) or None
