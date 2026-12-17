"""Izracunavanje igara (1X2, GG/NG, 3+, tacan rezultat...) iz matrice rezultata."""
from __future__ import annotations

import itertools

import numpy as np

from model import score_matrix

# kod -> (naziv, grupa)
MARKET_NAMES = {
    "1": ("Pobeda domaćina", "Konačan ishod"), "X": ("Nerešeno", "Konačan ishod"),
    "2": ("Pobeda gosta", "Konačan ishod"),
    "1X": ("Domaćin ili nerešeno", "Dupla šansa"), "X2": ("Gost ili nerešeno", "Dupla šansa"),
    "12": ("Bez nerešenog", "Dupla šansa"),
    "GG": ("Oba tima daju gol", "Golovi"), "NG": ("Bar jedan tim ne daje gol", "Golovi"),
    "0-2": ("Ukupno 0-2 gola", "Ukupno golova"), "3+": ("Ukupno 3+ gola", "Ukupno golova"),
    "2+": ("Ukupno 2+ gola", "Ukupno golova"), "0-1": ("Ukupno 0-1 gol", "Ukupno golova"),
    "4+": ("Ukupno 4+ gola", "Ukupno golova"), "2-3": ("Ukupno 2-3 gola", "Ukupno golova"),
    "D1+": ("Domaćin daje gol", "Timovi"), "G1+": ("Gost daje gol", "Timovi"),
    "D2+": ("Domaćin daje 2+", "Timovi"), "G2+": ("Gost daje 2+", "Timovi"),
    "I1+": ("I poluvreme 1+ gol", "Poluvreme"), "I0": ("I poluvreme 0 golova", "Poluvreme"),
    "II1+": ("II poluvreme 1+ gol", "Poluvreme"),
    "GG3+": ("GG i 3+", "Kombinacije"), "1&3+": ("1 i 3+", "Kombinacije"),
    "2&3+": ("2 i 3+", "Kombinacije"), "1&GG": ("1 i GG", "Kombinacije"),
    "1X&0-2": ("1X i 0-2", "Kombinacije"), "X2&0-2": ("X2 i 0-2", "Kombinacije"),
}

# igre koje ulaze u izbor "preporucenog tipa" i tiketa
TIP_MARKETS = ["1", "X", "2", "1X", "X2", "GG", "NG", "3+", "0-2", "2+", "D1+", "G1+", "4+"]


def compute(lh: float, la: float) -> dict:
    M = score_matrix(lh, la)
    n = M.shape[0]
    i, j = np.indices(M.shape)
    tot = i + j
    p = {}
    p["1"] = M[i > j].sum(); p["X"] = M[i == j].sum(); p["2"] = M[i < j].sum()
    p["1X"] = p["1"] + p["X"]; p["X2"] = p["X"] + p["2"]; p["12"] = p["1"] + p["2"]
    gg = (i > 0) & (j > 0)
    p["GG"] = M[gg].sum(); p["NG"] = 1 - p["GG"]
    for k in (2, 3, 4):
        p[f"{k}+"] = M[tot >= k].sum()
    p["0-2"] = 1 - p["3+"]; p["0-1"] = 1 - p["2+"]; p["2-3"] = M[(tot >= 2) & (tot <= 3)].sum()
    p["D1+"] = M[i > 0].sum(); p["G1+"] = M[j > 0].sum()
    p["D2+"] = M[i > 1].sum(); p["G2+"] = M[j > 1].sum()
    # poluvremena: ~45% golova pada u prvom poluvremenu
    h1 = (lh + la) * 0.45
    p["I1+"] = 1 - np.exp(-h1); p["I0"] = np.exp(-h1)
    p["II1+"] = 1 - np.exp(-(lh + la) * 0.55)
    p["GG3+"] = M[gg & (tot >= 3)].sum()
    p["1&3+"] = M[(i > j) & (tot >= 3)].sum(); p["2&3+"] = M[(i < j) & (tot >= 3)].sum()
    p["1&GG"] = M[(i > j) & gg].sum()
    p["1X&0-2"] = M[(i >= j) & (tot <= 2)].sum(); p["X2&0-2"] = M[(i <= j) & (tot <= 2)].sum()
    p = {k: round(float(v), 4) for k, v in p.items()}

    scores = sorted(((float(M[a, b]), f"{a}:{b}") for a, b in itertools.product(range(7), range(7))),
                    reverse=True)
    top = [{"s": s, "p": round(pr, 4)} for pr, s in scores[:6]]
    # tacan rezultat uskladjen sa najverovatnijim ishodom
    fav = max(("1", "X", "2"), key=lambda k: p[k])
    cond = {"1": lambda a, b: a > b, "X": lambda a, b: a == b, "2": lambda a, b: a < b}[fav]
    exact = next(s for pr, s in scores if cond(*map(int, s.split(":"))))
    dist_total = [round(float(M[tot == k].sum()), 4) for k in range(7)]
    return {"p": p, "top_scores": top, "exact": exact, "fav": fav,
            "xg": [round(lh, 2), round(la, 2)], "total_dist": dist_total}


def best_tip(p: dict) -> dict:
    """Najjaci tip: najveca verovatnoca uz minimalnu kvotu ~1.30."""
    cands = [(p[k], k) for k in TIP_MARKETS if 0.0 < p[k] <= 0.78]
    pr, k = max(cands)
    return {"m": k, "p": pr, "fair": round(1 / pr, 2)}


def evaluate(code: str, hg: int, ag: int) -> bool:
    t = hg + ag
    return {
        "1": hg > ag, "X": hg == ag, "2": hg < ag, "1X": hg >= ag, "X2": hg <= ag, "12": hg != ag,
        "GG": hg > 0 and ag > 0, "NG": hg == 0 or ag == 0,
        "2+": t >= 2, "3+": t >= 3, "4+": t >= 4, "0-2": t <= 2, "0-1": t <= 1, "2-3": 2 <= t <= 3,
        "D1+": hg > 0, "G1+": ag > 0, "D2+": hg > 1, "G2+": ag > 1,
        "GG3+": hg > 0 and ag > 0 and t >= 3, "1&3+": hg > ag and t >= 3, "2&3+": hg < ag and t >= 3,
        "1&GG": hg > ag and ag > 0, "1X&0-2": hg >= ag and t <= 2, "X2&0-2": hg <= ag and t <= 2,
    }.get(code)  # poluvremena se ne mogu proveriti bez HT rezultata -> None
