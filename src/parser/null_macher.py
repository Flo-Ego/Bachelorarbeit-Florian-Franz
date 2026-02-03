import re

from pathlib import Path

# Projektwurzel bestimmen
BASE_DIR = Path(__file__).resolve().parents[2]
CSV_DIR = BASE_DIR / "data" / "csv"

INPUT = CSV_DIR / "mqtt_raw_merged.csv"
OUTPUT = CSV_DIR / "mqtt_raw_merged.csv" 

# matcht:
# """"""""lastCode"""""""": """""""""""
PATTERN = re.compile(r'(["]+lastCode["]+\s*:\s*)(["]+)')

def replace_lastcode(match):
    key = match.group(1)      # z.B. """""""lastCode""""""":
    return f"{key}null"       # replaces ONLY once, no leftovers

with open(INPUT, "r", encoding="utf-8") as f:
    lines = f.readlines()

fixed = [PATTERN.sub(replace_lastcode, line) for line in lines]

with open(OUTPUT, "w", encoding="utf-8") as f:
    f.writelines(fixed)

print("FERTIG!")

