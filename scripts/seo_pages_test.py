"""Tests for scripts/seo_pages.py (crawlable league hub / game / props / team / UFC pages, sitemap, redirects, archive).

Builds from the committed site/data snapshot into a temp copy of site/ (never touches site/), offline, no API key.
Checks every generated page (unique titles + canonicals, og/description, app JS, 21+ / 1-800-GAMBLER / footer, no
'Florida-based', no hard-coded sportsbook offers, no pick language), that every internal link resolves to a file, the
sitemap (valid XML, unique, only real pages, lastmod), robots.txt, /preview/ redirects, the homepage cards, and the
finished-games archive: closing lines captured before the start, the final filled in after the game left the window,
the past-game page, and that a finished game is never pruned.
Usage: python3 scripts/seo_pages_test.py        (DATA_DIR=/path/to/data to test with fresher data)
"""
import hashlib
import html
from html.parser import HTMLParser
import json
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.pop("ODDS_API_KEY", None)
import previews as pv  # noqa: E402
import seo_pages as SP  # noqa: E402

# Short tags the odds tables emit (DK, FD). HR stays. Matched as whole tokens so a tag is not a substring.
_FL_SHORT = "|".join(re.escape(tag) for key, tag in SP.BOOK_TAG.items() if key != "hardrockbet")
FL_OTHER_BOOK = re.compile(rf"DraftKings|FanDuel|\b(?:{_FL_SHORT})\b")
# Only exact known player names are exempt. Sportsbook phrases such as "DK Odds" stay blocked.
_FL_PLAYER_ALLOWLIST = re.compile(r"\bDK\s+Metcalf\b")


def fl_book_scan(text):
    return _FL_PLAYER_ALLOWLIST.sub(" ", text or "")


def fl_other_book_hit(text):
    return FL_OTHER_BOOK.search(fl_book_scan(text))

passed = failed = 0


def check(ok, msg):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL", msg)


class Doc(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title, self.meta, self.links, self.hrefs, self.scripts, self.body = None, {}, {}, [], [], {}
        self._t = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._t = ""
        elif tag == "meta":
            k = a.get("name") or a.get("property") or a.get("http-equiv")
            if k:
                self.meta[k.lower()] = a.get("content") or ""
        elif tag == "link" and a.get("rel"):
            self.links[a["rel"]] = a.get("href") or ""
        elif tag == "a" and a.get("href") is not None:
            self.hrefs.append(a["href"])
        elif tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        elif tag == "body":
            self.body = a
        elif tag == "base":
            self.meta["_base"] = a.get("href") or ""

    def handle_data(self, d):
        if self._t is not None:
            self._t += d

    def handle_endtag(self, tag):
        if tag == "title" and self._t is not None:
            self.title, self._t = self._t.strip(), None


def parse(html):
    d = Doc()
    d.feed(html)
    return d


def ld_scripts(h):
    return [json.loads(raw.replace("<\\/", "</")) for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]


def walk_nodes(o, acc=None):
    acc = [] if acc is None else acc
    if isinstance(o, dict):
        acc.append(o)
        for v in o.values():
            walk_nodes(v, acc)
    elif isinstance(o, list):
        for v in o:
            walk_nodes(v, acc)
    return acc


def node_types(nodes):
    types = set()
    for n in nodes:
        t = n.get("@type")
        if isinstance(t, str):
            types.add(t)
        elif isinstance(t, list):
            types.update(x for x in t if isinstance(x, str))
    return types


GAME_HREF = re.compile(r"(?:^|/)(?:games|fights)/")
RESULT_HREF = re.compile(r"(?:^|/)(?:games|fights|events)/")
LD_TYPES = {
    "hub": {"CollectionPage", "BreadcrumbList"},
    "team": {"SportsTeam", "CollectionPage", "BreadcrumbList"},
    "fighter": {"Person", "CollectionPage", "BreadcrumbList"},
    "game": {"ItemPage", "BreadcrumbList"},
    "player": {"ProfilePage", "Person", "BreadcrumbList"},
    "event": {"ItemPage", "BreadcrumbList"},
    "results": {"CollectionPage", "ItemList", "BreadcrumbList"},
    "state": {"WebPage", "BreadcrumbList", "FAQPage"},
    "states": {"CollectionPage", "BreadcrumbList", "ItemList"},
    "lines": {"ItemList", "BreadcrumbList"},
    "standings": {"CollectionPage", "BreadcrumbList"},
}


def _listed_paths(hrefs, pat):
    """Matching URLs in document order, first time each path appears."""
    out, seen = [], set()
    for href in hrefs:
        if not href or href.startswith(("#", "http:", "https:", "mailto:", "tel:", "sms:", "javascript:", "//")):
            continue
        path = href.split("#", 1)[0].split("?", 1)[0]
        if not pat.search(path):
            continue
        if not path.endswith("/"):
            path += "/"
        if path not in seen:
            seen.add(path)
            out.append(path)
    return out


def visible_game_paths(hrefs):
    """Game and fight URLs in document order, first time each path appears."""
    return _listed_paths(hrefs, GAME_HREF)


def check_item_list(rel, il):
    els = il.get("itemListElement") or []
    check(il.get("@type") == "ItemList" and els and il.get("numberOfItems") == len(els), f"{rel}: ItemList has entries ({il.get('numberOfItems')})")
    ok = all(isinstance(e, dict) and e.get("@type") == "ListItem" and e.get("position") == i and e.get("name") and str(e.get("url") or "").startswith(SP.BASE_URL) for i, e in enumerate(els, 1))
    check(ok, f"{rel}: ItemList positions, names and absolute urls")
    return [e.get("url", "")[len(SP.BASE_URL):] if str(e.get("url") or "").startswith(SP.BASE_URL) else e.get("url") for e in els]


def check_page_ld(rel, h, hrefs, kind):
    """Every generated page: JSON-LD parses and carries the types that page should. Hubs and team pages: ItemList matches the game links."""
    try:
        tops = ld_scripts(h)
    except json.JSONDecodeError as e:
        check(False, f"{rel}: JSON-LD does not parse ({e})")
        return
    nodes = walk_nodes(tops)
    types = node_types(nodes)
    check(bool(tops) and bool(types), f"{rel}: JSON-LD present")
    missing = LD_TYPES.get(kind, set()) - types
    check(not missing, f"{rel}: JSON-LD types {sorted(types)} missing {sorted(missing)}")
    check("SearchAction" not in types, f"{rel}: no SearchAction")
    # The week crawl block repeats game URLs so new pages get found. It sits below #app (the app
    # replaces #app). The ItemList is the hub's own schedule and results, in that order, so those
    # extra links are not part of the comparison.
    scan_hrefs = hrefs
    if kind == "hub" and ('class="sx-pre' in h or 'sx-week:start' in h or 'class="wrap sx-week"' in h):
        body = re.sub(r'<section class="sx-pre\b.*?</section>\s*', "", h, count=1, flags=re.S)
        body = re.sub(r'<!-- sx-week:start -->.*?<!-- sx-week:end -->', "", body, count=1, flags=re.S)
        body = re.sub(r'<div class="wrap sx-week">.*?(?=<main)', "", body, count=1, flags=re.S)
        scan_hrefs = re.findall(r'href="([^"]*)"', body)
    elif kind == "lines" and 'class="sx-discover sx-board"' in h:
        # The board is a crawl list of upcoming games and teams. The ItemList is the comparison table.
        body = re.sub(r'<nav class="sx-discover sx-board".*?</nav>', "", h, count=1, flags=re.S)
        scan_hrefs = re.findall(r'href="([^"]*)"', body)
    games = visible_game_paths(scan_hrefs)
    lists = [n for n in nodes if n.get("@type") == "ItemList"]
    if kind in ("hub", "team", "fighter"):
        if not games:
            check(not lists, f"{rel}: no ItemList when the page links no games")
            return
        check(len(lists) == 1, f"{rel}: one ItemList ({len(lists)})")
        if not lists:
            return
        paths = check_item_list(rel, lists[0])
        check(paths == games, f"{rel}: ItemList matches visible game links ({len(paths)} vs {len(games)}; extra {paths[:2] if paths != games else ''})")
        pages = [n for n in nodes if n.get("@type") == "CollectionPage"]
        check(pages and (pages[0].get("mainEntity") or {}).get("@type") == "ItemList", f"{rel}: ItemList is the CollectionPage mainEntity")
        if kind == "hub":
            check(any(n.get("@type") == "CollectionPage" for n in tops), f"{rel}: hub CollectionPage is top-level")
        else:
            want = "Person" if kind == "fighter" else "SportsTeam"
            ents = [n for n in nodes if n.get("@type") == want]
            about = (pages[0].get("about") or {}).get("@id") if pages else ""
            check(ents and ents[0].get("@id") and ents[0].get("@id") == about, f"{rel}: page about the {want}")
    elif kind == "results":
        pages = [n for n in nodes if n.get("@type") == "CollectionPage"]
        check(pages and any(n.get("@type") == "CollectionPage" for n in tops), f"{rel}: CollectionPage is top-level")
        check(pages and (pages[0].get("mainEntity") or {}).get("@type") == "ItemList", f"{rel}: ItemList is the CollectionPage mainEntity")
        want = _listed_paths(hrefs, RESULT_HREF)
        check(len(lists) == 1, f"{rel}: one ItemList ({len(lists)})")
        if lists and want:
            paths = check_item_list(rel, lists[0])
            check(paths == want, f"{rel}: ItemList matches result links ({len(paths)} vs {len(want)})")
        elif lists:
            check(lists[0].get("numberOfItems") == 0, f"{rel}: empty results page has an empty ItemList")
    elif kind == "state":
        pages = [n for n in nodes if n.get("@type") == "WebPage"]
        about = (pages[0].get("about") or {}) if pages else {}
        check(pages and about.get("@type") == "State" and about.get("name"), f"{rel}: WebPage about a State")
        faqs = [n for n in nodes if n.get("@type") == "FAQPage"]
        check(len(faqs) == 1, f"{rel}: one FAQPage")
        ents = (faqs[0].get("mainEntity") or []) if faqs else []
        check(4 <= len(ents) <= 6, f"{rel}: FAQ has 4-6 questions ({len(ents)})")
        visible = html.unescape(h)
        for ent in ents:
            q, a = ent.get("name") or "", ((ent.get("acceptedAnswer") or {}).get("text") or "")
            check(bool(q and a) and q in visible and a in visible, f"{rel}: FAQ schema matches the visible text ({q[:48]})")
        book_lists = [n for n in lists if str(n.get("name") or "").startswith("Books we compare")]
        if book_lists:
            els = book_lists[0].get("itemListElement") or []
            check(book_lists[0].get("numberOfItems") == len(els) and els, f"{rel}: book ItemList has entries")
            check(all(e.get("@type") == "ListItem" and e.get("position") == i and str(e.get("url") or "").startswith("https://") for i, e in enumerate(els, 1)), f"{rel}: book ItemList positions and https urls")
    elif kind == "standings":
        check(any(n.get("@type") == "CollectionPage" for n in tops), f"{rel}: CollectionPage is top-level")
        check("BreadcrumbList" in types, f"{rel}: breadcrumb JSON-LD")
        check(not lists, f"{rel}: standings page has no ItemList")
    elif kind == "lines":
        check("SportsEvent" not in types and "Event" not in types, f"{rel}: best lines page has no Event markup")
        check("BreadcrumbList" in types, f"{rel}: breadcrumb JSON-LD")
        check(len(lists) == (1 if games else 0), f"{rel}: ItemList only when games are listed ({len(lists)})")
        if lists and games:
            paths = check_item_list(rel, lists[0])
            check(paths == games, f"{rel}: ItemList matches game links ({len(paths)} vs {len(games)})")
    elif kind == "states":
        check(any(n.get("@type") == "CollectionPage" for n in tops), f"{rel}: CollectionPage is top-level")
        check(len(lists) == 1, f"{rel}: one ItemList ({len(lists)})")
        if lists:
            paths = check_item_list(rel, lists[0])
            want = [p for p in _listed_paths(hrefs, re.compile(r"^[a-z0-9-]+/$")) if p.split("/")[0] not in SP.LEAGUE_DIRS and p not in ("states/", "best-lines-today/", "line-moves/", "methodology/", "alerts/")]
            check(paths == want, f"{rel}: ItemList matches state links ({len(paths)} vs {len(want)})")
    elif kind == "moves":
        check("BreadcrumbList" in types and any(n.get("@type") == "CollectionPage" for n in tops), f"{rel}: line-moves CollectionPage")
        if games:
            check(len(lists) == 1, f"{rel}: one ItemList ({len(lists)})")
            if lists:
                paths = check_item_list(rel, lists[0])
                check(paths == games, f"{rel}: ItemList matches the listed games ({len(paths)} vs {len(games)})")
        else:
            check(not lists, f"{rel}: no ItemList when no games are listed")
    else:
        check(not lists, f"{rel}: ItemList only on hubs, team, results, state and line-move pages")


def has_query_words(text):
    """True when lines, spreads and odds each appear as their own word."""
    low = (text or "").lower()
    return all(re.search(r"\b" + w + r"\b", low) for w in ("lines", "spreads", "odds"))


def book_name_tests():
    """ESPN's 'Draft Kings' and a bare 'Hard Rock' display as DraftKings and Hard Rock Bet.
    Florida legal copy is not a book-name field, so it is not rewritten."""
    import book_names as BN
    import build_data as BD
    check(BN.display_book("Draft Kings") == "DraftKings" and BN.display_book("DraftKings") == "DraftKings", "Draft Kings displays as DraftKings")
    check(BN.display_book("Hard Rock") == "Hard Rock Bet" and BN.display_book("Hard Rock Bet") == "Hard Rock Bet", "Hard Rock displays as Hard Rock Bet")
    check(BN.display_book("FanDuel") == "FanDuel" and BN.display_book("ESPN BET") == "ESPN BET", "FanDuel stays; ESPN BET is not one of our books")
    check(BN.display_book("ESPN (Draft Kings)") == "ESPN (DraftKings)", "an ESPN source string replaces only that spelling")
    legal = "in Florida, Hard Rock Bet is the only legal online sportsbook. DraftKings and FanDuel prices are shown for comparison where they are legal."
    check(BN.display_book(legal) == legal, "Florida legal copy is not rewritten")
    check(BN.book_key("Draft Kings") == "draftkings" and BN.book_key("Hard Rock") == "hardrockbet" and BN.book_key("ESPN BET") is None, "book_key maps the ESPN spellings")
    check(SP.TITLE_BOOK["hardrockbet"] == "Hard Rock Bet" and SP._book_name("odds", {"odds": {"provider": "Draft Kings"}}) == "DraftKings", "page copy uses the canonical names")
    alias = {"odds": {"provider": "Draft Kings", "homeML": -150, "awayML": 130}, "books": {}}
    check(SP.page_books(alias, "nba") == ["draftkings"], "an ESPN Draft Kings column counts as DraftKings")
    check(SP.page_books({"odds": {"provider": "Hard Rock", "homeML": -110, "awayML": 100}}, "nba") == ["hardrockbet"], "a Hard Rock column counts as Hard Rock Bet")
    norm = BD.norm_odds({"provider": {"displayName": "Draft Kings"}, "homeTeamOdds": {"moneyLine": -150}, "awayTeamOdds": {"moneyLine": 130}})
    check(norm and norm["provider"] == "DraftKings", f"a new data build stores DraftKings ({norm and norm.get('provider')})")

    class L:
        lg, kind, props = "nba", "basketball", {}
        def is_final(self, g):
            return True
        def score_line(self, g):
            return "LAL 96, SA 99"
        def final_label(self, g):
            return "Final"

    g = {"date": "2026-11-28T02:00:00Z", "state": "post", "completed": True, "_closing": True,
         "away": {"abbr": "LAL", "short": "Lakers", "name": "Los Angeles Lakers", "score": 96},
         "home": {"abbr": "SA", "short": "Spurs", "name": "San Antonio Spurs", "score": 99},
         "odds": {"provider": "Draft Kings", "homeML": -110, "awayML": -110, "homeSpread": -6.5, "awaySpread": 6.5, "total": 220},
         "books": {
             "hardrockbet": {"homeML": -105, "awayML": -115, "homeSpread": -6.5, "awaySpread": 6.5, "total": 220},
             "draftkings": {"homeML": -110, "awayML": -110, "homeSpread": -6.5, "awaySpread": 6.5, "total": 220},
             "fanduel": {"homeML": -108, "awayML": -112, "homeSpread": -6.5, "awaySpread": 6.5, "total": 220},
         }}
    _title, desc = SP.game_meta(L(), g, "1")
    check("Hard Rock Bet" in desc and "DraftKings" in desc and "FanDuel" in desc, f"finished description names Hard Rock Bet ({desc})")
    check(not re.search(r"Hard Rock(?! Bet)", desc) and "Draft Kings" not in desc, f"finished description does not use the short names ({desc})")
    check(len(desc) <= SP.DESC_MAX, f"finished description stays within {SP.DESC_MAX} ({len(desc)})")
    check("legal in Florida" not in desc and "available in Florida" not in desc, "finished description does not place a book in Florida")


def title_limit_tests():
    """Title cap includes the brand suffix; descriptions stop at 155; dedupe cannot push a title back over."""
    check(SP.TITLE_MAX == 60 and SP.DESC_MAX == 155 and len(SP.SUFFIX) == 12, "title 60 including suffix, description 155")
    check(SP.short_person("Christopher Rodriguez Jr.") == "Rodriguez" and SP.short_person("Alan Alpha") == "Alpha", "short person name skips Jr/Sr")
    check(SP.fit("x" * 70, "Short") == "Short" + SP.SUFFIX, "fit(): first candidate that fits with the suffix")
    check(SP.fit("y" * 50, "z" * 55) == "y" * 50, "fit(): drop the suffix rather than exceed 60")
    check(SP.fit("z" * 55, "y" * 50) == "z" * 55, "fit(): first candidate that fits without the suffix")
    long = "North Carolina State Wolfpack versus Appalachian State Mountaineers Odds"
    out = SP.fit(long)
    bare = SP.bare_title(out)
    check(len(out) <= SP.TITLE_MAX and long.startswith(bare) and (bare == long or long[len(bare):].startswith(" ")), f"fit(): word boundary, never mid-word ({out})")
    check(SP.fit("x" * 70) == "x" * SP.TITLE_MAX, "fit(): a single over-long token still stays within 60")
    dated = SP.with_extra("A" * 48, ", Oct 27")
    check(len(dated) <= SP.TITLE_MAX and dated.endswith(", Oct 27") and not dated.endswith(SP.SUFFIX), f"with_extra(): date kept by dropping the suffix ({dated})")
    kept = SP.with_extra("Rays vs Brewers Odds", ", Oct 27")
    check(kept == "Rays vs Brewers Odds, Oct 27" + SP.SUFFIX and len(kept) <= SP.TITLE_MAX, f"with_extra(): suffix stays when the dated title fits ({kept})")
    slug = SP.with_extra("M" * 40, " (" + "n" * 80 + ")")
    check(len(slug) <= SP.TITLE_MAX and "n" in slug, f"with_extra(): long slug stays inside the cap ({len(slug)})")
    clipped = SP.cut("word " * 80)
    check(len(clipped) <= SP.DESC_MAX and clipped.endswith("…") and not clipped[:-1].endswith(" "), f"cut(): descriptions end on a word ({len(clipped)})")
    check(SP.cut("Short description.") == "Short description.", "cut(): short text unchanged")
    sample = "Free NFL odds comparison: spreads, totals and moneylines from DraftKings, Hard Rock Bet and FanDuel, line movement and final scores."
    check(len(sample) <= SP.DESC_MAX and not PROMO_RE.search(sample) and "Florida" not in sample, "comparison description: no promo wording and no Florida availability claim")
    check(SP.hub_books() == "DraftKings, Hard Rock Bet and FanDuel", "hub book list is the odds-table book list")
    check(SP.hub_custom_lead("nba", 0) is None and SP.hub_custom_lead("nfl", 0) is None, "an empty slate keeps the shared empty intro")
    books = SP.hub_books()
    for lg, one, many in (
        ("nfl", "1 upcoming game", "3 upcoming games"),
        ("nba", "1 upcoming game", "3 upcoming games"),
        ("ncaaf", "1 upcoming NCAAF game", "3 upcoming NCAAF games"),
        ("ncaab", "1 upcoming NCAAB game", "3 upcoming NCAAB games"),
    ):
        spec = SP.HUB_COPY[lg]
        title, desc, h1 = SP.fit(spec["title"]), SP.cut(spec["desc"]), spec["h1"]
        check(title == spec["title"] + SP.SUFFIX and len(title) <= SP.TITLE_MAX, f"{lg} hub title <= 60 ({len(title)}: {title})")
        check(desc == spec["desc"] and len(desc) <= SP.DESC_MAX, f"{lg} hub description <= 155 ({len(desc)})")
        check(SP.hub_custom_lead(lg, 1).split(":", 1)[0].endswith(one), f"{lg} singular count ({SP.hub_custom_lead(lg, 1).split(':', 1)[0]})")
        lead = SP.hub_custom_lead(lg, 3)
        check(many in lead and books in lead and lead.startswith("Today's"), f"{lg} intro uses the count and the book list")
        check(not PROMO_RE.search(title + " " + desc + " " + h1 + " " + lead), f"{lg} hub copy has no promo wording")
        check(not FL_CLAIM.search(title + " " + desc + " " + h1 + " " + lead), f"{lg} hub copy does not place a book in Florida")
        blob = f"{spec['title']} {spec['h1']}".lower()
        if lg == "nfl":
            check("nfl spreads" in blob and "betting lines" in blob, f"nfl hub targets spreads and betting lines ({title} / {h1})")
        elif lg == "nba":
            check(spec["title"].lower().startswith("nba odds") and spec["h1"].lower().startswith("nba odds"), f"nba hub leads with NBA odds ({title} / {h1})")
        elif lg == "ncaaf":
            check("college football" in blob and "lines" in blob and "spreads" in blob and "ncaaf odds" in blob, f"ncaaf hub targets college football lines and NCAAF odds ({title} / {h1})")
            check(has_query_words(spec["desc"]) and has_query_words(lead), f"ncaaf description and intro still say lines, spreads and odds")
        elif lg == "ncaab":
            check("ncaab lines" in blob and "college basketball spreads" in blob, f"ncaab hub targets NCAAB lines and college basketball spreads ({title} / {h1})")
            check(has_query_words(spec["desc"]) and has_query_words(lead), f"ncaab description and intro still say lines, spreads and odds")


def _fixture_league(lg):
    ix = json.loads((ROOT / "site" / "data" / lg / "index.json").read_text())
    props_p = ROOT / "site" / "data" / "props" / f"{lg}.json"
    props = json.loads(props_p.read_text()) if props_p.exists() else None
    return SP.League(lg, ix, props, None, pv.parse_dt(ix.get("generated")), SP.BASE_URL)


def game_title_tests():
    """Upcoming titles lead with the matchup, then spread, odds and over/under. Finished titles stay on the score."""
    cases = [
        ("ncaaf", "401856734", "Florida vs Georgia Spread, Odds & Over/Under – Oct 31"),
        ("nfl", "401873026", "Ravens vs Bills Spread, Odds & Over/Under – Nov 1"),
        ("nfl", "401873024", "Cardinals vs Cowboys Spread, Odds & Over/Under – Nov 1"),
        ("ncaab", "401906769", "Miami vs Florida Spread, Odds & Over/Under – Nov 2"),
        ("ncaaf", "401866454", "Buffalo vs Miami OH Spread, Odds & Over/Under – Nov 3"),
        ("ncaaf", "401858509", "Ohio State vs USC Spread, Odds & Over/Under – Oct 31"),
        ("nba", "401909903", "Celtics vs Magic Spread, Odds & Over/Under – Nov 1"),
        ("nba", "401909895", "Grizzlies vs Blazers Spread, Odds & Over/Under – Oct 29"),
        ("nba", "401909893", "Cavaliers vs Hawks Spread, Odds & Over/Under – Oct 29"),
    ]
    leagues = {}
    seen_desc = {}
    for lg, gid, want in cases:
        L = leagues.setdefault(lg, _fixture_league(lg))
        g = L.cur[gid]
        title, desc = SP.game_meta(L, g, gid)
        check(title == want, f"{lg} {gid} title ({title})")
        snippet_ok(title, desc, f"{lg} {gid}", title_books=False)
        check(title.startswith(f"{SP.title_side(g['away'])} vs ") and ("Over/Under" in title or "Spread" in title), f"{lg} {gid} title leads with the matchup and the page ({title})")
        check(SP.title_side(g["away"]) in title and SP.title_side(g["home"]) in title, f"{lg} {gid} title names both teams ({title})")
        if lg in ("ncaaf", "ncaab"):
            check(has_query_words(desc), f"{lg} {gid} description says lines, spreads and odds ({desc})")
            check("Odds" in title, f"{lg} {gid} title still says Odds ({title})")
        seen_desc.setdefault(desc, []).append(gid)
    check(all(len(v) == 1 for v in seen_desc.values()), f"sample game descriptions are unique ({[v for v in seen_desc.values() if len(v) > 1]})")
    # A long college matchup stays readable inside 60, instead of collapsing to abbreviations to keep the brand suffix.
    long_phrase = "Tennessee Tech vs Mississippi St Odds: DK, FD & HR (Nov 2)"
    check(SP.prefer_title([long_phrase, "TNTC vs MSST Odds: DK, FD & HR (Nov 2)"]) == long_phrase, f"prefer_title keeps the readable name ({SP.prefer_title([long_phrase, 'TNTC vs MSST'])})")
    check(SP.day_in_title("Rays vs Brewers Odds (Oct 2)", "Oct 2") and not SP.day_in_title("Rays vs Brewers Odds (Oct 20)", "Oct 2"), "day_in_title does not treat Oct 2 as Oct 20")
    Lnb = _fixture_league("ncaab")
    long_t, long_d = SP.game_meta(Lnb, Lnb.cur["401906791"], "401906791")
    check(long_t.startswith("Tennessee Tech vs Mississippi St ") and len(long_t) <= SP.TITLE_MAX, f"long matchup stays readable ({long_t})")
    snippet_ok(long_t, long_d, "Tennessee Tech", title_books=False)
    # No line and a posted line share the comparison title. The description adds the number only when a line is up.
    L = leagues["ncaaf"]
    bare_t, bare_d = SP.game_meta(L, L.cur["401866454"], "401866454")
    buffalo = json.loads(json.dumps(L.cur["401866454"]))
    buffalo["books"] = {"draftkings": {"homeSpread": -3.5, "awaySpread": 3.5, "homeSpreadOdds": -110, "awaySpreadOdds": -110,
                                       "total": 48.5, "overOdds": -110, "underOdds": -110, "homeML": -160, "awayML": 140}}
    lined, lined_desc = SP.game_meta(L, buffalo, "401866454")
    check(lined == bare_t and "Odds" in lined and "Over/Under" in lined, f"Buffalo title is stable once a line posts ({lined})")
    check("total 48.5" in lined_desc and all(b in lined_desc for b in BOOKS3), f"Buffalo lined description names the number and the books ({lined_desc})")
    snippet_ok(lined, lined_desc, "Buffalo lined", title_books=False)
    check("Miami OH" in bare_d and "total 48.5" not in bare_d, "Buffalo without a line does not invent a number")
    check(has_query_words(bare_d), f"NCAAF game with no number yet still says lines, spreads and odds ({bare_d})")
    done = json.loads(json.dumps(leagues["ncaaf"].cur["401856734"]))
    done["state"], done["completed"] = "post", True
    done["statusDetail"] = "Final"
    done["away"]["score"], done["home"]["score"] = 17, 24
    done["home"]["winner"] = True
    done["_closing"] = True
    fin_t, fin_d = SP.game_meta(leagues["ncaaf"], done, "401856734")
    check("Final Score" in fin_t and "Box Score" in fin_t and has_query_words(fin_d), f"finished NCAAF game with a closing line says lines, spreads and odds ({fin_d})")
    bare_fin = json.loads(json.dumps(done))
    bare_fin["books"], bare_fin["odds"], bare_fin["_closing"] = {}, None, False
    _, bare_fin_d = SP.game_meta(leagues["ncaaf"], bare_fin, "401856734")
    check(has_query_words(bare_fin_d) and "no closing odds, lines or spreads" in bare_fin_d.lower(), f"finished NCAAF game with no line does not invent one ({bare_fin_d})")
    fl = leagues["ncaaf"].cur["401856734"]
    h1 = SP.game_h1(leagues["ncaaf"], fl)
    check(h1.startswith("Florida Gators vs Georgia Bulldogs ") and " at " not in h1, f"neutral H1 uses vs ({h1})")
    check(leagues["ncaaf"].game_slug(fl) == "florida-gators-at-georgia-bulldogs-2026-10-31", "neutral slug stays at")
    intro = SP.game_intro(leagues["ncaaf"], fl, "401856734")
    check("neutral site" in intro and "favored by" in intro and "should win" not in intro.lower(), f"Florida intro is the line, not a pick ({intro[:80]})")
    check(not pv.FORBIDDEN.search(intro) and not PROMO_RE.search(intro), "intro has no pick or promo wording")
    finished = {
        "401873012": "Bengals vs Ravens Oct 25: Final Score 35-13 & Box Score",
        "401873011": "Steelers vs Saints Oct 25: Final Score 16-10 & Box Score",
        "401873016": "Giants vs Texans Oct 25: Final Score 27-21, OT & Box Score",
    }
    nfl = leagues["nfl"]
    for gid, want in finished.items():
        title, desc = SP.game_meta(nfl, nfl.cur[gid], gid)
        check(title == want and len(desc) <= SP.DESC_MAX, f"finished title unchanged ({title})")
    # best number per side: +3.5 beats +3, -2.5 beats -3, lowest total for the over, highest for the under
    g = {"away": {"abbr": "BAL", "short": "Ravens", "name": "Baltimore Ravens"},
         "home": {"abbr": "BUF", "short": "Bills", "name": "Buffalo Bills"}}
    books = {
        "draftkings": {"awaySpread": 3, "homeSpread": -3, "awaySpreadOdds": -110, "homeSpreadOdds": -110,
                       "total": 45, "overOdds": -110, "underOdds": -108, "awayML": 130, "homeML": -150},
        "fanduel": {"awaySpread": 3.5, "homeSpread": -3.5, "awaySpreadOdds": -105, "homeSpreadOdds": -115,
                    "total": 44.5, "overOdds": -105, "underOdds": -115, "awayML": 120, "homeML": -140},
        "hardrockbet": {"awaySpread": 3.5, "homeSpread": -3.5, "awaySpreadOdds": -105, "homeSpreadOdds": -115,
                        "total": 44.5, "overOdds": -105, "underOdds": -115, "awayML": 120, "homeML": -140},
    }
    sides = SP.best_sides(g, books)
    check(sides["spread"][0][2].startswith("+3.5") and sides["spread"][1][2].startswith("-3 ("), f"best spread per side ({sides['spread']})")
    check(sides["total"][0][2].startswith("44.5") and sides["total"][1][2].startswith("45"), f"best over is the lower total, best under the higher ({sides['total']})")
    check(sides["ml"][0][2] == "+130" and sides["ml"][1][2] == "-140", f"best moneyline is the higher price ({sides['ml']})")
    check(SP.best_label(books, SP._market_fns(g)["spread"][0], g).endswith("FD, HR"), f"tied books ({SP.best_label(books, SP._market_fns(g)['spread'][0], g)})")
    # line_cell still scores the home spread only
    cell = SP.line_cell(g, books, {"fanduel": "FanDuel", "draftkings": "DraftKings", "hardrockbet": "Hard Rock"}, "spread")
    check(cell.startswith("BUF -3 ("), f"line_cell unchanged ({cell})")
    # One book on the row: the cell text has the number and no book name. Florida still blanks it.
    def one_book(key, name, spread, odds):
        row = {"homeSpread": spread, "homeSpreadOdds": odds, "awaySpread": -spread, "awaySpreadOdds": odds,
               "total": 41, "overOdds": odds, "underOdds": odds, "homeML": odds, "awayML": 100}
        html = SP.line_cell_html(g, {key: row}, {key: name}, "spread")
        seen = fl_visible_text(f"<td>{html}</td>")
        return html, seen
    dk_html, dk_seen = one_book("draftkings", "DraftKings", -3.5, -137)
    check("-137" not in dk_seen and "-3.5" not in dk_seen and "DraftKings" not in dk_seen, f"single-book DK line is blank in Florida ({dk_seen!r})")
    check('data-fl="national"' in dk_html and "-137" in dk_html and 'data-fl="only">—</span>' in dk_html, "the DK number stays in the crawlable cell")
    fd_html, fd_seen = one_book("fanduel", "FanDuel", -2.5, -141)
    check("-141" not in fd_seen and "-2.5" not in fd_seen and "FanDuel" not in fd_seen, f"single-book FD line is blank in Florida ({fd_seen!r})")
    check('data-fl="national"' in fd_html and "-141" in fd_html, "the FD number stays in the crawlable cell")
    hr_html, hr_seen = one_book("hardrockbet", "Hard Rock Bet", -1.5, -118)
    check("-1.5" in hr_seen and "-118" in hr_seen and "data-fl" not in hr_html, f"a single-book Hard Rock line stays ({hr_seen!r})")
    disagree = {
        "draftkings": {"homeSpread": -4.5, "awaySpread": 4.5, "total": 161.5, "homeML": -180, "awayML": 150},
        "hardrockbet": {"homeSpread": -5.5, "awaySpread": 5.5, "total": 159.5, "homeML": -200, "awayML": 170},
        "fanduel": {"homeSpread": -5.5, "awaySpread": 5.5, "total": 159.5, "homeML": -200, "awayML": 170},
    }
    phrase = SP.spread_phrase({"away": {"short": "Miami", "name": "Miami"}, "home": {"short": "Florida", "name": "Florida"}}, disagree)
    check(phrase == "Florida -4.5 to -5.5", f"spread range ({phrase})")
    js = (ROOT / "site" / "assets" / "app.js").read_text()
    check("PAGE_SEO" in js and ".seo-head" in js and "PAGE_ROUTE === `g/${key}/${id}`" in js, "app.js keeps .seo-head on the matching game route")


def _slate_game(gid, date, state="pre", line=True):
    g = {"id": gid, "date": date, "state": state, "completed": state == "post", "neutral": False,
         "away": {"id": "1", "name": "Away Team", "short": "Away", "abbr": "AWY"},
         "home": {"id": "2", "name": "Home Team", "short": "Home", "abbr": "HOM"}}
    if line:
        g["books"] = {"draftkings": {"homeSpread": -3, "awaySpread": 3, "homeSpreadOdds": -110, "awaySpreadOdds": -110,
                                     "total": 45, "overOdds": -110, "underOdds": -110, "homeML": -150, "awayML": 130}}
    else:
        g["books"] = {}
        g["odds"] = None
    return g


def _slate_league(lg, games, now):
    kind = {"nba": "basketball", "ncaab": "basketball", "nhl": "hockey", "mlb": "baseball"}.get(lg, "football")
    ix = {"league": {"kind": kind}, "games": games, "teams": {}, "generated": "2026-10-31T20:00:00Z"}
    L = SP.League(lg, ix, None, None, now, SP.BASE_URL)
    L.games = {str(g["id"]): g for g in games}
    L.paths = {str(g["id"]): f"{lg}/games/{g['id']}/" for g in games}
    return L


def top_games_order_tests():
    """Top games today: live first, then kickoff, not league priority. The label says so."""
    now = pv.parse_dt("2026-10-31T16:00:00Z")  # noon ET
    live = _slate_game("live", "2026-10-31T15:00:00Z", state="in")   # 11:00 AM ET, in progress
    mid = _slate_game("mid", "2026-10-31T17:00:00Z")                 # 1:00 PM ET
    late = _slate_game("late", "2026-10-31T21:00:00Z")               # 5:00 PM ET
    Ls = {
        "nfl": _slate_league("nfl", [late], now),
        "nba": _slate_league("nba", [mid], now),
        "ncaaf": _slate_league("ncaaf", [live], now),
    }
    # rows are (liveFlag, dt, pri, gidStr, lg, gid, g)
    ids = [r[5] for r in SP.top_game_picks(Ls, now)]
    check(ids == ["live", "mid", "late"], f"live, then kickoff, not NFL-first ({ids})")
    html = SP.home_cards(Ls, now)
    check(SP.TOP_ORDER_LABEL in html and "Best line across books" not in html, "the strip says it is ordered live first, then kickoff")
    strip = html.split('id="hcTop"', 1)[1].split("</section>", 1)[0]
    pos = [strip.find(f'href="{lg}/games/{gid}/"') for lg, gid in (("ncaaf", "live"), ("nba", "mid"), ("nfl", "late"))]
    check(pos[0] != -1 and pos[0] < pos[1] < pos[2], f"top-game cards follow kickoff order ({pos})")


def discover_link_tests():
    """Homepage and a hub link this week's games and the prop pages that have a number on them."""
    now = pv.parse_dt("2026-10-31T20:00:00Z")
    week = [_slate_game(f"g{i}", "2026-11-01T23:00:00Z") for i in range(1, 4)]
    far = _slate_game("far", "2026-11-20T23:00:00Z")
    L = _slate_league("nfl", week + [far], now)
    L.props = {"games": {"g1": {"props": [["p1", "rush_yds", 60.5]]}, "far": {"props": [["p2", "rush_yds", 40]]}}, "players": {}}
    L.players = {
        "p1": {"path": "nfl/props/josh-allen/", "p": {"n": "Josh Allen", "ta": "BUF"}},
        "p2": {"path": "nfl/props/later/", "p": {"n": "Later Back", "ta": "DAL"}},
    }
    nba = _slate_league("nba", [], now)
    home = SP.discover_nav({"nfl": L, "nba": nba}, None, games=True, props=True)
    check('href="nfl/games/g1/"' in home and 'href="nfl/props/josh-allen/"' in home, "homepage links this week's game and its prop page")
    check('href="nfl/games/far/"' not in home and 'href="nfl/props/later/"' not in home, "homepage does not pull a game or prop from outside the week when the week already fills the floor")
    check("Games this week" in home and "Player props this week" in home and 'href="nba/"' in home, "homepage headings and the other league")
    check(home.count("<a ") == home.lower().count("<a href="), "discover links are plain href anchors")
    check('<div class="sx-discover-block"><h2>Leagues</h2>' in home, "league pills stay an open heading")
    check('Games this week <span class="sx-fold-n">(3)</span>' in home and 'Player props this week <span class="sx-fold-n">(1)</span>' in home, "week headings show the count")
    check(home.count("<details") == 2 and home.count('data-week="games"') == 1 and not re.search(r"<details\b[^>]*\bopen\b", home), "games and props start collapsed; only the games list is marked")
    check("sx-fold-live" not in home, "no live count when nothing is in progress")
    games_block = re.search(r'<details\b[^>]*data-week="games".*?</details>', home, re.S).group(0)
    check('href="nfl/games/g1/"' in games_block.split("</summary>", 1)[1] and "<a " not in games_block.split("</summary>", 1)[0], "game links stay inside the collapsed games block")
    props_block = home.split("Player props this week", 1)[1].split("</details>", 1)[0]
    check('href="nfl/props/josh-allen/"' in props_block and "sx-fold-live" not in props_block, "prop links stay inside the collapsed props block")
    hub = SP.discover_nav({"nfl": L, "nba": nba}, "nfl", games=True, props=True, leagues=False)
    check('href="nfl/games/g1/"' in hub and 'href="nfl/props/josh-allen/"' in hub and 'href="nba/"' not in hub, "hub week nav is that sport's games and props")
    check("NFL games this week" in hub and "NFL player props this week" in hub, "hub headings name the sport")
    check('NFL games this week <span class="sx-fold-n">(4)</span>' in hub and 'NFL player props this week <span class="sx-fold-n">(1)</span>' in hub, "hub headings show the count")
    check(not re.search(r"<details\b[^>]*\bopen\b", hub) and 'href="nfl/games/g1/"' in re.search(r"<details\b.*?</details>", hub, re.S).group(0), "hub week lists start collapsed with the links inside")
    # a league with nothing this week still links its soonest game (the old floor)
    later = _slate_league("ncaab", [_slate_game("c1", "2026-11-20T23:00:00Z")], now)
    thin = SP.discover_nav({"ncaab": later}, None, games=True, props=False, leagues=False)
    check('href="ncaab/games/c1/"' in thin and '<span class="sx-fold-n">(1)</span>' in thin and "sx-fold-live" not in thin, "an empty week still links the soonest game, collapsed, with no live count")
    # Homepage cap is 12 per league. A 13th NBA game inside 72 hours still has to be linked.
    soon = [_slate_game(f"n{i}", f"2026-11-01T{10 + i:02d}:00:00Z") for i in range(13)]
    nba13 = _slate_league("nba", soon, now)
    home13 = SP.discover_nav({"nba": nba13}, None, games=True, props=False, leagues=False)
    missing13 = [g["id"] for g in soon if f'href="nba/games/{g["id"]}/"' not in home13]
    check(not missing13 and 'Games this week <span class="sx-fold-n">(13)</span>' in home13,
          f"homepage links every next-72-hour game past the 12-game league cap ({missing13})")
    check(home13.count("<a ") == home13.lower().count("<a href="), "the extra upcoming links stay plain href anchors")


def week_live_tests():
    """In-progress week rows are a LIVE badge. A later kickoff stays a time. A final is not LIVE."""
    now = pv.parse_dt("2026-10-31T20:00:00Z")  # 4:00 PM ET
    live = _slate_game("live1", "2026-10-31T19:00:00Z", "in")
    later = _slate_game("later1", "2026-11-01T18:00:00Z")
    done = _slate_game("done1", "2026-10-31T17:00:00Z", "post")
    L = _slate_league("nfl", [live, later, done], now)
    home = SP.discover_nav({"nfl": L}, None, games=True, props=False, leagues=False)
    when_live = SP._week_when(live, now)
    check('href="nfl/games/live1/"' in home and 'class="sx-live"' in home and "sx-live-badge" in home and ">LIVE<" in home, "in-progress game is a LIVE badge")
    check('data-state="in"' in home and 'data-lg="nfl"' in home and 'data-id="live1"' in home, "live row carries league, id and state")
    check(f'data-when="{when_live}"' in home and "data-start=" in home, f"live row keeps the kickoff for the client ({when_live})")
    row_later = home.split('href="nfl/games/later1/"', 1)[1].split("</li>", 1)[0]
    check("sx-live" not in row_later and "LIVE" not in row_later and "PM ET" in row_later and 'data-state="pre"' in row_later, "a game that has not started stays a time")
    check('href="nfl/games/done1/"' not in home and home.count(">LIVE<") == 1, "a finished game is not listed and does not say LIVE")
    check(home.count("<a ") == home.lower().count("<a href="), "live rows stay plain href anchors")
    done_li = SP._week_game_li("nfl/games/done1/", "Away Team at Home Team", done, now, "nfl")
    check("LIVE" not in done_li and ">Final<" in done_li and 'data-state="post"' in done_li and "sx-live" not in done_li, "a finished row says Final")
    hub = SP.discover_nav({"nfl": L}, "nfl", games=True, props=False, leagues=False)
    check("NFL games this week" in hub and 'class="sx-live"' in hub and ">LIVE<" in hub and 'href="nfl/games/later1/"' in hub, "hub week list badges the live game and keeps the later one")
    summary, rest = home.split("</summary>", 1)
    check('Games this week <span class="sx-fold-n">(2)</span>' in summary and 'class="sx-fold-live">1 live<' in summary and "sx-live-badge" not in summary, "collapsed games heading counts the one in-progress game")
    check('href="nfl/games/live1/"' in rest and not re.search(r"<details\b[^>]*\bopen\b", home), "the live game's link stays inside the closed details")
    check('class="sx-fold-live">1 live<' in hub and not re.search(r"<details\b[^>]*\bopen\b", hub), "hub heading shows the same live count and starts collapsed")
    live2 = _slate_game("live2", "2026-10-31T19:30:00Z", "in")
    both = SP.discover_nav({"nfl": _slate_league("nfl", [live, live2, later], now)}, None, games=True, props=False, leagues=False)
    check('class="sx-fold-live">2 live<' in both and both.count(">LIVE<") == 2 and '<span class="sx-fold-n">(3)</span>' in both, "heading counts every in-progress game")
    js = (ROOT / "site" / "assets" / "week-live.js").read_text()
    check("the-odds-api" not in js.lower() and "fetch(" not in js and "WeekLive" in js, "week-live.js does not fetch and does not call the Odds API")
    check("2 * 60 * 1000" in js and "7 * 3600 * 1000" in js, "client uses the same 2 min / 7 h window as live scores")
    check('details[data-week="games"]' in js and 'n + " live"' in js, "client refreshes the collapsed live count from the same rows")
    css = (ROOT / "site" / "assets" / "styles.css").read_text()
    check(".sx-live-badge" in css and "#dc2626" in css and ".sx-live-badge .live-dot{animation:none}" in css, "LIVE badge, red row, and no pulse under reduced motion")
    check(".sx-fold>summary" in css and "min-height:48px" in css and ".sx-fold-live" in css and "#dc2626" in css and ".sx-fold .sx-chev{transition:none}" in css, "heading is a 48px target, live count is red, chevron motion is off when reduced")
    shell = (ROOT / "site" / "index.html").read_text()
    check('src="assets/week-live.js"' in shell and shell.index("week-live.js") < shell.index('src="assets/app.js"'), "shell loads week-live.js")
    check('"assets/week-live.js"' in (ROOT / "site" / "sw.js").read_text(), "service worker caches week-live.js")


def best_lines_filter_tests():
    """Started, live, final, and no-line games are not listed. A partial line stays, with the missing markets blank.
    Next up skips a day whose games have no posted number."""
    now = pv.parse_dt("2026-10-31T20:00:00Z")  # 4:00 PM ET
    ml_only = _slate_game("nhl-ml", "2026-10-31T23:00:00Z", line=False)
    ml_only["books"] = {"draftkings": {"homeML": -150, "awayML": 130}}
    nfl = _slate_league("nfl", [
        _slate_game("nfl-later", "2026-10-31T23:00:00Z"),          # 7:00 PM ET, still ahead
        _slate_game("nfl-started", "2026-10-31T17:00:00Z"),        # 1:00 PM ET, already started
        _slate_game("nfl-now", "2026-10-31T20:00:00Z"),            # kickoff == build time
        _slate_game("nfl-live", "2026-10-31T23:30:00Z", "in"),
        _slate_game("nfl-final", "2026-10-31T17:00:00Z", "post"),
    ], now)
    nba = _slate_league("nba", [
        _slate_game("nba-noline", "2026-11-01T00:00:00Z", line=False),  # 8:00 PM ET, nothing posted
    ], now)
    nhl = _slate_league("nhl", [ml_only], now)
    rows, nxt = SP._best_line_rows({"nfl": nfl, "nba": nba, "nhl": nhl}, now)
    ids = [r[2] for r in rows]
    check(nxt is None and ids == ["nfl-later", "nhl-ml"], f"today keeps a full line and a moneyline-only game ({ids}, next={nxt})")
    check("nba-noline" not in ids and not any(x in ids for x in ("nfl-started", "nfl-now", "nfl-live", "nfl-final")), f"no-line, started, live and final stay off ({ids})")
    check([r[0] for r in rows] == ["nfl", "nhl"], f"a sport with no lined game is dropped ({[r[0] for r in rows]})")
    # nothing lined today: skip a later day that also has no line
    nfl2 = _slate_league("nfl", [_slate_game("nfl-old", "2026-10-31T17:00:00Z")], now)
    nba2 = _slate_league("nba", [_slate_game("nba-empty-day", "2026-11-01T23:00:00Z", line=False)], now)
    ncaaf = _slate_league("ncaaf", [
        _slate_game("ncaaf-next", "2026-11-02T16:00:00Z"),
        _slate_game("ncaaf-live", "2026-11-02T20:00:00Z", "in"),
    ], now)
    rows2, nxt2 = SP._best_line_rows({"nfl": nfl2, "nba": nba2, "ncaaf": ncaaf}, now)
    check(nxt2 == "2026-11-02" and [r[2] for r in rows2] == ["ncaaf-next"], f"Next up uses the next day that has a line ({[r[2] for r in rows2]}, {nxt2})")


OFFER = re.compile(r'class="of-book|Bet on (DraftKings|FanDuel|Hard Rock|BetMGM|Caesars|Fanatics)|href="https?://[^"]*(draftkings|fanduel|hardrock|betmgm|caesars|fanatics)[^"]*"', re.I)


def mask_official(h):
    """Official book URLs from the data file are not offers. Any other book-domain href still fails."""
    for url in (SP.load_books().get("urls") or {}).values():
        h = h.replace(f'href="{url}"', 'href="https://example.com/book"')
    return h
PROMO_RE = re.compile(r"\b(free bets?|risk[- ]free|no[- ]risk|guaranteed|bonus bets?|no[- ]sweat|free plays?)\b", re.I)   # same list as compliance_test.mjs
# Title and meta-description ban list for game and player-prop pages (also rejects the phrase inside a longer sentence).
SNIPPET_BANNED = re.compile(r"\b(locks?|guaranteed|free bets?|bonus bets?|risk[- ]free|no[- ]sweat|free plays?|free money|can(?:'|’)?t lose)\b", re.I)
FL_CLAIM = re.compile(r"\b(?:legal|available|offered)\s+in\s+florida\b|\bin\s+florida\b", re.I)
DATE_RE = re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\b")
BOOKS3 = ("DraftKings", "FanDuel", "Hard Rock Bet")


def snippet_ok(title, desc, who, books=True, title_books=True):
    """Length, the three books in the description, a date, and none of the banned or Florida-availability phrases.

    Game titles spend the 60 characters on the matchup, the date and the page contents, so they pass title_books=False.
    Player-prop titles still name the three-book comparison.
    """
    blob = f"{title or ''}\n{desc or ''}"
    check(bool(title) and len(title) <= SP.TITLE_MAX, f"{who}: title length {len(title or '')} ({title})")
    check(bool(desc) and 40 <= len(desc) <= SP.DESC_MAX, f"{who}: description length {len(desc or '')}")
    hit = SNIPPET_BANNED.search(blob)
    check(not hit, f"{who}: banned word ({hit and hit.group(0)})")
    hit = pv.FORBIDDEN.search(blob)
    check(not hit, f"{who}: pick or promo language ({hit and hit.group(0)})")
    check(not FL_CLAIM.search(blob), f"{who}: implies a book is available in Florida")
    if books:
        missing = [b for b in BOOKS3 if b not in (desc or "")]
        check(not missing, f"{who}: description missing {missing} ({desc})")
        if title_books:
            check(SP.TITLE_BOOKS in (title or "") or all(b in (title or "") for b in BOOKS3), f"{who}: title does not name the comparison ({title})")
        check(DATE_RE.search(title or "") and DATE_RE.search(desc or ""), f"{who}: title and description need a date ({title} / {desc})")
BAD_NAME = re.compile(r"\bRod\b|Rodney", re.I)


EV_DUR = {"nfl": 3.5, "ncaaf": 3.5, "nba": 2.5, "ncaab": 2.5, "nhl": 2.5, "mlb": 3, "ufc": 3}
ISO_OFF = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?[+-]\d\d:\d\d$")


def _coverage(rel, node):
    """(start, end) from temporalCoverage, an ISO 8601 interval."""
    raw = node.get("temporalCoverage") or ""
    parts = raw.split("/")
    check(len(parts) == 2 and ISO_OFF.match(parts[0]) and ISO_OFF.match(parts[1]), f"{rel}: temporalCoverage is an ISO interval ({raw})")
    return pv.parse_dt(parts[0]), pv.parse_dt(parts[1])


def _no_event_offers(rel, nodes):
    """The offers warning comes from Event rich results. Odds pages are not events and do not invent an offer."""
    for node in nodes:
        t = node.get("@type")
        types = t if isinstance(t, list) else [t]
        check(not any(x in SP.EVENT_TYPES or x == "Offer" for x in types), f"{rel}: no Event or Offer type ({types})")
        check("offers" not in node, f"{rel}: no offers property ({node.get('@type')} {node.get('name')})")


def event_ld_ok(rel, h, lg, kind):
    """ItemPage JSON-LD for a game, fight or UFC card. Validates as a WebPage subtype, which does not expect offers."""
    lds = [json.loads(x.replace("<\\/", "</")) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]
    nodes = walk_nodes(lds)
    _no_event_offers(rel, nodes)
    evs = [x for x in lds if x.get("@type") == "ItemPage"]
    check(len(evs) == 1, f"{rel}: one ItemPage JSON-LD ({len(evs)})")
    if not evs:
        return None
    ev = evs[0]
    st, en = _coverage(rel, ev)
    check(ev.get("name") and ev.get("url") == SP.BASE_URL + rel, f"{rel}: name and canonical url")
    check(isinstance(ev.get("description"), str) and ev["description"].strip(), f"{rel}: ItemPage description ({ev.get('description')!r})")
    check(st and en and en > st, f"{rel}: coverage ends after it starts")
    if kind != "event":
        check(bool(st and en) and en - st == timedelta(hours=EV_DUR[lg]), f"{rel}: coverage = start + {EV_DUR[lg]}h for {lg}")
    loc = ev.get("contentLocation") or {}
    check(loc.get("@type") == "Place" and (loc.get("address") or {}).get("@type") == "PostalAddress" and (loc.get("address") or {}).get("addressCountry"), f"{rel}: contentLocation Place + PostalAddress")
    check(loc.get("name") not in ("TBD", ""), f"{rel}: no placeholder venue name")
    org = ev.get("mentions") or {}
    check(org.get("@type") == "SportsOrganization" and org.get("name") and str(org.get("url") or "").startswith("https://") and org.get("url") == SP.ORGANIZER[lg][2], f"{rel}: mentions the league ({org})")
    about = ev.get("about") or []
    want = "Person" if lg == "ufc" else "SportsTeam"
    check(len(about) >= 2 and (kind == "event" or len(about) == 2) and all(p.get("@type") == want and p.get("name") for p in about), f"{rel}: about is {want}s with names")
    check(all(str(p.get("url", SP.BASE_URL)).startswith(SP.BASE_URL) for p in about) and any(p.get("url") for p in about), f"{rel}: teams or fighters link LineSmart pages")
    visible = re.sub(r"<script\b.*?</script>", " ", h, flags=re.S)
    check("Free odds and stats" not in visible and "Not a ticket" not in visible, f"{rel}: no invented offer wording")
    part = ev.get("isPartOf")
    if isinstance(part, dict):
        check(part.get("@type") == "ItemPage" and part.get("name") and str(part.get("url") or "").startswith(SP.BASE_URL + "ufc/events/"), f"{rel}: isPartOf is the card")
        check(isinstance(part.get("description"), str) and part["description"].strip(), f"{rel}: card description ({part.get('description')!r})")
        pst, pen = _coverage(rel + " card", part)
        check(pst and pen and pen > pst, f"{rel}: card coverage")
        sorg = part.get("mentions") or {}
        check(sorg.get("name") and sorg.get("url") == SP.ORGANIZER["ufc"][2], f"{rel}: card mentions UFC")
        pabout = part.get("about") or []
        check(len(pabout) >= 2 and all(p.get("@type") == "Person" and p.get("name") for p in pabout), f"{rel}: card about the fighters")
        check("offers" not in part, f"{rel}: card has no offers")
    if lg != "ufc" and kind != "event":
        names = [p.get("name") for p in about]
        check(len(names) == 2 and all(names), f"{rel}: both teams named ({names})")
    return ev


def ufc_fixture(now):
    """Small UFC card (upcoming, two segments) + a finished one, in the shape scripts/ufc.py writes."""
    def f(i, name, rec="10-2-0", win=None):
        return {"id": str(i), "abbr": name.split()[-1].upper(), "name": name, "short": name, "last": name.split()[-1], "record": rec, "country": "USA", "winner": win}
    def ev(eid, name, d0, segs, state, venue):
        return {"id": eid, "name": name, "short": name.split(":")[0], "date": d0, "state": state, **venue, "segments": segs, "broadcasts": ["Paramount+"]}
    now = now.replace(minute=0, second=0, microsecond=0)   # JSON-LD times are to the minute
    vx = {"venue": "Meta APEX", "city": "Las Vegas", "venueState": "NV", "venueCountry": "USA"}
    d_pre, d_main = SP.iso(now + timedelta(days=2)), SP.iso(now + timedelta(days=2, hours=3))
    d_past = SP.iso(now - timedelta(days=2))
    def bout(i, d, a, h, e, seg, state="pre", main=False):
        return {"id": str(i), "date": d, "name": f"{a['name']} vs. {h['name']}", "state": state, "statusDetail": "Final" if state == "post" else "Sat",
                "completed": state == "post", **vx, "away": a, "home": h, "event": {"id": e["id"], "name": e["name"]}, "segment": seg,
                "segmentName": "Main Card" if seg == "main" else "Prelims", "matchNo": 1 if main else 5, "weightClass": "Lightweight", "rounds": 5 if main else 3,
                "mainEvent": main, "result": ({"winner": a["id"], "method": "Decision"} if state == "post" else None), "books": {}, "odds": None}
    e1 = ev("900001", "UFC Fight Night: Alpha vs. Bravo", d_pre, [{"key": "main", "name": "Main Card", "start": d_main}, {"key": "prelims1", "name": "Prelims", "start": d_pre}], "pre", vx)
    e2 = ev("900002", "UFC 999: Charlie vs. Delta", d_past, [{"key": "main", "name": "Main Card", "start": d_past}], "post", vx)
    games = [bout(1, d_main, f(11, "Alan Alpha"), f(12, "Bob Bravo"), e1, "main", main=True), bout(2, d_pre, f(13, "Carl Echo"), f(14, "Dan Fox"), e1, "prelims1"),
             bout(3, d_past, f(15, "Cal Charlie", win=True), f(16, "Don Delta", win=False), e2, "main", state="post", main=True)]
    return {"generated": SP.iso(now), "league": {"key": "ufc", "name": "UFC", "full": "UFC (Mixed Martial Arts)", "kind": "mma"}, "teams": {}, "events": [e1, e2], "games": games}


def page_dirs(site):
    for d in SP.GEN_DIRS:
        if (site / d).exists():
            yield from sorted((site / d).rglob("index.html"))


def resolve(site, page_rel, base, href):
    """File a relative href points to (or None for anchors / external / app routes)."""
    if not href or href.startswith(("#", "http:", "https:", "mailto:", "tel:", "sms:", "javascript:", "//")):
        return None
    href = href.split("#", 1)[0].split("?", 1)[0]
    root = Path(os.path.normpath(str(Path("/") / page_rel / base))) if base is not None else Path("/") / page_rel
    t = Path(os.path.normpath(str(root / href))) if href else root
    f = site / str(t).lstrip("/")
    if href.endswith("/") or href == "" or f.is_dir():
        return f / "index.html"
    return f


def build_copy(tmp, name="site"):
    site = tmp / name
    top = str(ROOT / "site")

    def ign(d, names):   # generated output only at the top of site/ (site/data/nfl/ is input)
        if d == top:
            return [n for n in names if n in SP.GEN_DIRS or n == ".seo.tmp" or (n.startswith(".") and n.endswith(".old"))]
        return ["pages.json"] if d.endswith("data") else []
    shutil.copytree(ROOT / "site", site, ignore=ign)
    if os.environ.get("DATA_DIR"):     # test against fresher data (e.g. a deployed snapshot with props and UFC)
        shutil.rmtree(site / "data")
        shutil.copytree(os.environ["DATA_DIR"], site / "data", ignore=shutil.ignore_patterns("pages.json"))
    return site


WTW_ADVICE = re.compile(r"\b(cents?|bet this|lean|value play|sharp|juice|vig|hook|steam|chalk|fade|hammer|lock)\b", re.I)


def wtw_league(lg, kind, games, props=None):
    ix = {"league": {"kind": kind}, "games": games, "generated": "2026-10-26T00:00:00Z"}
    L = SP.League(lg, ix, props, None, pv.parse_dt("2026-10-26T00:00:00Z"), SP.BASE_URL)
    L.current = {g["id"] for g in games}
    return L


def wtw_game(**kw):
    g = {"id": "9001", "state": "pre", "date": "2026-11-01T17:00Z",
         "away": {"id": "6", "name": "Dallas Cowboys", "short": "Cowboys", "abbr": "DAL"},
         "home": {"id": "21", "name": "Philadelphia Eagles", "short": "Eagles", "abbr": "PHI"}}
    g.update(kw)
    return g


class _FlVisible(HTMLParser):
    """Body text a Florida visitor sees once the ls-fl rules hide national copy and DK/FD rows."""

    _VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag in self._VOID:
            return
        d = {k: (v or "") for k, v in attrs}
        parent = self.stack[-1] if self.stack else False
        book = d.get("data-book", "").lower()
        move = d.get("data-move-book", "").lower()
        fl = d.get("data-fl", "")
        hidden = any(k == "hidden" for k, _ in attrs) and fl != "only"
        hide = parent or hidden or tag in ("script", "style", "head", "noscript") or fl == "national"
        hide = hide or book in ("draftkings", "fanduel", "espn") or move in ("draftkings", "fanduel", "espn")
        self.stack.append(hide)

    def handle_endtag(self, tag):
        if tag in self._VOID:
            return
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if not self.stack or not self.stack[-1]:
            self.parts.append(data)

    def handle_startendtag(self, tag, attrs):
        return


def fl_visible_text(page_html):
    parser = _FlVisible()
    parser.feed(page_html)
    parser.close()
    return " ".join("".join(parser.parts).split())


def wtw_clean(notes, what):
    for k, t in notes:
        bad = pv.FORBIDDEN.search(t) or PROMO_RE.search(t) or WTW_ADVICE.search(t)
        check(not bad, f"wtw {what}/{k}: no pick, promo or slang words ({bad and bad.group(0)})")


def wtw_tests():
    """'What to watch' notes: real data only, plain dollars, skipped when missing."""
    books = {"draftkings": {"homeML": -162, "awayML": 136, "homeSpread": -3.5, "awaySpread": 3.5, "homeSpreadOdds": -110, "awaySpreadOdds": -110,
                            "total": 44.5, "overOdds": -110, "underOdds": -110},
             "hardrockbet": {"homeML": -150, "awayML": 134, "homeSpread": -3.5, "awaySpread": 3.5, "homeSpreadOdds": -112, "awaySpreadOdds": -108,
                             "total": 44.5, "overOdds": -108, "underOdds": -112},
             "fanduel": {"homeML": -158, "awayML": 134, "homeSpread": -4, "awaySpread": 4, "homeSpreadOdds": -105, "awaySpreadOdds": -115,
                         "total": 45, "overOdds": -110, "underOdds": -110}}
    move = {"book": "draftkings", "since": "2026-10-20T12:00:00Z", "spread": {"open": 3, "cur": -3.5, "delta": -6.5}, "total": {"open": 48.5, "cur": 44.5, "delta": -4}}
    wx = {"kind": "forecast", "label": "Light rain", "temp": 41, "wind": 18, "gust": 29, "pop": 70, "precipType": "rain", "watch": [{"k": "wind"}]}
    detail = {"injuriesAvailable": True, "injuries": {
        "6": [{"player": "Guard One", "pos": "G", "status": "Out"}, {"player": "Dak Prescott", "pos": "QB", "status": "Out"},
              {"player": "Wide Out", "pos": "WR", "status": "Doubtful"}, {"player": "Maybe Guy", "pos": "TE", "status": "Questionable"}],
        "21": [{"player": "Long Term", "pos": "RB", "status": "Injured Reserve"}]}}
    log = [["2026-10-25", "NYG", "vs", {"rec_yds": 80}], ["2026-10-18", "WSH", "@", {"rec_yds": 95}], ["2026-10-11", "NYG", "@", {"rec_yds": 71}],
           ["2026-10-04", "SF", "vs", {"rec_yds": 102}], ["2026-09-27", "LAR", "@", {"rec_yds": 40}]]
    props = {"markets": {"rec_yds": ["Receiving yards", "Rec yds"]}, "players": {"77": {"n": "CeeDee Lamb", "ta": "DAL", "pos": "WR", "log": log}},
             "games": {"9001": {"props": [["77", "rec_yds", 65.5, None, None, {"draftkings": {}}]]}}}
    g = wtw_game(books=books, move=move, weather=wx)
    L = wtw_league("nfl", "football", [g], props)
    notes = SP.what_to_watch(L, g, "9001", detail)
    by = dict(notes)
    check([k for k, _ in notes] == ["gap", "move", "inj", "wx"], f"wtw: gap, move, injuries, notable weather first; max {SP.WTW_MAX} ({[k for k, _ in notes]})")
    check(by.get("gap") == "Eagles moneyline: risk $150 to win $100 at Hard Rock Bet vs $162 at DraftKings.", f"wtw gap in plain dollars ({by.get('gap')})")
    check(by.get("move") == "Eagles spread moved from +3 to -3.5 and the total from 48.5 to 44.5 since the opening line (DraftKings).", f"wtw movement ({by.get('move')})")
    check(by.get("inj") == "Listed out for the Cowboys: Guard One (G), Dak Prescott (QB) and 1 more.", f"wtw injuries: out/doubtful only, report order, IR/questionable skipped ({by.get('inj')})")
    check(by.get("wx") == "Forecast near the start: Light rain, 41°F, wind 18 mph (gusts 29 mph), 70% chance of rain.", f"wtw weather ({by.get('wx')})")
    check(SP.wtw_prop(L, "9001") == "CeeDee Lamb went over 65.5 receiving yards in 4 of the last 5 games.", f"wtw hot prop with last-5 rate ({SP.wtw_prop(L, '9001')})")
    wtw_clean(notes + [("prop", SP.wtw_prop(L, "9001"))], "full")
    sec = SP.wtw_section(notes)
    check(sec.count("<li ") == 4 and 'id="wtw-s"' in sec and ">What to watch</h2>" in sec and "not a prediction" not in sec and "ld+json" not in sec, "wtw section: visible list, disclaimer lives in the page note, no JSON-LD")
    check('class="wtw-gap" data-fl="national"' in sec and 'class="wtw-move" data-fl="national"' in sec and 'class="wtw-inj"' in sec and 'wtw-inj" data-fl' not in sec, "wtw book notes are hidden for Florida; injuries stay")
    # underdog prices: what a $100 bet wins
    g2 = wtw_game(books={"draftkings": {"awayML": 170}, "fanduel": {"awayML": 185}})
    check(SP.wtw_gap(wtw_league("nfl", "football", [g2]), g2) == "Cowboys moneyline: a $100 bet wins $185 at FanDuel vs $170 at DraftKings.", "wtw gap: underdog wording")
    # mild weather fills a spare slot after the prop; one book = no gap; small gaps skipped
    g3 = wtw_game(books={"draftkings": books["draftkings"]}, weather=dict(wx, wind=6, gust=8, pop=0, label="Clear", watch=[]))
    L3 = wtw_league("nfl", "football", [g3], props)
    n3 = SP.what_to_watch(L3, g3, "9001", {})
    check([k for k, _ in n3] == ["prop", "wx"] and dict(n3)["wx"] == "Forecast near the start: Clear, 41°F, wind 6 mph (gusts 8 mph).", f"wtw: one book -> no gap, no move/injuries data -> skipped, mild weather last ({n3})")
    g4 = wtw_game(books={"draftkings": {"homeML": -110}, "fanduel": {"homeML": -112}})
    check(SP.wtw_gap(wtw_league("nfl", "football", [g4]), g4) is None, "wtw gap: under $5 difference skipped")
    # nothing known -> no notes, no section; indoor / pending weather never a note
    g5 = wtw_game(weather={"kind": "indoor", "roof": "dome"})
    L5 = wtw_league("nfl", "football", [g5])
    check(SP.what_to_watch(L5, g5, "9001", {}) == [] and SP.wtw_section([]) == "", "wtw: no data -> no section")
    # finals, live games and games outside the data window get nothing
    for st, extra in (("post", {}), ("in", {}), ("pre", {"completed": True})):
        gf = wtw_game(state=st, books=books, move=move, **extra)
        check(SP.what_to_watch(wtw_league("nfl", "football", [gf], props), gf, "9001", detail) == [], f"wtw: none for state={st} {extra}")
    gx = wtw_game(books=books)
    Lx = wtw_league("nfl", "football", [gx]); Lx.current = set()
    check(SP.what_to_watch(Lx, gx, "9001", {}) == [], "wtw: none for archived games")
    # hockey: moneyline move (not -101 -> +101 noise), puck line label, goals total
    gh = wtw_game(books={"draftkings": {"homeSpread": -1.5, "homeSpreadOdds": 180, "total": 6.5, "overOdds": 102}, "fanduel": {"homeSpread": -1.5, "homeSpreadOdds": 165, "total": 6.5, "overOdds": -104}},
                  move={"book": "draftkings", "homeML": {"open": -135, "cur": -162}, "awayML": {"open": 101, "cur": -101}})
    Lh = wtw_league("nhl", "hockey", [gh])
    check(SP.wtw_gap(Lh, gh) == "Eagles -1.5 puck line: a $100 bet wins $180 at DraftKings vs $165 at FanDuel.", f"wtw hockey gap ({SP.wtw_gap(Lh, gh)})")
    check(SP.wtw_move(Lh, gh) == "Eagles moneyline moved from -135 to -162 since the opening line (DraftKings).", f"wtw hockey move ({SP.wtw_move(Lh, gh)})")
    gn = wtw_game(move={"book": "draftkings", "awayML": {"open": 101, "cur": -101}})
    check(SP.wtw_move(wtw_league("nhl", "hockey", [gn]), gn) is None, "wtw: +101 -> -101 is not a move")


def edge_cases(tmp):
    """Postponed stays a live page, canceled has no score, a renamed team leaves a stub, thin finals stay up."""
    site = build_copy(tmp, "siteE")
    data = site / "data"
    now = pv.parse_dt(json.loads((data / "meta.json").read_text())["generated"])
    ix = json.loads((data / "nfl" / "index.json").read_text())

    def side(tid, name, abbr, score=None, winner=False):
        row = {"id": str(tid), "abbr": abbr, "name": name, "short": name.split()[-1], "record": "1-0"}
        if score is not None:
            row["score"] = score
        if winner:
            row["winner"] = True
        return row

    def game(gid, when, away, home, state, detail, books=None):
        return {"id": gid, "date": SP.iso(when), "state": state, "statusDetail": detail, "completed": state == "post" and "postpon" not in detail.lower() and "cancel" not in detail.lower(),
                "venue": "Test Field", "city": "Miami", "venueState": "FL", "venueCountry": "US",
                "home": home, "away": away, "books": books or {}, "odds": None}

    books = {"draftkings": {"homeSpread": -3.5, "awaySpread": 3.5, "homeSpreadOdds": -110, "awaySpreadOdds": -110,
                            "homeML": -160, "awayML": 140, "total": 44.5, "overOdds": -110, "underOdds": -110, "asOf": SP.iso(now - timedelta(hours=5))},
             "hardrockbet": {"homeSpread": -3, "awaySpread": 3, "homeML": -150, "awayML": 130, "total": 45, "overOdds": -110, "underOdds": -110}}
    A, B, C, D = side("91001", "Alpha Test", "ALP"), side("91002", "Beta Test", "BET"), side("91003", "Gamma Test", "GAM"), side("91004", "Delta Test", "DEL")
    thin = game("pp-thin", now - timedelta(days=80), side("91001", "Alpha Test", "ALP", 10), side("91002", "Beta Test", "BET", 20, True), "post", "Final")
    lined = game("pp-lined", now - timedelta(days=40), side("91003", "Gamma Test", "GAM", 14), side("91004", "Delta Test", "DEL", 21, True), "post", "Final", books)
    post = game("pp-post", now - timedelta(days=2), side("91001", "Alpha Test", "ALP"), side("91003", "Gamma Test", "GAM"), "post", "Postponed", books)
    can = game("pp-can", now - timedelta(days=3), side("91003", "Gamma Test", "GAM", 0), side("91004", "Delta Test", "DEL", 0), "post", "Canceled")
    sus = game("pp-sus", now - timedelta(days=1), side("91001", "Alpha Test", "ALP", 1), side("91002", "Beta Test", "BET", 0, True), "post", "Suspended", books)
    sus["completed"] = True
    held = game("pp-held", now - timedelta(hours=20), side("91003", "Gamma Test", "GAM", 0), side("91004", "Delta Test", "DEL", 0), "post", "FT")
    held["completed"] = False
    pre = game("pp-pre", now + timedelta(days=3), side("91001", "Alpha Test", "ALP"), side("91004", "Delta Test", "DEL"), "pre", "Sun", books)
    ix["games"].extend([thin, lined, post, can, sus, held, pre])
    (data / "nfl" / "index.json").write_text(json.dumps(ix))
    arch = tmp / "archE"
    SP.build(site, data, now, archive_dir=arch)
    man = json.loads((data / "pages.json").read_text())
    gman = man["g"]["nfl"]

    def page(gid):
        rel = gman[gid]
        return rel, (site / rel / "index.html").read_text()

    rel, h = page("pp-thin")
    check("Closing lines not recorded" in h and "Final score" in h, "final with no closing line says so, and still has the score")
    rel, h = page("pp-lined")
    check("Closing lines" in h and "Closed at" in h and 'class="card sx-result"' in h, "final with lines shows the closing table and the closed-at time")
    ev = event_ld_ok(rel, h, "nfl", "game")
    check(ev and ev.get("@type") == "ItemPage" and "offers" not in ev and "eventStatus" not in ev, "lined final is an ItemPage with no offers or event status")
    rel, h = page("pp-post")
    check("Postponed" in h and "Final score" not in h and 'class="sx-score' not in h, "postponed page stays up and is not a final")
    ev = event_ld_ok(rel, h, "nfl", "game")
    check(ev and ev.get("@type") == "ItemPage" and "offers" not in ev and "eventStatus" not in ev, "postponed JSON-LD is not an Event and has no offers")
    check(f'href="{rel}"' not in (site / "nfl" / "results" / "index.html").read_text().split('id="recent-s"', 1)[-1].split('id="by-team"', 1)[0], "postponed game is not listed as a result")
    rel, h = page("pp-can")
    check("Canceled" in h and "No score" in h and 'class="sx-score' not in h, "canceled page stays up and shows no score")
    ev = event_ld_ok(rel, h, "nfl", "game")
    check(ev and ev.get("@type") == "ItemPage" and "offers" not in ev and "eventStatus" not in ev, "canceled JSON-LD is not an Event and has no offers")
    check((site / "nfl" / "results" / "index.html").exists() and "CollectionPage" in (site / "nfl" / "results" / "index.html").read_text(), "results index has CollectionPage")
    rel, h = page("pp-sus")
    check("Suspended" in h and "No score" in h and 'class="sx-score' not in h and "Final score" not in h, "suspended page shows the status and no score")
    check(f'href="{rel}"' not in (site / "nfl" / "results" / "index.html").read_text().split('id="recent-s"', 1)[-1].split('id="by-team"', 1)[0], "suspended game is not listed as a result")
    check("21+" in h and "1-800-GAMBLER" in h and "1-833-PLAYWISE" in h, "suspended page keeps the 21+ notice and the helplines")
    sus_main = h.split('id="app">', 1)[-1].split("</main>", 1)[0]
    check(not re.search(r"(?:DraftKings|FanDuel).{0,80}legal in Florida|legal in Florida.{0,80}(?:DraftKings|FanDuel)", sus_main, re.I), "suspended page does not say DraftKings or FanDuel are legal in Florida")
    rel, h = page("pp-held")
    check("Not played" in h and 'class="sx-score' not in h and "Final score" not in h, "post without completed is not rendered as a final")
    check(f'href="{rel}"' not in (site / "nfl" / "results" / "index.html").read_text().split('id="recent-s"', 1)[-1].split('id="by-team"', 1)[0], "unfinished post game is not listed as a result")
    # reschedule: old slug becomes a stub
    old_pre = gman["pp-pre"]
    ix = json.loads((data / "nfl" / "index.json").read_text())
    for g in ix["games"]:
        if g["id"] == "pp-pre":
            g["date"] = SP.iso(now + timedelta(days=10))
    (data / "nfl" / "index.json").write_text(json.dumps(ix))
    SP.build(site, data, now + timedelta(hours=1), archive_dir=arch)
    man = json.loads((data / "pages.json").read_text())
    new_pre = man["g"]["nfl"]["pp-pre"]
    check(new_pre != old_pre and (site / old_pre / "index.html").exists(), f"reschedule keeps the old path as a stub ({old_pre} -> {new_pre})")
    stub = (site / old_pre / "index.html").read_text()
    check(f'rel="canonical" href="{SP.BASE_URL + new_pre}"' in stub or f'href="{SP.BASE_URL + new_pre}"' in stub, "reschedule stub canonical points at the new page")
    check("http-equiv" in stub and "refresh" in stub, "reschedule stub meta-refreshes")
    # team rename
    old_team = man["t"]["nfl"]["91002"]
    ix = json.loads((data / "nfl" / "index.json").read_text())
    for g in ix["games"]:
        for s in ("home", "away"):
            if str((g.get(s) or {}).get("id")) == "91002":
                g[s]["name"] = "Beta Renamed"
    (data / "nfl" / "index.json").write_text(json.dumps(ix))
    SP.build(site, data, now + timedelta(hours=2), archive_dir=arch)
    man = json.loads((data / "pages.json").read_text())
    new_team = man["t"]["nfl"]["91002"]
    check(new_team != old_team and "beta-renamed" in new_team, f"rename moves the team URL ({old_team} -> {new_team})")
    th = (site / old_team / "index.html").read_text()
    check(f'href="{SP.BASE_URL + new_team}"' in th and "refresh" in th, "old team slug is a canonical + meta-refresh stub")
    stored = json.loads((arch / "state.json").read_text())["team_paths"]["nfl"]["91002"]
    check(stored[0] == new_team and old_team in stored, f"team_paths remembers the old slug ({stored})")
    # drop them out of the data window: pages stay
    ix = json.loads((data / "nfl" / "index.json").read_text())
    ix["games"] = [g for g in ix["games"] if not str(g["id"]).startswith("pp-")]
    (data / "nfl" / "index.json").write_text(json.dumps(ix))
    SP.build(site, data, now + timedelta(days=70), archive_dir=arch)
    man = json.loads((data / "pages.json").read_text())["g"]["nfl"]
    for gid in ("pp-thin", "pp-lined", "pp-post", "pp-can", "pp-sus", "pp-held"):
        check(gid in man and (site / man[gid] / "index.html").exists(), f"{gid} still published 70 days later")
    check("Postponed" in (site / man["pp-post"] / "index.html").read_text(), "postponed game is still labeled Postponed after it leaves the window")
    check("Closing lines not recorded" in (site / man["pp-thin"] / "index.html").read_text(), "thin final still says closing lines were not recorded")


def _main_text(h):
    return h.split('id="app">', 1)[1].split("</main>", 1)[0]


def state_built_checks(site):
    """Pages built from the data file: Florida, a full legal state, an uncertain state, an empty book list."""
    doc = SP.load_books()
    legal = {slug for _, _, slug in SP.legal_states(doc)}
    check(len(legal) == 33 and all((site / slug / "index.html").exists() for slug in legal), "a page for every onlineLegal state")
    check((site / "states" / "index.html").exists(), "/states/ index exists")
    for code, st in doc["states"].items():
        slug = st.get("slug") or ""
        if st.get("onlineLegal"):
            continue
        check(not slug or not (site / slug).exists(), f"{code}: no neutral page yet")
    fl = (site / "florida" / "index.html").read_text()
    fl_main = _main_text(fl)
    check("only legal online sportsbook" in fl_main and "Hard Rock Bet" in fl_main, "Florida says Hard Rock Bet is the only legal online sportsbook")
    check("DraftKings" not in fl_main and "FanDuel" not in fl_main, "Florida main does not name DraftKings or FanDuel")
    check("BetMGM" not in fl_main and "betmgm" not in fl_main.lower(), "BetMGM never appears on the Florida page")
    check("https://www.hardrock.bet/" in fl_main, "Florida links the Hard Rock Bet official site")
    check("Online sports betting is legal in Florida." in fl_main, "Florida says online betting is legal as its own sentence")
    check("legal in Florida as of" not in fl_main and "is legal as of" not in fl_main, "Florida does not glue the word legal to the verification date")
    check("Last verified October 26, 2026" in fl_main, "Florida keeps a clear verification date")
    check("best price among Hard Rock Bet" not in fl_main and "The lines are the Hard Rock Bet price." in fl_main, "one book reads as that book's price")
    check("October 26, 2026" in fl_main and "https://www.americangaming.org/" in fl_main, "Florida shows asOf and a source link")
    check("1-833-PLAYWISE" in fl_main and "1-800-GAMBLER" in fl_main, "Florida helpline is 1-833-PLAYWISE plus 1-800-GAMBLER")
    check('data-page="state"' in fl and 'data-route="' not in fl, "Florida page stays static")
    ny = _main_text((site / "new-york" / "index.html").read_text())
    check("DraftKings" in ny and "FanDuel" in ny and "BetMGM" in ny, "New York lists its books")
    check("The lines are the best price among DraftKings, FanDuel and BetMGM." in ny, "several books still say best price among")
    check("Status unconfirmed" not in ny and "1-877-8-HOPENY" in ny, "New York is a straight legal page with its helpline")
    la = _main_text((site / "louisiana" / "index.html").read_text())
    check("Status unconfirmed" in la and "parishes" in la, "Louisiana shows the note and status unconfirmed")
    check("Online sports betting is legal in Louisiana" not in la, "Louisiana does not get a flat yes")
    de = _main_text((site / "delaware" / "index.html").read_text())
    check("lists none of the books we compare" in de and "Status unconfirmed" not in de, "Delaware says we list none of our books")
    nv = _main_text((site / "nevada" / "index.html").read_text())
    check("Status unconfirmed" in nv and "lists none of the books we compare" in nv, "Nevada is unconfirmed and lists no books")
    check("1-800-GAMBLER" in _main_text((site / "ohio" / "index.html").read_text()) and "1-833-PLAYWISE" not in _main_text((site / "ohio" / "index.html").read_text()), "Ohio uses 1-800-GAMBLER")
    hub = (site / "nfl" / "index.html").read_text()
    check('href="states/"' in hub, "NFL hub links to /states/")
    idx = (site / "states" / "index.html").read_text()
    check(idx.count('href="florida/"') >= 1 and "texas/" not in idx and "wisconsin/" not in idx, "index lists legal states only")


def college_title_tests():
    """College team titles keep the school name and a short NCAAF/NCAAB label. No URL slug."""
    samples = [
        ("Duke Blue Devils", "ncaab"),
        ("Kentucky Wildcats", "ncaab"),
        ("Arkansas-Pine Bluff Golden Lions", "ncaab"),
        ("North Carolina Central Eagles", "ncaab"),
        ("North Carolina Tar Heels", "ncaab"),
        ("Duke Blue Devils", "ncaaf"),
    ]
    titles = []
    for name, lg in samples:
        title = SP.college_team_title(name, lg)
        bare = SP.bare_title(title)
        slug = name.lower().replace(" ", "-")
        check(len(title) <= SP.TITLE_MAX, f"{name} title fits ({len(title)}: {title})")
        check(f"({SP.SHORT[lg]})" in bare, f"{name} title names {SP.SHORT[lg]} ({title})")
        check(name in bare, f"{name} is not clipped ({title})")
        check(f"({slug})" not in bare and slug not in bare, f"{name} title has no slug ({title})")
        titles.append(title)
    check(len(set(titles)) == len(titles), f"sample college titles are unique ({titles})")


def fight_method_tests():
    g = {"away": {"name": "Islam Makhachev", "winner": True}, "home": {"name": "Ian Machado Garry", "winner": False},
         "result": {"round": 5, "clock": "5:00"}, "statusDetail": "Final"}
    bare = SP.ufc_result_line(g)
    check("won by in round" not in bare and bare == "Islam Makhachev won in round 5 at 5:00", f"missing method is not 'won by in round' ({bare})")
    decision = SP.ufc_result_line(SP.apply_fight_method(g, {"method": "Decision - Unanimous", "round": 5, "clock": "5:00"}))
    check(decision == "Islam Makhachev won by Decision - Unanimous in round 5 at 5:00", f"decision method ({decision})")
    bare_ko = {"away": g["away"], "home": g["home"], "result": {}, "statusDetail": "Final"}
    ko = SP.ufc_result_line(SP.apply_fight_method(bare_ko, {"method": "KO/TKO", "detail": "Punches", "round": 3, "clock": "3:20"}))
    check(ko == "Islam Makhachev won by KO/TKO (Punches) in round 3 at 3:20", f"ko method ({ko})")
    split = SP.ufc_result_line(SP.apply_fight_method(g, {"method": "Decision - Split"}))
    check(split == "Islam Makhachev won by Decision - Split in round 5 at 5:00", f"split decision keeps the stored round ({split})")


def age_notice_shell_tests():
    """The 21+ dialog is in the static HTML so it paints before site.js. Generated pages copy that shell."""
    index = (ROOT / "site" / "index.html").read_text()
    head, body = index.split("</head>", 1)
    check("ls-age-ok" in head and "age-dismissed" in head, "homepage hides a dismissed 21+ notice before first paint")
    check("html.age-dismissed #ageNotice{display:none}" in head, "dismissed notice is hidden before styles.css loads")
    check(body.count('id="ageNotice"') == 1, "homepage has one static 21+ notice")
    notice = body.split('id="ageNotice"', 1)[1].split("<svg", 1)[0]
    check("1-800-GAMBLER" in notice and "tel:18004262537" in notice, "static notice keeps 1-800-GAMBLER")
    check("1-833-PLAYWISE" in notice and "tel:18337529947" in notice, "static notice keeps the Florida 1-833-PLAYWISE line")
    check("For adults 21 and over" in notice and "I'm 21 or older" in notice and "responsible-gambling.html" in notice, "static notice keeps the dialog copy and the responsible-gambling link")
    check('getElementById("ageOk")' in notice and "touchend" in notice and "pointerup" in notice and 'localStorage.setItem("ls-age-ok",new Date().toISOString())' in notice, "static notice binds confirm on click, touchend, and pointerup before site.js")
    sh = SP.Shell(index, SP.BASE_URL)
    html = sh.page("nfl/games/example/", "Example", "Example game.", "<p>Game</p>", kind="game", lg="nfl")
    check(html.count('id="ageNotice"') == 1 and html.count('id="ageOk"') == 1, "generated game shell keeps exactly one static 21+ notice")
    gnotice = html.split('id="ageNotice"', 1)[1].split('id="app"', 1)[0]
    check("1-800-GAMBLER" in gnotice and "1-833-PLAYWISE" in gnotice and "tel:18004262537" in gnotice and "tel:18337529947" in gnotice, "generated game notice keeps both helplines")
    check("touchend" in gnotice and "pointerup" in gnotice and 'localStorage.setItem("ls-age-ok",new Date().toISOString())' in gnotice, "generated pages keep the early confirm binding")


def state_date_tests():
    """The states index 'as of' is the build. The book-list date stays labeled as last verified."""
    doc = json.loads(json.dumps(SP.load_books()))
    doc["asOf"] = "2026-10-26"
    sh = SP.Shell((ROOT / "site" / "index.html").read_text(), SP.BASE_URL)
    now = datetime(2026, 11, 11, 18, 0, tzinfo=timezone.utc)
    html, _title = SP.states_index(doc, sh, {}, now)
    main = re.sub(r"<!--.*?-->", "", _main_text(html), flags=re.S)
    check(f"as of {SP.built_long(now)}" in main, f"states page as-of is the build day ({SP.built_long(now)})")
    check(f"Last verified {SP.asof_long(doc)}" in main, "states page still names when the book list was checked")
    check(f"as of {SP.asof_long(doc)}" not in main, "the older verification date is not the page as-of")
    check("Book list verified October 26, 2026" in html, "the description keeps the book-list date")


def state_unit_tests():
    """Slug clash, stale asOf, and templates with no state-specific legal strings."""
    import inspect
    doc = SP.load_books()
    check(len(SP.legal_states(doc)) == 33, f"33 onlineLegal states ({len(SP.legal_states(doc))})")
    check(not SP.slug_clashes(doc), f"state slugs do not clash ({SP.slug_clashes(doc)})")
    check(doc["states"]["DC"]["slug"] == "washington-dc" and doc["states"]["NY"]["slug"] == "new-york", "DC and New York slugs")
    check(doc["states"]["FL"]["books"] == ["hardrockbet"] and "betmgm" not in doc["states"]["FL"]["books"], "Florida data is Hard Rock Bet only")
    for code in ("LA", "WI", "PR", "AR", "MS"):
        check(doc["states"][code].get("uncertain") and doc["states"][code].get("note"), f"{code}: uncertain, with a note")
    fake = json.loads(json.dumps(doc))
    fake["states"]["ZZ"] = {"name": "NFL", "onlineLegal": True, "books": [], "slug": "nfl"}
    check("nfl" in SP.slug_clashes(fake), "a slug of nfl clashes with the league folder")
    stale_day = datetime(2026, 11, 26).date()
    check(SP.books_age_days(doc, stale_day) == 31, "asOf age is counted in days")
    # 7:15 PM ET on Nov 25 is 00:15 UTC on Nov 26. That is the refresh that started the outage.
    outage = datetime(2026, 11, 26, 0, 15, tzinfo=timezone.utc)
    outage_info = SP.books_freshness(doc, outage)
    check(outage_info["ageDays"] == 31 and outage_info["stale"], "Nov 25 7:15 PM ET is past the 30-day limit")
    still = SP.books_freshness(doc, datetime(2026, 11, 25, 23, 0, tzinfo=timezone.utc))
    check(still["ageDays"] == 30 and not still["stale"], "asOf is still inside the limit on Nov 25 UTC")
    fresh_day = datetime(2026, 10, 28).date()
    check(SP.books_age_days(doc, fresh_day) <= SP.ASOF_MAX_DAYS, "asOf is fresh on 2026-10-28")
    fresh = SP.warn_stale_books(doc, fresh_day)
    check(not fresh["stale"] and fresh["ageDays"] == 2, f"a fresh asOf does not warn ({fresh})")
    info = SP.warn_stale_books(doc, stale_day)
    check(info["stale"] and info["ageDays"] == 31 and doc["asOf"] == "2026-10-26" and "October 26, 2026" in info["message"],
          f"stale asOf warns and leaves the verified date ({info})")
    check("DraftKings" not in info["message"] and "FanDuel" not in info["message"] and "Florida" not in info["message"],
          "the stale warning does not make a legal claim")
    health = Path(tempfile.mkdtemp(prefix="books-health-")) / "health.json"
    health.write_text(json.dumps({"v": 1, "counts": {"findings": 1, "warnings": 0, "errors": 0}, "findings": [{"level": "warn", "code": "stale_league"}]}))
    noted = SP.warn_stale_books(doc, stale_day, [health, health.parent / "missing.json"])
    saved = json.loads(health.read_text())
    check(noted["stale"] and saved["booksByState"]["stale"] and saved["booksByState"]["asOf"] == "2026-10-26"
          and saved["counts"]["warnings"] == 1 and saved["counts"]["findings"] == 2
          and [f["code"] for f in saved["findings"]] == ["stale_league", "books_by_state_stale"],
          "health.json records the stale book list once")
    SP.warn_stale_books(doc, stale_day, [health])
    again = json.loads(health.read_text())
    check(again["counts"]["warnings"] == 1 and len(again["findings"]) == 2, "a second warning does not double-count")
    shutil.rmtree(health.parent, ignore_errors=True)
    src = "\n".join(inspect.getsource(fn) for fn in (SP.legal_copy, SP.state_faqs, SP.state_title, SP.state_desc, SP.state_page, SP.states_index, SP.books_block, SP.lines_block))
    for bad in ("Florida", "Louisiana", "BetMGM", "Hard Rock", "DraftKings", "FanDuel", "only legal"):
        check(bad not in src, f"state templates have no {bad!r}")
    js = (ROOT / "site" / "assets" / "books-by-state.js").read_text()
    check(js == SP.books_js(doc), "books-by-state.js is the generated copy of the JSON")
    home = (ROOT / "site" / "index.html").read_text()
    check(re.search(re.escape(SP.HOME_START) + re.escape(SP.HOME_END), home), "homepage markers stay empty in the committed file")
    for slug in ("florida", "new-york", "new-jersey", "pennsylvania", "illinois", "ohio", "michigan", "arizona", "colorado", "north-carolina", "virginia", "massachusetts", "states"):
        check(f'href="{slug}/"' in home, f"homepage links {slug}/")
    me, pa = doc["states"]["ME"], doc["states"]["PA"]
    me_legal = fl_visible_text(f'<p>{SP.fl_answer(SP.legal_copy(doc, "ME", me), doc, me)}</p>')
    check("Books we compare." not in me_legal and "DraftKings" not in me_legal and "FanDuel" not in me_legal, f"Maine status is a full sentence ({me_legal})")
    check(me_legal.startswith("Online sports betting is legal in Maine.") and "Last verified" in me_legal, f"Maine keeps the legal status ({me_legal})")
    pa_legal = fl_visible_text(f'<p>{SP.fl_answer(SP.legal_copy(doc, "PA", pa), doc, pa)}</p>')
    check("Books we compare: BetMGM." in pa_legal and "DraftKings" not in pa_legal and "FanDuel" not in pa_legal, f"Pennsylvania keeps BetMGM only ({pa_legal})")
    for code, st in (("ME", me), ("PA", pa)):
        for q, a in SP.state_faqs(doc, code, st):
            seen = fl_visible_text(f"<dd>{SP.fl_answer(a, doc, st)}</dd>")
            check("DraftKings" not in seen and "FanDuel" not in seen, f"{code} FAQ names no other book ({q}: {seen})")
            check("lists the books we compare." not in seen and "among BetMGM" not in seen, f"{code} FAQ sentence is complete ({q}: {seen})")
    css = (ROOT / "site" / "assets" / "styles.css").read_text()
    check('html.ls-fl li[data-fl="only"]{display:list-item!important}' in css and 'html.ls-fl li[data-fl="only"]{display:list-item!important}' in home, "Florida fallback list item stays a list item")
    check("html.ls-fl .sx-game>.pv-lead" in css and "html.ls-fl #app>.pv-lead" in css, "Florida game lead is not clamped to two lines")
    check(".sx-lines .bl-scroll td:first-child" in css and "min-width:10.5rem" in css and "overflow-wrap:break-word" in css, "best-lines Game column keeps a min-width and wraps on word boundaries")
    check(".sx-lines .bl-scroll table.books{width:100%;font-size:var(--fs-sm)}" in css, "desktop best-lines table still fits the article")
    check("overflow-wrap:anywhere" not in css.split(".sx-lines .bl-scroll", 1)[-1].split(".pv-books td:first-child", 1)[0], "best-lines Game column does not use overflow-wrap:anywhere")
    check(".sx-state .pv-tbl table.pv-books{table-layout:auto;width:max-content;min-width:100%}" in css, "state-page books table uses auto layout and max-content on a phone")
    check(".sx-state .pv-tbl table.pv-books th," in css and "white-space:nowrap" in css, "state-page books cells stay nowrap on a phone")
    preview = (ROOT / "site" / "assets" / "preview.js").read_text()
    check(r"/\bDK\s+Metcalf\b/g" in preview and "hasFlBook" in preview and "PLAYER_ALLOWLIST" in preview, "Florida filter exempts only the exact DK Metcalf player name")
    check(r"(?:DK|FD)\s+[A-Z]" not in preview, "Florida filter does not use a broad DK/FD initials allowlist")
    check(not fl_other_book_hit("DK Metcalf props"), "DK Metcalf props stays allowed in Florida")
    for phrase in ("Best price at DK Sportsbook today.", "Top line: DK FD", "DK Odds", "DK SGP", "IND -190 DK"):
        check(bool(fl_other_book_hit(phrase)), f"Florida still catches sportsbook copy ({phrase})")
    check(bool(fl_other_book_hit("DraftKings")) and bool(fl_other_book_hit("FanDuel")) and bool(fl_other_book_hit("HR, DK")), "bare DK/FD tags and sportsbook names still count")


def _prop_league(players, games, props_by_game, now):
    """A tiny NFL league with prop pages, built the same way the SEO build collects players. No odds API."""
    ix_games = []
    raw = json.loads((ROOT / "site" / "data" / "nfl" / "index.json").read_text())
    by_id = {g["id"]: g for g in raw["games"]}
    for gid in games:
        ix_games.append(by_id[gid])
    props = {
        "markets": {"rush_yds": ["Rushing yards", "Rush yds"], "rec": ["Receptions", "Recs"], "anytime_td": ["Anytime TD", "TD"]},
        "players": players,
        "games": props_by_game,
    }
    L = SP.League("nfl", {"league": {"kind": "football"}, "games": ix_games, "teams": {}, "generated": SP.iso(now)}, props, SP.Archive(None), now, SP.BASE_URL)
    L.select()
    L.assign_paths()
    L.collect_players()
    L.collect_teams()
    return L


def snippet_copy_tests():
    """Player-prop titles and descriptions, plus the banned-word and Florida guards."""
    for phrase in ("lock", "locks", "guaranteed", "free bet", "free bets", "bonus bet", "risk-free", "risk free", "no sweat", "no-sweat", "free play", "free money", "can't lose", "can’t lose"):
        check(SNIPPET_BANNED.search(f"this is a {phrase} tonight"), f"banned guard catches {phrase!r}")
    check(not SNIPPET_BANNED.search("the clock and a block of text"), "banned guard ignores clock and block")
    check(FL_CLAIM.search("DraftKings is legal in Florida") and FL_CLAIM.search("available in Florida") and not FL_CLAIM.search("Compare Florida vs Georgia NCAAF odds"), "Florida guard is an availability claim, not the Gators")
    now = pv.parse_dt("2026-10-26T12:00:00Z")
    players = {
        "1": {"n": "Josh Jacobs", "ta": "GB", "pos": "RB", "t": "9", "log": []},
        "2": {"n": "Christopher Rodriguez Jr.", "ta": "WAS", "pos": "RB", "t": "28", "log": []},
        "3": {"n": "Christopher Montgomery Rodriguez", "ta": "GB", "pos": "RB", "t": "9", "log": []},
        "4": {"n": "Josh Jacobs", "ta": "LV", "pos": "RB", "t": "13", "log": []},
    }
    row = lambda pid, mk, ln: [pid, mk, ln, None, None, {"draftkings": [ln, -110, -110], "fanduel": [ln, -115, -105], "hardrockbet": [ln, -110, -110]}]
    props_by_game = {
        "401873023": {"props": [row("1", "rush_yds", 68.5), row("1", "rec", 3.5), row("1", "anytime_td", 0.5), row("3", "rush_yds", 40.5)]},
        "401873026": {"props": [row("2", "rush_yds", 55.5), row("4", "rush_yds", 70.5)]},
    }
    L = _prop_league(players, ["401873023", "401873026"], props_by_game, now)
    titles, descs = {}, {}
    for pid in players:
        title, desc = SP.player_meta(L, pid)
        snippet_ok(title, desc, f"player {players[pid]['n']} {players[pid]['ta']}", title_books=False)
        check(players[pid]["n"] in title or SP.short_person(players[pid]["n"]) in title, f"{pid} title names the player ({title})")
        check(players[pid]["ta"] in title or players[pid]["ta"] in desc, f"{pid} names the team ({title} / {desc})")
        titles.setdefault(title, []).append(pid)
        descs.setdefault(desc, []).append(pid)
    check(all(len(v) == 1 for v in titles.values()), f"prop titles unique ({[v for v in titles.values() if len(v) > 1]})")
    check(all(len(v) == 1 for v in descs.values()), f"prop descriptions unique ({[v for v in descs.values() if len(v) > 1]})")
    jt, jd = SP.player_meta(L, "1")
    check(jt == "Josh Jacobs Props: Lines & Last-5 Results – Oct 29", f"Josh Jacobs title ({jt})")
    check(jd.startswith("Compare Josh Jacobs (GB) NFL props for Panthers at Packers on Thu, Oct 29 across DraftKings, FanDuel and Hard Rock Bet."), f"Josh Jacobs description ({jd})")
    check("Rushing yards 68.5" in jd and "best bet" not in jd.lower(), "Josh Jacobs description states the posted line")
    long_t, long_d = SP.player_meta(L, "3")
    check(long_t.startswith("Christopher Montgomery Rodriguez ") and len(long_t) <= SP.TITLE_MAX and "Oct 29" in long_t, f"long player name keeps the date ({long_t})")
    check(all(b in long_d for b in BOOKS3) and "Oct 29" in long_d, f"long player description names the books and the date ({long_d})")
    sh = SP.Shell((ROOT / "site" / "index.html").read_text(), SP.BASE_URL)
    html, title = SP.player_page(L, sh, "1")
    d = parse(html)
    desc = d.meta.get("description")
    check(d.title == title == d.meta.get("og:title") == d.meta.get("twitter:title"), "prop page og:title and twitter:title match <title>")
    check(desc == d.meta.get("og:description") == d.meta.get("twitter:description"), "prop page og:description and twitter:description match")
    check("21+" in html and "1-800-GAMBLER" in html, "prop page keeps the 21+ notice and the helpline")


NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def sitemap_page_urls(site):
    """Page <loc>s from every child urlset. The index lists sitemap files, not pages."""
    urls = []
    for p in sorted(Path(site).glob("sitemap-*.xml")):
        root = ET.fromstring(p.read_text().encode())
        if not root.tag.endswith("urlset"):
            continue
        for u in root.findall(NS + "url"):
            loc = u.find(NS + "loc")
            if loc is not None and loc.text:
                urls.append(loc.text)
    return urls


def check_sitemap_files(site, label):
    """Every sitemap URL is a file from this build. A game URL's file is the page, not a redirect stub."""
    urls = sitemap_page_urls(site)
    missing, stubs = [], []
    for u in urls:
        rel = u[len(SP.BASE_URL):] if u.startswith(SP.BASE_URL) else None
        f = SP.rel_file(site, rel) if rel is not None else None
        if f is None or not f.is_file():
            missing.append(u)
            continue
        if rel and SP.is_game_rel(rel) and SP.is_redirect_file(f):
            stubs.append(u)
    check(bool(urls) and not missing, f"{label}: every sitemap URL has a file ({len(urls)} urls, missing {missing[:3]})")
    check(not stubs, f"{label}: no game redirect is listed ({stubs[:2]})")
    return urls


def _side(tid, name, abbr, score=None, winner=False):
    row = {"id": str(tid), "abbr": abbr, "name": name, "short": name.split()[-1], "record": "4-1"}
    if score is not None:
        row["score"] = score
    if winner:
        row["winner"] = True
    return row


def _game(gid, when, away, home, state, books):
    return {"id": gid, "date": SP.iso(when), "state": state,
            "statusDetail": "Final" if state == "post" else "Sat", "completed": state == "post",
            "venue": "Ohio Stadium", "city": "Columbus", "venueState": "OH", "venueCountry": "US",
            "home": home, "away": away, "books": books or {}, "odds": None}


def sitemap_game_guard_tests():
    """A game URL enters a sitemap only with HTML from that build, and leaves when the page does.

    NCAAF needs a posted line. The Oregon page is listed once that page exists. UCLA, which has no
    line, is not listed and gets no file. When Oregon's line comes down before the game is archived,
    the URL leaves the sitemap and the file becomes a hub redirect (no odds, no Pro). The finished
    game stays in sitemap-games. Putting the line back restores the page and the sitemap entry.
    """
    line = {"draftkings": {"homeSpread": -3.5, "awaySpread": 3.5, "homeML": -160, "awayML": 140,
                           "total": 48.5, "overOdds": -110, "underOdds": -110}}
    tmp = Path(tempfile.mkdtemp(prefix="seosm-"))
    try:
        # ---- writer: sitemap-games cannot name a game file this build did not write
        unit = tmp / "unit"
        unit.mkdir()
        (unit / "sitemap.xml").write_text("<sitemapindex/>\n")
        (unit / "sitemap-core.xml").write_text("")
        now_u = pv.parse_dt("2026-11-07T16:00:00Z")
        fin_g = _game("401858514", now_u, _side("1", "Oregon Ducks", "ORE", 28), _side("2", "Ohio State Buckeyes", "OSU", 41, True), "post", line)
        L = SP.League("ncaaf", {"games": [fin_g], "teams": {}, "league": {"kind": "football"}}, None, SP.Archive(None), now_u, SP.BASE_URL)
        rel = "ncaaf/games/oregon-ducks-at-ohio-state-buckeyes-2026-11-07/"
        L.games = {"401858514": fin_g}
        L.paths = {"401858514": rel}
        (unit / "ncaaf").mkdir()
        (unit / "ncaaf" / "index.html").write_text("<html>hub</html>\n")
        entries = [("ncaaf/", "2026-11-07T16:00:00Z"), (rel, "2026-11-07T16:00:00Z")]
        SP.update_sitemap(unit, entries, {"ncaaf": L}, "2026-11-07T16:00:00Z")
        check(SP.BASE_URL + rel not in sitemap_page_urls(unit) and not list(unit.glob("sitemap-games-*.xml")),
              "sitemap-games omits a game whose HTML was not written")
        f = unit / rel / "index.html"
        f.parent.mkdir(parents=True)
        f.write_text("<html><title>Oregon vs Ohio State Result</title></html>\n")
        SP.update_sitemap(unit, entries, {"ncaaf": L}, "2026-11-07T16:00:00Z")
        games_xml = unit / "sitemap-games-ncaaf-2026-11.xml"
        check(games_xml.is_file() and SP.BASE_URL + rel in games_xml.read_text(), "sitemap-games lists the game once its file exists")
        f.write_text(SP.redirect_stub(rel, "ncaaf/", SP.BASE_URL, "College Football odds"))
        SP.update_sitemap(unit, entries, {"ncaaf": L}, "2026-11-07T16:00:00Z")
        check(SP.BASE_URL + rel not in sitemap_page_urls(unit) and not games_xml.exists(), "a game redirect is dropped from sitemap-games")

        # ---- build: line posted, line removed, line restored. Other leagues are emptied so this stays small.
        site = build_copy(tmp, "flicker")
        data = site / "data"
        now = pv.parse_dt(json.loads((data / "meta.json").read_text())["generated"])
        for lg in SP.ORDER:
            p = data / lg / "index.json"
            if not p.exists():
                continue
            doc = json.loads(p.read_text())
            doc["games"] = []
            p.write_text(json.dumps(doc))
        ore = _side("2483", "Oregon Ducks", "ORE")
        osu = _side("194", "Ohio State Buckeyes", "OSU")
        ucla = _side("26", "UCLA Bruins", "UCLA")
        minn = _side("135", "Minnesota Golden Gophers", "MINN")
        lined = _game("flicker-ore", now + timedelta(days=3), ore, osu, "pre", line)
        bare = _game("flicker-ucla", now + timedelta(days=3), ucla, minn, "pre", {})
        past = _game("flicker-final", now - timedelta(days=1),
                     _side("2483", "Oregon Ducks", "ORE", 17), _side("194", "Ohio State Buckeyes", "OSU", 24, True), "post", line)
        ix = json.loads((data / "ncaaf" / "index.json").read_text())
        ix["games"] = [lined, bare, past]
        (data / "ncaaf" / "index.json").write_text(json.dumps(ix))
        arch = tmp / "archF"
        SP.build(site, data, now, archive_dir=arch)
        man = json.loads((data / "pages.json").read_text())["g"].get("ncaaf") or {}
        ore_path, fin_path = man.get("flicker-ore"), man.get("flicker-final")
        check(ore_path and (site / ore_path / "index.html").is_file() and "oregon-ducks-at-ohio-state-buckeyes" in ore_path,
              f"lined NCAAF game is a real page ({ore_path})")
        ucla_hit = list((site / "ncaaf" / "games").glob("*ucla*")) if (site / "ncaaf" / "games").is_dir() else []
        check("flicker-ucla" not in man and not ucla_hit, "NCAAF game with no line is not generated")
        urls = check_sitemap_files(site, "with a line")
        fin_ym = SP.day_et(pv.parse_dt(past["date"]))[:7]
        check(SP.BASE_URL + ore_path in urls and SP.BASE_URL + fin_path in urls, "lined game and final are in the sitemap")
        check(SP.BASE_URL + ore_path in (site / "sitemap-upcoming.xml").read_text(), "a game inside 72 hours is in sitemap-upcoming, not invented early")
        live_ore = (site / "sitemap-live.xml").read_text() if (site / "sitemap-live.xml").is_file() else ""
        check(SP.BASE_URL + ore_path in live_ore, "a game inside 72 hours is also listed in sitemap-live")
        check(SP.BASE_URL + fin_path in (site / f"sitemap-games-ncaaf-{fin_ym}.xml").read_text(), f"final is in sitemap-games-{fin_ym}")
        check("ucla-bruins" not in SP.read_sitemaps(site) and "ucla-bruins" not in (site / "ncaaf" / "index.html").read_text(),
              "no-line game is absent from the sitemap and the hub")
        # line comes down: page leaves the sitemap; the URL refreshes to the hub instead of 404
        ix = json.loads((data / "ncaaf" / "index.json").read_text())
        for g in ix["games"]:
            if g["id"] == "flicker-ore":
                g["books"], g["odds"] = {}, None
        (data / "ncaaf" / "index.json").write_text(json.dumps(ix))
        SP.build(site, data, now, archive_dir=arch)
        man = json.loads((data / "pages.json").read_text())["g"].get("ncaaf") or {}
        check("flicker-ore" not in man and man.get("flicker-final") == fin_path, "dropped upcoming game leaves the manifest; the final stays")
        stub_f = site / ore_path / "index.html"
        stub = stub_f.read_text()
        check('http-equiv="refresh"' in stub and f'href="{SP.BASE_URL}ncaaf/"' in stub, "dropped game refreshes to the college football hub")
        check("21+" in stub and "1-800-GAMBLER" in stub and "1-833-PLAYWISE" in stub, "hub redirect keeps the 21+ notice and the helplines")
        check("pro-gate" not in stub and "rankings" not in stub.lower() and "data-offers-slot" not in stub and "Free odds and stats" not in stub,
              "hub redirect has no Pro data and no odds")
        check(SP.BASE_URL + ore_path not in sitemap_page_urls(site), "dropped game leaves every sitemap")
        check(SP.BASE_URL + fin_path in (site / f"sitemap-games-ncaaf-{fin_ym}.xml").read_text(), "sitemap-games keeps the final that still has a page")
        check_sitemap_files(site, "after the line drops")
        fin_html = (site / fin_path / "index.html").read_text()
        check("21+" in fin_html and "1-800-GAMBLER" in fin_html and "1-833-PLAYWISE" in fin_html and "1-888-ADMIT-IT" in fin_html
              and "data-aff-disclosure" in fin_html and "data-rg-local" in fin_html, "final page still has 21+, state helplines, and the Ad slot")
        check('content="noindex, nofollow"' in (site / "owner.html").read_text(), "Pro owner page stays noindex")
        check('noindex, nofollow' in (ROOT / "site" / "assets" / "pro-gate.js").read_text() and 'class="aff-tag">Ad' in (ROOT / "site" / "assets" / "site.js").read_text(),
              "Pro noindex and the Ad label are unchanged")
        # line returns: same URL is a real page and is listed again
        ix = json.loads((data / "ncaaf" / "index.json").read_text())
        for g in ix["games"]:
            if g["id"] == "flicker-ore":
                g["books"] = line
        (data / "ncaaf" / "index.json").write_text(json.dumps(ix))
        SP.build(site, data, now, archive_dir=arch)
        man = json.loads((data / "pages.json").read_text())["g"]["ncaaf"]
        check(man.get("flicker-ore") == ore_path, f"the same URL comes back when the line is posted ({man.get('flicker-ore')})")
        back = (site / ore_path / "index.html").read_text()
        check('http-equiv="refresh"' not in back and SP.BASE_URL + ore_path in sitemap_page_urls(site), "restored page is real HTML and back in the sitemap")
        check_sitemap_files(site, "line restored")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def sitemap_trim_tests():
    """Thin, empty, duplicate and meta-refresh URLs stay out of the sitemap. Hubs and upcoming games stay in."""
    now = pv.parse_dt("2026-11-07T16:00:00Z")
    lm = "2026-11-07T16:00:00Z"
    line = {"draftkings": {"homeSpread": -3.5, "awaySpread": 3.5, "total": 47.5, "homeML": -150, "awayML": 130}}
    L = SP.League("nfl", {"games": [], "teams": {}, "league": {"kind": "football"}}, None, SP.Archive(None), now, SP.BASE_URL)

    def side(tid, name, abbr, score=None):
        row = {"id": tid, "abbr": abbr, "name": name, "short": name.split()[-1]}
        if score is not None:
            row["score"] = score
        return row

    def game(gid, state, books, detail="Sat", scores=None):
        away, home = side("1", "Away Team", "AWY"), side("2", "Home Team", "HOM")
        if scores:
            away["score"], home["score"] = scores
            home["winner"] = True
        return {"id": gid, "date": SP.iso(now - timedelta(days=1) if state == "post" else now + timedelta(days=1)),
                "state": state, "completed": state == "post", "statusDetail": detail,
                "venue": "Stadium", "city": "Miami", "venueState": "FL", "venueCountry": "US",
                "away": away, "home": home, "books": books or {}, "odds": None}

    L.games = {
        "up": game("up", "pre", line),
        "fin": game("fin", "post", line, "Final", (10, 17)),
        "thin": game("thin", "post", {}, "Final", (7, 14)),
        "noscore": game("noscore", "post", line, "Final"),
        "held": game("held", "pre", {}, "Postponed"),
    }
    L.paths = {gid: f"nfl/games/{gid}/" for gid in L.games}
    L.players = {
        "good": {"path": "nfl/props/good/", "rows": [("up", ["good", "rush_yds", 55.5])], "archived": False, "p": {"n": "Good"}},
        "empty": {"path": "nfl/props/empty/", "rows": [], "archived": False, "p": {"n": "Empty"}},
        "blank": {"path": "nfl/props/blank/", "rows": [("up", ["blank", "rush_yds", None])], "archived": False, "p": {"n": "Blank"}},
        "stale": {"path": "nfl/props/stale/", "rows": [("fin", ["stale", "rush_yds", 40])], "archived": True, "p": {"n": "Stale"}},
    }
    L.team_paths = {"1": "nfl/teams/away/"}
    L.ev = {}
    U = SP.League("ufc", {"games": [], "teams": {}, "league": {"kind": "mma"}}, None, SP.Archive(None), now, SP.BASE_URL)
    U.ev = {"e": {"path": "ufc/events/empty-card/", "bouts": [], "name": "Empty Card", "date": SP.iso(now)}}
    U.games, U.paths, U.players, U.team_paths = {}, {}, {}, {}
    pages = [
        "nfl/", "nfl/results/", "nfl/standings/", "nfl/teams/away/",
        "nfl/games/up/", "nfl/games/fin/", "nfl/games/thin/", "nfl/games/noscore/", "nfl/games/held/",
        "nfl/props/good/", "nfl/props/empty/", "nfl/props/blank/", "nfl/props/stale/",
        "ufc/events/empty-card/", "nfl/teams/canon/",
    ]
    tmp = Path(tempfile.mkdtemp(prefix="seotrim-"))
    try:
        (tmp / "sitemap.xml").write_text("<sitemapindex/>\n")
        (tmp / "sitemap-core.xml").write_text("")
        for rel in pages:
            f = tmp / rel / "index.html"
            f.parent.mkdir(parents=True, exist_ok=True)
            canon = SP.BASE_URL + ("nfl/" if rel == "nfl/teams/canon/" else rel)
            f.write_text(f'<html><head><link rel="canonical" href="{canon}"></head><body><p>21+ 1-800-GAMBLER</p></body></html>\n')
        stub = tmp / "nfl/teams/old/index.html"
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(SP.redirect_stub("nfl/teams/old/", "nfl/", SP.BASE_URL, "NFL odds"))
        moved = tmp / "nfl/games/moved/index.html"
        moved.parent.mkdir(parents=True, exist_ok=True)
        moved.write_text(SP.redirect_stub("nfl/games/moved/", "nfl/", SP.BASE_URL, "NFL odds"))
        entries = [(rel, lm) for rel in pages] + [
            ("nfl/", lm),
            ("nfl/teams/old/", lm),
            ("nfl/games/moved/", lm),
            ("nfl/games/missing/", lm),
            ("preview/nfl/", lm),
        ]
        stats = SP.update_sitemap(tmp, entries, {"nfl": L, "ufc": U}, lm)
        urls = set(sitemap_page_urls(tmp))
        keep = ["nfl/", "nfl/results/", "nfl/standings/", "nfl/teams/away/", "nfl/games/up/", "nfl/games/fin/", "nfl/props/good/"]
        drop = ["nfl/games/thin/", "nfl/games/noscore/", "nfl/games/held/", "nfl/props/empty/", "nfl/props/blank/",
                "ufc/events/empty-card/", "nfl/teams/old/", "nfl/games/moved/", "nfl/games/missing/", "preview/nfl/", "nfl/teams/canon/"]
        for rel in keep:
            check(SP.BASE_URL + rel in urls, f"sitemap keeps {rel}")
        check(SP.BASE_URL + "nfl/props/stale/" in urls, "a published NFL prop page with no current line stays in the sitemap")
        props_txt = (tmp / "sitemap-props.xml").read_text() if (tmp / "sitemap-props.xml").exists() else ""
        live_txt = (tmp / "sitemap-live.xml").read_text() if (tmp / "sitemap-live.xml").exists() else ""
        check(SP.BASE_URL + "nfl/props/stale/" in props_txt and SP.BASE_URL + "nfl/props/stale/" not in live_txt, "stale NFL prop page is in sitemap-props, not sitemap-live")
        for rel in drop:
            check(SP.BASE_URL + rel not in urls, f"sitemap drops {rel}")
        raw = "\n".join(p.read_text() for p in tmp.glob("sitemap-*.xml"))
        check(raw.count("<loc>" + SP.BASE_URL + "nfl/</loc>") == 1, "duplicate hub is listed once")
        reasons = stats["dropped"]
        check(reasons.get("past game with no odds") == 1, f"past game with no odds dropped ({reasons})")
        check(reasons.get("past game with little content") == 1, f"past game with little content dropped ({reasons})")
        check(reasons.get("postponed or canceled game with no odds") == 1, f"postponed game with no odds dropped ({reasons})")
        check(reasons.get("empty prop page") == 2, f"empty prop pages dropped ({reasons})")
        check(reasons.get("empty event page") == 1, f"empty event page dropped ({reasons})")
        check(reasons.get("meta-refresh") == 1, f"non-game meta-refresh dropped ({reasons})")
        check(reasons.get("duplicate redirect") == 2, f"preview and canonical mismatch dropped ({reasons})")
        check(reasons.get("duplicate url") == 1, f"repeated URL dropped ({reasons})")
        check(sum(reasons.values()) == stats["before"] - stats["after"], f"trim delta matches ({stats['before']} -> {stats['after']}, {reasons})")
        check("21+" in stub.read_text() and "1-800-GAMBLER" in stub.read_text() and 'class="aff-tag">Ad' not in stub.read_text(), "meta-refresh stub keeps the 21+ notice and helpline")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def logo_and_cap_tests():
    class _L:
        lg, hub, base_url = "nfl", "nfl/", SP.BASE_URL
        generated = pv.parse_dt("2026-10-26T00:00:00Z")
        players = {
            "1": {"path": "nfl/props/josh-allen/", "p": {"n": "Josh Allen", "ta": "BUF"}},
            "2": {"path": "nfl/props/patrick-mahomes/", "p": {"n": "Patrick Mahomes", "ta": "KC"}},
        }
    sh = SP.Shell((ROOT / "site" / "index.html").read_text(), SP.BASE_URL)
    html, title = SP.props_index_page(_L(), sh)
    check("nfl/props/josh-allen/" in html and "nfl/props/patrick-mahomes/" in html, "props index links the player pages")
    check('rel="canonical" href="https://linesmart.app/nfl/props/"' in html, "props index canonical")
    check("Player Props" in title and len(title) <= SP.TITLE_MAX, f"props index title ({title})")
    check('name="description"' in html and "DraftKings" in html and "FanDuel" in html and "Hard Rock Bet" in html, "props index description names the books")
    check("21+" in html and "1-800-GAMBLER" in html, "props index keeps the 21+ notice")
    check("florida" not in html.lower() or "1-833-PLAYWISE" in html, "props index does not claim a book is legal in Florida")
    src = pv.logo_src("https://a.espncdn.com/i/teamlogos/nfl/500/scoreboard/lv.png", 22)
    check(src == "https://a.espncdn.com/combiner/i?img=/i/teamlogos/nfl/500/scoreboard/lv.png&w=64&h=64", f"22px logo asks the combiner for 64px ({src})")
    check(pv.logo_src("https://a.espncdn.com/i/teamlogos/nfl/500/gb.png", 34).endswith("w=64&h=64"), "34px tile asks for 64px, not 128")
    check(pv.logo_src("https://a.espncdn.com/i/teamlogos/nfl/500/gb.png", 42).endswith("w=96&h=96"), "42px logo asks for 96px")
    check(pv.logo_src("https://a.espncdn.com/i/teamlogos/ncaa/500/150.png", 96).endswith("w=192&h=192"), "96px logo asks for 192px")
    check(pv.logo_src("https://example.com/x.png", 22) == "https://example.com/x.png", "non-ESPN logos stay put")
    srcset = pv.logo_srcset("https://a.espncdn.com/i/teamlogos/nfl/500/gb.png", 34)
    check("w=64&h=64 64w" in srcset and "w=128&h=128 128w" in srcset, f"34px tile srcset is 64 and 128 ({srcset})")
    shown, rest = SP._split_cap(list(range(80)), SP.HUB_GAME_CAP)
    check(shown == list(range(SP.HUB_GAME_CAP)) and rest == list(range(SP.HUB_GAME_CAP, 80)), "a long slate keeps a window and a remainder")
    check(SP._split_cap(list(range(3)), SP.HUB_GAME_CAP)[1] == [], "a short slate is not split")


def keep_published_player_tests():
    """NFL and NBA prop pages stay after the 14-day window. NHL still expires. Wicks comes back from the registry."""
    now = pv.parse_dt("2026-11-16T16:00:00Z")
    arch_dir = Path(tempfile.mkdtemp(prefix="proparch-"))
    try:
        arch = SP.Archive(arch_dir)
        arch.players["nfl"] = {"9": {"p": {"n": "Old Player", "ta": "GB", "t": "9"}, "rows": [["g", ["9", "rec_yds", 40.5]]], "seen": "2026-10-01T00:00:00Z"}}
        arch.players["nhl"] = {"8": {"p": {"n": "Old Skater", "ta": "BOS", "t": "1"}, "rows": [["g", ["8", "sog", 2.5]]], "seen": "2026-10-01T00:00:00Z"}}
        arch.save()

        def league(lg, kind):
            L = SP.League(lg, {"league": {"kind": kind}, "games": [], "teams": {}}, {"players": {}, "games": {}}, SP.Archive(arch_dir), now, SP.BASE_URL)
            L.select()
            L.assign_paths()
            L.collect_players()
            return L

        nfl = league("nfl", "football")
        check("9" in nfl.players and nfl.players["9"].get("archived") and nfl.players["9"]["path"] == "nfl/props/old-player/", f"an NFL page older than 14 days stays ({nfl.players.get('9', {}).get('path')})")
        wicks = nfl.players.get("4428850") or {}
        check(wicks.get("path") == "nfl/props/dontayvion-wicks/" and wicks.get("archived") and (wicks.get("p") or {}).get("n") == "Dontayvion Wicks", f"Wicks is restored from the published registry ({wicks.get('path')})")
        sh = SP.Shell((ROOT / "site" / "index.html").read_text(), SP.BASE_URL)
        html, _title = SP.player_page(nfl, sh, "4428850")
        check("No current lines" in html and 'class="pp-b' in html and "1-800-GAMBLER" in html, "Wicks page shows no current lines, last-5 boxes, and the helpline")
        nhl = league("nhl", "hockey")
        check("8" not in nhl.players, "an NHL page still expires after 14 days")
    finally:
        shutil.rmtree(arch_dir, ignore_errors=True)


def corrected_final_slug_tests():
    """A neutral final keeps the corrected away-at-home URL after home/away flips.

    The archive already has the right sides (Murray State away, NC State home). The stored
    path is the reverse, frozen when the game left pre. The corrected URL is the page, the
    old URL redirects, and a matching final slug is left alone. Non-Division I team pages
    stay published with noindex, follow and leave every sitemap. Division I pages do not.
    """
    line = {"draftkings": {"homeSpread": -7.5, "awaySpread": 7.5, "homeML": -280, "awayML": 220,
                           "total": 154.5, "overOdds": -110, "underOdds": -110}}
    tmp = Path(tempfile.mkdtemp(prefix="seofinal-"))
    try:
        site = build_copy(tmp, "slug")
        data = site / "data"
        now = pv.parse_dt("2026-11-23T18:00:00Z")
        for lg in SP.ORDER:
            p = data / lg / "index.json"
            if not p.exists():
                continue
            doc = json.loads(p.read_text())
            doc["games"] = []
            p.write_text(json.dumps(doc))
        mur = _side("93", "Murray State Racers", "MUR", 83)
        ncsu = _side("152", "NC State Wolfpack", "NCSU", 93, True)
        alma = _side("2800", "Alma Scots", "ALMA", 55)
        duke = _side("150", "Duke Blue Devils", "DUKE", 88, True)
        final = _game("401918959", pv.parse_dt("2026-11-19T23:00:00Z"), mur, ncsu, "post", line)
        final["neutral"] = True
        final["name"] = "Murray State Racers at NC State Wolfpack"
        final["venue"] = "Baha Mar Convention Center"
        final["city"] = "Nassau"
        buy = _game("alma-duke", pv.parse_dt("2026-11-18T00:00:00Z"), alma, duke, "post", line)
        ix = json.loads((data / "ncaab" / "index.json").read_text())
        ix["games"] = [final, buy]
        ix["league"] = dict(ix.get("league") or {}, kind="basketball", full="Men's College Basketball (D-I)")
        (data / "ncaab" / "index.json").write_text(json.dumps(ix))
        (data / "ncaab" / "division-i.json").write_text(json.dumps({
            "source": "ESPN", "group": "50", "name": "NCAA Division I", "ids": ["93", "152", "150"]}))
        wrong = "ncaab/games/nc-state-wolfpack-at-murray-state-racers-2026-11-19/"
        right = "ncaab/games/murray-state-racers-at-nc-state-wolfpack-2026-11-19/"
        arch = tmp / "archSlug"
        arch.mkdir()
        (arch / "games-ncaab.json").write_text(json.dumps({"401918959": final, "alma-duke": buy}))
        (arch / "state.json").write_text(json.dumps({"paths": {"ncaab": {
            "401918959": [wrong],
            "alma-duke": ["ncaab/games/alma-scots-at-duke-blue-devils-2026-11-17/"],
        }}}))
        SP.build(site, data, now, archive_dir=arch)
        man = json.loads((data / "pages.json").read_text())["g"]["ncaab"]
        teams = json.loads((data / "pages.json").read_text())["t"]["ncaab"]
        check(man.get("401918959") == right, f"corrected neutral final uses away-at-home ({man.get('401918959')})")
        page = (site / right / "index.html").read_text()
        check('http-equiv="refresh"' not in page and "Murray State Racers" in page and "NC State Wolfpack" in page and ">83<" in page and ">93<" in page,
              "corrected URL is the final page, with both scores")
        check("21+" in page and "1-800-GAMBLER" in page and "1-833-PLAYWISE" in page, "corrected final keeps the 21+ notice and the helplines")
        stub = (site / wrong / "index.html").read_text()
        check('http-equiv="refresh"' in stub and f'href="{SP.BASE_URL + right}"' in stub, "old reversed slug redirects to the corrected page")
        check("21+" in stub and "1-800-GAMBLER" in stub, "slug redirect keeps the 21+ notice and the helpline")
        urls = sitemap_page_urls(site)
        check(SP.BASE_URL + right in urls and SP.BASE_URL + wrong not in urls, "sitemap lists the corrected final and not the redirect")
        check(man.get("alma-duke") == "ncaab/games/alma-scots-at-duke-blue-devils-2026-11-17/", "a final whose slug already matches is not moved")
        alma_rel, duke_rel = teams.get("2800"), teams.get("150")
        check(alma_rel and duke_rel and (site / alma_rel / "index.html").is_file() and (site / duke_rel / "index.html").is_file(),
              f"both team pages stay published ({alma_rel}, {duke_rel})")
        alma_html = (site / alma_rel / "index.html").read_text()
        duke_html = (site / duke_rel / "index.html").read_text()
        check('name="robots" content="noindex, follow"' in alma_html and "nofollow" not in alma_html, "Alma Scots is noindex, follow")
        check('name="robots"' not in duke_html.split("</head>", 1)[0] or "noindex" not in duke_html, "a Division I team page stays indexed")
        check(SP.BASE_URL + alma_rel not in urls and SP.BASE_URL + duke_rel in urls, "sitemap drops the non-Division I team and keeps Duke")
        check("21+" in alma_html and "1-800-GAMBLER" in alma_html, "non-Division I team page keeps the 21+ notice")
        SP.build(site, data, now + timedelta(hours=1), archive_dir=arch)
        man2 = json.loads((data / "pages.json").read_text())["g"]["ncaab"]
        check(man2.get("401918959") == right and 'http-equiv="refresh"' not in (site / right / "index.html").read_text(),
              "the corrected final slug stays on the next build")
        stored = json.loads((arch / "state.json").read_text())["paths"]["ncaab"]["401918959"]
        check(stored[0] == right and wrong in stored, f"archive remembers the old slug ({stored})")
        stub2 = (site / wrong / "index.html").read_text()
        check(stub2 == SP.redirect_stub(wrong, right, SP.BASE_URL, "Murray State Racers vs NC State Wolfpack"),
              "the old slug is still the same canonical redirect on the next build")
        check('name="robots"' not in stub2, "the slug redirect has no robots tag")
        check(SP.BASE_URL + wrong not in sitemap_page_urls(site), "the old slug stays out of the sitemap")

        # A final that has left the data window, then a team rename, then a second rename.
        # Both earlier URLs keep redirecting at the corrected page. Neither is a 404 or a sitemap URL.
        wil_old = "ncaab/games/wilson-wilson-at-delaware-blue-hens-2026-11-17/"
        wil_mid = "ncaab/games/wilson-phoenix-at-delaware-blue-hens-2026-11-17/"
        dew = _side("48", "Delaware Blue Hens", "DEL", 70, True)
        phoenix = _side("2900", "Wilson Phoenix", "WIL", 61)
        renamed = _game("401920904", pv.parse_dt("2026-11-17T23:30:00Z"), phoenix, dew, "post", line)
        renamed["name"] = "Wilson Phoenix at Delaware Blue Hens"
        # Archive-only finals keep lines under "closing". Without that the sitemap treats them as thin.
        final["closing"] = {"books": line, "closedAt": "2026-11-19T22:00:00Z"}
        renamed["closing"] = {"books": line, "closedAt": "2026-11-17T22:00:00Z"}
        ix = json.loads((data / "ncaab" / "index.json").read_text())
        ix["games"] = []
        (data / "ncaab" / "index.json").write_text(json.dumps(ix))
        (arch / "games-ncaab.json").write_text(json.dumps({"401918959": final, "401920904": renamed, "alma-duke": buy}))
        state = json.loads((arch / "state.json").read_text())
        state["paths"]["ncaab"]["401920904"] = [wil_old]
        (arch / "state.json").write_text(json.dumps(state))
        SP.build(site, data, now + timedelta(hours=2), archive_dir=arch)
        man3 = json.loads((data / "pages.json").read_text())["g"]["ncaab"]
        check(man3.get("401918959") == right and man3.get("401920904") == wil_mid,
              f"archive-only finals move to the corrected slug ({man3.get('401918959')}, {man3.get('401920904')})")
        urls = sitemap_page_urls(site)
        for old, new, label in ((wrong, right, "Murray State Racers vs NC State Wolfpack"),
                                (wil_old, wil_mid, "Wilson Phoenix at Delaware Blue Hens")):
            got = (site / old / "index.html").read_text()
            check(got == SP.redirect_stub(old, new, SP.BASE_URL, label), f"{old} redirects to {new}")
            check((site / new / "index.html").is_file() and 'http-equiv="refresh"' not in (site / new / "index.html").read_text(),
                  f"{new} is the page")
            check(SP.BASE_URL + old not in urls and SP.BASE_URL + new in urls, f"{old} is out of the sitemap and {new} is in it")
        # second rename, still post: the first frozen URL and the middle URL both follow to the latest page
        phoenix["name"] = "Wilson Firebirds"
        renamed["away"] = phoenix
        renamed["name"] = "Wilson Firebirds at Delaware Blue Hens"
        wil_new = "ncaab/games/wilson-firebirds-at-delaware-blue-hens-2026-11-17/"
        (arch / "games-ncaab.json").write_text(json.dumps({"401918959": final, "401920904": renamed}))
        SP.build(site, data, now + timedelta(hours=3), archive_dir=arch)
        man4 = json.loads((data / "pages.json").read_text())["g"]["ncaab"]
        check(man4.get("401920904") == wil_new, f"a later rename of a final moves the page ({man4.get('401920904')})")
        urls = sitemap_page_urls(site)
        for old in (wil_old, wil_mid):
            got = (site / old / "index.html").read_text()
            check(got == SP.redirect_stub(old, wil_new, SP.BASE_URL, "Wilson Firebirds at Delaware Blue Hens"),
                  f"{old} still redirects after a second slug change")
            check(SP.BASE_URL + old not in urls, f"{old} stays out of the sitemap")
        check(SP.BASE_URL + wil_new in urls and 'http-equiv="refresh"' not in (site / wil_new / "index.html").read_text(),
              "the latest slug is the indexed page")
        remembered = json.loads((arch / "state.json").read_text())["paths"]["ncaab"]["401920904"]
        check(remembered[0] == wil_new and wil_old in remembered and wil_mid in remembered,
              f"every earlier slug is remembered ({remembered})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _line_books():
    return {"draftkings": {"homeSpread": -3.5, "awaySpread": 3.5, "total": 8.5, "homeML": -150, "awayML": 130,
                           "homeSpreadOdds": -110, "awaySpreadOdds": -110, "overOdds": -110, "underOdds": -110}}


def board_link_tests():
    """Hubs link later games and the teams that are playing. Best Lines Today links the same four sports."""
    now = pv.parse_dt("2026-10-31T20:00:00Z")
    week = [_slate_game(f"w{i}", "2026-11-01T23:00:00Z") for i in range(13)]
    far = _slate_game("far", "2026-11-12T23:00:00Z")
    nfl = _slate_league("nfl", week + [far], now)
    nfl.team_paths = {"1": "nfl/teams/away-team/", "2": "nfl/teams/home-team/"}
    ncaaf = _slate_league("ncaaf", [_slate_game("cf1", "2026-11-07T17:00:00Z")], now)
    ncaaf.team_paths = {"1": "ncaaf/teams/away-team/", "2": "ncaaf/teams/home-team/"}
    nba = _slate_league("nba", [], now)
    ncaab = _slate_league("ncaab", [_slate_game("cb1", "2026-11-02T23:00:00Z")], now)
    ncaab.team_paths = {"1": "ncaab/teams/away-team/", "2": "ncaab/teams/home-team/"}
    Ls = {"nfl": nfl, "nba": nba, "ncaaf": ncaaf, "ncaab": ncaab}
    hub = SP.discover_nav(Ls, "nfl", games=True, props=False, leagues=False)
    check(all(f'href="nfl/games/w{i}/"' in hub for i in range(13)) and 'href="nfl/games/far/"' in hub, "hub links this week and a later game in the window")
    check('href="nfl/teams/away-team/"' in hub and 'href="nfl/teams/home-team/"' in hub, "hub links the teams that are playing")
    check("NFL teams" in hub and "Later NFL games" in hub and not re.search(r"<details\b[^>]*\bopen\b", hub), "team and later-game lists start collapsed")
    check(hub.lower().count("<a ") == hub.lower().count("<a href="), "hub board links are plain href anchors")
    home = SP.discover_nav(Ls, None, games=True, props=False)
    check('href="nfl/games/far/"' not in home and "nfl/teams/" not in home, "homepage does not grow a later-game or team list")
    sh = SP.Shell((ROOT / "site" / "index.html").read_text(), SP.BASE_URL)
    html, _title = SP.best_lines_page(Ls, sh, now, SP.BASE_URL)
    for href in ("nfl/games/far/", "nfl/games/w0/", "nfl/teams/away-team/", "ncaaf/games/cf1/", "ncaaf/teams/home-team/", "ncaab/games/cb1/", "ncaab/teams/away-team/"):
        check(f'href="{href}"' in html, f"best lines today links {href}")
    check("nba/games/" not in html and "nba/teams/" not in html, "a sport with no upcoming game adds no empty board")
    board = re.search(r'<nav class="sx-discover sx-board".*?</nav>', html, re.S)
    check(board and not re.search(r"<details\b[^>]*\bopen\b", board.group(0)), "best lines board starts collapsed")
    check(board and board.group(0).lower().count("<a ") == board.group(0).lower().count("<a href="), "best lines board links are plain href anchors")
    check("21+" in html and "1-800-GAMBLER" in html and "1-833-PLAYWISE" in html and "1-888-ADMIT-IT" in html, "best lines keeps the 21+ notice and the helplines")
    bl_desc = re.search(r'<meta name="description" content="([^"]*)"', html)
    bl_text = bl_desc.group(1) if bl_desc else ""
    check("Hard Rock Bet" in bl_text and not re.search(r"Hard Rock(?! Bet)", bl_text), f"best lines meta says Hard Rock Bet ({bl_text[:140]})")
    check(not PROMO_RE.search(re.sub(r"<[^>]+>", " ", html)), "best lines board has no promo wording")
    check(not re.search(r"\b(?:legal|available|offered)\s+in\s+florida\b", html, re.I), "best lines does not say a book is legal in Florida")


def _minimal_site(tmp):
    site = tmp / "site"
    (site / "data").mkdir(parents=True)
    (site / "assets").mkdir()
    shutil.copy(ROOT / "site" / "index.html", site / "index.html")
    shutil.copy(ROOT / "site" / "sitemap.xml", site / "sitemap.xml")
    core = ROOT / "site" / "sitemap-core.xml"
    if core.is_file():
        shutil.copy(core, site / "sitemap-core.xml")
    else:
        (site / "sitemap-core.xml").write_text("")
    return site


def _write_index(site, lg, games, kind):
    d = site / "data" / lg
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.json").write_text(json.dumps({"league": {"kind": kind, "name": lg}, "games": games, "teams": {}}))


def schedule_retirement_tests():
    """Page 2 is a real page while the slate needs it, then a stub. The same rule covers every sport.
    NCAAB /schedule/2/ is stubbed even with no archive memory, because Google already requests it."""
    now = pv.parse_dt("2026-11-20T16:00:00Z")
    books = _line_books()
    tmp = Path(tempfile.mkdtemp(prefix="seosched-"))
    try:
        site = _minimal_site(tmp)
        arch = tmp / "arch"

        def nfl_games(n):
            out = []
            for i in range(n):
                out.append({"id": f"s{i}", "date": SP.iso(now + timedelta(hours=6 + i)), "state": "pre", "completed": False,
                            "away": {"id": "11", "name": "Away Team", "abbr": "AWY", "short": "Away"},
                            "home": {"id": "12", "name": "Home Team", "abbr": "HOM", "short": "Home"},
                            "books": books})
            return out

        def mlb_final(gid, away, home, books_or_none, when):
            g = {"id": gid, "date": SP.iso(when), "state": "post", "completed": True, "statusDetail": "Final",
                 "away": away, "home": home, "books": books_or_none or {}}
            if not books_or_none:
                g["odds"] = None
            return g

        brewers = {"id": "8", "name": "Milwaukee Brewers", "abbr": "MIL", "short": "Brewers", "score": 10, "winner": True}
        rays = {"id": "30", "name": "Tampa Bay Rays", "abbr": "TB", "short": "Rays", "score": 1, "winner": False}
        yankees = {"id": "18", "name": "New York Yankees", "abbr": "NYY", "short": "Yankees", "score": 3, "winner": False}
        dodgers = {"id": "19", "name": "Los Angeles Dodgers", "abbr": "LAD", "short": "Dodgers", "score": 4, "winner": True}
        _write_index(site, "nfl", nfl_games(45), "football")
        _write_index(site, "mlb", [
            mlb_final("ws", brewers, rays, books, now - timedelta(days=10)),
            mlb_final("thin", yankees, dodgers, None, now - timedelta(days=19)),
        ], "baseball")
        SP.build(site, site / "data", now, archive_dir=arch)
        p1 = (site / "nfl/schedule/index.html").read_text()
        p2 = (site / "nfl/schedule/2/index.html").read_text()
        check("page 1 of 2" in p1 and 'href="nfl/schedule/2/"' in p1 and 'href="nfl/schedule/3/"' not in p1, "schedule page 1 links page 2 and not page 3")
        check("http-equiv" not in p2 and "page 2 of 2" in p2 and 'href="nfl/schedule/"' in p2, "schedule page 2 is a real page with a previous link")
        urls = set(sitemap_page_urls(site))
        check(SP.BASE_URL + "nfl/schedule/" in urls and SP.BASE_URL + "nfl/schedule/2/" in urls, "both live schedule pages are in the sitemap")
        for rel, target in (("ncaab/schedule/2/", "ncaab/"), ("ncaaf/schedule/2/", "ncaaf/")):
            stub = (site / rel / "index.html").read_text()
            d = parse(stub)
            check('http-equiv="refresh"' in stub and d.links.get("canonical") == SP.BASE_URL + target, f"{rel} refreshes to {target}")
            check('name="robots"' not in stub and "21+" in stub and "1-800-GAMBLER" in stub and "1-833-PLAYWISE" in stub, f"{rel} stub keeps notices and has no robots tag")
            check(SP.BASE_URL + rel not in urls, f"{rel} stub is not in the sitemap")
        man = json.loads((site / "data" / "pages.json").read_text())["g"]["mlb"]
        rich, thin = man["ws"], man["thin"]
        rich_html = (site / rich / "index.html").read_text()
        thin_html = (site / thin / "index.html").read_text()
        check("http-equiv" not in rich_html and "http-equiv" not in thin_html, "both MLB finals stay as real pages")
        check(SP.BASE_URL + rich in urls and SP.BASE_URL + thin not in urls, "a final with closing odds stays in the sitemap; a final with no odds does not")
        check("noindex" not in thin_html, "a final with a score and no odds stays indexable and is only left out of the sitemap")
        check("MIL" in rich_html and "TB" in rich_html and "Closing" in rich_html, "World Series page keeps the teams and the closing lines")
        check("21+" in rich_html and "1-800-GAMBLER" in rich_html, "MLB final keeps the 21+ notice")
        # slate shrinks to one page: page 2 becomes a stub back to the index, and nothing links it
        _write_index(site, "nfl", nfl_games(38), "football")
        SP.build(site, site / "data", now, archive_dir=arch)
        p1 = (site / "nfl/schedule/index.html").read_text()
        stub = (site / "nfl/schedule/2/index.html").read_text()
        urls = set(sitemap_page_urls(site))
        check("page 1 of 1" in p1 and 'href="nfl/schedule/2/"' not in p1, "one-page schedule does not link a missing page 2")
        check('http-equiv="refresh"' in stub and parse(stub).links.get("canonical") == SP.BASE_URL + "nfl/schedule/", "retired NFL page 2 refreshes to the schedule index")
        check('name="robots"' not in stub and SP.BASE_URL + "nfl/schedule/2/" not in urls, "retired page 2 has no robots tag and is off the sitemap")
        hub = (site / "nfl/index.html").read_text()
        check('href="nfl/schedule/2/"' not in hub and 'href="nfl/schedule/2/"' not in (site / "index.html").read_text(), "hub and homepage do not link the retired page")
        # slate shrinks under the hub cap: the index itself refreshes to the hub
        _write_index(site, "nfl", nfl_games(8), "football")
        SP.build(site, site / "data", now, archive_dir=arch)
        urls = set(sitemap_page_urls(site))
        for rel in ("nfl/schedule/", "nfl/schedule/2/"):
            text = (site / rel / "index.html").read_text()
            check('http-equiv="refresh"' in text and parse(text).links.get("canonical") == SP.BASE_URL + "nfl/", f"{rel} refreshes to the NFL hub once the directory is gone")
            check(SP.BASE_URL + rel not in urls and 'name="robots"' not in text, f"{rel} stays out of the sitemap")
        check('href="nfl/schedule/"' not in (site / "nfl/index.html").read_text(), "hub does not link a schedule directory that is only a stub")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def home_order_tests():
    """PR-8: visual reorder only. Raw HTML keeps #intro, the H1, both paragraphs, and the links."""
    src = (ROOT / "site" / "index.html").read_text()
    app = (ROOT / "site" / "assets" / "app.js").read_text()
    h1 = "Free sports odds comparison, player props and matchups"
    check(src.find('id="intro"') < src.find('id="app"'), "raw HTML: #intro stays before the #app shell")
    check(f"<h1 id=\"introTitle\">{h1}</h1>" in src, "raw HTML: H1 text unchanged")
    check(src.count("LineSmart compares <strong>Hard Rock Bet</strong>, <strong>DraftKings</strong>") == 1, "raw HTML: first intro paragraph stays")
    check("data-books-fl" in src and "In Florida, Hard Rock Bet is the only legal online sportsbook." in src and "DraftKings" not in src.split('data-books-fl', 1)[1].split("</span>", 1)[0], "raw HTML: Florida intro names only Hard Rock Bet")
    check('class="intro-more"' in src and 'href="nfl/"' in src and 'href="ufc/"' in src, "raw HTML: second intro paragraph and hub links stay")
    check('class="intro-rg"' in src and "1-800-GAMBLER" in src and "1-833-PLAYWISE" in src, "raw HTML: 21+ line stays")
    check("noindex" not in src.lower(), "raw HTML: no noindex")
    check("<title>LineSmart: Free Sports Odds Comparison, Props &amp; Matchups</title>" in src, "title unchanged")
    check('name="description" content="Free sports odds comparison: Hard Rock Bet, DraftKings and FanDuel lines side by side, plus props with hit rates, matchups, weather and a bet tracker. 21+."' in src, "meta description unchanged")
    check('rel="canonical" href="https://linesmart.app/"' in src, "canonical unchanged")
    check('type="application/ld+json"' in src and '"@type":"Organization"' in src and '"@type":"WebSite"' in src, "structured data unchanged")
    check('data-news-signup="home"' not in src and 'data-news-signup="footer"' in src, "empty home newsletter dropped; footer signup stays")
    check('createElement("h2")' in app and 'moreOddsTitle' in app and "More odds today" in app, "More odds today is an H2 created after load")
    check("sx-pre-h" not in app or ".remove()" not in app.split("placeHome")[1].split("function route")[0], "the reorder does not delete the Odds heading")
    moved = app.split("function placeHome")[1].split("async function route")[0]
    check("style.display" not in moved and ".hidden =" not in moved and "display:none" not in moved, "placeHome does not hide the moved lists")
    css = (ROOT / "site" / "assets" / "styles.css").read_text()
    check("body.app #intro:not([hidden]){display:contents}" in css, "display:contents applies only while the intro is on screen")
    check("#intro[hidden]{display:none}" in css and "#moreOdds[hidden]{display:none}" in css, "a hidden intro and More odds block stay display:none")
    check("body.app #app:has(> .loading){min-height:max(280px,calc(100dvh - 240px))}" in css, "the slate slot is reserved only while the skeleton is showing")
    check("moreOdds.hidden = introEl.hidden" in app, "More odds follows the intro on and off home")
    check("body.app > .seo-more,body.app > .sx-week{order:4}" in css and "body.app #app{order:3}" in css, "seo-more and the hub week block stay below #app")


def plural_team_tests():
    """Plural nicknames take 'are' (Buccaneers, Lakers, Red Sox, 49ers). Singular nicknames stay 'is'."""
    check(SP.team_verb("Buccaneers") == "are" and SP.team_verb("Lakers") == "are", "Buccaneers and Lakers are plural")
    check(SP.team_verb("Red Sox") == "are" and SP.team_verb("49ers") == "are", "Red Sox and 49ers are plural")
    check(SP.team_verb("Heat") == "is" and SP.team_verb("Jazz") == "is" and SP.team_verb("Thunder") == "is" and SP.team_verb("Wild") == "is", "Heat, Jazz, Thunder and Wild stay singular")
    for school in ("Saint Mary's", "St John's", "UC Davis", "Rutgers"):
        check(SP.team_verb(school, "ncaaf") == "is" and SP.team_verb(school, "ncaab") == "is", f"{school} stays singular in college")
    check(SP.team_verb("Jones", "ufc") == "is" and SP.team_verb("Edwards", "ufc") == "is", "UFC fighter names stay singular")

    def line(home, away, lg="", **book):
        g = {"away": {"short": away, "name": away, "abbr": "AWY"}, "home": {"short": home, "name": home, "abbr": "HOM"}}
        return SP._intro_line(g, {"draftkings": book}, lg)

    bucs = line("Buccaneers", "Falcons", homeSpread=-3, awaySpread=3, total=45.5)
    check("Buccaneers are favored" in bucs and "is favored" not in bucs, f"plural spread verb ({bucs})")
    heat = line("Heat", "Celtics", homeSpread=-4.5, awaySpread=4.5)
    check("Heat is favored" in heat and "Heat are" not in heat, f"singular spread verb ({heat})")
    sox = line("Red Sox", "Yankees", homeSpread=-1.5, awaySpread=1.5)
    check("Red Sox are favored" in sox, f"Red Sox verb ({sox})")
    niners = line("49ers", "Rams", homeSpread=-6, awaySpread=6)
    check("49ers are favored" in niners and "Rams are" not in niners, f"49ers verb ({niners})")
    lakers = line("Lakers", "Heat", homeML=-150, awayML=130)
    check("Lakers are the moneyline favorite" in lakers, f"plural moneyline ({lakers})")
    jazz = line("Jazz", "Lakers", homeML=-120, awayML=100)
    check("Jazz is the moneyline favorite" in jazz, f"singular moneyline ({jazz})")
    mary = line("Saint Mary's", "Gonzaga", "ncaab", homeSpread=-2.5, awaySpread=2.5)
    check("Saint Mary's is favored" in mary and "are favored" not in mary, f"college school stays singular ({mary})")
    jones = line("Jones", "Edwards", "ufc", homeML=-180, awayML=150)
    check("Jones is the moneyline favorite" in jones and "are the moneyline" not in jones, f"UFC moneyline stays singular ({jones})")
    src = (ROOT / "scripts" / "seo_pages.py").read_text()
    check('f"{fav} is favored' not in src and 'f"{fav} is the moneyline' not in src, "generator no longer hard-codes a singular verb for the favorite")


def ncaab_ahead_tests():
    """NCAAB pages publish 2-3 days ahead without a line, the same 72-hour window as NFL, NBA and NHL."""
    now = pv.parse_dt("2026-12-02T17:00:00Z")
    def side(i, name, abbr):
        return {"id": str(i), "name": name, "short": name, "abbr": abbr}
    def g(gid, hours, line=False, away=None, home=None):
        return {"id": gid, "date": SP.iso(now + timedelta(hours=hours)), "state": "pre",
                "statusDetail": "Sat", "completed": False,
                "away": away or side(1, "UConn Huskies", "CONN"),
                "home": home or side(2, "Illinois Fighting Illini", "ILL"),
                "books": ({"draftkings": {"homeML": -150, "awayML": 130}} if line else {}),
                "odds": ({"provider": "DraftKings", "homeML": -150, "awayML": 130} if line else None)}
    games = [
        g("uconn", 50),                                          # Dec 4-ish, no line
        g("harvard", 60, away=side(3, "Harvard Crimson", "HARV"), home=side(4, "Duke Blue Devils", "DUKE")),
        g("gonzaga", 70, away=side(5, "Gonzaga Bulldogs", "GONZ"), home=side(6, "UCLA Bruins", "UCLA")),
        g("far", 96),                                            # past 72h, no line
        g("lined", 120, True),                                   # inside the 7-day horizon
        g("way", 200, True),                                     # past 7 days
    ]
    L = SP.League("ncaab", {"league": {"kind": "basketball"}, "games": games, "teams": {}}, None, SP.Archive(None), now, SP.BASE_URL)
    L.select()
    L.assign_paths()
    ids = set(L.games)
    check("uconn" in ids and "harvard" in ids and "gonzaga" in ids, f"NCAAB within 72h is a page without a line ({sorted(ids)})")
    check("far" not in ids, "NCAAB without a line past 72h is not published")
    check("lined" in ids and "way" not in ids, f"a lined NCAAB game publishes inside 7 days only ({sorted(ids)})")
    for gid in ("uconn", "harvard", "gonzaga", "lined"):
        check(gid in L.paths and L.paths[gid].startswith("ncaab/games/"), f"{gid} has a sitemap path ({L.paths.get(gid)})")


def ufc_public_html_tests():
    """Raw UFC HTML has no DraftKings or FanDuel names or prices. Hard Rock Bet can stay."""
    now = pv.parse_dt("2026-12-02T18:00:00Z")
    dk = {"homeML": -227, "awayML": 187, "total": 2.5, "overOdds": -133, "underOdds": -107}
    hr = {"homeML": -174, "awayML": 154, "total": 1.5, "overOdds": -115, "underOdds": -105, "stale": False}
    away = {"id": "11", "name": "Alex Smith", "short": "A. Smith", "last": "Smith", "abbr": "SMITH", "record": "10-1"}
    home = {"id": "12", "name": "Bob Jones", "short": "B. Jones", "last": "Jones", "abbr": "JONES", "record": "12-2"}
    base = {"id": "uf1", "date": SP.iso(now + timedelta(days=3)), "state": "pre", "statusDetail": "Sat", "completed": False,
            "away": away, "home": home, "name": "Alex Smith vs. Bob Jones", "rounds": 5, "weightClass": "Welterweight",
            "venue": "T-Mobile Arena", "city": "Las Vegas", "books": {"draftkings": dict(dk), "fanduel": {"homeML": -255, "awayML": 211}, "hardrockbet": dict(hr)},
            "odds": dict(dk, provider="DraftKings"),
            "move": {"book": "draftkings", "homeML": {"open": -200, "cur": -227}, "awayML": {"open": 170, "cur": 187}}}
    bare = dict(base, id="uf2", books={"draftkings": dict(dk)}, odds=dict(dk, provider="DraftKings"), move={"book": "draftkings", "awayML": {"open": 170, "cur": 187}})
    sh = SP.Shell((ROOT / "site" / "index.html").read_text(), SP.BASE_URL)
    L = SP.League("ufc", {"league": {"kind": "mma", "full": "UFC"}, "games": [base, bare], "teams": {}}, None, SP.Archive(None), now, SP.BASE_URL)
    L.select()
    L.assign_paths()
    L.ev = {}
    L.current = set()
    names = re.compile(r"DraftKings|FanDuel|\bDK\b|\bFD\b")
    prices = re.compile(r"(?<!\d)(?:\+187|-227|\+211|-255)(?!\d)")
    for gid in ("uf1", "uf2"):
        html, _title = SP.game_page(L, sh, gid)
        head = html.split("</head>", 1)[0]
        main = html.split("<main", 1)[1].split("</main>", 1)[0] if "<main" in html else html
        more = html.split('class="wrap seo-more"', 1)[1].split("</section>", 1)[0] if 'class="wrap seo-more"' in html else ""
        blob = head + main + more
        check(not names.search(blob), f"{gid} head, article and links have no DK/FD names")
        check(not prices.search(blob), f"{gid} has no DraftKings or FanDuel prices")
        check("application/ld+json" in html, f"{gid} keeps JSON-LD")
    check("154" in SP.game_page(L, sh, "uf1")[0] and "Hard Rock Bet" in SP.game_page(L, sh, "uf1")[0], "a Hard Rock Bet line stays on the fight page")
    check("See current odds." in SP.game_page(L, sh, "uf2")[0], "a DK-only fight says see current odds")
    brief = L.lines_brief(base)
    check("174" in brief and "187" not in brief and "227" not in brief, f"card line uses the Hard Rock Bet favorite ({brief})")
    check("DraftKings" not in SP.hub_lead(L, 2) and "FanDuel" not in SP.hub_lead(L, 2), "UFC hub lead names no out-of-state book")


def seo_batch_tests():
    """Titles stay, sitemap predicates, Florida preview scope, box store, methodology text."""
    now = pv.parse_dt("2026-12-14T18:00:00Z")
    g = {"id": "g1", "date": "2026-12-01T18:00:00Z", "state": "pre",
         "away": {"id": "a", "name": "Buffalo Bills", "short": "Bills", "abbr": "BUF"},
         "home": {"id": "h", "name": "Green Bay Packers", "short": "Packers", "abbr": "GB"}}
    store = {"games": {
        "g1": {"d": "2026-12-20T18:00:00Z", "h": "h", "a": "a", "sp": -3},
        "old": {"d": "2026-10-04T17:00:00Z", "h": "h", "a": "a", "hs": 27, "as": 24, "sp": -3, "tot": 47.5},
        "later": {"d": "2026-12-20T18:00:00Z", "h": "h", "a": "a", "hs": 10, "as": 7, "sp": -3},
        "blank": {"d": "2026-11-01T17:00:00Z", "h": "h", "a": "a", "sp": -7},
    }}
    rows = SP.SC.meetings(store, g)
    check(len(rows) == 1 and rows[0].get("d", "").startswith("2026-10-04"), f"earlier meeting skips this game, a later date, and a row with no score ({rows})")
    check(not SP.SC.noline_prop_old(now, "2026-12-01T00:00:00Z", False), "a no-line prop inside 21 days stays indexable")
    check(SP.SC.noline_prop_old(now, "2026-11-01T00:00:00Z", False), "a no-line prop older than 21 days is the shared noindex predicate")
    check(not SP.SC.noline_prop_old(now, None, False), "a no-line prop with no date is not guessed into noindex")
    check(SP.SC.finished_sitemap_old(now, "2026-11-01T18:00:00Z", True), "a final older than 14 days leaves the sitemap")
    check(not SP.SC.finished_sitemap_old(now, "2026-12-10T18:00:00Z", True), "a final inside 14 days stays in the sitemap")
    check(SP.SC.upcoming_soon(now, "2026-12-16T18:00:00Z", False, False), "a game inside 72 hours is upcoming-sitemap")
    check(not SP.SC.upcoming_soon(now, "2026-12-20T18:00:00Z", False, False), "a game past 72 hours stays in the live sitemap")
    books = {
        "draftkings": {"homeSpread": -3.5, "awaySpread": 3.5, "homeML": -150, "awayML": 130, "total": 47.5, "homeSpreadOpen": -2.5},
        "fanduel": {"homeSpread": -3, "awaySpread": 3, "homeML": -140, "awayML": 120, "total": 47},
        "hardrockbet": {"homeSpread": -3, "awaySpread": 3, "homeML": -145, "awayML": 125, "total": 47},
    }
    game = dict(g, books=books, state="pre")
    national, florida = SP.SC.game_facts("nfl", "football", game, {}, {}, None, {}, {})
    check("DraftKings" in national and "FanDuel" in national, f"national preview can name the books ({national[:120]})")
    fl_only, _same = SP.SC.game_facts("nfl", "football", game, {}, {}, None, {}, {}, books=("hardrockbet",))
    check(not re.search(r"DraftKings|FanDuel|\bDK\b|\bFD\b", fl_only), f"Florida-scoped preview names no other book ({fl_only})")
    check("Hard Rock Bet" in fl_only or fl_only == "", f"Florida-scoped preview uses Hard Rock Bet or says nothing ({fl_only[:80]})")
    page = SP.SC.methodology_article()
    check("(NFL: consensus closing line from nflverse)" in page, "methodology names the nflverse closing line")
    check("contact.html" in page and "DraftKings" not in page and "FanDuel" not in page and "free bet" not in page.lower() and "Florida-based" not in page, "methodology is the Florida text with a contact link")
    check("Past results, not predictions." in page, "methodology keeps the past-results line")
    alerts = SP.SC.alerts_article()
    check("Get line alerts on your phone" in alerts and "Add to Home Screen" in alerts and "On Android" in alerts and "On a computer" in alerts and "Turn notifications off" in alerts and "Today's games" in alerts and "this line" not in alerts and "DraftKings" not in alerts and "FanDuel" not in alerts and "free bet" not in alerts.lower() and "For adults 21+." in alerts, "alerts page is the phone how-to and does not name a book")
    check("For adults 21+." in SP.SC.PAGE_NOTE, "the in-content note still says For adults 21+.")
    shown = SP.fl_visible("NFL lines from DraftKings, Hard Rock Bet and FanDuel tonight.")
    check('data-fl="national"' in shown and 'data-fl="only">Hard Rock Bet' in shown and shown.count("tonight") == 1 and "DraftKings" in shown, "hub intros keep every book once and swap the list for Florida")
    check(SP.market_label(type("L", (), {"markets": {}})(), "rush_yds") == "Rushing yards" and SP.market_label(type("L", (), {"markets": {}})(), "anytime_td") == "Anytime touchdown", "prop keys get human labels")
    check(SP.SC._clean("All listed books have the spread as a pick'em.") == "All listed books have the spread as a pick'em.", "pick'em is not treated as a free bet")
    check(SP.SC._clean("Take the free bet.") == "", "free bet is still dropped")
    store = {"games": {
        "a": {"d": "2026-09-01T17:00:00Z", "h": "21", "a": "6", "hs": 24, "as": 17, "sp": -3.0, "tot": 40},
        "b": {"d": "2026-10-01T17:00:00Z", "h": "6", "a": "21", "hs": 10, "as": 27, "sp": 3.0, "tot": 44},
        "later": {"d": "2026-11-01T17:00:00Z", "h": "21", "a": "6", "hs": 30, "as": 0, "sp": -7.0, "tot": 41},
    }}
    recap_game = {"state": "post", "date": "2026-10-20T17:00:00Z", "home": {"id": "21", "short": "Eagles", "score": 20, "name": "Philadelphia Eagles"}, "away": {"id": "6", "short": "Cowboys", "score": 17, "name": "Dallas Cowboys"},
                  "books": {"draftkings": {"homeSpread": -3.5, "homeSpreadOpen": -2.5, "total": 44}, "hardrockbet": {"homeSpread": -3, "total": 44.5}}}
    recap = SP.SC.recap_html("nfl", "football", recap_game, None, None, store)
    check("opened -2.5 and closed -3.5 at DraftKings" in recap and "closed -3 at Hard Rock Bet" in recap, "recap says opened and closed, and keeps a Hard Rock Bet sentence")
    check("Eagles 2-0 ATS" in recap and "Cowboys 0-2 ATS" in recap and "3-0" not in recap, f"ATS is through this game, not later results ({recap})")
    same = SP.SC.closing_phrase_html({"home": {"id": "21"}, "books": {"draftkings": {"homeSpread": -3}, "hardrockbet": {"homeSpread": -3}}}, "21")
    check('data-book="draftkings"' in same and 'data-fl="only"' in same and "Hard Rock Bet" in same, "a matching Hard Rock close hides DraftKings before the lookup")
    class _IntroL:
        lg, kind = "nfl", "football"
        def is_final(self, game):
            return game.get("state") == "post"
    intro_g = {
        "id": "1", "state": "pre", "date": "2026-12-13T18:00:00Z",
        "away": {"id": "2", "name": "Buffalo Bills", "short": "Bills", "abbr": "BUF"},
        "home": {"id": "9", "name": "Green Bay Packers", "short": "Packers", "abbr": "GB"},
        "books": {
            "draftkings": {"homeSpread": -2.5, "awaySpread": 2.5, "total": 51.5, "homeML": -140, "awayML": 120},
            "hardrockbet": {"homeSpread": -3, "awaySpread": 3, "total": 50.5, "homeML": -145, "awayML": 125},
        },
        "odds": {"provider": "DraftKings", "homeSpread": -2.5, "total": 51.5, "homeML": -140, "awayML": 120},
        "move": {"book": "draftkings", "spread": {"open": -3, "cur": -2.5}, "total": {"open": 52, "cur": 51.5}},
    }
    intro_html = SP.game_intro_html(_IntroL(), intro_g, "1")
    intro_only = re.search(r'data-fl="only">(.*?)</span>', intro_html)
    check(intro_only and "DraftKings" in intro_html and "Hard Rock Bet" in intro_only.group(1), "game lead keeps DraftKings for crawlers and Hard Rock Bet for Florida")
    check(intro_only and "DraftKings" not in intro_only.group(1) and "FanDuel" not in intro_only.group(1) and "2.5" not in intro_only.group(1) and "51.5" not in intro_only.group(1), f"Florida game lead has no DraftKings name or price ({intro_only.group(1) if intro_only else intro_html})")
    dk_only = dict(intro_g, books={"draftkings": intro_g["books"]["draftkings"]})
    dk_html = SP.game_intro_html(_IntroL(), dk_only, "1")
    dk_only_span = re.search(r'data-fl="only">(.*?)</span>', dk_html)
    check(dk_only_span and "DraftKings" not in dk_only_span.group(1) and "2.5" not in dk_only_span.group(1) and "51.5" not in dk_only_span.group(1) and "Confirm the line" in dk_only_span.group(1), "a DraftKings-only lead uses neutral Florida wording")
    prev = SP.SC.preview_html("DraftKings has the Bills as a 2.5-point favorite. The Bills and the Packers meet Sunday.", "")
    shown_prev = re.sub(r'<span data-fl="national">.*?</span>', "", prev)
    check("DraftKings" in prev and "DraftKings" not in shown_prev and "2.5" not in shown_prev, "game preview hides the DraftKings sentence in Florida")
    tmp = Path(tempfile.mkdtemp(prefix="seobox-"))
    try:
        box = {"away": {"abbr": "BUF", "stats": [{"label": "Total yards", "value": "300"}]}, "home": {"abbr": "GB", "stats": [{"label": "Total yards", "value": "280"}]}}
        check(SP.SC.store_box(tmp, "nfl", "1", g, box) and not SP.SC.store_box(tmp, "nfl", "1", g, {"away": {}}), "a stored box is not overwritten")
        check(not SP.SC.store_box(tmp, "ncaab", "2", g, box), "NCAAB boxes are not stored")
        html = SP.SC.box_html(SP.SC.load_stored_box(tmp, "nfl", "1", g), g["away"], g["home"])
        check("Total yards" in html and "300" in html and "280" in html, "box html matches the stored compact box")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ids = SP.SC.fbs_ids({"groups": [{"divisions": [{"teams": [{"id": "1"}, {"id": "2"}]}]}]})
    check(ids == {"1", "2"}, f"FBS ids come from the standings teams ({ids})")
    check(SP.SC.fbs_ids({}) is None, "missing standings does not noindex every NCAAF team")


def main():
    seo_batch_tests()
    home_order_tests()
    ncaab_ahead_tests()
    ufc_public_html_tests()
    plural_team_tests()
    age_notice_shell_tests()
    board_link_tests()
    schedule_retirement_tests()
    keep_published_player_tests()
    corrected_final_slug_tests()
    logo_and_cap_tests()
    sitemap_game_guard_tests()
    sitemap_trim_tests()
    title_limit_tests()
    book_name_tests()
    game_title_tests()
    top_games_order_tests()
    discover_link_tests()
    week_live_tests()
    snippet_copy_tests()
    best_lines_filter_tests()
    wtw_tests()
    state_unit_tests()
    state_date_tests()
    college_title_tests()
    fight_method_tests()
    # last-5 prop strip: boxes render oldest -> newest (newest on the right), each with its M/D date under it; the stats stay latest first
    lg5 = [["2026-10-25", "DDD", "vs", {}], ["2026-10-24", "CCC", "@", {"points": 20}], ["2026-10-22", "BBB", "vs", {"points": 30}],
           ["2026-10-20", "EEE", "@", {"points": 24.5}], ["2026-10-18", "FFF", "vs", {"points": 28}], ["2026-10-16", "GGG", "vs", {"points": 40}]]
    sh5 = SP.strip_html(lg5, "points", 24.5)
    check(re.findall(r"<i>(\w+)</i>", sh5) == ["FFF", "EEE", "BBB", "CCC", "DDD"], "last-5 strip oldest -> newest, left to right")
    check(re.findall(r'data-d="([^"]*)"', sh5) == ["10/18", "10/20", "10/22", "10/24", "10/25"] and sh5.count("<span class=\"pp-b") == 5, "M/D game date under every box (incl. DNP), no UTC day shift")
    check('10/25 vs DDD: no game (latest)"' in sh5 and sh5.count("(latest)") == 1 and "oldest to newest" in sh5, "tooltip has date, newest says (latest), aria label")
    check([b["r"] for b in SP.strip(lg5, "points", 24.5)] == ["x", "u", "o", "p", "o"] and SP.rate(lg5, "points", 24.5) == {"o": 2, "n": 4} and not SP.is_hot(lg5, "points", 24.5), "strip()/rate()/is_hot unchanged (latest first)")
    tmp = Path(tempfile.mkdtemp(prefix="seotest-"))
    try:
        site = build_copy(tmp)
        data = site / "data"
        meta = json.loads((data / "meta.json").read_text())
        now = pv.parse_dt(meta["generated"])
        st = SP.build(site, data, now, archive_dir=tmp / "arch")
        print(f"snapshot build: {st['pages']} pages + {st['redirects']} redirects, {st['bytes'] / 1e6:.1f} MB, {st['seconds']}s {st['total']}")
        wicks = site / "nfl/props/dontayvion-wicks/index.html"
        wicks_html = wicks.read_text() if wicks.is_file() else ""
        check(wicks.is_file() and "No current lines" in wicks_html and 'class="pp-b' in wicks_html, "Dontayvion Wicks stays up with no current lines and last-5 boxes")
        live_sm = (site / "sitemap-live.xml").read_text() if (site / "sitemap-live.xml").is_file() else ""
        prop_sm = (site / "sitemap-props.xml").read_text() if (site / "sitemap-props.xml").is_file() else ""
        check("dontayvion-wicks" not in live_sm and "dontayvion-wicks" in prop_sm, "Wicks is in sitemap-props and out of sitemap-live")
        moves = site / "line-moves/index.html"
        moves_html = moves.read_text() if moves.is_file() else ""
        check(moves.is_file() and "Biggest Line Moves" in moves_html and "1-800-GAMBLER" in moves_html and "Hard Rock Bet is the only legal online sportsbook in Florida" in moves_html, "line-moves hub is published with the Florida line")
        check(st["pages"] > 50, f"snapshot builds a real number of pages ({st['pages']})")
        for lg in ("nfl", "nba", "ncaaf", "ncaab"):
            h = (site / lg / "index.html").read_text()
            d = parse(h)
            spec = SP.HUB_COPY[lg]
            h1 = html.unescape(re.search(r'class="pv-h1">(.*?)</h1>', h).group(1))
            lead = html.unescape(re.search(r'class="pv-lead">(.*?)</p>', h).group(1))
            cp = next(n for n in walk_nodes(ld_scripts(h)) if n.get("@type") == "CollectionPage")
            check(d.title == spec["title"] + SP.SUFFIX and len(d.title) <= SP.TITLE_MAX, f"{lg} rendered title {len(d.title)}")
            check(d.meta.get("description") == spec["desc"] and len(spec["desc"]) <= SP.DESC_MAX, f"{lg} rendered description {len(spec['desc'])}")
            check(h1 == spec["h1"], f"{lg} rendered h1")
            check(f'data-seo-h1="{html.escape(spec["h1"], quote=True)}"' in h, f"{lg}: app keeps this H1 after it replaces #app")
            check(cp.get("name") == spec["title"] and cp.get("description") == spec["desc"], f"{lg} CollectionPage name and description follow the new copy")
            check(SP.hub_books() in lead, f"{lg} intro names the books from the book table")
            if lg in ("ncaaf", "ncaab"):
                check(has_query_words(d.meta.get("description") or "") and has_query_words(lead), f"{lg} rendered description and intro say lines, spreads and odds")
        for lg in SP.ORDER:
            h = (site / lg / "index.html").read_text()
            main_h = h.split('id="app">', 1)[1].split("</main>", 1)[0]
            more_h = h.split("</main>", 1)[1].split("<footer", 1)[0]
            check('class="sx-discover"' in main_h and 'class="sx-discover"' in more_h, f"{lg}: crawlable league links in the page and again outside #app")
            check(all(f'href="{o}/"' in more_h for o in SP.ORDER if o != lg), f"{lg}: other league hubs are plain links outside #app")
            lead_h = h.split("<main", 1)[0]
            after_h = h.split("</main>", 1)[1].split("<footer", 1)[0]
            today = re.search(r'class="pv-list sx-today">(.*?)</ul>', main_h, re.S)
            if today:
                hrefs = re.findall(r'href="([^"]+)"', today.group(1))
                if hrefs:
                    check('class="wrap sx-week"' not in lead_h, f"{lg}: week links are not above #app")
                    check('class="wrap sx-week"' in after_h and "games this week" in after_h, f"{lg}: this week's links sit below #app")
                    check(any(href in after_h for href in hrefs), f"{lg}: an upcoming game is linked below #app")
                    week = after_h.split('class="wrap sx-week"', 1)[-1]
                    if "/games/" in week or "/fights/" in week:
                        check('data-start="' in week and 'data-state="' in week and 'data-when="' in week, f"{lg}: week rows carry start and state for the live badge")
                        if "sx-live" in week:
                            check("sx-live-badge" in week and ">LIVE<" in week, f"{lg}: an in-progress week row is a LIVE badge")
                        folded = re.search(r'<details\b[^>]*data-week="games"[^>]*>.*?</details>', week, re.S)
                        check(folded and not re.search(r"\bopen\b", folded.group(0).split(">", 1)[0]) and "<a href=" in folded.group(0).split("</summary>", 1)[-1], f"{lg}: games this week start collapsed with the links still in the HTML")
                        check(re.search(r'games this week <span class="sx-fold-n">\(\d+\)</span>', week), f"{lg}: games heading shows a count")
                        if "sx-live" in (folded.group(0) if folded else ""):
                            check(re.search(r'class="sx-fold-live">\d+ live<', folded.group(0).split("</summary>", 1)[0]), f"{lg}: collapsed heading counts in-progress games")
        man = json.loads((data / "pages.json").read_text())
        meta2 = json.loads((data / "meta.json").read_text())
        check(meta2.get("pages", {}).get("count") == st["pages"] and "previews" not in meta2, "meta.json: pages count, no previews block")
        check(not (site / ".seo.tmp").exists() and not list(site.glob(".*.old")), "temp dirs cleaned up")
        keys = [f.name for f in (ROOT / "site").glob("*.txt") if re.fullmatch(r"[0-9a-f]{32}", f.stem)]
        check(keys and all((site / k).exists() for k in keys), f"IndexNow key file survives the build ({keys})")
        for lg in SP.ORDER:
            if (data / lg / "index.json").exists():
                check(man["l"].get(lg) == f"{lg}/" and (site / lg / "index.html").exists(), f"{lg}: hub page")
        check("epl" not in man["l"] and not (site / "epl").exists(), "soccer has no SEO pages")

        # Upcoming NBA, NFL, NCAAF and NCAAB games and the teams playing them are plain <a href>
        # links in the static HTML: below #app on the hub (the app replaces #app), and on Best Lines Today.
        bl = (site / "best-lines-today" / "index.html").read_text()
        for lg in ("nfl", "nba", "ncaaf", "ncaab"):
            hub_html = (site / lg / "index.html").read_text()
            week_m = re.search(r'<!-- sx-week:start -->.*?<!-- sx-week:end -->', hub_html, re.S)
            lead = week_m.group(0) if week_m else ""
            by_id = {str(g["id"]): g for g in json.loads((data / lg / "index.json").read_text()).get("games") or []}
            up_paths, team_ids = [], set()
            for gid, path in (man["g"].get(lg) or {}).items():
                g = by_id.get(str(gid))
                if not g or g.get("state") == "post" or g.get("completed") or SP.abnormal(g):
                    continue
                up_paths.append(path)
                for side in ("home", "away"):
                    tid = str((g.get(side) or {}).get("id") or "")
                    if tid:
                        team_ids.add(tid)
            playing = [p for tid, p in (man["t"].get(lg) or {}).items() if str(tid) in team_ids]

            def sched_html(page_html, league=lg):
                if f'href="{league}/schedule/"' not in page_html:
                    return ""
                folder = site / league / "schedule"
                if not folder.is_dir():
                    return ""
                parts = []
                for p in folder.rglob("index.html"):
                    text = p.read_text()
                    if 'http-equiv="refresh"' in text[:1500]:
                        continue
                    parts.append(text)
                return "\n".join(parts)

            missing_g = [p for p in up_paths if f'href="{p}"' not in lead + sched_html(lead)]
            missing_t = [p for p in playing if f'href="{p}"' not in lead]
            missing_bg = [p for p in up_paths if f'href="{p}"' not in bl + sched_html(bl)]
            missing_bt = [p for p in playing if f'href="{p}"' not in bl]
            check(not missing_g, f"{lg} hub links every upcoming game below #app or from the schedule ({len(up_paths)} games, missing {missing_g[:2]})")
            check(not missing_t, f"{lg} hub links every playing team below #app ({len(playing)} teams, missing {missing_t[:2]})")
            check(not missing_bg, f"best lines links every upcoming {lg} game ({missing_bg[:2]})")
            check(not missing_bt, f"best lines links every playing {lg} team ({missing_bt[:2]})")
            if up_paths:
                check(bool(playing), f"{lg} upcoming games have team pages")

        # ---- every page
        titles, canon, descs = {}, {}, {}
        stubs, real, broken = [], [], []
        hydrated = []
        event_pages = []
        for f in page_dirs(site):
            rel = str(f.parent.relative_to(site)) + "/"
            h = f.read_text()
            d = parse(h)
            if "http-equiv" in h and d.meta.get("refresh"):
                stubs.append((rel, d, h))
                continue
            real.append(rel)
            titles.setdefault(d.title, []).append(rel)
            canon.setdefault(d.links.get("canonical"), []).append(rel)
            descs.setdefault(d.meta.get("description"), []).append(rel)
            check(d.links.get("canonical") == SP.BASE_URL + rel, f"{rel}: canonical is its own URL ({d.links.get('canonical')})")
            check(d.meta.get("og:url") == SP.BASE_URL + rel and d.meta.get("og:title") and d.meta.get("og:description"), f"{rel}: og tags")
            desc_len = len(d.meta.get("description") or "")
            check(40 <= desc_len <= SP.DESC_MAX, f"{rel}: description length {desc_len} (max {SP.DESC_MAX})")
            check(d.title and len(d.title) <= SP.TITLE_MAX, f"{rel}: title <= {SP.TITLE_MAX} including the brand ({len(d.title)}: {d.title})")
            if rel.startswith(("ncaaf/teams/", "ncaab/teams/")) and d.body.get("data-page") == "team":
                label = "NCAAF" if rel.startswith("ncaaf/") else "NCAAB"
                bare = SP.bare_title(d.title or "")
                slug = rel.strip("/").rsplit("/", 1)[-1]
                h1m = re.search(r'class="pv-h1">(.*?)</h1>', h)
                h1 = html.unescape(re.sub(r"<[^>]+>", "", h1m.group(1))) if h1m else ""
                school = re.sub(r" odds, schedule & results$", "", h1, flags=re.I)
                check(f"({label})" in bare, f"{rel}: title names {label} ({d.title})")
                check(not re.search(r"\([a-z0-9]+(?:-[a-z0-9]+)+\)", bare) and slug not in bare, f"{rel}: title has no url slug ({d.title})")
                if school and len(school) + len(f" ({label})") <= SP.TITLE_MAX:
                    check(school in bare, f"{rel}: school name is not clipped ({d.title})")
            check(not d.title.endswith(SP.SUFFIX) or len(SP.bare_title(d.title)) <= SP.TITLE_MAX - len(SP.SUFFIX), f"{rel}: suffix only when the phrase fits ({d.title})")
            check(not PROMO_RE.search(d.meta.get("description") or ""), f"{rel}: description has no promo wording")
            check(d.meta.get("og:title") == d.title == d.meta.get("twitter:title"), f"{rel}: og:title / twitter:title match <title>")
            check_page_ld(rel, h, d.hrefs, d.body.get("data-page") or "")
            robots = d.meta.get("robots") or ""
            if d.body.get("data-page") == "fighter" and "noindex" in robots:
                pass
            else:
                check("noindex" not in robots, f"{rel}: indexable")
            check(any(s.endswith("assets/app.js") for s in d.scripts), f"{rel}: loads the app JS")
            check(d.meta.get("_base") == "../" * rel.count("/"), f"{rel}: <base> points at the site root")
            check("21+" in h and "1-800-GAMBLER" in h, f"{rel}: 21+ and 1-800-GAMBLER")
            if 'class="note pv-upd"' in h:
                check("For adults 21+." in h, f"{rel}: in-content 21+ line")
            if d.body.get("data-page") == "game":
                for chunk in re.findall(r'data-fl="only">(.*?)</span>', h):
                    plain = re.sub(r"<[^>]+>", " ", html.unescape(chunk))
                    check(not re.search(r"DraftKings|FanDuel|\bDK\b|\bFD\b", plain), f"{rel}: Florida game copy names no other book")
            seen = fl_visible_text(h)
            hit = fl_other_book_hit(seen)
            check(not hit, f"{rel}: Florida-visible text names no other book ({hit and hit.group(0)})")
            check("Contact / Report an issue" in h and "mailto:contact@linesmart.app" in h, f"{rel}: contact stays in the footer")
            # page chrome only (header, footer, meta): game/player content can contain real names like Rodney
            chrome = re.sub(r'<main class="wrap" id="app">.*?</main>|<section class="wrap seo-more".*?</section>\s*(?=<footer|<nav|<div class="ftr|$)|<script.*?</script>', " ", h, flags=re.S)
            check("Florida-based" not in h and not BAD_NAME.search(chrome), f"{rel}: no owner location or name")
            m = OFFER.search(mask_official(h))
            check(not m, f"{rel}: no hard-coded sportsbook offer ({m and m.group(0)})")
            prose = " ".join(re.findall(r'<div class="card pv-summary"><p>(.*?)</p>', h, re.S) + re.findall(r'<div class="card sx-result">(.*?)</div>', h, re.S))
            m = pv.FORBIDDEN.search(re.sub(r"<[^>]+>", " ", prose))
            check(not m, f"{rel}: no pick/guarantee language ({m and m.group(0)})")
            check('<main class="wrap" id="app">' in h and 'class="wrap seo-more"' in h, f"{rel}: content in #app + persistent links")
            check(len(re.sub(r"<[^>]+>", " ", h.split('id="app">', 1)[1].split("</main>", 1)[0]).split()) >= 25, f"{rel}: real content in the page")
            check(re.search(r'<nav class="hub-links"', h), f"{rel}: footer links the league hubs")
            seg = rel.split("/")
            if len(seg) > 2 and seg[1] in ("games", "fights", "events"):
                event_ld_ok(rel, h, seg[0], "event" if seg[1] == "events" else "game")
                event_pages.append(rel)
            route = d.body.get("data-route")
            if route:
                hydrated.append((rel, route))
            for href in d.hrefs:
                t = resolve(site, rel, d.meta.get("_base"), href)
                if t is not None and not t.exists():
                    broken.append(f"{rel} -> {href}")
        check(real and all(len(v) == 1 for v in titles.values()), f"titles unique ({[v for v in titles.values() if len(v) > 1][:3]})")
        check(all(len(v) == 1 for v in canon.values()), "canonicals unique")
        check(sum(len(v) > 1 for v in descs.values()) <= len(real) // 50, f"descriptions (nearly) unique ({sum(len(v) > 1 for v in descs.values())} dupes)")
        ev_lgs = {r.split("/")[0] for r in event_pages}
        check({"nfl", "nba", "nhl", "ncaaf"} <= ev_lgs and len(event_pages) == sum(len(v) for v in man["g"].values()), f"ItemPage JSON-LD checked on every game page ({len(event_pages)}, {sorted(ev_lgs)})")
        nfl_ix = json.loads((data / "nfl" / "index.json").read_text())
        past = [g for g in nfl_ix["games"] if g.get("state") == "post" and g["id"] in man["g"].get("nfl", {})]
        if past:
            pev = event_ld_ok(man["g"]["nfl"][past[0]["id"]], (site / man["g"]["nfl"][past[0]["id"]] / "index.html").read_text(), "nfl", "game")
            check(pev and pev.get("@type") == "ItemPage" and "offers" not in pev and "SportsEvent" not in json.dumps(pev), "finished game is an ItemPage and does not invent offers")
        check(SP.event_status({"statusDetail": "Postponed"}).endswith("EventPostponed") and SP.event_status({"statusDetail": "Canceled"}).endswith("EventCancelled")
              and SP.event_status({"statusDetail": "Final/OT"}).endswith("EventScheduled"), "event_status(): postponed / canceled / final")
        check(SP.place_ld({"city": "Miami"}) == {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Miami", "addressCountry": "US"}}, "place_ld(): no venue -> no placeholder name")
        check(not broken, f"all internal links resolve ({len(broken)} broken, e.g. {broken[:4]})")
        state_built_checks(site)
        check(len(real) == st["pages"], f"page files match stats ({len(real)} vs {st['pages']})")
        # hydration: only hubs and current, unfinished games hand #app to the live app view
        for rel, route in hydrated:
            parts = route.split("/")
            kind, lg = parts[0], parts[1] if len(parts) > 1 else ""
            ok = (route == f"l/{lg}" and rel == f"{lg}/") or (route == f"l/{lg}/standings" and rel == f"{lg}/standings/") or (kind == "g" and len(parts) > 2 and (man["g"].get(lg) or {}).get(parts[2]) == rel)
            check(ok, f"{rel}: data-route {route} matches the manifest")
        with_data = [lg for lg in man["l"] if (data / lg / "index.json").exists()]
        hubs = sorted({r.split("/")[1] for _, r in hydrated if r.count("/") == 1 and r.startswith("l/")})
        check(any(r.startswith("g/") for _, r in hydrated) and hubs == sorted(with_data), "hubs (with data) and upcoming games are hydrated")
        check(len(man["l"]) == len(SP.ORDER), "every league has a hub, even without data this run")

        # ---- internal linking
        def html_of(p):
            return (site / p / "index.html").read_text()
        for lg, hub in man["l"].items():
            hh = html_of(hub)
            check(f'href="{lg}/results/"' in hh and (site / lg / "results" / "index.html").exists(), f"{lg} hub links /{lg}/results/")
            # A long slate keeps the hub light: overflow games, teams and players live on directory pages the hub links.
            extra = ""
            for rel_extra in (f"{lg}/props/", f"{lg}/teams/", f"{lg}/schedule/"):
                if f'href="{rel_extra}"' not in hh:
                    continue
                folder = site / rel_extra
                if folder.is_dir():
                    extra += "\n" + "\n".join(p.read_text() for p in folder.rglob("index.html"))
            blob = hh + extra
            for kind in ("g", "t", "p"):
                for pid, p in (man[kind].get(lg) or {}).items():
                    if kind == "g":
                        # finals older than the hub's 14-day list live on the results archive, which the hub links
                        continue
                    if f'href="{p}"' not in blob:
                        check(False, f"{lg} hub (or its directory) links {p}")
            res_html = ""
            rdir = site / lg / "results"
            if rdir.is_dir():
                res_html = "\n".join(p.read_text() for p in rdir.rglob("index.html"))
            for p in (man["g"].get(lg) or {}).values():
                if f'href="{p}"' not in blob and f'href="{p}"' not in res_html:
                    check(False, f"{lg} hub, schedule or results archive links {p}")
            if lg in SP.PROP_INDEX_LGS and any("/props/" in p for p in (man.get("p") or {}).get(lg, {}).values()):
                ph = (site / lg / "props" / "index.html").read_text()
                pd = parse(ph)
                check(pd.links.get("canonical") == SP.BASE_URL + f"{lg}/props/", f"{lg} props index canonical")
                check(pd.title and "Player Props" in pd.title and len(pd.title) <= SP.TITLE_MAX, f"{lg} props index title ({pd.title})")
                check(pd.meta.get("description") and pd.meta.get("og:description") == pd.meta.get("description"), f"{lg} props index description")
                check(f'href="{lg}/props/"' in hh, f"{lg} hub links the props index")
                check("21+" in ph and "1-800-GAMBLER" in ph, f"{lg} props index keeps the 21+ notice")
                check(not PROMO_RE.search(pd.meta.get("description") or ""), f"{lg} props index description has no promo wording")
        check(True, "hubs link teams, players, the results archive, and (with the archive) their games")
        # every result row on a sample of team pages is a link; the archive, not ESPN's last-5 text, is the source
        sample = []
        for lg, tm in list(man["t"].items()):
            sample.extend(list(tm.values())[:4])
        sample = sample[:20]
        unlinked = 0
        linked_rows = 0
        for rel in sample:
            h = html_of(rel)
            block = re.search(r'id="results-s".*?</section>', h, re.S)
            if not block:
                continue
            for li in re.findall(r"<li\b.*?</li>", block.group(0), re.S):
                linked_rows += 1
                if "<a href=" not in li:
                    unlinked += 1
            if "sx-results" in block.group(0):
                check('>Full results</a>' in block.group(0), f"{rel}: Full results link")
        check(len(sample) >= 8 and linked_rows > 0 and unlinked == 0, f"sample of {len(sample)} team pages: {linked_rows} result rows, {unlinked} without a link")
        props = man["p"].get("nfl") or man["p"].get("nba") or {}
        lgp = "nfl" if man["p"].get("nfl") else "nba"
        if props:
            linked = []
            for pid, pp in props.items():
                ph = html_of(pp)
                gl = [p for p in (man["g"].get(lgp) or {}).values() if f'href="{p}"' in ph]
                if gl:
                    linked.append((pp, ph, gl))
            current = [(pp, ph, gl) for pp, ph, gl in linked if "No current lines" not in ph]
            if current:
                pp, ph, gl = current[0]
                check(f'href="{pp}"' in html_of(gl[0]), f"game page {gl[0]} links back to the player")
                check('class="na sx-gl"' in ph and '<span class="na">· ' not in ph, "player page: prop header game label uses .sx-gl, no literal leading dot")
                check(not re.search(r'class="(?:pv-lead|pp-sum na)">[^<]*[^\u00a0]· ', ph), "player page: lead / last-5 separators glued with a no-break space")
            check(f'href="{man["l"][lgp]}"' in html_of(next(iter(props.values()))), "player page links the hub")
        some_g = next(iter(man["g"]["nfl"].values())) if man["g"].get("nfl") else None
        if some_g:
            gh = html_of(some_g)
            check(any(f'href="{p}"' in gh for p in man["t"]["nfl"].values()), "game page links its teams")
            check('href="nfl/"' in gh, "game page links the hub")

        # ---- hub -> today's (or the next) slate, game -> each team's next matchup, line alert entry
        def ul(h, cls):
            m = re.search(r'<ul class="pv-list ' + cls + r'">(.*?)</ul>', h, re.S)
            return re.findall(r'href="([^"]+)"[^>]*>([^<]*)<', m.group(1)) if m else None
        hubs_today = 0
        for lg, hub in man["l"].items():
            hh = html_of(hub)
            main_h = hh.split('id="app">', 1)[1].split("</main>", 1)[0]
            items = ul(main_h, "sx-today")
            gp = set((man["g"].get(lg) or {}).values())
            if items is None:
                check('class="na sx-none"' in main_h or not gp, f"{lg} hub: no slate -> 'No games today' (or no games at all)")
                continue
            hubs_today += 1
            check(items and all(h in gp for h, _ in items), f"{lg} hub: today/next slate links only real {lg} game pages ({items[:2]})")
            check('id="schedule"' not in main_h or main_h.index("sx-today") < main_h.index('id="schedule"'), f"{lg} hub: slate sits above the schedule")
            check(re.search(r"<h2[^>]*>(Today&#x27;s|Today's|Next) ", main_h[:main_h.index("sx-today")]) is not None, f"{lg} hub: slate heading says Today's / Next")
        check(hubs_today >= 2, f"at least two hubs show a today/next slate ({hubs_today})")
        n_next = n_cta = n_pcta = 0
        for lg, gm in man["g"].items():
            ixp = data / lg / "index.json"
            if not ixp.exists():
                continue
            games = {str(g["id"]): g for g in json.loads(ixp.read_text())["games"] if g.get("home") and g.get("away")}
            for gid, rel in gm.items():
                h = html_of(rel)
                g = games.get(gid)
                if g is None:      # archived (finished, out of the data window): never offers an alert
                    check("al-cta" not in h, f"{rel}: archived game has no alert entry")
                    continue
                final = g.get("state") == "post" or g.get("completed")
                dt = pv.parse_dt(g["date"])
                want = []
                for t in (g["away"], g["home"]):
                    cands = sorted((pv.parse_dt(o["date"]), oid) for oid, o in games.items() if oid != gid and oid in gm and not (o.get("state") == "post" or o.get("completed"))
                                   and str(t.get("id")) in {str(o["home"].get("id")), str(o["away"].get("id"))} and pv.parse_dt(o["date"]) > dt)
                    if cands:
                        want.append(gm[cands[0][1]])
                got = ul(h, "sx-next") or []
                check([x for x, _ in got] == want, f"{rel}: next-matchup links = each team's next game page ({got} vs {want})")
                check(all(lab.startswith("Next for ") and (" vs" in lab or " at " in lab) for _, lab in got), f"{rel}: next-matchup labels read 'Next for X: vs/at Y, Day M/D'")
                n_next += bool(got)
                cta = f'data-al="{lg}/{gid}"' in h
                if g.get("state") == "pre" and not final and pv.has_line(g):
                    check(cta and "Get a line alert" in h, f"{rel}: upcoming game with lines has the line alert entry")
                    n_cta += cta
                else:
                    check(not cta, f"{rel}: {'final' if final else g.get('state')} game has no line alert entry")
        check(n_next and n_cta, f"next-matchup links on {n_next} game pages, alert entry on {n_cta}")
        if (man["g"].get("nfl") or {}).get("401873012"):     # committed snapshot: Bengals at Ravens (final, 10/25)
            got = ul(html_of(man["g"]["nfl"]["401873012"]), "sx-next") or []
            check([lab for _, lab in got] == ["Next for the Bengals: vs Titans, Sun 11/1", "Next for the Ravens: at Bills, Sun 11/1"], f"finished game still links each team's next game ({got})")
        for lg, pm in man["p"].items():
            states = {str(x["id"]): x.get("state") for x in json.loads((data / lg / "index.json").read_text())["games"]}
            for pid, rel in pm.items():
                h = html_of(rel)
                for m in re.finditer(r'data-al-prop="([^"]+)"', h):
                    plg, pgid, ppid, mk = m.group(1).split("|")
                    check(plg == lg and ppid == pid and mk and states.get(pgid) == "pre", f"{rel}: prop alert entry pre-filled for an upcoming game ({m.group(1)})")
                    start = h.rfind("<", 0, m.start())
                    end = h.find(">", m.start())
                    tag = h[start:end + 1] if start >= 0 and end > start else ""
                    check(tag.startswith("<button") and "href=" not in tag and "/log" not in tag, f"{rel}: prop alert is a button, not the in-app /log link ({tag[:140]})")
                    n_pcta += 1
                if 'class="pv-live"' in h:
                    check(re.search(r'class="pv-live" href="#/p/[^"]+/log"', h) is not None, f"{rel}: open-in-app link still uses the /log route")
        live_prop = False
        for lg, pm in (man.get("p") or {}).items():
            for rel in (pm or {}).values():
                if "/props/" in rel and "No current lines" not in html_of(rel):
                    live_prop = True
        check(not live_prop or n_pcta, f"prop pages with a current line carry prop alert entries ({n_pcta})")
        for rel in real:
            h = html_of(rel)
            if "al-cta" in h:
                m = PROMO_RE.search(re.sub(r"<[^>]+>", " ", h))
                check(not m and "Free account, up to 5 alerts a day." in h, f"{rel}: alert entry copy has no promo wording, states the 5-a-day limit ({m and m.group(0)})")

        # ---- redirects (/preview/ folded into the new pages)
        check(stubs, "redirect stubs written")
        for rel, d, h in stubs:
            target = d.links.get("canonical", "")
            check(target.startswith(SP.BASE_URL), f"stub {rel}: canonical to the new URL ({target})")
            if SP.is_schedule_rel(rel):
                check('name="robots"' not in h and "21+" in h and "1-800-GAMBLER" in h and "1-833-PLAYWISE" in h, f"{rel}: schedule stub has no robots tag and keeps the notices")
                check(f'href="{rel}"' not in (site / "index.html").read_text(), f"homepage does not link retired {rel}")
            tp = target[len(SP.BASE_URL):]
            check(tp == "" or tp in real, f"stub {rel}: target {tp} is a real page")
            check("location.replace(" in h and "location.hash" in h and "<base" not in h, f"stub {rel}: JS redirect keeps the hash, no <base>")
            m = re.search(r'url=([^"]+)"', d.meta.get("refresh", "") + '"')
            check(m and resolve(site, rel, None, m.group(1)).exists(), f"stub {rel}: meta refresh resolves ({d.meta.get('refresh')})")
        check((site / "preview" / "index.html").exists() and SP.BASE_URL in parse(html_of("preview/")).links.get("canonical", "x"), "preview/ redirects home")
        for lg in man["l"]:
            if lg in pv.LEAGUES:
                c = parse(html_of(f"preview/{lg}/")).links.get("canonical")
                check(c == SP.BASE_URL + f"{lg}/", f"preview/{lg}/ redirects to the {lg} hub ({c})")
        used = set()
        ix = json.loads((data / "nfl" / "index.json").read_text())
        cur = [g for g in sorted(ix["games"], key=lambda g: (g["date"], g["id"])) if g["id"] in man["g"].get("nfl", {})]
        if cur:
            old = pv.page_path("nfl", cur[0], used)
            check((site / old / "index.html").exists() and parse(html_of(old)).links.get("canonical") == SP.BASE_URL + man["g"]["nfl"][cur[0]["id"]],
                  f"old preview URL {old} redirects to the game page")

        # ---- sitemap index + robots
        sm = (site / "sitemap.xml").read_text()
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        root = ET.fromstring(sm.encode())
        check(root.tag == ns + "sitemapindex", "sitemap.xml is a sitemap index")
        child_locs = [s.find(ns + "loc").text for s in root.findall(ns + "sitemap")]
        check(child_locs and len(child_locs) == len(set(child_locs)), f"index lists each child once ({len(child_locs)})")
        check(all(u.startswith(SP.BASE_URL + "sitemap-") and u.endswith(".xml") for u in child_locs), f"index children are sitemap-*.xml ({child_locs[:4]})")
        check(SP.MAP_START not in sm and "<urlset" not in sm and "<changefreq>" not in sm, "index has no page urls and no old markers")
        files = {u[len(SP.BASE_URL):]: site / u[len(SP.BASE_URL):] for u in child_locs}
        check(all(p.is_file() for p in files.values()), "every index child exists on disk")
        locs = []
        for name, p in files.items():
            croot = ET.fromstring(p.read_text().encode())
            check(croot.tag == ns + "urlset", f"{name} is a urlset")
            check(p.read_text().count(SP.MAP_START) == 1, f"{name}: one generated block")
            rows = [(u.find(ns + "loc").text, (u.find(ns + "lastmod").text if u.find(ns + "lastmod") is not None else None)) for u in croot.findall(ns + "url")]
            check(len(rows) < 50000, f"{name}: under 50k URLs ({len(rows)})")
            locs.extend(rows)
        urls = [u for u, _ in locs]
        up_file = site / "sitemap-upcoming.xml"
        live_file = site / "sitemap-live.xml"
        up_rows = []
        live_rows = []
        if up_file.is_file():
            up_rows = [(u.find(ns + "loc").text, (u.find(ns + "lastmod").text if u.find(ns + "lastmod") is not None else None))
                       for u in ET.fromstring(up_file.read_text().encode()).findall(ns + "url")]
        if live_file.is_file():
            live_rows = [(u.find(ns + "loc").text, (u.find(ns + "lastmod").text if u.find(ns + "lastmod") is not None else None))
                         for u in ET.fromstring(live_file.read_text().encode()).findall(ns + "url")]
        up_map = dict(up_rows)
        live_map = dict(live_rows)
        counts = {}
        for u in urls:
            counts[u] = counts.get(u, 0) + 1
        unexpected = [u for u, n in counts.items() if n > 1 and not (n == 2 and u in up_map and u in live_map)]
        check(not unexpected, f"sitemap: duplicates only when an upcoming URL is also in sitemap-live ({unexpected[:3]})")
        check(SP.BASE_URL + "sitemap-upcoming.xml" in child_locs, "sitemap index still lists sitemap-upcoming.xml")
        check(bool(up_map) and set(up_map) <= set(live_map), f"every sitemap-upcoming URL is also in sitemap-live ({len(up_map)} upcoming)")
        check(all(live_map.get(u) == lm for u, lm in up_map.items()), "upcoming URLs keep the same lastmod in sitemap-live")
        check(len(up_rows) == len(up_map), "sitemap-upcoming lists each URL once")
        check(all(lm and re.match(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:\d{2}))?$", lm) for _, lm in locs), "sitemap: every URL has a W3C lastmod")
        sm = st.get("sitemap") or {}
        dropped_paths = {p for paths in (sm.get("dropped_paths") or {}).values() for p in paths}
        check(sm.get("before") == st["pages"] + 1 + len(SP.TOOL_PAGES), f"sitemap before trim counts every page plus home and tools ({sm.get('before')} vs {st['pages'] + 1 + len(SP.TOOL_PAGES)})")
        check(sm.get("after") == len(set(urls)), f"sitemap after trim matches the written urls ({sm.get('after')} vs {len(set(urls))})")
        check(sum((sm.get("dropped") or {}).values()) == sm.get("before", 0) - sm.get("after", 0), f"dropped counts add up ({sm.get('dropped')})")
        check(set(SP.BASE_URL + p for p in real if p not in dropped_paths) <= set(urls), "sitemap lists every page it did not trim")
        check(not any(SP.BASE_URL + p in set(urls) for p in dropped_paths), "sitemap omits the trimmed pages")
        check(all(SP.BASE_URL + f"{lg}/" in set(urls) for lg in man["l"]), "sitemap keeps every league hub")
        check(not any(u[len(SP.BASE_URL):] in {r for r, _, _ in stubs} for u in urls), "sitemap: no redirect stubs")
        check(any(u.endswith("/results/") for u in urls), "sitemap-results (or a child) lists results pages")
        core_txt = (site / "sitemap-core.xml").read_text()
        for rel in ("florida/", "new-york/", "louisiana/", "delaware/", "states/", "best-lines-today/"):
            check(SP.BASE_URL + rel in core_txt, f"sitemap-core lists {rel}")
        bl_lm = home_lm = None
        for u in ET.fromstring(core_txt.encode()).findall(ns + "url"):
            loc, lm = u.find(ns + "loc").text, u.find(ns + "lastmod").text
            if loc == SP.BASE_URL:
                home_lm = lm
            if loc == SP.BASE_URL + "best-lines-today/":
                bl_lm = lm
        check(bl_lm and bl_lm == home_lm, f"best-lines-today lastmod is this run's generated stamp ({bl_lm})")
        live_txt = (site / "sitemap-live.xml").read_text() if (site / "sitemap-live.xml").exists() else ""
        check(SP.BASE_URL + "florida/" not in live_txt and SP.BASE_URL + "states/" not in live_txt, "state pages are not in sitemap-live")
        missing, stub_games, game_n = [], [], 0
        for u in urls:
            rel = u[len(SP.BASE_URL):] if u.startswith(SP.BASE_URL) else None
            f = SP.rel_file(site, rel) if rel is not None else None
            if f is None or not f.is_file():
                missing.append(u)
                continue
            if SP.is_game_rel(rel):
                game_n += 1
                if SP.is_redirect_file(f):
                    stub_games.append(u)
        check(not missing, f"every sitemap URL has a matching file ({len(missing)} missing, {missing[:3]})")
        check(game_n > 0 and not stub_games, f"sitemap game URLs are pages this build wrote ({game_n}, stubs {stub_games[:2]})")
        robots = (site / "robots.txt").read_text()
        check("Sitemap: https://linesmart.app/sitemap.xml" in robots, "robots.txt points at the sitemap")
        # rebuild with nothing changed: same lastmods (content-hash driven). JSON-LD still has no offers.
        sample_rel = next(iter(man["g"]["nfl"].values()))
        event_ld_ok(sample_rel, (site / sample_rel / "index.html").read_text(), "nfl", "game")
        st_b = SP.build(site, data, now + timedelta(minutes=30), archive_dir=tmp / "arch")
        event_ld_ok(sample_rel, (site / sample_rel / "index.html").read_text(), "nfl", "game")
        lm1 = dict(locs)
        lm2 = {}
        for p in sorted((site).glob("sitemap-*.xml")):
            for u in ET.fromstring(p.read_text().encode()).findall(ns + "url"):
                lm2[u.find(ns + "loc").text] = u.find(ns + "lastmod").text
        same = sum(lm1.get(u) == v for u, v in lm2.items() if u != SP.BASE_URL)
        check(same >= 0.9 * (len(lm2) - 1), f"rebuild keeps lastmod for unchanged pages ({same}/{len(lm2) - 1})")
        check(st_b["pages"] == st["pages"], "rebuild: same page count")
        parts = SP.chunk_sitemap("sitemap-games-nba-2026-10", [(f"https://linesmart.app/p{i}/", "2026-10-28T00:00:00Z") for i in range(5)], limit=2)
        check([n for n, _ in parts] == ["sitemap-games-nba-2026-10.xml", "sitemap-games-nba-2026-10-2.xml", "sitemap-games-nba-2026-10-3.xml"]
              and all(len(rows) <= 2 for _, rows in parts) and sum(len(rows) for _, rows in parts) == 5, f"sitemap split stays under the cap ({[n for n, _ in parts]})")

        # ---- game / fight / prop snippets. Upcoming team-sport descriptions name the three books even when a
        # column is still empty (the page compares that set; a missing column is "no line yet"). The title leads
        # with the matchup and the date. Finished pages and UFC still name only a book that is actually on the page.
        # UFC is DraftKings only.
        snip_desc = {}
        for lg, gmap in man["g"].items():
            ixg = {str(x["id"]): x for x in (json.loads((data / lg / "index.json").read_text()).get("games") or [])} if (data / lg / "index.json").exists() else {}
            for gid, rel in gmap.items():
                h = (site / rel / "index.html").read_text()
                d = parse(h)
                t, desc = d.title, d.meta.get("description") or ""
                head = re.search(r'<table class="books pv-books"><thead><tr><th>Market</th>(.*?)</tr></thead>', h)
                cols = set(html.unescape(x) for x in re.findall(r'<th data-book="[^"]*">([^<]*)<', head.group(1))) if head else set()
                named = {full for short, full in (("Hard Rock", "Hard Rock Bet"), ("DraftKings", "DraftKings"), ("FanDuel", "FanDuel")) if short in t or short in desc}
                check(" vs " in t and " at " not in t.split(" vs ")[0], f"{rel}: '<away> vs <home>' title ({t})")
                g = ixg.get(str(gid))
                upcoming = bool(g and g.get("state") in ("pre", "in") and lg != "ufc" and not SP.abnormal(g))
                if lg == "ufc":
                    check(named <= {"DraftKings"}, f"{rel}: UFC names DraftKings only ({t})")
                elif upcoming:
                    snippet_ok(t, desc, rel, title_books=False)
                    check(d.meta.get("og:title") == t == d.meta.get("twitter:title"), f"{rel}: og/twitter title")
                    check(d.meta.get("og:description") == desc == d.meta.get("twitter:description"), f"{rel}: og/twitter description")
                    snip_desc.setdefault(desc, []).append(rel)
                else:
                    check(named <= cols, f"{rel}: title/description name only books shown on the page ({sorted(named)} vs {sorted(cols)})")
                if g and lg != "ufc":
                    away_names = {SP.title_side(g["away"]), pv.side_name(g["away"])}
                    check(any(t.startswith(f"{n} vs ") for n in away_names if n) or t.startswith(f"{g['away'].get('abbr')} vs "), f"{rel}: away team first ({t})")
                if upcoming or (g and g.get("state") in ("pre", "in") and lg == "ufc" and not SP.abnormal(g)):
                    check(" Odds" in t, f"{rel}: upcoming title says Odds ({t})")
                if "/games/" in rel and 'class="card sx-result"' in h or (g and g.get("state") == "post"):
                    check("Result" in t or "Final Score" in t, f"{rel}: finished game says Result ({t})")
        for lg, pmap in (man.get("p") or {}).items():
            for pid, rel in (pmap or {}).items():
                if "/props/" not in rel:
                    continue
                h = (site / rel / "index.html").read_text()
                d = parse(h)
                desc = d.meta.get("description") or ""
                snippet_ok(d.title, desc, rel, title_books=False)
                check(d.meta.get("og:title") == d.title == d.meta.get("twitter:title"), f"{rel}: og/twitter title")
                check(d.meta.get("og:description") == desc == d.meta.get("twitter:description"), f"{rel}: og/twitter description")
                check("21+" in h and "1-800-GAMBLER" in h, f"{rel}: 21+ and helpline stay on the prop page")
                snip_desc.setdefault(desc, []).append(rel)
        dupes = [v for v in snip_desc.values() if len(v) > 1]
        check(not dupes, f"upcoming game and prop descriptions are unique ({dupes[:2]})")
        nfl_t = [parse((site / r / "index.html").read_text()).title for r in man["g"].get("nfl", {}).values()]
        pre_t = [x for x in nfl_t if "Final Score" not in x and "Result" not in x and "Canceled" not in x and "Postponed" not in x]
        check(pre_t and all(DATE_RE.search(x) and "Odds" in x and "Over/Under" in x for x in pre_t), f"NFL upcoming titles name the date, odds and over/under ({pre_t[:2]})")
        check(all("Final Score" in x or "Result" in x or "Canceled" in x or "Postponed" in x or "Odds" in x for x in nfl_t), f"NFL titles are a result or odds ({[x for x in nfl_t if 'Odds' not in x and 'Final' not in x and 'Result' not in x][:2]})")
        check(SP.and_list(["Hard Rock", "DraftKings", "FanDuel"]) == "Hard Rock, DraftKings and FanDuel" and SP.and_list(["FanDuel"]) == "FanDuel", "and_list()")
        g0 = {"odds": {"provider": "DraftKings", "homeML": -150, "awayML": 130}, "books": {}}
        check(SP.page_books({"odds": {"provider": "ESPN BET", "homeML": -150, "awayML": 130}}, "nba") == [] and
              SP.page_books(g0, "nba") in (["draftkings"], []), "page_books(): ESPN column counts only when it is one of our books")

        # ---- homepage cards
        ih = (site / "index.html").read_text()
        home = parse(ih)
        hdesc = home.meta.get("description") or ""
        check(home.title and len(home.title) <= SP.TITLE_MAX, f"homepage title <= {SP.TITLE_MAX} ({len(home.title or '')}: {home.title})")
        check(40 <= len(hdesc) <= SP.DESC_MAX, f"homepage description <= {SP.DESC_MAX} ({len(hdesc)})")
        check("Hard Rock Bet" in hdesc and "DraftKings" in hdesc and "FanDuel" in hdesc, "homepage description names Hard Rock Bet, DraftKings and FanDuel")
        check("available in Florida" not in hdesc and "legal in Florida" not in hdesc and "DraftKings (via ESPN) and Hard Rock Bet" not in hdesc, "homepage description does not place DraftKings or FanDuel in Florida")
        check(not PROMO_RE.search(hdesc), "homepage description: no promo wording")
        home_nodes = walk_nodes(ld_scripts(ih))
        org = next((n for n in home_nodes if n.get("@type") == "Organization"), {})
        web = next((n for n in home_nodes if n.get("@type") == "WebSite"), {})
        check(org.get("sameAs") == ["https://x.com/LineSmartApp", "https://www.youtube.com/@LineSmartApp"], f"homepage Organization sameAs ({org.get('sameAs')})")
        check(org.get("alternateName") == "Line Smart" and web.get("alternateName") == "Line Smart" and web.get("name") == "LineSmart", "homepage alternateName for the site name")
        check(all(n.get("@type") != "SearchAction" and (not isinstance(n.get("potentialAction"), dict) or n["potentialAction"].get("@type") != "SearchAction") for n in home_nodes), "homepage has no SearchAction")
        block = ih.split(SP.HOME_START, 1)[1].split(SP.HOME_END, 1)[0]
        check("home-cards" in block and "Top games" in block, "homepage cards filled in")
        check('class="sx-discover"' in block and "Games this week" in block and "Leagues" in block, "homepage lists this week's games and league hubs in static HTML")
        home_games = re.search(r'<details\b[^>]*data-week="games"[^>]*>.*?</details>', block, re.S)
        check(home_games and not re.search(r"\bopen\b", home_games.group(0).split(">", 1)[0]), "homepage games list starts collapsed")
        check(home_games and "<a href=" in home_games.group(0).split("</summary>", 1)[-1] and re.search(r'Games this week <span class="sx-fold-n">\(\d+\)</span>', home_games.group(0)), "homepage game links and the count stay inside the collapsed block")
        if "Player props this week" in block:
            props_at = block.find("Player props this week")
            props_open = block.rfind("<details", 0, props_at)
            props_close = block.find("</details>", props_at)
            check(props_open != -1 and props_close != -1 and not re.search(r"\bopen\b", block[props_open:block.find(">", props_open) + 1]) and "<a href=" in block[props_at:props_close], "homepage prop links stay inside a collapsed details")
        check('href="ncaaf/"' in block and 'href="ncaab/"' in block and block.lower().count("odds, lines and spreads") >= 2, "homepage links NCAAF and NCAAB with lines, spreads and odds")
        check(block.find('class="home-cards"') < block.find('class="sx-discover"'), "homepage odds cards sit above the SEO link blocks")
        disc_m = re.search(r'<nav class="sx-discover".*?</nav>', block, re.S)
        disc = disc_m.group(0) if disc_m else ""
        game_hrefs = re.findall(r'href="([^"]*/(?:games|fights)/[^"]*)"', disc)
        check(game_hrefs and all(resolve(site, "", None, x).exists() for x in game_hrefs), f"homepage upcoming links are real game pages ({len(game_hrefs)})")
        home_hrefs = set(re.findall(r'href="([^"]+)"', ih))
        missing_home = [u[len(SP.BASE_URL):] for u in up_map if u[len(SP.BASE_URL):] not in home_hrefs]
        check(not missing_home, f"homepage HTML links every sitemap-upcoming game ({missing_home[:3]})")
        check(all(f'href="{rel}"' in ih for rel in (u[len(SP.BASE_URL):] for u in up_map)), "upcoming homepage links are plain href anchors")
        check(any(h.startswith("ncaaf/games/") for h in game_hrefs) and any(h.startswith("ncaab/games/") for h in game_hrefs), "homepage links an NCAAF game and an NCAAB game")
        hc_logos = re.findall(r'<img class="hc-logo"[^>]*>', block)
        check(len(hc_logos) >= 2, f"homepage game cards include team logos ({len(hc_logos)})")
        check(all("espncdn.com" in t and 'loading="lazy"' not in t and "onerror=" in t and "visibility" in t for t in hc_logos),
              "homepage logos load immediately and hide Safari's broken-image box")
        hc_rule = re.search(r"\.hc-tm img,\.hc-logo\{([^}]*)\}", (ROOT / "site" / "assets" / "styles.css").read_text())
        check(hc_rule and "max-width:none" in hc_rule.group(1) and "flex:none" in hc_rule.group(1),
              "home card logos opt out of the flex max-width:100% trap")
        check('href="best-lines-today/"' in block and "See all best lines today" in block, "homepage cards link best lines today")
        hrefs = re.findall(r'href="([^"]+)"', block)
        check(hrefs and all(resolve(site, "", None, x).exists() for x in hrefs if not x.startswith("#")), "homepage cards link real pages")
        check(not OFFER.search(block), "homepage cards: no hard-coded offers")
        src_ix = (ROOT / "site" / "index.html").read_text()
        check(re.search(re.escape(SP.HOME_START) + re.escape(SP.HOME_END), src_ix), "committed site/index.html keeps empty homepage markers")
        intro_at, app_at = ih.find('id="intro"'), ih.find('id="app"')
        check(0 < intro_at < app_at, "built home: #intro stays before the empty #app shell")
        check("Free sports odds comparison, player props and matchups" in ih, "built home: H1 text unchanged")
        check(ih.split('id="intro"', 1)[1].split('id="app"', 1)[0].count("<p") >= 2, "built home: intro paragraphs stay in #intro")
        check('class="sx-pre-h"' in block and ">Odds</h2>" in block, "built home: Odds stays an H2")
        check('id="homeCards"' in block and 'class="sx-discover"' in block, "built home: cards and weekly lists stay in the HTML")
        check("display:none" not in block and "display: none" not in block, "built home: odds lists are not display:none")
        check('id="moreOdds"' not in ih, "built home: More odds today is not baked into the raw HTML")
        check(not (ROOT / "site" / "nfl").exists() or not os.popen(f"git -C {ROOT} ls-files site/nfl site/ufc site/data/pages.json").read().strip(), "generated pages are not committed")

        # ---- archive: closing lines -> final -> past page -> pruned
        site2 = build_copy(tmp, "site2")
        d2 = site2 / "data"
        ix = json.loads((d2 / "nfl" / "index.json").read_text())
        g = next((x for x in sorted(ix["games"], key=lambda x: x["date"]) if x["state"] == "pre" and pv.has_line(x)), None)
        check(g, "snapshot has an upcoming NFL game with lines")
        if g:
            start = pv.parse_dt(g["date"])
            arch = tmp / "arch2"
            SP.build(site2, d2, start - timedelta(hours=2), archive_dir=arch)
            path = json.loads((d2 / "pages.json").read_text())["g"]["nfl"][g["id"]]
            a = json.loads((arch / "games-nfl.json").read_text())
            check(a.get(g["id"], {}).get("closing"), "closing lines archived before the start")
            far = [x for x in ix["games"] if x["state"] == "pre" and pv.parse_dt(x["date"]) > start + timedelta(hours=SP.ARCHIVE_AHEAD_H + 1)]
            check(not far or str(far[-1]["id"]) not in a, "games far from their start are not archived yet")
            # the game leaves the data window; the final comes from the home team's recent results
            ix["games"] = [x for x in ix["games"] if x["id"] != g["id"]]
            hid, aab = str(g["home"]["id"]), g["away"]["abbr"]
            ix["teams"].setdefault(hid, {}).setdefault("recent", []).insert(0, {"date": g["date"], "res": "W", "pf": 31.0, "pa": "17", "home": True, "opp": aab})
            (d2 / "nfl" / "index.json").write_text(json.dumps(ix))
            SP.build(site2, d2, start + timedelta(hours=5), archive_dir=arch)
            man2 = json.loads((d2 / "pages.json").read_text())
            check(man2["g"]["nfl"].get(g["id"]) == path, f"finished game keeps its URL ({man2['g']['nfl'].get(g['id'])})")
            ph = (site2 / path / "index.html").read_text()
            pd = parse(ph)
            check("Final Score" in pd.title and " vs " in pd.title and "17-31" in pd.title and pd.title.startswith(pv.side_name(g["away"]) + " vs "), f"past-game title: away vs home, final score ({pd.title})")
            check(pd.meta.get("og:title") == pd.title == pd.meta.get("twitter:title") and "result" in (pd.meta.get("description") or ""), "past-game og/twitter titles + description follow")
            check("Closing lines" in ph and 'class="card sx-result"' in ph, "past-game page: result card + closing lines")
            check(f'href="#/g/nfl/{g["id"]}/box"' in ph, "past-game page links to the box score")
            check(re.search(r"covered the closing spread|closing spread was a push|No spread", ph) or "closing total" in ph, "past-game page grades the closing line")
            check(not pd.body.get("data-route"), "past-game page stays static (not hydrated)")
            check(pd.links.get("canonical") == SP.BASE_URL + path and SP.BASE_URL + path in SP.read_sitemaps(site2), "past-game page canonical + in sitemap")
            check("Closed at" in ph, "past-game page shows when the lines closed")
            check(f'href="{path}"' in (site2 / "nfl" / "index.html").read_text(), "hub links the past game")
            a = json.loads((arch / "games-nfl.json").read_text())[g["id"]]
            check(a["state"] == "post" and a["home"]["score"] == 31 and a["away"]["score"] == 17, f"archive final normalized ({a['home'].get('score')!r}-{a['away'].get('score')!r})")
            # 61 days later: still in the archive, still a page, still in the sitemap
            lm_before = None
            for pth in (site2).glob("sitemap-*.xml"):
                for u in ET.fromstring(pth.read_text().encode()).findall("{http://www.sitemaps.org/schemas/sitemap/0.9}url"):
                    if u.find("{http://www.sitemaps.org/schemas/sitemap/0.9}loc").text == SP.BASE_URL + path:
                        lm_before = u.find("{http://www.sitemaps.org/schemas/sitemap/0.9}lastmod").text
            # a record change that is not the score or the closing line must not move lastmod
            saved = json.loads((arch / "games-nfl.json").read_text())
            saved[g["id"]]["home"]["record"] = "9-9"
            (arch / "games-nfl.json").write_text(json.dumps(saved))
            SP.build(site2, d2, start + timedelta(days=61), archive_dir=arch)
            man3 = json.loads((d2 / "pages.json").read_text())
            check(man3["g"]["nfl"].get(g["id"]) == path and (site2 / path / "index.html").exists(), "game page never pruned")
            check(g["id"] in json.loads((arch / "games-nfl.json").read_text()), "archive never pruned")
            check(SP.BASE_URL + path not in SP.read_sitemaps(site2), "a final older than 14 days leaves the sitemap")
            old_html = (site2 / path / "index.html").read_text()
            check("noindex" not in old_html, "a final older than 14 days stays indexable")
            lm_after = ((json.loads((arch / "state.json").read_text()).get("finals") or {}).get(path) or [None, None])[1]
            check(lm_before and lm_before == lm_after, f"finished lastmod frozen when the score and closing line do not change ({lm_before} -> {lm_after})")
            home_rel = man3["t"]["nfl"][str(g["home"]["id"])]
            th = (site2 / home_rel / "index.html").read_text()
            check(f'href="{path}#/g/nfl/{g["id"]}/box"' in th and ">Full results</a>" in th, "team page result opens that game's box score")
            # 404 page handles the expired URL
            nf = (site2 / "404.html").read_text()
            check("expired" in nf and "noindex" in nf and "1-800-GAMBLER" in nf, "404 page explains expired pages")

        # ---- postponed, canceled, team-rename stub, results schema (tiny archive build)
        edge_cases(tmp)

        # ---- UFC fight + event pages: SportsEvent JSON-LD (the committed snapshot has no UFC data)
        site4 = build_copy(tmp, "site4")
        (site4 / "data" / "ufc").mkdir(parents=True, exist_ok=True)
        fix = ufc_fixture(now)
        old_bout = {
            "id": "401old", "date": SP.iso(now - timedelta(days=40)),
            "name": "Islam Makhachev vs. Ian Machado Garry", "state": "post", "statusDetail": "Final", "completed": True,
            "away": {"id": "21", "name": "Islam Makhachev", "short": "Makhachev", "last": "Makhachev", "record": "27-1-0", "winner": True},
            "home": {"id": "22", "name": "Ian Machado Garry", "short": "Garry", "last": "Garry", "record": "16-1-0", "winner": False},
            "event": {"id": "900002", "name": "UFC 999: Charlie vs. Delta"}, "segment": "main", "segmentName": "Main Card", "matchNo": 2,
            "weightClass": "Lightweight", "rounds": 5, "mainEvent": True,
            "result": {"winner": "away", "round": 5, "clock": "5:00"}, "books": {}, "odds": None,
        }
        fix["games"].append(old_bout)
        (site4 / "data" / "ufc" / "index.json").write_text(json.dumps(fix))
        (site4 / "data" / "ufc" / "fighters.json").write_text(json.dumps({
            "fighters": {"21": {"id": "21", "name": "Islam Makhachev", "hist": [
                {"id": "401old", "method": "Decision - Unanimous", "round": 5, "clock": "5:00", "opp": "Ian Machado Garry"},
            ]}},
        }))
        SP.build(site4, site4 / "data", now, archive_dir=None)
        man4 = json.loads((site4 / "data" / "pages.json").read_text())
        fights = list((man4["g"].get("ufc") or {}).values())
        check(len(fights) == 4, f"UFC fixture: 4 fight pages ({fights})")
        fighter_pages = list((site4 / "ufc" / "fighters").glob("*/index.html"))
        booked = no_book = 0
        core4 = (site4 / "sitemap-core.xml").read_text() if (site4 / "sitemap-core.xml").exists() else ""
        for fp in fighter_pages:
            rel = "ufc/fighters/" + fp.parent.name + "/"
            page = fp.read_text()
            noindex = 'name="robots" content="noindex, follow"' in page
            listed = SP.BASE_URL + rel in core4
            if "islam-makhachev" in rel:
                check("won by Decision - Unanimous in round 5 at 5:00" in page and "won by in round" not in page, "fighter page uses the stored finish method")
                check(noindex and "nofollow" not in page and not listed, "a fighter with no upcoming bout is noindex, follow and off the sitemap")
            check(noindex and not listed, f"{rel}: every UFC fighter page is noindex, follow and off the sitemap")
            no_book += 1
        check(no_book == len(fighter_pages) and no_book >= 1, f"every UFC fighter page is noindex ({no_book})")
        for rel in fights:
            fev = event_ld_ok(rel, (site4 / rel / "index.html").read_text(), "ufc", "game")
            check(fev and (fev.get("isPartOf") or {}).get("url", "").startswith(SP.BASE_URL + "ufc/events/"), f"{rel}: fight links its card (isPartOf)")
        evs = sorted(p.parent for p in (site4 / "ufc" / "events").glob("*/index.html"))
        check(len(evs) == 2, f"UFC fixture: 2 event pages ({len(evs)})")
        for p in evs:
            rel = str(p.relative_to(site4)) + "/"
            eev = event_ld_ok(rel, (p / "index.html").read_text(), "ufc", "event")
            if eev and "alpha" in rel:
                main_start = pv.parse_dt(ufc_fixture(now)["events"][0]["segments"][0]["start"])
                card_end = pv.parse_dt((eev.get("temporalCoverage") or "").split("/")[-1])
                check(card_end == main_start + timedelta(hours=SP.UFC_CARD_TAIL_H) and len(eev.get("about") or []) == 4,
                      f"{rel}: card ends {SP.UFC_CARD_TAIL_H}h after the main card starts; every fighter is listed")

        # ---- "What to watch": only on upcoming pages that hydrate, clean wording, and the JSON-LD is identical without it
        ld = lambda h: re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
        wtw_pages = {}
        for p in site.glob("*/*/*/index.html"):
            h = p.read_text()
            if 'id="wtw-s"' in h:
                rel = str(p.parent.relative_to(site)) + "/"
                wtw_pages[rel] = h
                lis = re.findall(r'<span class="wtw-t">(.*?)</span>', h)
                check(1 <= len(lis) <= SP.WTW_MAX and 'data-route="g/' in h, f"{rel}: wtw has 1-{SP.WTW_MAX} notes, upcoming page only")
                check(h.index('id="wtw-s"') < h.index('Betting lines') if 'Betting lines' in h else True, f"{rel}: wtw sits above the odds")
                wtw_clean([("t", html.unescape(t)) for t in lis], rel)
        check(len(wtw_pages) >= 10, f"snapshot: wtw on upcoming game pages ({len(wtw_pages)})")
        site5 = build_copy(tmp, "site5")
        real = SP.what_to_watch
        SP.what_to_watch = lambda *a, **k: []
        try:
            SP.build(site5, site5 / "data", now, archive_dir=tmp / "arch5")
        finally:
            SP.what_to_watch = real
        same = all(ld(h) == ld((site5 / rel / "index.html").read_text()) for rel, h in wtw_pages.items())
        check(same and not any('id="wtw-s"' in (site5 / rel / "index.html").read_text() for rel in wtw_pages), "wtw: JSON-LD unchanged, section is the only difference")

        # ---- no archive dir (data-history unavailable): still builds from site/data alone
        site3 = build_copy(tmp, "site3")
        st3 = SP.build(site3, site3 / "data", now, archive_dir=None)
        check(st3["pages"] > 50 and st3["archive"] is None, "builds without an archive")
        check(not SP.build(site3, site3 / "data", now, archive_dir=None, write_site_files=False) is None and
              SP.HOME_START in (site3 / "index.html").read_text(), "--no-site-files path works")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{'PASS' if not failed else 'FAIL'} seo_pages: {passed}/{passed + failed}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
