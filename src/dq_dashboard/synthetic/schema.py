"""Questionnaire schema shared by the synthetic data generator and (later) rules.yaml.

Every limit used to generate *clean* data sits safely inside the validation limits, so
a correctly written rule never flags a clean record. Planted errors deliberately break
exactly one of these limits.
"""

from __future__ import annotations

# --------------------------------------------------------------------------- geography
#  district -> (latitude, longitude) of an approximate centre point
REGIONS: dict[str, dict[str, tuple[float, float]]] = {
    "Central": {
        "Kampala": (0.35, 32.58), "Wakiso": (0.40, 32.48), "Mukono": (0.35, 32.75),
        "Masaka": (-0.33, 31.73), "Mpigi": (0.23, 32.33),
    },
    "Eastern": {
        "Jinja": (0.44, 33.20), "Mbale": (1.08, 34.18), "Soroti": (1.71, 33.61),
        "Tororo": (0.69, 34.18), "Iganga": (0.61, 33.47),
    },
    "Northern": {
        "Gulu": (2.78, 32.30), "Lira": (2.25, 32.90), "Arua": (3.02, 30.91),
        "Kitgum": (3.29, 32.88), "Moroto": (2.53, 34.66),
    },
    "Western": {
        "Mbarara": (-0.61, 30.65), "Kabarole": (0.65, 30.27), "Kasese": (0.18, 30.08),
        "Hoima": (1.43, 31.35), "Kabale": (-1.25, 29.99),
    },
}
# Household ID prefixes. Explicit, because first-three-letters collides
# (Mbale/Mbarara -> MBA, Kabale/Kabarole -> KAB).
DISTRICT_CODES = {
    "Kampala": "KLA", "Wakiso": "WAK", "Mukono": "MUK", "Masaka": "MSK", "Mpigi": "MPG",
    "Jinja": "JIN", "Mbale": "MBL", "Soroti": "SOR", "Tororo": "TOR", "Iganga": "IGA",
    "Gulu": "GUL", "Lira": "LIR", "Arua": "ARU", "Kitgum": "KIT", "Moroto": "MOR",
    "Mbarara": "MBR", "Kabarole": "KBR", "Kasese": "KAS", "Hoima": "HOI", "Kabale": "KBL",
}
ENUMERATORS_PER_REGION = 5
GPS_JITTER = 0.05

# Relative income level by region (multiplies BASE_MONTHLY_INCOME)
REGION_INCOME_FACTOR = {"Central": 1.3, "Eastern": 0.85, "Northern": 0.7, "Western": 1.0}
BASE_MONTHLY_INCOME = 450_000  # UGX, median household income
INCOME_SIGMA = 0.6             # log-scale spread of clean incomes
INCOME_CLIP = (0.15, 6.0)      # clean incomes stay within these multiples of the median

# --------------------------------------------------------------------------- categories
SEX = ["Female", "Male"]
MARITAL_STATUS = ["Never married", "Married", "Divorced/Separated", "Widowed"]
YES_NO = ["Yes", "No"]
WATER_SOURCE = ["Piped", "Borehole", "Protected well", "Unprotected well",
                "Surface water", "Rainwater"]
# Avoid answer labels such as "None" or "NA": pandas reads them as missing values.
TOILET_TYPE = ["Flush", "VIP latrine", "Pit latrine", "No facility"]
ROOF_MATERIAL = ["Iron sheets", "Tiles", "Thatch", "Other"]

HOUSING_SECTION = ["main_water_source", "toilet_type", "roof_material"]

# --------------------------------------------------------------------------- validation limits
# (min, max) inclusive. These are the values rules.yaml will use.
VALID_RANGES: dict[str, tuple[float, float]] = {
    "resp_age": (15, 99),
    "hh_size": (1, 20),
    "children_under5": (0, 15),
    "land_acres": (0.1, 1000),
    "num_cattle": (0, 500),
    "monthly_income_ugx": (0, 50_000_000),
    "gps_lat": (-1.5, 4.3),
    "gps_lon": (29.5, 35.1),
}
REQUIRED_FIELDS = ["resp_age", "resp_sex", "marital_status", "hh_size",
                   "monthly_income_ugx", *HOUSING_SECTION]
ADULT_AGE = 18                       # ever-married respondents must be at least this age
DURATION_LIMITS_MIN = (15, 180)      # plausible interview length in minutes

# Skip logic: (gate question, value that opens the follow-up, follow-up question)
SKIP_PATTERNS = [
    ("owns_land", "Yes", "land_acres"),
    ("has_livestock", "Yes", "num_cattle"),
]

# --------------------------------------------------------------------------- clean-data generation limits
CLEAN_AGE = (18, 85)
CLEAN_HH_SIZE = (1, 12)
CLEAN_DURATION_MIN = (20, 90)
CLEAN_LAND_ACRES = (0.25, 50)
CLEAN_CATTLE = (0, 30)
FIELDWORK_START = "2026-09-01"
FIELDWORK_DAYS = 21

# --------------------------------------------------------------------------- uploads and workload
# A tablet normally syncs within a day of the interview. Later than this is a timeliness issue.
MAX_UPLOAD_HOURS = 72
CLEAN_UPLOAD_HOURS = (0.1, 24)       # clean sync delay, hours after the interview ends
LATE_UPLOAD_DAYS = (5, 20)           # planted late uploads
# Each enumerator is assigned more households than an average share of the sample,
# so progress is measurable (most are part-way through when the data is exported).
TARGET_FACTOR = (1.05, 1.30)

# --------------------------------------------------------------------------- column order
COLUMNS = [
    "record_id", "instance_uuid", "hh_id", "region", "district", "enumerator_id",
    "start_time", "end_time", "submitted_at", "gps_lat", "gps_lon",
    "resp_age", "resp_sex", "marital_status", "hh_size", "children_under5",
    "owns_land", "land_acres", "has_livestock", "num_cattle", "monthly_income_ugx",
    "main_water_source", "toilet_type", "roof_material",
]

VARIABLE_LABELS = {
    "record_id": "Submission ID",
    "instance_uuid": "Device instance UUID",
    "hh_id": "Household ID",
    "region": "Region",
    "district": "District",
    "enumerator_id": "Enumerator ID",
    "start_time": "Interview start time",
    "end_time": "Interview end time",
    "submitted_at": "Time received on the server",
    "gps_lat": "GPS latitude",
    "gps_lon": "GPS longitude",
    "resp_age": "Respondent age (years)",
    "resp_sex": "Respondent sex",
    "marital_status": "Respondent marital status",
    "hh_size": "Number of household members",
    "children_under5": "Children under 5 in household",
    "owns_land": "Household owns agricultural land",
    "land_acres": "Land owned (acres)",
    "has_livestock": "Household keeps livestock",
    "num_cattle": "Number of cattle owned",
    "monthly_income_ugx": "Household monthly income (UGX)",
    "main_water_source": "Main source of drinking water",
    "toilet_type": "Type of toilet facility",
    "roof_material": "Main roofing material",
}

# Categorical columns stored as labelled integers in the Stata export
LABELLED_COLUMNS = {
    "region": list(REGIONS),
    "resp_sex": SEX,
    "marital_status": MARITAL_STATUS,
    "owns_land": YES_NO,
    "has_livestock": YES_NO,
    "main_water_source": WATER_SOURCE,
    "toilet_type": TOILET_TYPE,
    "roof_material": ROOF_MATERIAL,
}

# Error categories planted by the generator (5 rule types + duplicates + outliers + late uploads)
ERROR_CATEGORIES = ["range", "consistency", "missing", "skip_logic", "duration",
                    "duplicate", "outlier", "timeliness"]
