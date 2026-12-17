# Prognoza – automatske prognoze fudbalskih utakmica

Statički sajt (GitHub Pages) + Python skripta koju GitHub Actions pokreće dva puta dnevno.
**Ne koristi Claude** – sve radi besplatni statistički model, pa ne troši tokene.

## Šta prikazuje
- Šanse 1 / X / 2, predviđen tačan rezultat, očekivani golovi (xG)
- Klik na utakmicu: GG/NG, 3+, 2+, 4+, dupla šansa, timovi daju gol, poluvremena, kombinacije (GG&3+, 1&3+…),
  matrica tačnih rezultata, raspodela golova, forma, međusobni dueli, povrede, fer kvota i kalkulator isplativosti
- **Tiket dana**: „Siguran“ (≈ kvota 3) i „Najisplatljiviji“ (parovi gde je tržišna kvota veća od fer kvote modela);
  unos kvota sa Mozzart / Meridian / MaxBet / Soccerbet / Admiral / BalkanBet, ulog i dobitak sa porezom
- **Pogodci**: koliko model pogađa (uživo + test na prošloj sezoni), po ligama, po danima, kalibracija, istorija tiketa
- Tabele liga

## Izvori podataka (besplatni)
| Izvor | Ključ | Za šta |
|---|---|---|
| football-data.co.uk | ne treba | rezultati 13 liga, prosečne kvote tržišta |
| openfootball (GitHub) | ne treba | raspored ostatka sezone, rezervni izvor |
| football-data.org | `FOOTBALL_DATA_KEY` (besplatan) | opcioni brži rezultati/raspored |
| API-Football | `API_FOOTBALL_KEY` (besplatno 100 zahteva/dan) | povrede i suspenzije |

Srpske kladionice nemaju javni API, pa se njihove kvote ne preuzimaju automatski – upisuju se na sajtu
(čuvaju se u pregledaču) i sajt odmah računa isplativost.

## Pokretanje
1. Napravi GitHub repozitorijum i postavi ove fajlove.
2. Settings → Pages → Source: *Deploy from branch*, folder `/docs`.
3. (Opciono) Settings → Secrets → Actions: dodaj `API_FOOTBALL_KEY` (povrede) i/ili `FOOTBALL_DATA_KEY`.
4. Actions → „Dnevne prognoze“ → *Run workflow*. Posle toga se sve osvežava samo.

Lokalno: `pip install -r requirements.txt && python engine/run.py && python -m http.server -d docs`

## Model
Dixon-Coles / Poisson: jačina napada i odbrane svakog tima iz tekuće i prošle sezone, novije utakmice nose veću težinu,
prednost domaćeg terena, korekcija za povrede. Sve igre se računaju iz iste matrice rezultata.

**Realno očekivanje:** na sezoni 2025/26 (4447 utakmica, 13 liga) model pogađa ishod 1X2 u ~50% utakmica,
preporučen tip u ~74%, tačan rezultat u ~11%. Pojedinačne „value“ opklade po prosečnim tržišnim kvotama
dale su povrat od oko −12% – model sam ne pobeđuje kladionice. Igraj odgovorno, 18+.
