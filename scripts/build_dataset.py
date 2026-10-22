#!/usr/bin/env python3
"""Build the published Passport Ranking dataset from the raw rating exports.

Reads the raw datasource exports in ``raw/`` and writes, for every edition:

* ``data/<edition>/passport-ranking-<edition>.csv``  - one row per country
* ``data/<edition>/passport-ranking-<edition>.json`` - the same records, nested
* ``data/passport-ranking-all-editions.csv``         - all editions, long format
* ``data/countries.csv``                             - country reference table
* ``datapackage.json``                               - Frictionless Data descriptor
* ``docs/data-dictionary.md``                        - field reference

Every published score is recomputed from its inputs with the methodology v2.0
formulas and the build fails if a stored value disagrees, so the dataset is
checked to be reproducible from its own columns.

Standard library only:

    python3 scripts/build_dataset.py
    python3 scripts/build_dataset.py --omit-source fatf_assessment_ratings
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import os
import sys
from dataclasses import dataclass
from typing import Any, Callable, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "raw")
DATA_DIR = os.path.join(ROOT, "data")
DOCS_DIR = os.path.join(ROOT, "docs")

SITE = "https://immigrantinvest.com/passport-index/"
METHODOLOGY_URL = SITE + "methodology/"
DATASET_TITLE = "Passport Ranking by Immigrant Invest"
LICENSE = {
    "name": "CC-BY-4.0",
    "title": "Creative Commons Attribution 4.0 International",
    "path": "https://creativecommons.org/licenses/by/4.0/",
}
METHODOLOGY_VERSION = "2.0"
SCHEMA_VERSION = "1.0.0"

# Editions recomputed under methodology v2.0 are not the rankings published at
# the time. 2024 is the first v2.0 edition, so it has no year-on-year change.
EDITIONS = {
    2026: {"data_revision": "2026.1", "recomputed": False},
    2025: {"data_revision": "2025.1", "recomputed": True},
    2024: {"data_revision": "2024.1", "recomputed": True},
}
FIRST_EDITION = min(EDITIONS)

COMPOSITE_WEIGHTS = {
    "travelFreedom": 0.35,
    "assetsProtect": 0.35,
    "planB": 0.20,
    "qualityOfLife": 0.10,
}
INDEX_IDS = {
    "travelFreedom": "travel_freedom",
    "assetsProtect": "asset_protection",
    "planB": "plan_b",
    "qualityOfLife": "quality_of_life",
}

SCHENGEN_MEMBERS = {
    "AT", "BE", "BG", "CH", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR",
    "HU", "IS", "IT", "LI", "LT", "LU", "LV", "MT", "NL", "NO", "PL", "PT", "RO",
    "SE", "SI", "SK",
}

SOURCES = {
    "immigrant_invest_visa_analysis": ("Immigrant Invest analysis of open sources", "https://immigrantinvest.com/passport-index/methodology/"),
    "world_bank_wgi": ("World Bank Worldwide Governance Indicators", "https://www.worldbank.org/en/publication/worldwide-governance-indicators"),
    "world_bank_wdi": ("World Bank World Development Indicators", "https://databank.worldbank.org/source/world-development-indicators"),
    "yale_epi": ("Yale Environmental Performance Index", "https://epi.yale.edu/"),
    "fatf_assessment_ratings": ("FATF consolidated assessment ratings (2013 methodology)", "https://www.fatf-gafi.org/en/publications/Mutualevaluations/Assessment-ratings.html"),
    "fatf": ("FATF high-risk and increased-monitoring jurisdictions", "https://www.fatf-gafi.org/en/countries/black-and-grey-lists.html"),
    "eu_council_ncj": ("EU list of non-cooperative jurisdictions for tax purposes", "https://www.consilium.europa.eu/en/policies/eu-list-of-non-cooperative-jurisdictions/"),
    "personal_income_tax_rates": ("Personal income tax rates (Trading Economics, KPMG)", "https://tradingeconomics.com/country-list/personal-income-tax-rate"),
}

# Absolute tolerance when a recomputed value is compared to the stored one.
# Stored sub-index scores are rounded to 2 decimals, and the composite is
# computed from unrounded sub-index scores, hence the wider composite margin.
TOLERANCE = 0.011
# Compliance is stored to 1 decimal and was computed from the unrounded AML
# risk score, while the dataset carries that score rounded to 3 decimals.
COMPLIANCE_TOLERANCE = 0.06

# FATF requires this citation and disclaimer wherever its ratings are reused,
# so they travel with the data files, not only with the README.
FATF_TABLE_ACCESSED = "3 November 2026"
FATF_ATTRIBUTION = (
    "FATF (2026), Consolidated assessment ratings (2013 methodology), "
    "https://www.fatf-gafi.org/en/publications/Mutualevaluations/Assessment-ratings.html "
    f"(accessed on {FATF_TABLE_ACCESSED})."
)
FATF_DISCLAIMER = (
    "This is an adaptation of an original work by the Financial Action Task Force (FATF). "
    "The opinions expressed and arguments employed in this adaptation should not be reported as "
    "representing the official views of the FATF or of its Members or of its Secretariat."
)
COMPOSITE_TOLERANCE = 0.02


def clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def r2(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(value + 0.0, 2)


# --------------------------------------------------------------------------
# Field specification: one entry per published column, in output order.
# --------------------------------------------------------------------------


@dataclass
class Field:
    name: str
    group: str  # JSON section the field is nested under
    type: str  # Frictionless type: string | integer | number | boolean
    description: str
    get: Callable[["Record"], Any]
    source: Optional[str] = None  # primary source id, for input fields only


@dataclass
class Record:
    """One country in one edition, with derived values attached."""

    edition: int
    iso: str
    raw: dict
    country: dict
    derived: dict

    def sub(self, key: str) -> dict:
        return self.raw[key]


def year(sub: dict, field: str, kind: str) -> Any:
    return sub.get("years", {}).get(field, {}).get(kind)


FIELDS: list[Field] = [
    # Identity
    Field("edition", "", "integer", "Edition year of the ranking.", lambda r: r.edition),
    Field("iso2", "", "string", "ISO 3166-1 alpha-2 code of the passport-issuing country.", lambda r: r.iso),
    Field("country", "", "string", "Country name in English.", lambda r: r.country["country"]),
    Field("profile_url", "", "string", "Passport profile page on immigrantinvest.com.", lambda r: r.country["profile_url"]),
    # Passport Index (composite)
    Field("score", "passport_index", "number",
          "Passport Index score, 0-100: weighted mean of the four sub-index scores (0.35 Travel Freedom, 0.35 Asset Protection, 0.20 Plan B, 0.10 Quality of Life), renormalised over the sub-indices that have a score.",
          lambda r: r.raw.get("commonScore")),
    Field("rank", "passport_index", "integer",
          "Passport Index rank. Standard competition ranking on the score rounded to 2 decimals (1, 2, 2, 4). Empty when unscored.",
          lambda r: r.raw.get("commonRank")),
    Field("rank_change", "passport_index", "integer",
          "Change in Passport Index rank against the previous edition; positive = moved up. Empty for the first v2.0 edition (2024) or when either edition is unscored.",
          lambda r: r.derived["rank_change"]["common"]),
    Field("weight_applied", "passport_index", "number",
          "Share of the total sub-index weight available for this country, 0-1. Below 0.5 the country is not scored.",
          lambda r: r2(r.raw["commonWeightApplied"])),
    Field("components_used", "passport_index", "string",
          "Sub-indices that entered the composite, joined with '+'.",
          lambda r: "+".join(INDEX_IDS[c] for c in r.raw["commonComponentsUsed"])),
    Field("unscored_reason", "passport_index", "string",
          "Why the country has no Passport Index score; empty when scored.",
          lambda r: r.raw.get("unscoredReason") if r.raw.get("commonScore") is None else None),
    # Travel Freedom
    Field("score", "travel_freedom", "number",
          "Travel Freedom score: 0.6 x tier1_access + 0.4 x wgi_score, published to 3 decimals; the rank uses it rounded to 2.",
          lambda r: r.sub("travelFreedom")["totalScore"]),
    Field("rank", "travel_freedom", "integer", "Travel Freedom rank.", lambda r: r.sub("travelFreedom")["rank"]),
    Field("rank_change", "travel_freedom", "integer",
          "Change in Travel Freedom rank against the previous edition; positive = moved up.",
          lambda r: r.derived["rank_change"]["travelFreedom"]),
    Field("tier1_access", "travel_freedom", "number",
          "Tier-1 access: tier1_destinations x 0.25 + USA x 20 + UK x 15 + Schengen x 15 + China x 10.",
          lambda r: r.sub("travelFreedom")["tier1Access"]),
    Field("tier1_destinations", "travel_freedom", "integer",
          "Visa-free destinations not already counted by the hub bonuses: visa_free_destinations minus the USA, UK, the Schengen states and China where the passport has access (the issuing country itself is never a destination).",
          lambda r: r.derived["tier1_destinations"]),
    Field("wgi_score", "travel_freedom", "number",
          "Governance score: (wgi_political_stability + wgi_rule_of_law) / 2.",
          lambda r: r.sub("travelFreedom")["wgiScore"]),
    # Asset Protection
    Field("score", "asset_protection", "number",
          "Asset Protection score: 0.4 x business_score + 0.3 x tax_score + 0.3 x financial_compliance_score.",
          lambda r: r.sub("assetsProtect").get("totalScore")),
    Field("rank", "asset_protection", "integer", "Asset Protection rank.", lambda r: r.sub("assetsProtect").get("rank")),
    Field("rank_change", "asset_protection", "integer",
          "Change in Asset Protection rank against the previous edition; positive = moved up.",
          lambda r: r.derived["rank_change"]["assetsProtect"]),
    Field("business_score", "asset_protection", "number",
          "Business freedom and property rights: (wgi_regulatory_quality + wgi_rule_of_law) / 2.",
          lambda r: r.sub("assetsProtect")["businessScore"]),
    Field("tax_score", "asset_protection", "number",
          "Tax efficiency: clamp(100 - personal_income_tax_rate, 0, 100).",
          lambda r: r.sub("assetsProtect")["taxScore"]),
    Field("financial_compliance_score", "asset_protection", "number",
          "Financial compliance, shared with Plan B: clamp(100 - (FATF black x 30 + FATF grey x 10 + EU Annex I x 30 + EU Annex II x 10 + aml_risk x 10), 0, 100), published to 1 decimal. Empty without an AML risk score.",
          lambda r: r.sub("assetsProtect").get("complianceScore")),
    Field("unscored_reason", "asset_protection", "string",
          "Why the country has no Asset Protection score; empty when scored.",
          lambda r: r.sub("assetsProtect").get("unscoredReason")),
    # Plan B
    Field("score", "plan_b", "number",
          "Plan B score: 0.4 x legal_refuge_score + 0.3 x financial_compliance_score + 0.3 x geopolitical_score.",
          lambda r: r.sub("planB").get("totalScore")),
    Field("rank", "plan_b", "integer", "Plan B rank.", lambda r: r.sub("planB").get("rank")),
    Field("rank_change", "plan_b", "integer",
          "Change in Plan B rank against the previous edition; positive = moved up.",
          lambda r: r.derived["rank_change"]["planB"]),
    Field("legal_refuge_score", "plan_b", "number",
          "Legal refuge: WGI Voice and Accountability, percentile rank 0-100.",
          lambda r: r.sub("planB")["legalRefugeScore"]),
    Field("geopolitical_score", "plan_b", "number",
          "Geopolitical stability: WGI Political Stability, 0-100.",
          lambda r: r.sub("planB")["geopoliticalScore"]),
    Field("unscored_reason", "plan_b", "string",
          "Why the country has no Plan B score; empty when scored.",
          lambda r: r.sub("planB").get("unscoredReason")),
    # Quality of Life
    Field("score", "quality_of_life", "number",
          "Quality of Life score: 0.40 x living_standard_score + 0.15 x life_expectancy_score + 0.15 x environment_score + 0.30 x safety_score, renormalised over the indicators available.",
          lambda r: r.sub("qualityOfLife").get("totalScore")),
    Field("rank", "quality_of_life", "integer", "Quality of Life rank.", lambda r: r.sub("qualityOfLife").get("rank")),
    Field("rank_change", "quality_of_life", "integer",
          "Change in Quality of Life rank against the previous edition; positive = moved up.",
          lambda r: r.derived["rank_change"]["qualityOfLife"]),
    Field("living_standard_score", "quality_of_life", "number",
          "clamp((ln(gdp_per_capita_ppp) - ln 1000) / (ln 100000 - ln 1000) x 100, 0, 100).",
          lambda r: r.derived["qol"].get("living_standard")),
    Field("life_expectancy_score", "quality_of_life", "number",
          "clamp((life_expectancy - 50) / 35 x 100, 0, 100).",
          lambda r: r.derived["qol"].get("life_expectancy")),
    Field("environment_score", "quality_of_life", "number",
          "clamp((epi_score - 20) / 60 x 100, 0, 100).",
          lambda r: r.derived["qol"].get("environment")),
    Field("safety_score", "quality_of_life", "number",
          "WGI Political Stability, 0-100.",
          lambda r: r.derived["qol"].get("safety")),
    Field("weight_applied", "quality_of_life", "number",
          "Share of the Quality of Life indicator weight available, 0-1. Below 0.5 the index is not scored.",
          lambda r: r2(r.sub("qualityOfLife")["weightApplied"])),
    Field("unscored_reason", "quality_of_life", "string",
          "Why the country has no Quality of Life score; empty when scored.",
          lambda r: r.sub("qualityOfLife").get("unscoredReason")),
    # Inputs
    Field("visa_free_destinations", "inputs", "integer",
          "Destinations the passport can enter without a visa obtained in advance (visa-free, visa on arrival or electronic travel authorisation).",
          lambda r: r.sub("travelFreedom")["visaFreeSummary"], "immigrant_invest_visa_analysis"),
    Field("visa_free_usa", "inputs", "integer", "1 if the passport enters the USA without a visa obtained in advance, else 0.",
          lambda r: r.sub("travelFreedom")["usa"], "immigrant_invest_visa_analysis"),
    Field("visa_free_uk", "inputs", "integer", "1 if the passport enters the UK without a visa obtained in advance, else 0.",
          lambda r: r.sub("travelFreedom")["uk"], "immigrant_invest_visa_analysis"),
    Field("visa_free_schengen", "inputs", "integer", "1 if the passport enters the Schengen area without a visa obtained in advance, else 0.",
          lambda r: r.sub("travelFreedom")["schengen"], "immigrant_invest_visa_analysis"),
    Field("visa_free_china", "inputs", "integer", "1 if the passport enters China without a visa obtained in advance, else 0.",
          lambda r: r.sub("travelFreedom")["china"], "immigrant_invest_visa_analysis"),
    Field("visa_data_as_of", "inputs", "string", "Month the visa data reflects (YYYY-MM); empty where the export does not record it.",
          lambda r: year(r.sub("travelFreedom"), "visaFreeSummary", "asOfDate"), "immigrant_invest_visa_analysis"),
    Field("wgi_political_stability", "inputs", "number", "WGI Political Stability and Absence of Violence/Terrorism, percentile rank 0-100.",
          lambda r: r.sub("travelFreedom")["wgiPoliticalStability"], "world_bank_wgi"),
    Field("wgi_rule_of_law", "inputs", "number", "WGI Rule of Law, percentile rank 0-100.",
          lambda r: r.sub("travelFreedom")["wgiRuleOfLaw"], "world_bank_wgi"),
    Field("wgi_regulatory_quality", "inputs", "number", "WGI Regulatory Quality, percentile rank 0-100.",
          lambda r: r.sub("assetsProtect")["wgiRegulatoryQuality"], "world_bank_wgi"),
    Field("wgi_voice_accountability", "inputs", "number", "WGI Voice and Accountability, percentile rank 0-100.",
          lambda r: r.sub("planB")["wgiVoiceAccountability"], "world_bank_wgi"),
    Field("wgi_observation_year", "inputs", "integer", "Year the WGI values describe.",
          lambda r: year(r.sub("travelFreedom"), "wgiRuleOfLaw", "observationYear"), "world_bank_wgi"),
    Field("personal_income_tax_rate", "inputs", "number", "Top personal income tax rate, %.",
          lambda r: r.sub("assetsProtect")["taxRate"], "personal_income_tax_rates"),
    Field("personal_income_tax_rate_edition", "inputs", "integer", "Edition of the tax-rate source.",
          lambda r: year(r.sub("assetsProtect"), "taxRate", "sourceEdition"), "personal_income_tax_rates"),
    Field("aml_risk", "inputs", "number",
          "Money-laundering risk score, 0-10 (higher = higher risk), published to 3 decimals: 0.75 x FATF risk + 0.25 x (100 - WGI Control of Corruption governance score) / 10, where FATF risk = 10 x (1 - (2 x aml_risk_fatf_effectiveness + aml_risk_fatf_technical_compliance) / 9). Empty when the country has no FATF assessment by the edition's cut-off date.",
          lambda r: r.raw.get("amlRisk"), "fatf_assessment_ratings"),
    Field("aml_risk_fatf_technical_compliance", "inputs", "number",
          "Mean FATF technical compliance rating over Recommendations 1-40, 0-3 (C = 3, LC = 2, PC = 1, NC = 0; not-applicable ratings left out).",
          lambda r: r.raw.get("amlRiskFatfTc"), "fatf_assessment_ratings"),
    Field("aml_risk_fatf_effectiveness", "inputs", "number",
          "Mean FATF effectiveness rating over Immediate Outcomes 1-11, 0-3 (HE = 3, SE = 2, ME = 1, LE = 0).",
          lambda r: r.raw.get("amlRiskFatfEff"), "fatf_assessment_ratings"),
    Field("aml_risk_fatf_report_type", "inputs", "string",
          "FATF assessment the ratings come from: MER (mutual evaluation report), MER+FUR(s) (with follow-up re-ratings) or MER+FUR(s)+FUAR.",
          lambda r: year(r.raw, "amlRisk", "fatfReportType"), "fatf_assessment_ratings"),
    Field("aml_risk_fatf_report_date", "inputs", "string", "Date of that FATF assessment (YYYY-MM).",
          lambda r: year(r.raw, "amlRisk", "fatfReportDate"), "fatf_assessment_ratings"),
    Field("aml_risk_fatf_table_date", "inputs", "string", "Publication date of the FATF consolidated ratings table used (YYYY-MM-DD).",
          lambda r: year(r.raw, "amlRisk", "fatfTableDate"), "fatf_assessment_ratings"),
    Field("aml_risk_wgi_observation_year", "inputs", "integer", "Year the WGI Control of Corruption value in aml_risk describes.",
          lambda r: year(r.raw, "amlRisk", "wgiObservationYear"), "world_bank_wgi"),
    Field("fatf_black_list", "inputs", "integer", "1 if on the FATF list of high-risk jurisdictions subject to a call for action, else 0.",
          lambda r: r.raw["fatfBlack"], "fatf"),
    Field("fatf_grey_list", "inputs", "integer", "1 if on the FATF list of jurisdictions under increased monitoring, else 0.",
          lambda r: r.raw["fatfGrey"], "fatf"),
    Field("fatf_lists_as_of", "inputs", "string", "Date of the FATF lists used (YYYY-MM-DD).",
          lambda r: year(r.raw, "fatfBlack", "asOfDate"), "fatf"),
    Field("eu_annex_i", "inputs", "integer", "1 if on Annex I of the EU list of non-cooperative jurisdictions for tax purposes, else 0.",
          lambda r: r.raw["euBlack"], "eu_council_ncj"),
    Field("eu_annex_ii", "inputs", "integer", "1 if on Annex II (state of play) of the EU list, else 0.",
          lambda r: r.raw["euGrey"], "eu_council_ncj"),
    Field("eu_list_as_of", "inputs", "string", "Date of the EU list used (YYYY-MM-DD).",
          lambda r: year(r.raw, "euBlack", "asOfDate"), "eu_council_ncj"),
    Field("gdp_per_capita_ppp", "inputs", "number", "GDP per capita, PPP (current international $). Empty when missing or too old to use.",
          lambda r: r.sub("qualityOfLife").get("gdp"), "world_bank_wdi"),
    Field("gdp_observation_year", "inputs", "integer", "Year of the latest GDP per capita value.",
          lambda r: year(r.sub("qualityOfLife"), "gdp", "observationYear"), "world_bank_wdi"),
    Field("gdp_stale", "inputs", "boolean", "true when the latest GDP value is too old and was left out of the score.",
          lambda r: bool(year(r.sub("qualityOfLife"), "gdp", "stale")), "world_bank_wdi"),
    Field("life_expectancy", "inputs", "number", "Life expectancy at birth, years.",
          lambda r: r.sub("qualityOfLife")["lifeExpectancy"], "world_bank_wdi"),
    Field("life_expectancy_observation_year", "inputs", "integer", "Year of the life expectancy value.",
          lambda r: year(r.sub("qualityOfLife"), "lifeExpectancy", "observationYear"), "world_bank_wdi"),
    Field("epi_score", "inputs", "number", "Yale Environmental Performance Index score, 0-100. Empty when the country is not covered.",
          lambda r: r.sub("qualityOfLife").get("epi"), "yale_epi"),
    Field("epi_edition", "inputs", "integer", "Edition of the Environmental Performance Index.",
          lambda r: year(r.sub("qualityOfLife"), "epi", "sourceEdition"), "yale_epi"),
]

GROUP_TITLES = {
    "": "Identity",
    "passport_index": "Passport Index (composite)",
    "travel_freedom": "Travel Freedom",
    "asset_protection": "Asset Protection",
    "plan_b": "Plan B",
    "quality_of_life": "Quality of Life",
    "inputs": "Inputs",
}


def column(field: Field) -> str:
    """Flat CSV column name: section prefix + field name (inputs are unprefixed)."""
    return field.name if field.group in ("", "inputs") else f"{field.group}_{field.name}"


COUNTRY_FIELDS = [
    ("iso2", "string", "ISO 3166-1 alpha-2 code."),
    ("country", "string", "Country name in English."),
    ("slug", "string", "URL slug used on immigrantinvest.com."),
    ("profile_url", "string", "Passport profile page on immigrantinvest.com."),
    ("region", "string", "Region used for grouping on the site."),
    ("eu", "boolean", "EU member state."),
    ("schengen", "boolean", "Schengen area member."),
    ("g7", "boolean", "G7 member."),
    ("g20", "boolean", "G20 member."),
    ("gcc", "boolean", "Gulf Cooperation Council member."),
    ("caricom", "boolean", "CARICOM member."),
    ("brics_plus", "boolean", "BRICS+ member."),
    ("passport_cover", "string", "Colour of the ordinary passport cover."),
]


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def read_export(path: str) -> dict[str, dict]:
    csv.field_size_limit(sys.maxsize)
    with open(path, newline="", encoding="utf-8") as fh:
        return {row["name"]: json.loads(row["value"]) for row in csv.DictReader(fh)}


def find_raw(pattern: str) -> str:
    matches = sorted(glob.glob(os.path.join(RAW_DIR, pattern)))
    if not matches:
        sys.exit(f"no raw export matches raw/{pattern}")
    return matches[-1]


def load_countries() -> dict[str, dict]:
    with open(os.path.join(ROOT, "scripts", "countries.csv"), newline="", encoding="utf-8") as fh:
        names = {row["iso2"]: row for row in csv.DictReader(fh)}
    groups = read_export(find_raw("all-passports-*.csv"))
    countries = {}
    for iso, row in sorted(names.items()):
        g = groups[iso]
        countries[iso] = {
            "iso2": iso,
            "country": row["country"],
            "slug": row["slug"],
            "profile_url": f"{SITE}{row['slug']}/",
            "region": g["region"],
            "eu": g["eu"],
            "schengen": g["schengen"],
            "g7": g["g7"],
            "g20": g["g20"],
            "gcc": g["gcc"],
            "caricom": g["caricom"],
            "brics_plus": g["bricsPlus"],
            "passport_cover": g["passportCover"],
        }
    return countries


# --------------------------------------------------------------------------
# Derivation and validation
# --------------------------------------------------------------------------


class Checker:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def close(self, label: str, expected: Optional[float], actual: Optional[float], tol: float = TOLERANCE) -> None:
        if expected is None and actual is None:
            return
        if expected is None or actual is None or abs(expected - actual) > tol:
            self.errors.append(f"{label}: recomputed {expected!r}, stored {actual!r}")

    def true(self, label: str, condition: bool) -> None:
        if not condition:
            self.errors.append(label)


def compliance(raw: dict) -> Optional[float]:
    if raw.get("amlRisk") is None:
        return None
    penalty = (raw["fatfBlack"] * 30 + raw["fatfGrey"] * 10 + raw["euBlack"] * 30
               + raw["euGrey"] * 10 + raw["amlRisk"] * 10)
    return clamp(100 - penalty)


def tier1_destinations(iso: str, tf: dict) -> int:
    covered = (
        tf["usa"] * (0 if iso == "US" else 1)
        + tf["uk"] * (0 if iso == "GB" else 1)
        + tf["schengen"] * (len(SCHENGEN_MEMBERS) - (1 if iso in SCHENGEN_MEMBERS else 0))
        + tf["china"] * (0 if iso == "CN" else 1)
    )
    return max(0, tf["visaFreeSummary"] - covered)


def quality_of_life_components(q: dict) -> dict[str, float]:
    parts = {
        "life_expectancy": clamp((q["lifeExpectancy"] - 50) / 35 * 100),
        "safety": q["wgiPoliticalStability"],
    }
    if q.get("gdp"):
        parts["living_standard"] = clamp(
            (math.log(q["gdp"]) - math.log(1000)) / (math.log(100000) - math.log(1000)) * 100)
    if q.get("epi") is not None:
        parts["environment"] = clamp((q["epi"] - 20) / 60 * 100)
    return parts


QOL_WEIGHTS = {"living_standard": 0.40, "life_expectancy": 0.15, "environment": 0.15, "safety": 0.30}


def check_record(c: Checker, edition: int, iso: str, d: dict) -> dict:
    """Recompute every score from its inputs and return the derived values."""
    tf, ap, pb, ql = d["travelFreedom"], d["assetsProtect"], d["planB"], d["qualityOfLife"]
    p = f"{edition} {iso}"

    # Inputs that several sub-indices share must be one value.
    c.true(f"{p}: WGI Political Stability differs between sub-indices",
           tf["wgiPoliticalStability"] == pb["wgiPoliticalStability"] == ql["wgiPoliticalStability"] == pb["geopoliticalScore"])
    c.true(f"{p}: WGI Rule of Law differs between sub-indices", tf["wgiRuleOfLaw"] == ap["wgiRuleOfLaw"])
    c.true(f"{p}: WGI observation years differ",
           len({tf["years"][k]["observationYear"] for k in ("wgiPoliticalStability", "wgiRuleOfLaw")}
               | {ap["years"][k]["observationYear"] for k in ("wgiRegulatoryQuality", "wgiRuleOfLaw")}
               | {pb["years"]["wgiVoiceAccountability"]["observationYear"]}
               | ({d["years"]["amlRisk"]["wgiObservationYear"]} if d.get("amlRisk") is not None else set())) == 1)
    c.true(f"{p}: retired Freedom House or Basel AML field in the export",
           not any(k in block for block in (d, ap, pb)
                   for k in ("freedomHouseScore", "freedomStatus", "amlIndex", "baselAmlIndex", "baselAmlRisk")))

    # AML risk. The WGI Control of Corruption value is not in the export, so the
    # score cannot be recomputed in full: its FATF part is, and the corruption
    # part (0-10, weight 0.25) bounds what is left.
    if d.get("amlRisk") is not None:
        fatf_risk = 10 * (1 - (2 * d["amlRiskFatfEff"] + d["amlRiskFatfTc"]) / 9)
        c.true(f"{p}: aml_risk outside the range its FATF ratings allow",
               0.75 * fatf_risk - TOLERANCE <= d["amlRisk"] <= 0.75 * fatf_risk + 2.5 + TOLERANCE)
    c.true(f"{p}: FATF and EU list dates differ within a list",
           d["years"]["fatfBlack"] == d["years"]["fatfGrey"] and d["years"]["euBlack"] == d["years"]["euGrey"])

    # Travel Freedom
    dest = tier1_destinations(iso, tf)
    tier1 = dest * 0.25 + tf["usa"] * 20 + tf["uk"] * 15 + tf["schengen"] * 15 + tf["china"] * 10
    c.close(f"{p} tier1_access", tier1, tf["tier1Access"])
    c.close(f"{p} travel wgi_score", (tf["wgiPoliticalStability"] + tf["wgiRuleOfLaw"]) / 2, tf["wgiScore"])
    c.close(f"{p} travel_freedom score", 0.6 * tf["tier1Access"] + 0.4 * tf["wgiScore"], tf["totalScore"])

    # Asset Protection and Plan B
    comp = compliance(d)
    c.close(f"{p} business_score", (ap["wgiRegulatoryQuality"] + ap["wgiRuleOfLaw"]) / 2, ap["businessScore"])
    c.close(f"{p} tax_score", clamp(100 - ap["taxRate"]), ap["taxScore"])
    c.close(f"{p} compliance (asset protection)", comp, ap.get("complianceScore"), COMPLIANCE_TOLERANCE)
    c.true(f"{p}: compliance differs between sub-indices", ap.get("complianceScore") == pb.get("complianceScore"))
    comp = ap.get("complianceScore")  # sub-index scores are built from the published 1-decimal value
    ap_score = None if comp is None else 0.4 * ap["businessScore"] + 0.3 * ap["taxScore"] + 0.3 * comp
    c.close(f"{p} asset_protection score", ap_score, ap.get("totalScore"))
    pb_score = None if comp is None else 0.4 * pb["legalRefugeScore"] + 0.3 * comp + 0.3 * pb["geopoliticalScore"]
    c.close(f"{p} plan_b score", pb_score, pb.get("totalScore"))
    c.close(f"{p} legal_refuge_score", pb["wgiVoiceAccountability"], pb["legalRefugeScore"])

    # Quality of Life
    parts = quality_of_life_components(ql)
    weight = sum(QOL_WEIGHTS[k] for k in parts)
    c.close(f"{p} quality_of_life weight_applied", weight, ql["weightApplied"], 0.001)
    ql_score = sum(QOL_WEIGHTS[k] * v for k, v in parts.items()) / weight if weight >= 0.5 else None
    c.close(f"{p} quality_of_life score", ql_score, ql.get("totalScore"))

    # Composite
    available = {k: d[k]["totalScore"] for k in COMPOSITE_WEIGHTS if d[k].get("totalScore") is not None}
    cw = sum(COMPOSITE_WEIGHTS[k] for k in available)
    c.close(f"{p} passport_index weight_applied", cw, d["commonWeightApplied"], 0.001)
    composite = sum(COMPOSITE_WEIGHTS[k] * v for k, v in available.items()) / cw if cw >= 0.5 else None
    c.close(f"{p} passport_index score", composite, d.get("commonScore"), COMPOSITE_TOLERANCE)

    return {"tier1_destinations": dest, "qol": {k: r2(v) for k, v in parts.items()}}


def check_ranks(c: Checker, edition: int, rows: dict[str, dict]) -> None:
    """Ranks must be standard competition ranks on the score rounded to 2 decimals."""
    for key, score_of, rank_of in (
        ("common", lambda d: d.get("commonScore"), lambda d: d.get("commonRank")),
        *[(k, (lambda k: lambda d: d[k].get("totalScore"))(k), (lambda k: lambda d: d[k].get("rank"))(k))
          for k in COMPOSITE_WEIGHTS],
    ):
        scored = sorted(((round(score_of(d), 2), iso) for iso, d in rows.items() if score_of(d) is not None),
                        key=lambda x: -x[0])
        rank = 0
        for i, (score, iso) in enumerate(scored):
            if i == 0 or score < scored[i - 1][0]:
                rank = i + 1
            c.true(f"{edition} {iso} {key} rank: expected {rank}, stored {rank_of(rows[iso])}", rank_of(rows[iso]) == rank)
        for iso, d in rows.items():
            if score_of(d) is None:
                c.true(f"{edition} {iso} {key}: rank without a score", rank_of(d) is None)


RANK_KEYS = {
    "common": (lambda d: d.get("commonRank"), lambda d: d.get("commonRankDelta")),
    **{k: ((lambda k: lambda d: d[k].get("rank"))(k), (lambda k: lambda d: d[k].get("rankDelta"))(k))
       for k in COMPOSITE_WEIGHTS},
}


def rank_changes(c: Checker, edition: int, iso: str, d: dict, prev: Optional[dict]) -> dict:
    """Year-on-year rank change, recomputed from the previous edition's ranks."""
    out = {}
    for key, (rank_of, delta_of) in RANK_KEYS.items():
        if edition == FIRST_EDITION or prev is None or rank_of(d) is None or rank_of(prev) is None:
            out[key] = None
            continue
        out[key] = rank_of(prev) - rank_of(d)
        stored = delta_of(d)
        c.true(f"{edition} {iso} {key} rank change: recomputed {out[key]}, stored {stored}", stored == out[key])
    return out


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------


def cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def json_value(value: Any, ftype: str) -> Any:
    if value is None:
        return None
    if ftype == "integer":
        return int(value)
    if ftype == "number":
        return int(value) if float(value).is_integer() else value
    return value


def write_csv(path: str, header: list[str], rows: list[list[Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([[cell(v) for v in row] for row in rows])


def write_json(path: str, payload: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def edition_meta(edition: int) -> dict:
    meta = EDITIONS[edition]
    return {
        "title": f"{DATASET_TITLE}, {edition} edition",
        "edition": edition,
        "methodology_version": METHODOLOGY_VERSION,
        "data_revision": meta["data_revision"],
        "schema_version": SCHEMA_VERSION,
        "recomputed": meta["recomputed"],
        "publisher": "Immigrant Invest",
        "homepage": SITE,
        "methodology": METHODOLOGY_URL,
        "license": LICENSE["name"],
        "license_url": LICENSE["path"],
        "citation": f"{DATASET_TITLE}, {edition} edition (methodology v{METHODOLOGY_VERSION}). Immigrant Invest. {METHODOLOGY_URL}",
        "third_party_notices": [f"{FATF_ATTRIBUTION} {FATF_DISCLAIMER}"],
    }


def nested(record_values: list[tuple[Field, Any]]) -> dict:
    out: dict[str, Any] = {}
    for field, value in record_values:
        if field.name == "edition":
            continue
        value = json_value(value, field.type)
        if field.group:
            out.setdefault(field.group, {})[field.name] = value
        else:
            out[field.name] = value
    return out


def frictionless_schema(fields: list[tuple[str, str, str]], primary_key: list[str]) -> dict:
    return {
        "fields": [{"name": n, "type": t, "description": d} for n, t, d in fields],
        "primaryKey": primary_key,
        "missingValues": [""],
    }


def write_datapackage(fields: list[Field], editions: list[int], omitted: set[str]) -> None:
    ranking_fields = [(column(f), f.type, f.description) for f in fields]
    country_fields = [(n, t, d) for n, t, d in COUNTRY_FIELDS]
    ranking_schema = frictionless_schema(ranking_fields, ["edition", "iso2"])
    resources = [
        {
            "name": f"passport-ranking-{e}",
            "title": f"{DATASET_TITLE}, {e} edition",
            "path": f"data/{e}/passport-ranking-{e}.csv",
            "format": "csv",
            "mediatype": "text/csv",
            "encoding": "utf-8",
            "schema": ranking_schema,
        }
        for e in editions
    ]
    resources.append({
        "name": "passport-ranking-all-editions",
        "title": f"{DATASET_TITLE}, all editions",
        "path": "data/passport-ranking-all-editions.csv",
        "format": "csv",
        "mediatype": "text/csv",
        "encoding": "utf-8",
        "schema": ranking_schema,
    })
    resources.append({
        "name": "countries",
        "title": "Countries",
        "path": "data/countries.csv",
        "format": "csv",
        "mediatype": "text/csv",
        "encoding": "utf-8",
        "schema": frictionless_schema(country_fields, ["iso2"]),
    })
    package = {
        "profile": "tabular-data-package",
        "name": "passport-ranking",
        "title": DATASET_TITLE,
        "description": (
            "Ranking of 193 passports on travel freedom, asset protection, Plan B resilience and quality of life, "
            "with every input value, its year and source, the intermediate component scores, sub-index and composite "
            "scores, ranks and year-on-year rank changes."
        ),
        "version": f"{METHODOLOGY_VERSION}.0",
        "homepage": SITE,
        "keywords": ["passport ranking", "passport index", "passport power", "visa-free travel",
                     "travel freedom", "asset protection", "plan b", "quality of life", "open data"],
        "licenses": [LICENSE],
        "contributors": [
            {"title": "Immigrant Invest", "role": "publisher", "path": "https://immigrantinvest.com/"},
            {"title": "Elena Ruda", "role": "author", "path": "https://immigrantinvest.com/experts/elena-ruda/"},
        ],
        "sources": [{"title": t, "path": u} for i, (t, u) in SOURCES.items() if i not in omitted],
        "third_party_notices": [f"{FATF_ATTRIBUTION} {FATF_DISCLAIMER}"],
        "resources": resources,
    }
    write_json(os.path.join(ROOT, "datapackage.json"), package)


def write_dictionary(fields: list[Field]) -> None:
    lines = [
        "# Data dictionary",
        "",
        "<!-- Generated by scripts/build_dataset.py. Do not edit by hand. -->",
        "",
        "Columns of `data/<edition>/passport-ranking-<edition>.csv` and "
        "`data/passport-ranking-all-editions.csv`. In the JSON files the same values are nested: "
        "a column `travel_freedom_score` is `travel_freedom.score`, and input columns sit under `inputs`.",
        "",
        "Empty cells (JSON `null`) mean the value is missing or not applicable. Scores are on a 0-100 scale "
        "and rounded to 2 decimals unless stated otherwise. Ranks use standard competition ranking "
        "(1, 2, 2, 4). A positive rank change means the country moved up.",
        "",
    ]
    group = None
    for f in fields:
        if f.group != group:
            group = f.group
            lines += [f"## {GROUP_TITLES[group]}", "", "| Column | Type | Source | Description |", "|---|---|---|---|"]
        source = f"[{SOURCES[f.source][0]}]({SOURCES[f.source][1]})" if f.source else ""
        lines.append(f"| `{column(f)}` | {f.type} | {source} | {f.description.replace('|', '/')} |")
        if f is fields[-1] or fields[fields.index(f) + 1].group != group:
            lines.append("")
    lines += ["## Countries (`data/countries.csv`)", "", "| Column | Type | Description |", "|---|---|---|"]
    lines += [f"| `{n}` | {t} | {d} |" for n, t, d in COUNTRY_FIELDS]
    lines.append("")
    os.makedirs(DOCS_DIR, exist_ok=True)
    with open(os.path.join(DOCS_DIR, "data-dictionary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--omit-source", action="append", default=[], choices=sorted(SOURCES),
                        help="leave out the input columns taken from this primary source (repeatable); "
                             "scores derived from it are kept")
    args = parser.parse_args()
    omitted = set(args.omit_source)
    fields = [f for f in FIELDS if f.source not in omitted]

    countries = load_countries()
    checker = Checker()
    header = [column(f) for f in fields]
    all_rows: list[list[Any]] = []
    prev_rows: Optional[dict[str, dict]] = None

    for edition in sorted(EDITIONS):
        rows = read_export(find_raw(f"passport-rating-new-{edition}_*.csv"))
        checker.true(f"{edition}: country set differs from scripts/countries.csv", set(rows) == set(countries))
        check_ranks(checker, edition, rows)
        flat_rows, json_rows = [], []
        for iso in sorted(rows):
            d = rows[iso]
            derived = check_record(checker, edition, iso, d)
            derived["rank_change"] = rank_changes(checker, edition, iso, d, prev_rows.get(iso) if prev_rows else None)
            record = Record(edition, iso, d, countries[iso], derived)
            values = [(f, f.get(record)) for f in fields]
            flat_rows.append([v for _, v in values])
            json_rows.append(nested(values))

        # Rank order reads best: scored countries by rank, then unscored by name.
        order = sorted(range(len(flat_rows)), key=lambda i: (
            json_rows[i]["passport_index"]["rank"] is None,
            json_rows[i]["passport_index"]["rank"] or 0,
            json_rows[i]["country"],
        ))
        flat_rows = [flat_rows[i] for i in order]
        json_rows = [json_rows[i] for i in order]

        base = os.path.join(DATA_DIR, str(edition), f"passport-ranking-{edition}")
        write_csv(base + ".csv", header, flat_rows)
        write_json(base + ".json", {**edition_meta(edition), "countries": json_rows})
        all_rows += flat_rows
        prev_rows = rows

    if checker.errors:
        print(f"{len(checker.errors)} validation error(s):", file=sys.stderr)
        for err in checker.errors[:50]:
            print("  " + err, file=sys.stderr)
        sys.exit(1)

    all_rows.sort(key=lambda row: -row[0])
    write_csv(os.path.join(DATA_DIR, "passport-ranking-all-editions.csv"), header, all_rows)
    write_csv(os.path.join(DATA_DIR, "countries.csv"), [n for n, _, _ in COUNTRY_FIELDS],
              [[c[n] for n, _, _ in COUNTRY_FIELDS] for c in countries.values()])
    write_datapackage(fields, sorted(EDITIONS, reverse=True), omitted)
    write_dictionary(fields)
    print(f"built {len(EDITIONS)} editions x {len(countries)} countries, {len(header)} columns; all checks passed")


if __name__ == "__main__":
    main()
