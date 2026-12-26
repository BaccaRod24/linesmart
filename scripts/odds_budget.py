"""Credit budget guard for The Odds API (paid 100K plan) - pure functions, no network. Used by build_data.py.

Plan: 100,000 credits per billing month; we budget ODDS_BUDGET (default 80,000) of them and keep a floor in reserve.
Credits reset on the subscription day of the month (Odds API FAQ), ODDS_BILLING_DAY (default 26: subscribed 2026-10-26).
The calendar day is only the expected reset. The new cycle starts when `x-requests-used` actually drops
(see detect_reset). If 00:00 UTC on the billing day arrives and the used counter is still the old cycle's
count, pacing stays on the previous cycle so that used count is not spread across a fresh month.

Throttle (decided every run from the free /sports quota headers + free /events counts):
  budget_left = min(remaining, budget - used) - floor           credits we may still spend this cycle
  days_left   = time until the next reset (min 1 hour)
  allowance   = budget_left / days_left                         credits/day we can afford from now on
  need_games  = games_per_run * runs/day at the 30-min cadence  (games_per_run = 3 credits x leagues with events in 7 days)
  need_props  = props_per_run * props runs/day (every 2 h)      (props_per_run = odds_props.run_credits:
                                                                core markets on events inside 36 h, plus slower
                                                                groups weighted by how rarely they are fetched)
  level "full"       allowance >= need_games + need_props       game lines every 30 min, props every 2 h
        "no-props"   allowance >= need_games                    step 1: props paused, game lines every 30 min
        "slow-games" otherwise                                  step 2: props paused, game lines every 60/90/120/180/240/360 min
                                                                (smallest step that fits the allowance)
        "stop"       budget_left <= 0, or quota unknown         no paid calls; the site shows the last persisted pull
"""
import datetime as dt, math

GAME_STEPS = (30, 60, 90, 120, 180, 240, 360)   # minutes between game-line pulls, fastest first
PROPS_INTERVAL = 120                             # minutes between props pulls at "full"
# cron-job.org dispatches at :15 and :45 ET. Eastern offsets are whole hours, so those
# minute marks are the same on the UTC clock the build uses.
GAME_SLOT_MINUTES = (15, 45)
# Normal 30-min game lines only. 25 min covers a refresh queued behind a deploy
# (2026-12-13: 02:49:02Z then 03:15:22Z, a 26m20s gap the old 28-min gate skipped).
# 45 min is the site's stale banner for this cadence: pull now if the next slot would pass it.
GAME_DUE_AFTER_MIN = 25
GAME_STALE_MIN = 45

def _utc(t): return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)

def _day_in(y, m, day):
    """The billing day in month m, clamped to the month's length (day 31 -> Feb 28/29)."""
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return min(day, (nxt - dt.timedelta(days=1)).day)

def cycle_bounds(now, billing_day=26):
    """(start, end) of the billing cycle containing now; resets at 00:00 UTC on the billing day."""
    now = _utc(now); y, m = now.year, now.month
    start = dt.datetime(y, m, _day_in(y, m, billing_day), tzinfo=dt.timezone.utc)
    if now < start:
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        start = dt.datetime(y, m, _day_in(y, m, billing_day), tzinfo=dt.timezone.utc)
    y2, m2 = (start.year + 1, 1) if start.month == 12 else (start.year, start.month + 1)
    end = dt.datetime(y2, m2, _day_in(y2, m2, billing_day), tzinfo=dt.timezone.utc)
    return start, end

def detect_reset(prev_used, used):
    """True when the used counter went down since the last run (the plan reset)."""
    return isinstance(prev_used, (int, float)) and isinstance(used, (int, float)) and used < prev_used

def _parse_iso(value):
    if isinstance(value, dt.datetime): return _utc(value)
    if not value: return None
    try: return _utc(dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError: return None

def previous_cycle_bounds(now, billing_day=26):
    """(start, end) of the cycle before the one that contains now."""
    start, _end = cycle_bounds(now, billing_day)
    return cycle_bounds(start - dt.timedelta(microseconds=1), billing_day)

# Refresh is about twice an hour. Four capped runs an hour leaves room for a retry
# without treating a fresh cycle's used count as the previous month's total.
RESET_WAIT_RUNS_PER_HOUR = 4
RESET_WAIT_RUN_CAP = 250

def max_spend_since(start, now, run_cap=RESET_WAIT_RUN_CAP):
    """Upper bound on credits a cycle that started at `start` could have used by `now`."""
    hours = max((_utc(now) - _utc(start)).total_seconds() / 3600.0, 0.0)
    return run_cap * (RESET_WAIT_RUNS_PER_HOUR * hours + 1)

def awaiting_used_reset(now, used, *, billing_day=26, prev_used=None, prev_now=None,
                        awaiting_reset=False, run_cap=RESET_WAIT_RUN_CAP):
    """True when the calendar cycle has rolled over and the Odds API used count has not dropped.

    The new cycle starts only after that drop. Until then the previous cycle stays in force,
    including after the previous cycle's calendar end (days_left then floors at 1 hour).
    """
    now = _utc(now)
    if detect_reset(prev_used, used):
        return False
    if awaiting_reset and isinstance(used, (int, float)):
        return True
    start, _end = cycle_bounds(now, billing_day)
    prev_t = _parse_iso(prev_now)
    if prev_t is not None:
        prev_start, _prev_end = cycle_bounds(prev_t, billing_day)
        if prev_start < start:
            return True
    # No usable previous stamp (first run, or the last check already landed after the
    # calendar roll). A real reset leaves `used` near the spend since `start`. The old
    # cycle's used count is far larger than that ceiling for the first days of a month.
    return isinstance(used, (int, float)) and used > max_spend_since(start, now, run_cap)

def effective_cycle_bounds(now, billing_day=26, used=None, prev_used=None, prev_now=None,
                           awaiting_reset=False, run_cap=RESET_WAIT_RUN_CAP):
    """Calendar cycle, unless the used counter shows the billed reset has not happened yet."""
    awaiting = awaiting_used_reset(now, used, billing_day=billing_day, prev_used=prev_used,
                                   prev_now=prev_now, awaiting_reset=awaiting_reset, run_cap=run_cap)
    if awaiting:
        start, end = previous_cycle_bounds(now, billing_day)
    else:
        start, end = cycle_bounds(now, billing_day)
    return start, end, awaiting

def plan(remaining, used, now, *, billing_day=26, budget=80000, plan_credits=100000, floor=300,
         games_per_run=0, props_per_run=0, prev_used=None, prev_now=None, awaiting_reset=False,
         run_cap=RESET_WAIT_RUN_CAP):
    """Decide this run's level. Returns a dict (all numbers rounded for logs/meta)."""
    now = _utc(now)
    start, end, awaiting = effective_cycle_bounds(
        now, billing_day, used=used, prev_used=prev_used, prev_now=prev_now,
        awaiting_reset=awaiting_reset, run_cap=run_cap)
    days_left = max((end - now).total_seconds() / 86400, 1 / 24)
    out = dict(level="stop", gameInterval=None, props=False, remaining=remaining, used=used, budget=budget,
               cycleEnd=end.isoformat(), daysLeft=round(days_left, 2), gamesPerRun=games_per_run, propsPerRun=props_per_run,
               awaitingReset=awaiting)
    if not isinstance(remaining, (int, float)):
        out.update(reason="credit balance unknown"); return out
    if not isinstance(used, (int, float)): used = max(0, plan_credits - remaining)
    budget_left = min(remaining, budget - used) - floor
    allowance = budget_left / days_left
    need_games = games_per_run * 1440 / GAME_STEPS[0]
    need_props = props_per_run * 1440 / PROPS_INTERVAL
    out.update(budgetLeft=round(budget_left), allowancePerDay=round(allowance), needGamesPerDay=round(need_games),
               needPropsPerDay=round(need_props))
    if budget_left <= 0:
        out.update(reason=f"monthly budget reached ({used} used of {budget}, floor {floor})"); return out
    if allowance >= need_games + need_props:
        out.update(level="full", gameInterval=GAME_STEPS[0], props=True, reason="on pace"); return out
    if allowance >= need_games:
        out.update(level="no-props", gameInterval=GAME_STEPS[0], props=False,
                   reason=f"allowance {allowance:.0f}/day < {need_games + need_props:.0f} needed: props paused"); return out
    step = next((s for s in GAME_STEPS[1:] if games_per_run * 1440 / s <= allowance), GAME_STEPS[-1])
    out.update(level="slow-games", gameInterval=step, props=False,
               reason=f"allowance {allowance:.0f}/day < {need_games:.0f} for 30-min game lines: props paused, game lines every {step} min")
    return out

def next_game_slot(now):
    """Next :15 or :45 strictly after now. That is the next scheduled game-line run."""
    now = _utc(now)
    hour = now.replace(minute=0, second=0, microsecond=0)
    for add_h in (0, 1):
        base = hour + dt.timedelta(hours=add_h)
        for minute in GAME_SLOT_MINUTES:
            slot = base.replace(minute=minute)
            if slot > now:
                return slot
    return hour + dt.timedelta(hours=1, minutes=GAME_SLOT_MINUTES[0])

def due(last_iso, interval_min, now, slack_min=2):
    """Is a pull due? No last pull, or a stamp that does not parse, is due.

    At the normal 30-min game-line cadence, due when either the last pull is at least
    GAME_DUE_AFTER_MIN (25) minutes old, or waiting for the next :15/:45 slot would
    leave it older than GAME_STALE_MIN (45) minutes. On-time runs about 30 min apart
    still pull once. A follow-up inside 25 min does not, unless skipping it would
    cross the stale banner before the next slot.

    Every other interval keeps interval_min minus slack_min. Props (2 h / 6 h / 18 h)
    and a budget level that has stretched game lines to 60 min or slower stay on that
    rule, so a tight month does not spend on the full cadence.
    """
    if not last_iso: return True
    try: last = _utc(dt.datetime.fromisoformat(str(last_iso).replace("Z", "+00:00")))
    except ValueError: return True
    now = _utc(now)
    age = (now - last).total_seconds()
    if interval_min == GAME_STEPS[0]:
        if age >= GAME_DUE_AFTER_MIN * 60: return True
        return (next_game_slot(now) - last).total_seconds() > GAME_STALE_MIN * 60
    return age >= (interval_min - slack_min) * 60

def monthly_estimate(game_leagues=9, game_markets=3, game_runs_per_day=48, props=None, days=30.4):
    """Worst-case monthly credits. props: [(name, markets, events_per_day, pulls_per_event)]."""
    rows = [("Game lines", game_leagues * game_markets * game_runs_per_day * days)]
    for name, mk, epd, ppe in props or []: rows.append((name, mk * epd * ppe * days))
    return rows, sum(r[1] for r in rows)

def futures_gate(budget, *, cost, run_spent, remaining, floor=300, cap=250):
    """Whether this run may spend `cost` credits on outright futures.

    Futures sit behind game lines. They do not run when the level is stop or slow-games
    (game lines are already short), when the balance is unknown, when the pull would land
    below `floor`, when it would pass the per-run `cap`, or when the daily allowance does
    not still cover game lines (and, at full, props) plus this once-a-day cost.
    A cost of 0 (no active keys) is allowed whenever paid pulls are otherwise on.
    """
    level = (budget or {}).get("level")
    if level in (None, "stop", "slow-games"):
        return False, "game lines come first (futures wait while game lines are stopped or slowed)"
    if not isinstance(cost, int) or cost < 0:
        return False, "futures cost unknown"
    if cost == 0:
        return True, "no active outright keys (0 credits)"
    if not isinstance(remaining, (int, float)):
        return False, "credit balance unknown"
    if remaining - cost < floor:
        return False, f"would cross the {floor} credit floor"
    spent = run_spent if isinstance(run_spent, (int, float)) else 0
    if spent + cost > cap:
        return False, f"would pass the {cap} per-run cap"
    allowance = (budget or {}).get("allowancePerDay")
    if not isinstance(allowance, (int, float)):
        return False, "daily allowance unknown"
    need_games = (budget or {}).get("needGamesPerDay") or 0
    if level == "full":
        need = need_games + ((budget or {}).get("needPropsPerDay") or 0) + cost
        if allowance < need:
            return False, "allowance doesn't cover game lines, props, and futures"
    elif allowance < need_games + cost:
        return False, "allowance doesn't cover game lines and futures"
    return True, "ok"
