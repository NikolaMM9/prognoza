"""Dnevno pokretanje: preuzmi podatke, napravi prognoze, azuriraj statistiku.

  python engine/run.py                 # prognoze za danas + narednih 7 dana
  python engine/run.py --backtest      # proveri model na prosloj sezoni (statistika)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from collections import defaultdict
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))

from config import BOOKMAKERS, DAYS_AHEAD, INJURY_CAP, INJURY_PENALTY, LEAGUES  # noqa: E402
from markets import MARKET_NAMES, TIP_MARKETS, best_tip, compute, evaluate  # noqa: E402
from model import LeagueModel  # noqa: E402
from sources import SOURCES_USED, fetch_injuries, load_matches, season_labels  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "..", "docs", "data")


def jload(name, default):
    path = os.path.join(DATA, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def jsave(name, obj):
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------ pomocno
def form_and_table(played: list[dict], season_start: dt.date):
    """Forma (poslednjih 5) i tabela tekuce sezone po ligi."""
    form = defaultdict(list)
    table = defaultdict(lambda: defaultdict(lambda: {"P": 0, "W": 0, "D": 0, "L": 0, "GF": 0, "GA": 0, "Pts": 0}))
    for m in sorted(played, key=lambda x: x["date"]):
        h, a, hg, ag = m["home"], m["away"], m["hg"], m["ag"]
        rh = "W" if hg > ag else "D" if hg == ag else "L"
        ra = {"W": "L", "D": "D", "L": "W"}[rh]
        form[h].append({"r": rh, "s": f"{hg}:{ag}", "o": a, "d": m["date"], "h": 1})
        form[a].append({"r": ra, "s": f"{ag}:{hg}", "o": h, "d": m["date"], "h": 0})
        if dt.date.fromisoformat(m["date"]) >= season_start:
            for t, gf, ga, r in ((h, hg, ag, rh), (a, ag, hg, ra)):
                row = table[m["league"]][t]
                row["P"] += 1; row["GF"] += gf; row["GA"] += ga
                row[r] += 1; row["Pts"] += {"W": 3, "D": 1, "L": 0}[r]
    tables = {}
    for lg, rows in table.items():
        ordered = sorted(rows.items(), key=lambda kv: (-kv[1]["Pts"], -(kv[1]["GF"] - kv[1]["GA"]), -kv[1]["GF"]))
        tables[lg] = [{"team": t, **r} for t, r in ordered]
    return form, tables


def h2h(played, home, away, k=5):
    games = [m for m in played if {m["home"], m["away"]} == {home, away}]
    games.sort(key=lambda m: m["date"], reverse=True)
    return [{"d": m["date"], "h": m["home"], "a": m["away"], "s": f"{m['hg']}:{m['ag']}"} for m in games[:k]]


def build_tickets(preds: list[dict]) -> dict:
    """Tiket dana: 'Siguran' (visoka verovatnoca) i 'Isplativ' (veca kvota, i dalje razuman)."""
    if not preds:
        return {}
    by_day = defaultdict(list)
    for p in preds:
        by_day[p["date"]].append(p)
    day = next((d for d in sorted(by_day) if len(by_day[d]) >= 3), sorted(by_day)[0])
    games = by_day[day]

    def pick(g, lo, hi):
        c = [(g["p"][k], k) for k in TIP_MARKETS if lo <= g["p"][k] <= hi]
        return max(c) if c else None

    safe = []
    for g in games:
        c = pick(g, 0.58, 0.80)
        if c:
            safe.append({"id": g["id"], "m": c[1], "p": c[0]})
    safe.sort(key=lambda x: -x["p"])
    chosen, odds = [], 1.0
    for s in safe:
        if len(chosen) >= 5 or (odds >= 3.2 and len(chosen) >= 3):
            break
        chosen.append(s); odds *= 1 / s["p"]

    # najisplatljiviji: ako imamo trzisne kvote, biramo parove sa najvecom ocekivanom vrednoscu
    value = []
    for g in games:
        best = None
        for k, o in (g.get("odds") or {}).items():
            p_ = g["p"].get(k, 0)
            ev = p_ * o - 1
            if p_ >= 0.40 and ev > 0.03 and (not best or ev > best["ev"]):
                best = {"id": g["id"], "m": k, "p": p_, "odds": o, "ev": round(ev, 3)}
        if best:
            value.append(best)
    if len(value) >= 2:
        value.sort(key=lambda x: -x["ev"])
        value = value[:4]
    else:
        value = []
        for g in games:
            c = pick(g, 0.42, 0.62)
            if c:
                value.append({"id": g["id"], "m": c[1], "p": c[0]})
        value.sort(key=lambda x: -x["p"])
        value = value[:5]

    def pack(picks, kind):
        if not picks:
            return None
        prob, fair, mkt = 1.0, 1.0, 1.0
        for x in picks:
            x["fair"] = round(1 / x["p"], 2)
            prob *= x["p"]; fair *= 1 / x["p"]
            mkt *= x.get("odds") or (1 / x["p"])
        return {"type": kind, "date": day, "picks": picks, "prob": round(prob, 4), "fair": round(fair, 2),
                "market": round(mkt, 2) if any("odds" in x for x in picks) else None}

    return {k: v for k, v in (("safe", pack(chosen, "safe")), ("value", pack(value, "value"))) if v}


def resolve_stats(history: dict) -> dict:
    keys = ["1X2", "exact", "gg", "ou", "tip"]
    agg = {k: [0, 0] for k in keys}
    per_league = defaultdict(lambda: [0, 0])
    days = defaultdict(lambda: [0, 0])
    for r in history["matches"].values():
        if not r.get("res"):
            continue
        for k in keys:
            agg[k][1] += 1
            agg[k][0] += int(bool(r["hit"][k]))
        per_league[r["league"]][1] += 1
        per_league[r["league"]][0] += int(r["hit"]["1X2"])
        days[r["date"]][1] += 1
        days[r["date"]][0] += int(r["hit"]["1X2"])
    tk = {"safe": [0, 0], "value": [0, 0]}
    for t in history["tickets"]:
        if t.get("status") in ("won", "lost"):
            tk[t["type"]][1] += 1
            tk[t["type"]][0] += t["status"] == "won"
    trend = [{"d": d, "h": v[0], "n": v[1]} for d, v in sorted(days.items())][-30:]
    return {"overall": agg, "leagues": dict(per_league), "tickets": tk, "trend": trend}


# ------------------------------------------------------------------ dnevni rad
def daily(today: dt.date):
    print("Datum:", today)
    matches = load_matches(today)
    played = [m for m in matches if m["hg"] is not None and m["date"] < today.isoformat()]
    end = today + dt.timedelta(days=DAYS_AHEAD)
    upcoming = [m for m in matches if m["hg"] is None and today.isoformat() <= m["date"] <= end.isoformat()]
    upcoming.sort(key=lambda m: (m["date"], m["time"], m["league"]))
    cur, _ = season_labels(today)
    form, tables = form_and_table(played, dt.date(cur, 7, 1))
    injuries = fetch_injuries(upcoming, today)

    models = {}
    for lg in LEAGUES:
        lp = [m for m in played if m["league"] == lg]
        if len(lp) >= 30:
            models[lg] = LeagueModel(lp, today)

    preds = []
    for f in upcoming:
        mdl = models.get(f["league"])
        if not mdl:
            continue
        lh, la = mdl.expected_goals(f["home"], f["away"])
        inj = injuries.get(f["id"], {"home": [], "away": []})
        nh, na = len(inj.get("home", [])), len(inj.get("away", []))
        lh *= (1 - min(INJURY_CAP, INJURY_PENALTY * nh)) * (1 + min(INJURY_CAP, INJURY_PENALTY * na) / 2)
        la *= (1 - min(INJURY_CAP, INJURY_PENALTY * na)) * (1 + min(INJURY_CAP, INJURY_PENALTY * nh) / 2)
        mk = compute(lh, la)
        tab = {r["team"]: i + 1 for i, r in enumerate(tables.get(f["league"], []))}
        lp = [m for m in played if m["league"] == f["league"]]
        preds.append({
            **{k: f[k] for k in ("id", "league", "date", "time", "home", "away")},
            **mk, "tip": best_tip(mk["p"]),
            "rating": [mdl.rating(f["home"]), mdl.rating(f["away"])],
            "pos": [tab.get(f["home"]), tab.get(f["away"])],
            "form": [form[f["home"]][-5:], form[f["away"]][-5:]],
            "h2h": h2h(lp, f["home"], f["away"]),
            "inj": inj if (nh or na) else None,
            "odds": f.get("odds"),
        })

    tickets = build_tickets(preds)

    # ---- istorija i pogodci
    history = jload("history.json", {"matches": {}, "tickets": []})
    results = {m["id"]: (m["hg"], m["ag"]) for m in matches if m["hg"] is not None}
    for p in preds:  # najnovija prognoza pre utakmice zamenjuje staru
        old = history["matches"].get(p["id"])
        if old and old.get("res"):
            continue
        history["matches"][p["id"]] = {
            "league": p["league"], "date": p["date"], "home": p["home"], "away": p["away"],
            "fav": p["fav"], "exact": p["exact"], "tip": p["tip"]["m"], "tp": p["tip"]["p"],
            "gg": "GG" if p["p"]["GG"] >= 0.5 else "NG", "ou": "3+" if p["p"]["3+"] >= 0.5 else "0-2",
            "p": [p["p"]["1"], p["p"]["X"], p["p"]["2"]], "res": None,
        }
    for mid, r in history["matches"].items():
        if not r.get("res") and mid in results:
            hg, ag = results[mid]
            r["res"] = [hg, ag]
            r["hit"] = {"1X2": evaluate(r["fav"], hg, ag), "exact": r["exact"] == f"{hg}:{ag}",
                        "gg": evaluate(r["gg"], hg, ag), "ou": evaluate(r["ou"], hg, ag),
                        "tip": evaluate(r["tip"], hg, ag)}
    known = {(t["date"], t["type"]) for t in history["tickets"]}
    for t in tickets.values():
        if (t["date"], t["type"]) not in known and t["date"] == today.isoformat():
            history["tickets"].append(json.loads(json.dumps(t)) | {"status": "pending"})
    for t in history["tickets"]:
        if t["status"] != "pending":
            continue
        outs = []
        for x in t["picks"]:
            if x["id"] in results:
                x["ok"] = evaluate(x["m"], *results[x["id"]])
                outs.append(x["ok"])
            else:
                outs.append(None)
        if False in outs:
            t["status"] = "lost"
        elif all(o is True for o in outs):
            t["status"] = "won"
    # cuvaj samo poslednjih 400 dana
    cutoff = (today - dt.timedelta(days=400)).isoformat()
    history["matches"] = {k: v for k, v in history["matches"].items() if v["date"] >= cutoff}
    history["tickets"] = [t for t in history["tickets"] if t["date"] >= cutoff]
    jsave("history.json", history)

    recent = sorted((dict(id=k, **v) for k, v in history["matches"].items() if v.get("res")),
                    key=lambda r: r["date"], reverse=True)[:80]
    jsave("predictions.json", {
        "generated": dt.datetime.now(ZoneInfo("Europe/Belgrade")).isoformat(timespec="minutes"),
        "today": today.isoformat(),
        "source": ", ".join(sorted(SOURCES_USED)),
        "injuries_enabled": bool(os.environ.get("API_FOOTBALL_KEY")),
        "leagues": {k: {"name": v[0], "flag": v[1]} for k, v in LEAGUES.items()},
        "markets": {k: v[0] for k, v in MARKET_NAMES.items()},
        "groups": {k: v[1] for k, v in MARKET_NAMES.items()},
        "bookmakers": BOOKMAKERS,
        "matches": preds, "tickets": tickets,
        "tables": {k: v[:20] for k, v in tables.items()},
        "stats": resolve_stats(history),
        "recent": recent,
        "ticket_history": sorted(history["tickets"], key=lambda t: t["date"], reverse=True)[:40],
    })
    print(f"Gotovo: {len(preds)} prognoza, tiketi: {list(tickets)}")


# ------------------------------------------------------------------ backtest
def backtest(today: dt.date):
    """Simulira prognoze za proslu sezonu nedelju po nedelju (samo raniji podaci)."""
    _, prev = season_labels(today)
    matches = load_matches(today, seasons=(prev, prev - 1))
    start = dt.date(prev, 8, 1)
    end = dt.date(prev + 1, 6, 30)
    played_all = [m for m in matches if m["hg"] is not None]
    hist = {"matches": {}, "tickets": []}
    week = start
    calib = defaultdict(lambda: [0, 0])
    all_preds = []
    vb = [0, 0, 0.0]  # opklade, dobitne, povrat
    while week <= end:
        nxt = week + dt.timedelta(days=7)
        for lg in LEAGUES:
            train = [m for m in played_all if m["league"] == lg and m["date"] < week.isoformat()]
            test = [m for m in played_all if m["league"] == lg and week.isoformat() <= m["date"] < nxt.isoformat()]
            if len(train) < 30 or not test:
                continue
            mdl = LeagueModel(train, week)
            for m in test:
                mk = compute(*mdl.expected_goals(m["home"], m["away"]))
                tip = best_tip(mk["p"])
                hg, ag = m["hg"], m["ag"]
                gg = "GG" if mk["p"]["GG"] >= 0.5 else "NG"
                ou = "3+" if mk["p"]["3+"] >= 0.5 else "0-2"
                hist["matches"][m["id"]] = {
                    "league": lg, "date": m["date"], "res": [hg, ag],
                    "hit": {"1X2": evaluate(mk["fav"], hg, ag), "exact": mk["exact"] == f"{hg}:{ag}",
                            "gg": evaluate(gg, hg, ag), "ou": evaluate(ou, hg, ag),
                            "tip": evaluate(tip["m"], hg, ag)},
                }
                best = None
                for k, o in (m.get("odds") or {}).items():
                    ev = mk["p"].get(k, 0) * o - 1
                    if mk["p"].get(k, 0) >= 0.40 and ev > 0.03 and (not best or ev > best[0]):
                        best = (ev, k, o)
                if best:
                    vb[0] += 1
                    if evaluate(best[1], hg, ag):
                        vb[1] += 1; vb[2] += best[2]
                b = min(9, int(mk["p"][mk["fav"]] * 10))
                calib[b][1] += 1
                calib[b][0] += int(evaluate(mk["fav"], hg, ag))
                all_preds.append({"id": m["id"], "date": m["date"], "p": mk["p"], "res": (hg, ag)})
        week = nxt
    # simulacija dnevnih tiketa preko svih liga
    by_day = defaultdict(list)
    for p in all_preds:
        by_day[p["date"]].append(p)
    res = {p["id"]: p["res"] for p in all_preds}
    for d, games in sorted(by_day.items()):
        if len(games) < 3:
            continue
        for t in build_tickets(games).values():
            ok = all(evaluate(x["m"], *res[x["id"]]) for x in t["picks"])
            hist["tickets"].append({"type": t["type"], "status": "won" if ok else "lost", "fair": t["fair"]})
    st = resolve_stats(hist)
    jsave("backtest.json", {
        "season": f"{prev}/{str(prev + 1)[-2:]}",
        "n": sum(1 for _ in hist["matches"]),
        "overall": st["overall"], "leagues": st["leagues"], "tickets": st["tickets"],
        "calibration": {str(k): v for k, v in sorted(calib.items())},
        "value_bets": {"n": vb[0], "won": vb[1], "roi": round((vb[2] - vb[0]) / vb[0], 4) if vb[0] else None},
    })
    print("Tiketi:", st["tickets"], "Value:", vb)
    print("Backtest:", {k: f"{v[0]}/{v[1]} = {v[0] / max(1, v[1]):.1%}" for k, v in st["overall"].items()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="YYYY-MM-DD (podrazumevano danas, Beograd)")
    ap.add_argument("--backtest", action="store_true")
    a = ap.parse_args()
    d = dt.date.fromisoformat(a.date) if a.date else dt.datetime.now(ZoneInfo("Europe/Belgrade")).date()
    backtest(d) if a.backtest else daily(d)
