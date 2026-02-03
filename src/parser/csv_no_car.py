import csv
from pathlib import Path

# Projektwurzel sauber bestimmen
BASE_DIR = Path(__file__).resolve().parents[2]

# CSV-Verzeichnis
CSV_DIR = BASE_DIR / "data" / "csv"

datei_pfad = CSV_DIR / "ftagile_cleaned.csv"
neue_datei_pfad = CSV_DIR / "ftagile_no_car.csv"


try:
    # 1. Zeilen einlesen und filtern
    with open(datei_pfad, 'r', encoding='utf-8', newline='') as csv_datei:
        reader = csv.reader(csv_datei, delimiter=';', quotechar='"')
        gefilterte_zeilen = [zeile for zeile in reader 
                             if 'SVR4H77011' not in ';'.join(zeile)]

    # 2. Gefilterte Zeilen zurückschreiben
    with open(neue_datei_pfad, 'w', encoding='utf-8', newline='') as csv_datei:
        writer = csv.writer(csv_datei, delimiter=';', quotechar='"', quoting=csv.QUOTE_MINIMAL)
        writer.writerows(gefilterte_zeilen)

    print(f"Datei gefiltert und in '{neue_datei_pfad}' gespeichert.")

except FileNotFoundError:
    print(f"FEHLER: Die Datei '{datei_pfad}' wurde nicht gefunden.")