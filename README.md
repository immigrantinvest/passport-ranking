<p align="center">
  <img src="assets/social-preview.png" alt="Passport Ranking by Immigrant Invest: open dataset of 193 passports" width="100%">
</p>

# Passport Ranking by Immigrant Invest: open passport index dataset

[![License: CC BY 4.0](https://img.shields.io/badge/license-CC%20BY%204.0-lightgrey.svg)](LICENSE)
[![Methodology v2.0](https://img.shields.io/badge/methodology-v2.0-blue.svg)](https://immigrantinvest.com/passport-index/methodology/)
[![Editions 2024-2026](https://img.shields.io/badge/editions-2024%E2%80%932026-green.svg)](#files)
[![Frictionless Data](https://img.shields.io/badge/data%20package-frictionless-orange.svg)](datapackage.json)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24782079.svg)](https://doi.org/10.5281/zenodo.24782079)

The **[Passport Ranking by Immigrant Invest](https://immigrantinvest.com/passport-index/)** is a passport index that ranks the ordinary passports of **193 countries**. Most passport rankings count visa-free destinations and stop there. This one also weighs what citizenship gives you once you are not travelling: how well your assets are protected, whether the country works as a Plan B in a crisis, and the quality of life at home.

This repository holds the full dataset behind the ranking: every input value with its year and source, the intermediate component scores, the four sub-index scores, the composite Passport Index score, ranks and year-on-year rank changes. The files are plain CSV and JSON. You can open them in a spreadsheet or load them in any language, and our code is not needed to use them.

- **Ranking:** [immigrantinvest.com/passport-index](https://immigrantinvest.com/passport-index/)
- **Methodology:** [immigrantinvest.com/passport-index/methodology](https://immigrantinvest.com/passport-index/methodology/)
- **Editions:** 2026 (current), 2025 and 2024, all on methodology v2.0
- **Licence:** [CC BY 4.0](LICENSE). Free to use, share and adapt, including commercially, with attribution

## Passport Index 2026: top 10

| Rank | Passport | Passport Index | Travel Freedom | Asset Protection | Plan B | Quality of Life |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Liechtenstein | 89.55 | 97.62 | 80.89 | 85.58 | 99.60 |
| 2 | Luxembourg | 86.42 | 94.71 | 77.14 | 84.86 | 93.02 |
| 3 | Andorra | 86.20 | 95.04 | 79.79 | 76.53 | 97.09 |
| 4 | New Zealand | 86.01 | 94.87 | 77.73 | 85.96 | 84.11 |
| 5 | Switzerland | 85.45 | 94.05 | 76.88 | 83.05 | 90.16 |
| 6 | Norway | 85.27 | 93.68 | 76.79 | 83.13 | 89.79 |
| 7 | San Marino | 84.05 | 93.30 | 71.54 | 83.66 | 96.25 |
| 8 | Finland | 83.05 | 93.21 | 73.42 | 81.02 | 85.29 |
| 9 | Singapore | 82.74 | 94.65 | 80.14 | 63.82 | 88.00 |
| 10 | Ireland | 82.45 | 90.91 | 75.15 | 78.81 | 85.68 |

The full table of 193 passports is in [`data/2026/passport-ranking-2026.csv`](data/2026/passport-ranking-2026.csv). In 2026, 180 passports have a composite score. The other 13 have no FATF assessment, so they have no Asset Protection or Plan B score either, and the remaining data is not enough for a composite (see [Missing data](#missing-data)).

## How the passport ranking is calculated

All scores run from 0 to 100, where higher is better. The composite **Passport Index** is a weighted mean of four sub-indices:

| Sub-index | Weight | What it measures | Formula |
|---|---:|---|---|
| [Travel Freedom](https://immigrantinvest.com/passport-index/rating/travel-freedom/) | 35% | Visa-free access, with extra weight for the USA, UK, Schengen area and China, adjusted for governance | 0.6 × tier-1 access + 0.4 × WGI score |
| [Asset Protection](https://immigrantinvest.com/passport-index/rating/assets-protect/) | 35% | Business environment and property rights, tax burden, financial compliance | 0.4 × business + 0.3 × tax + 0.3 × compliance |
| [Plan B](https://immigrantinvest.com/passport-index/rating/plan-b/) | 20% | Voice and accountability, financial compliance and political stability, so whether the country is a safe place to move to | 0.4 × legal refuge + 0.3 × compliance + 0.3 × geopolitical |
| [Quality of Life](https://immigrantinvest.com/passport-index/rating/life-quality/) | 10% | Living standard, life expectancy, environment and safety | 0.40 × living standard + 0.15 × life expectancy + 0.15 × environment + 0.30 × safety |

The components:

- **Tier-1 access** = destinations × 0.25 + USA × 20 + UK × 15 + Schengen × 15 + China × 10. *Destinations* are the visa-free destinations not already counted by a hub bonus, and each hub is 1 or 0.
- **WGI score** = (WGI Political Stability + WGI Rule of Law) / 2.
- **Business** = (WGI Regulatory Quality + WGI Rule of Law) / 2.
- **Tax** = clamp(100 − top personal income tax rate %, 0, 100).
- **Compliance** = clamp(100 − (FATF black × 30 + FATF grey × 10 + EU Annex I × 30 + EU Annex II × 10 + AML risk × 10), 0, 100).
- **AML risk** (0–10, higher is worse) = 0.75 × FATF risk + 0.25 × (100 − WGI Control of Corruption) / 10. *FATF risk* = 10 × (1 − (2 × effectiveness + technical compliance) / 9), where the two terms are the country's mean FATF ratings on a 0–3 scale: effectiveness over the 11 Immediate Outcomes, technical compliance over the 40 Recommendations.
- **Legal refuge** is WGI Voice and Accountability. **Geopolitical** and **safety** are WGI Political Stability.
- **Living standard** = clamp((ln GDP per capita PPP − ln 1,000) / (ln 100,000 − ln 1,000) × 100, 0, 100).
- **Life expectancy** = clamp((years − 50) / 35 × 100, 0, 100).
- **Environment** = clamp((Yale EPI − 20) / 60 × 100, 0, 100).

**Ranks** use standard competition ranking on the score rounded to 2 decimals. Equal scores share a rank and the next rank is skipped (1, 2, 2, 4).

The full methodology, with the rationale for each weight, is at [immigrantinvest.com/passport-index/methodology](https://immigrantinvest.com/passport-index/methodology/).

### Missing data

A missing sub-index is never counted as zero. The composite weights are renormalised over the sub-indices that have a score, and `passport_index_weight_applied` shows the share of weight used. If less than half of the total weight is available, the country is not scored and `passport_index_unscored_reason` says why. Quality of Life works the same way at the indicator level: if the GDP or EPI value is missing, it drops out and the remaining weights are renormalised.

A country that FATF had not assessed under its 2013 methodology by the edition's cut-off date has no AML risk score and so no compliance value. In this dataset that leaves it without Asset Protection and Plan B scores. Travel Freedom and Quality of Life then carry at most 45% of the weight, which is below the threshold, so the country gets no composite score.

## Files

```
data/
├── 2026/passport-ranking-2026.csv     one row per country, 71 columns
├── 2026/passport-ranking-2026.json    the same records, nested by sub-index
├── 2025/…                             recomputed under methodology v2.0
├── 2024/…                             recomputed under methodology v2.0
├── passport-ranking-all-editions.csv  all editions stacked, keyed by edition + iso2
└── countries.csv                      names, profile URLs, regions, EU / Schengen / G7 / G20 / GCC / CARICOM / BRICS+ membership
datapackage.json                       Frictionless Data descriptor: schema, types and field descriptions
docs/data-dictionary.md                every column, its type, source and formula
```

Each CSV row is one passport in one edition. Columns are grouped by prefix:

| Prefix | Contents |
|---|---|
| `passport_index_*` | Composite score, rank, rank change, weight applied, sub-indices used, reason if unscored |
| `travel_freedom_*` | Score, rank, rank change, tier-1 access, counted destinations, WGI score |
| `asset_protection_*` | Score, rank, rank change, business, tax and financial-compliance scores |
| `plan_b_*` | Score, rank, rank change, legal-refuge and geopolitical scores |
| `quality_of_life_*` | Score, rank, rank change, living standard, life expectancy, environment and safety scores |
| *(no prefix)* | Inputs: visa-free destinations and hub access, WGI indicators, tax rate, AML risk score with its FATF ratings, FATF and EU lists, GDP per capita, life expectancy, EPI. Each comes with its observation year, source edition or as-of date |

`rank_change` is positive when a passport moved up. It is empty for 2024, the first edition on methodology v2.0, because changes are only reported between editions with the same methodology version.

The JSON files carry the edition metadata (methodology version, data revision, licence, citation) next to the records. The CSV columns map to JSON keys directly: `travel_freedom_score` is `travel_freedom.score`, and inputs sit under `inputs`.

### Quick start

```python
import pandas as pd

df = pd.read_csv("https://raw.githubusercontent.com/immigrantinvest/passport-ranking/main/data/2026/passport-ranking-2026.csv")
df.nsmallest(10, "passport_index_rank")[["passport_index_rank", "country", "passport_index_score"]]
```

```r
df <- read.csv("https://raw.githubusercontent.com/immigrantinvest/passport-ranking/main/data/2026/passport-ranking-2026.csv")
head(df[order(df$passport_index_rank), c("passport_index_rank", "country", "passport_index_score")], 10)
```

```python
# Passports with visa-free access to all four hubs: the USA, UK, Schengen area and China
hubs = ["visa_free_usa", "visa_free_uk", "visa_free_schengen", "visa_free_china"]
df[df[hubs].eq(1).all(axis=1)][["country", "visa_free_destinations"]]
```

## Editions

| Edition | Methodology | Data revision | Notes |
|---|---|---|---|
| 2026 | v2.0 | 2026.1 | Current edition. Visa data as of November 2026 |
| 2025 | v2.0 | 2025.1 | Recomputed under v2.0, so it is not the ranking published in 2025 |
| 2024 | v2.0 | 2024.1 | Recomputed under v2.0. No rank changes, as it is the first v2.0 edition |

The 2022 edition used methodology v1.0 and is not in this dataset.

## Sources

| Source | Used for | Version / date in the 2026 edition |
|---|---|---|
| [Immigrant Invest analysis of open sources](https://immigrantinvest.com/passport-index/methodology/) | Visa-free destinations, USA / UK / Schengen / China access | November 2026 |
| [World Bank Worldwide Governance Indicators](https://www.worldbank.org/en/publication/worldwide-governance-indicators) | Political Stability, Rule of Law, Regulatory Quality, Voice and Accountability, Control of Corruption | 2026 release, 2024 observations |
| [World Bank World Development Indicators](https://databank.worldbank.org/source/world-development-indicators) | GDP per capita (PPP), life expectancy | Latest available year, per country |
| [Yale Environmental Performance Index](https://epi.yale.edu/) | Environment | 2026 edition |
| [FATF consolidated assessment ratings](https://www.fatf-gafi.org/en/publications/Mutualevaluations/Assessment-ratings.html) | Money-laundering risk | Table updated 24 August 2026 |
| [FATF black and grey lists](https://www.fatf-gafi.org/en/countries/black-and-grey-lists.html) | Compliance penalties | 19 June 2026 |
| [EU list of non-cooperative jurisdictions](https://www.consilium.europa.eu/en/policies/eu-list-of-non-cooperative-jurisdictions/) | Compliance penalties | 17 February 2026 |
| [Personal income tax rates (Trading Economics, KPMG)](https://tradingeconomics.com/country-list/personal-income-tax-rate) | Tax efficiency | 2026 edition |

The exact year, edition or date of each value is in the row, next to the value.

Earlier editions use the same sources at an earlier cut-off: FATF assessments dated up to December 2024 and 2023 WGI observations for 2025, up to December 2023 and 2022 observations for 2024.

FATF source: FATF (2026), Consolidated assessment ratings (2013 methodology), https://www.fatf-gafi.org/en/publications/Mutualevaluations/Assessment-ratings.html (accessed on 3 November 2026). This is an adaptation of an original work by the Financial Action Task Force (FATF). The opinions expressed and arguments employed in this adaptation should not be reported as representing the official views of the FATF or of its Members or of its Secretariat. If you reuse the `aml_risk` columns, keep this citation and disclaimer with them.

The visa data is published as counts and hub flags only. The underlying destination-by-destination visa requirements are not part of this dataset.

## How to cite

> Immigrant Invest Research. (2026). *Passport Ranking by Immigrant Invest 2026* (Methodology Version 2.0) [Data set]. Immigrant Invest. https://doi.org/10.5281/zenodo.24782079. Available at https://immigrantinvest.com/passport-index/

```bibtex
@misc{immigrantinvest2026passport,
  title        = {Passport Ranking by Immigrant Invest 2026},
  author       = {{Immigrant Invest Research}},
  publisher    = {Immigrant Invest},
  year         = {2026},
  note         = {Methodology version 2.0, data revision 2026.1},
  howpublished = {\url{https://github.com/immigrantinvest/passport-ranking}},
  url          = {https://immigrantinvest.com/passport-index/},
  doi          = {10.5281/zenodo.24782079}
}
```

Please keep the link to [immigrantinvest.com/passport-index](https://immigrantinvest.com/passport-index/) in articles and posts that use the data: readers can check the current ranking and the methodology there.

GitHub's **Cite this repository** button reads the same reference from [`CITATION.cff`](CITATION.cff). Every release is archived on [Zenodo](https://doi.org/10.5281/zenodo.24782079); the DOI above always resolves to the latest version, and each release also has its own version DOI. When you quote a number, name the edition and the index it comes from, for example "Passport Index 2026, Travel Freedom".

## Licence

The dataset is published under the [Creative Commons Attribution 4.0 International licence](LICENSE) (CC BY 4.0). You may copy, redistribute and adapt it for any purpose, commercial use included. You must credit **Passport Ranking by Immigrant Invest**, link to the licence and say whether you made changes.

The licence covers the scores, ranks and the compilation. Input values taken from third-party sources remain subject to their publishers' terms. See the links in [Sources](#sources).

## Scope and limitations

- Scores describe a country as a whole, not an individual applicant, and cover ordinary passports held by citizens only.
- Visa counts and hub access reflect the edition's data date. Check entry requirements with the carrier and the destination's official sources before you travel.
- The dataset says nothing about individual eligibility, legal status or tax liability, or about citizenship and residence by investment programmes. It does not predict future outcomes.

## About

The Passport Ranking is researched and published by [Immigrant Invest](https://immigrantinvest.com/). Lead expert: [Elena Ruda](https://immigrantinvest.com/experts/elena-ruda/).

Questions about the data or a possible error? [Open an issue](https://github.com/immigrantinvest/passport-ranking/issues).
