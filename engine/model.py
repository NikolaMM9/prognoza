"""Dixon-Coles / Poisson model jacine timova sa vremenskim opadanjem tezine."""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from config import MAX_GOALS, PRIOR_WEIGHT, RHO, XI


class LeagueModel:
    def __init__(self, played: list[dict], ref_date: dt.date):
        self.ref = ref_date
        self.fit(played)

    def fit(self, played: list[dict]):
        teams = sorted({m["home"] for m in played} | {m["away"] for m in played})
        self.teams = teams
        idx = {t: i for i, t in enumerate(teams)}
        n = len(teams)
        H = np.array([idx[m["home"]] for m in played])
        A = np.array([idx[m["away"]] for m in played])
        hg = np.array([m["hg"] for m in played], float)
        ag = np.array([m["ag"] for m in played], float)
        age = np.array([(self.ref - dt.date.fromisoformat(m["date"])).days for m in played], float)
        w = np.exp(-XI * np.clip(age, 0, None))

        self.avg_home = max((w * hg).sum() / w.sum(), 0.5)
        self.avg_away = max((w * ag).sum() / w.sum(), 0.4)
        att = np.ones(n)
        dfn = np.ones(n)
        home_adv = self.avg_home / self.avg_away
        base = self.avg_away
        # iterativno (Maher / IPF) resavanje, sa prior-om ka proseku lige
        for _ in range(60):
            lam_h = base * home_adv * att[H] * dfn[A]
            lam_a = base * att[A] * dfn[H]
            # napad
            num = np.bincount(H, w * hg, n) + np.bincount(A, w * ag, n) + PRIOR_WEIGHT * base * 1.2
            den = (np.bincount(H, w * lam_h / att[H], n) + np.bincount(A, w * lam_a / att[A], n)
                   + PRIOR_WEIGHT * base * 1.2)
            att = num / den
            lam_h = base * home_adv * att[H] * dfn[A]
            lam_a = base * att[A] * dfn[H]
            # odbrana
            num = np.bincount(A, w * hg, n) + np.bincount(H, w * ag, n) + PRIOR_WEIGHT * base * 1.2
            den = (np.bincount(A, w * lam_h / dfn[A], n) + np.bincount(H, w * lam_a / dfn[H], n)
                   + PRIOR_WEIGHT * base * 1.2)
            dfn = num / den
            att /= np.exp(np.log(att).mean())
            dfn /= np.exp(np.log(dfn).mean())
            lam_h = base * home_adv * att[H] * dfn[A]
            lam_a = base * att[A] * dfn[H]
            home_adv = (w * hg).sum() / (w * lam_h / home_adv).sum()
            base = ((w * hg).sum() + (w * ag).sum()) / ((w * lam_h / base).sum() + (w * lam_a / base).sum())
        self.att = dict(zip(teams, att))
        self.dfn = dict(zip(teams, dfn))
        self.home_adv = home_adv
        self.base = base

    def rating(self, team: str) -> float:
        """Jednostavan rejting 0-100 za prikaz."""
        a = self.att.get(team, 0.85)
        d = self.dfn.get(team, 1.15)
        return round(max(0, min(100, 50 + 40 * math.log(a / d))), 1)

    def expected_goals(self, home: str, away: str) -> tuple[float, float]:
        ah = self.att.get(home, 0.85)   # novajlije: malo ispod proseka
        dh = self.dfn.get(home, 1.15)
        aa = self.att.get(away, 0.85)
        da = self.dfn.get(away, 1.15)
        return self.base * self.home_adv * ah * da, self.base * aa * dh


def score_matrix(lh: float, la: float) -> np.ndarray:
    g = np.arange(MAX_GOALS + 1)
    ph = np.exp(-lh) * lh ** g / np.array([math.factorial(int(k)) for k in g])
    pa = np.exp(-la) * la ** g / np.array([math.factorial(int(k)) for k in g])
    M = np.outer(ph, pa)
    # Dixon-Coles korekcija
    M[0, 0] *= 1 - lh * la * RHO
    M[0, 1] *= 1 + lh * RHO
    M[1, 0] *= 1 + la * RHO
    M[1, 1] *= 1 - RHO
    return M / M.sum()
