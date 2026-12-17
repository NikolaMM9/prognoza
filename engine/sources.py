"""Preuzimanje podataka: rezultati, raspored i povrede.

Izvori (svi besplatni):
  * openfootball (GitHub)          - bez kljuca, rezultati + raspored (ponekad kasni)
  * football-data.org              - besplatan kljuc FOOTBALL_DATA_KEY, sveziji rezultati
  * API-Football (api-sports.io)   - besplatan kljuc API_FOOTBALL_KEY, povrede/suspenzije
"""
from __future__ import annotations

import datetime as dt
import difflib
import os
import re
import time

import requests

from config import LEAGUES

UA = {"User-Agent": "prognoza-bot/1.0"}
OPENFOOTBALL = "https://raw.githubusercontent.com/openfootball/football.json/master/{season}/{code}.json"


def season_labels(today: dt.date) -> tuple[int, int]:
    """Pocetna godina tekuce i prethodne sezone (sezona pocinje u julu)."""
    start = today.year if today.month >= 7 else today.year - 1
    return start, start - 1


def _match(league, date, time_, home, away, hg, ag, status="") -> dict:
    return {
        "id": f"{league}-{date}-{slug(home)}-{slug(away)}",
        "league": league, "date": date, "time": time_ or "",
        "home": home, "away": away, "hg": hg, "ag": ag, "status": status,
    }


def slug(name: str) -> str:
    import unicodedata
    n = unicodedata.normalize("NFKD", clean_name(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", n.lower())


def clean_name(name: str) -> str:
    name = re.sub(r"\b(FC|AFC|CF|SC|SSC|AC|AS|FK|SV|VfB|VfL|RC|OGC|CD|UD|SD|RCD|1\.)\b", "", name)
    return re.sub(r"\s+", " ", name).strip() or name


# ---------------------------------------------------------- football-data.co.uk
CO_UK = "https://football-data.co.uk/"
_fixtures_cache: list | None = None


def _co_uk_odds(row: dict) -> dict | None:
    def f(*keys):
        for k in keys:
            try:
                v = float(row.get(k) or 0)
                if v > 1:
                    return v
            except ValueError:
                pass
        return None
    o = {"1": f("AvgH", "BbAvH", "PSH", "B365H"), "X": f("AvgD", "BbAvD", "PSD", "B365D"),
         "2": f("AvgA", "BbAvA", "PSA", "B365A"),
         "3+": f("Avg>2.5", "BbAv>2.5", "P>2.5", "B365>2.5"), "0-2": f("Avg<2.5", "BbAv<2.5", "P<2.5", "B365<2.5")}
    o = {k: v for k, v in o.items() if v}
    return o or None


def _co_uk_rows(text: str, league: str, only_div: str | None = None) -> list[dict]:
    import csv
    import io
    out = []
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        if only_div and row.get("Div") != only_div:
            continue
        if not row.get("HomeTeam") or not row.get("Date"):
            continue
        d, mth, y = row["Date"].split("/")
        y = ("20" + y) if len(y) == 2 else y
        date = f"{y}-{mth}-{d}"
        t = row.get("Time") or ""
        if t:  # UK -> Beograd (+1h)
            hh, mm = t.split(":")[:2]
            t = f"{(int(hh) + 1) % 24:02d}:{mm}"
        hg, ag = row.get("FTHG"), row.get("FTAG")
        played = hg not in (None, "") and ag not in (None, "")
        m = _match(league, date, t, row["HomeTeam"].strip(), row["AwayTeam"].strip(),
                   int(float(hg)) if played else None, int(float(ag)) if played else None)
        m["odds"] = _co_uk_odds(row)
        out.append(m)
    return out


def fetch_co_uk(league: str, season_start: int) -> list[dict]:
    div = LEAGUES[league][5]
    code = f"{season_start % 100:02d}{(season_start + 1) % 100:02d}"
    try:
        r = requests.get(f"{CO_UK}mmz4281/{code}/{div}.csv", headers=UA, timeout=30)
    except requests.RequestException:
        return []
    if r.status_code != 200 or "HomeTeam" not in r.text[:400]:
        return []
    return _co_uk_rows(r.content.decode("latin-1"), league)


def fetch_co_uk_fixtures(league: str) -> list[dict]:
    global _fixtures_cache
    if _fixtures_cache is None:
        try:
            r = requests.get(CO_UK + "fixtures.csv", headers=UA, timeout=30)
            _fixtures_cache = [r.content.decode("latin-1")] if r.status_code == 200 else [""]
        except requests.RequestException:
            _fixtures_cache = [""]
    return _co_uk_rows(_fixtures_cache[0], league, LEAGUES[league][5]) if _fixtures_cache[0] else []


# ---------------------------------------------------------------- openfootball
def fetch_openfootball(league: str, season_start: int) -> list[dict]:
    code = LEAGUES[league][2]
    if not code:
        return []
    season = f"{season_start}-{str(season_start + 1)[-2:]}"
    r = requests.get(OPENFOOTBALL.format(season=season, code=code), headers=UA, timeout=30)
    if r.status_code != 200:
        return []
    out = []
    data = r.json()
    rows = data.get("matches") or [g for rd in data.get("rounds", []) for g in rd.get("matches", [])]
    for m in rows:
        sc = m.get("score")
        ft = sc.get("ft") if isinstance(sc, dict) else sc
        if ft is None and "score1" in m:
            ft = [m.get("score1"), m.get("score2")]
        hg, ag = (ft if ft and len(ft) == 2 and None not in ft else (None, None))
        out.append(_match(league, m["date"], m.get("time"), clean_name(m["team1"]),
                          clean_name(m["team2"]), hg, ag))
    return out


# ------------------------------------------------------------ football-data.org
def fetch_football_data(league: str, season_start: int, key: str) -> list[dict]:
    code = LEAGUES[league][3]
    url = f"https://api.football-data.org/v4/competitions/{code}/matches?season={season_start}"
    for attempt in range(3):
        r = requests.get(url, headers={"X-Auth-Token": key, **UA}, timeout=30)
        if r.status_code == 429:
            time.sleep(65)
            continue
        break
    time.sleep(6.5)  # besplatni plan: 10 zahteva u minuti
    if r.status_code != 200:
        print(f"  ! football-data {code} {season_start}: HTTP {r.status_code}")
        return []
    out = []
    for m in r.json().get("matches", []):
        utc = dt.datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        local = utc + dt.timedelta(hours=1)  # CET (Beograd); leti +2, dovoljno za prikaz
        ft = m["score"]["fullTime"]
        played = m["status"] == "FINISHED"
        out.append(_match(league, local.date().isoformat(), local.strftime("%H:%M"),
                          clean_name(m["homeTeam"].get("shortName") or m["homeTeam"]["name"]),
                          clean_name(m["awayTeam"].get("shortName") or m["awayTeam"]["name"]),
                          ft["home"] if played else None, ft["away"] if played else None,
                          m["status"]))
    return out


SOURCES_USED: set = set()

ALIASES = {
    "manchesterunited": "Man United", "manchestercity": "Man City", "nottinghamforest": "Nott'm Forest",
    "wolverhamptonwanderers": "Wolves", "sheffieldwednesday": "Sheffield Weds", "sheffieldunited": "Sheffield United",
    "westbromwichalbion": "West Brom", "queensparkrangers": "QPR", "bayernmunchen": "Bayern Munich",
    "borussiamonchengladbach": "M'gladbach", "bayer04leverkusen": "Leverkusen", "eintrachtfrankfurt": "Ein Frankfurt",
    "atleticomadrid": "Ath Madrid", "athleticclub": "Ath Bilbao", "athleticbilbao": "Ath Bilbao",
    "parissaintgermain": "Paris SG", "internazionale": "Inter", "intermilano": "Inter", "acmilan": "Milan",
    "milan": "Milan", "psveindhoven": "PSV Eindhoven", "sportingcp": "Sp Lisbon", "sportingclubeportugal": "Sp Lisbon",
    "sportingbraga": "Sp Braga", "bragasc": "Sp Braga", "fcporto": "Porto", "slbenfica": "Benfica",
    "rcdespanyol": "Espanol", "espanyol": "Espanol", "realbetis": "Betis", "realsociedad": "Sociedad",
    "celtavigo": "Celta", "rayovallecano": "Vallecano", "deportivoalaves": "Alaves", "fsvmainz05": "Mainz",
    "mainz05": "Mainz", "tsg1899hoffenheim": "Hoffenheim", "1fckoln": "FC Koln", "koln": "FC Koln",
    "hamburgersv": "Hamburg", "stpauli": "St Pauli", "fcstpauli": "St Pauli", "unionberlin": "Union Berlin",
    "rbleipzig": "RB Leipzig", "olympiquemarseille": "Marseille", "olympiquelyonnais": "Lyon",
    "stadebrestois29": "Brest", "brightonhovealbion": "Brighton", "tottenhamhotspur": "Tottenham",
    "westhamunited": "West Ham", "newcastleunited": "Newcastle", "leedsunited": "Leeds",
    "ipswichtown": "Ipswich", "coventrycity": "Coventry", "hullcity": "Hull", "leicestercity": "Leicester",
    "afcbournemouth": "Bournemouth", "bournemouth": "Bournemouth", "twente65": "Twente", "azalkmaar": "AZ Alkmaar",
    "az": "AZ Alkmaar", "clubatleticodemadrid": "Ath Madrid", "deportivolacoruna": "La Coruna",
    "internazionalemilano": "Inter", "staderennais1901": "Rennes", "nec": "Nijmegen",
    "sportingclubedebraga": "Sp Braga", "espanyoldebarcelona": "Espanol", "sportingclubedeportugal": "Sp Lisbon", "espanyolbarcelona": "Espanol", "rcdespanyolbarcelona": "Espanol", "sbvexcelsior": "Excelsior", "spartarotterdam": "Sparta Rotterdam",
}


def map_names(names: set, targets: set) -> dict:
    """Povezi imena timova iz openfootball sa imenima iz football-data.co.uk."""
    out, tl = {}, {slug(t): t for t in targets}
    for n in names:
        s_ = slug(n)
        if ALIASES.get(s_) in targets:
            out[n] = ALIASES[s_]; continue
        if s_ in tl:
            out[n] = tl[s_]; continue
        cand = [t for k, t in tl.items() if k and (k in s_ or s_ in k)]
        if len(cand) == 1:
            out[n] = cand[0]; continue
        hit = difflib.get_close_matches(s_, list(tl), n=1, cutoff=0.6)
        if hit:
            out[n] = tl[hit[0]]
    return out



def load_matches(today: dt.date, leagues=None, seasons=None) -> list[dict]:
    key = os.environ.get("FOOTBALL_DATA_KEY", "").strip()
    cur, prev = seasons or season_labels(today)
    allm = []
    for lg in leagues or LEAGUES:
        got, src = [], ""
        if key and LEAGUES[lg][3]:
            got, src = fetch_football_data(lg, prev, key) + fetch_football_data(lg, cur, key), "football-data.org"
        if not got and LEAGUES[lg][5]:
            got = fetch_co_uk(lg, prev) + fetch_co_uk(lg, cur)
            if got:
                src = "football-data.co.uk"
                # buduce utakmice + prosecne kvote trzista
                odds = {m["id"]: m for m in fetch_co_uk_fixtures(lg)}
                have = {m["id"] for m in got}
                got += [m for i, m in odds.items() if i not in have]
                # raspored ostatka sezone iz openfootball, sa preslikanim imenima timova
                sched = [m for m in fetch_openfootball(lg, cur) if m["hg"] is None]
                teams = {m["home"] for m in got} | {m["away"] for m in got}
                nm = map_names({m["home"] for m in sched} | {m["away"] for m in sched}, teams)
                pairs = {(m["home"], m["away"]) for m in got if m["date"] >= f"{cur}-07-01"}
                for m in sched:
                    h, a = nm.get(m["home"]), nm.get(m["away"])
                    if h and a and (h, a) not in pairs:
                        got.append(_match(lg, m["date"], m["time"], h, a, None, None))
                        pairs.add((h, a))
        elif got and LEAGUES[lg][5]:
            odds = {m["id"]: m["odds"] for m in fetch_co_uk_fixtures(lg)}
            for m in got:
                m["odds"] = odds.get(m["id"])
        if not got:
            got, src = fetch_openfootball(lg, prev) + fetch_openfootball(lg, cur), "openfootball"
        print(f"  {lg}: {len(got)} utakmica ({src})")
        SOURCES_USED.add(src) if got else None
        allm += got
    # ukloni duplikate
    seen, uniq = set(), []
    for m in allm:
        if m["id"] not in seen:
            seen.add(m["id"])
            uniq.append(m)
    return uniq


# ------------------------------------------------------------------ API-Football
def fetch_injuries(fixtures: list[dict], today: dt.date) -> dict:
    """Vraca {match_id: {"home": [...], "away": [...]}}. Prazno ako nema kljuca."""
    key = os.environ.get("API_FOOTBALL_KEY", "").strip()
    if not key or not fixtures:
        return {}
    cur, _ = season_labels(today)
    result = {}
    for lg in sorted({f["league"] for f in fixtures}):
        lid = LEAGUES[lg][4]
        for day in sorted({f["date"] for f in fixtures if f["league"] == lg}):
            try:
                r = requests.get("https://v3.football.api-sports.io/injuries",
                                 params={"league": lid, "season": cur, "date": day},
                                 headers={"x-apisports-key": key, **UA}, timeout=30)
                rows = r.json().get("response", []) if r.status_code == 200 else []
            except Exception as e:  # mreza / limit
                print("  ! povrede:", e)
                rows = []
            by_team: dict[str, list] = {}
            for row in rows:
                t = clean_name(row["team"]["name"])
                by_team.setdefault(t, []).append({
                    "name": row["player"]["name"],
                    "type": row["player"].get("type") or "",
                    "reason": row["player"].get("reason") or "",
                })
            names = list(by_team)
            for f in fixtures:
                if f["league"] != lg or f["date"] != day:
                    continue
                entry = {}
                for side in ("home", "away"):
                    hit = difflib.get_close_matches(f[side], names, n=1, cutoff=0.55)
                    entry[side] = by_team.get(hit[0], []) if hit else []
                result[f["id"]] = entry
    return result
