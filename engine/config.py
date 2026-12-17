"""Podesavanja modela i lista liga."""

# kod lige -> (naziv, zastava, openfootball, football-data.org, API-Football id, football-data.co.uk)
LEAGUES = {
    "PL":  ("Premier liga", "🏴", "en.1", "PL", 39, "E0"),
    "BL":  ("Bundesliga", "🇩🇪", "de.1", "BL1", 78, "D1"),
    "LL":  ("La Liga", "🇪🇸", "es.1", "PD", 140, "SP1"),
    "SA":  ("Serie A", "🇮🇹", "it.1", "SA", 135, "I1"),
    "L1":  ("Ligue 1", "🇫🇷", "fr.1", "FL1", 61, "F1"),
    "ERE": ("Eredivisie", "🇳🇱", "nl.1", "DED", 88, "N1"),
    "POR": ("Primeira Liga", "🇵🇹", "pt.1", "PPL", 94, "P1"),
    "CH":  ("Championship", "🏴", "en.2", "ELC", 40, "E1"),
    "BL2": ("2. Bundesliga", "🇩🇪", "de.2", None, 79, "D2"),
    "SA2": ("Serie B", "🇮🇹", "it.2", None, 136, "I2"),
    "BEL": ("Jupiler liga", "🇧🇪", None, None, 144, "B1"),
    "TUR": ("Süper Lig", "🇹🇷", None, None, 203, "T1"),
    "GRE": ("Super liga Grčke", "🇬🇷", None, None, 197, "G1"),
}

# Velike srpske kladionice (za poredjenje kvota)
BOOKMAKERS = ["Mozzart", "Meridian", "MaxBet", "Soccerbet", "Admiral", "BalkanBet"]

XI = 0.0019            # vremensko opadanje tezine utakmica (po danu)
RHO = -0.08            # Dixon-Coles korekcija za niske rezultate
PRIOR_WEIGHT = 3.0     # "lazne" prosecne utakmice za stabilizaciju novih timova
MAX_GOALS = 10
DAYS_AHEAD = 7         # koliko dana unapred se prave prognoze
INJURY_PENALTY = 0.025 # smanjenje napada po povredjenom/suspendovanom igracu
INJURY_CAP = 0.15
