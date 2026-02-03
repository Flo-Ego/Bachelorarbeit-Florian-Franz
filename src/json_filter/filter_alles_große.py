import json

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]

#INPUT = "zeitbestimmte.json"
INPUT =  BASE_DIR / "data" / "json" / "ftagile_without_duplicate_payloads.json"      #Originaldatei
OUTPUT =  BASE_DIR / "data" / "json" / "ftagile_filtered.json"             # neue Datei ohne die blockierten Topics

# Topics, die GELÖSCHT werden sollen
BLOCKLIST = {
    #Sensoren eher unwichtig
    "/j1/txt/1/i/ldr", #Helligkeitssensor
    "/j1/txt/1/i/bme680", # Umweltsensor
    "/j1/txt/1/c/cam", # Cam
    "/j1/txt/1/c/ldr", #""
    "/j1/txt/1/c/bme680", #""
    
    #Module groß muss ich noch schauen
    "module/v1/ff/SVR3QL1089/connection",
    "module/v1/ff/SVR4H77011/connection",
    "module/v1/ff/SVR4H73901/connection",
    "module/v1/ff/SVR4H92774/connection",
    "module/v1/ff/SVR4H88474/connection",
    "ccu/pairing/state",
    
    #Auto
    "fts/v1/ff/ylK4/connection",
    "ccu/pairing/pair_fts", #number "ylK4"
    #"fts/v1/ff/ylK4/order", # was hat das auto gemacht sehr wichtig 40

    #Kaputt
    "fts/v1/ff/ylK4/state",
    "module/v1/ff/NodeRed/SVR4H77011/state",
    "ccu/state/stock",
    "/j1/txt/1/f/i/stock",
    "module/v1/ff/NodeRed/SVR4H92774/state",
    "module/v1/ff/SVR3QL1089/state",
    "module/v1/ff/SVR4H77011/state",
    "module/v1/ff/SVR4H73901/state",
    "module/v1/ff/SVR4H92774/state",

    "\"\"\"\"red\"\"\"\":false",
    "\"\"\"\"hasCalibration\"\"\"\":true}",

    #NodeRed
    "module/v1/ff/NodeRed/SVR4H77011/connection",
    "module/v1/ff/NodeRed/status",
    "module/v1/ff/NodeRed/SVR4H92774/connection",
    "module/v1/ff/NodeRed/SVR4H92774/order", #interessant für types maybe
    "module/v1/ff/NodeRed/SVR4H77011/order",
    "module/v1/ff/NodeRed/SVR4H92774/factsheet",
    "module/v1/ff/NodeRed/SVR4H77011/factsheet",


    #Layout immer 5
    "ccu/state/layout", #5
    "ccu/state/config", #5
    "ccu/state/flows", #5
    "/j1/txt/1/f/i/config/hbw", # aber nur 2 Timestamps

    #Missmatch 
    "ccu/state/version-mismatch",

    #Orders
    "ccu/order/completed", # 4 Leer und 12 gefüllt alle gefüllten gleich
    "/j1/txt/1/f/o/order",
    "/j1/txt/1/f/i/order", #Prozess oder Waiting. Bei prozess einmal blau und ein mal rot
    "ccu/order/request", #welcher Type wann. Sehr wichtig 12 davon
    "ccu/order/response", # weg sehr cool 12 davon
    "module/v1/ff/SVR4H92774/order", # DPS order mit history 8
    "module/v1/ff/SVR4H73901/order", #HBW orders 10
    "module/v1/ff/SVR3QL1089/order", # Drill order 12
    "module/v1/ff/SVR4H88474/order", # Mill order 10
    "module/v1/ff/SVR4H77011/order", #AIQS order 13
    "ccu/order/active", #auch interessant

    #Aufbau Module immer 5 #DPS
    "module/v1/ff/SVR4H92774/factsheet", #AIQS 
    "module/v1/ff/SVR4H77011/factsheet", #Vom system
    "module/v1/ff/SVR4H88474/factsheet", #MILL
    "module/v1/ff/SVR3QL1089/factsheet", #Drill
    "module/v1/ff/SVR4H73901/factsheet", #HBW
    "fts/v1/ff/ylK4/factsheet", #Auto

    #Status MILL
    "module/v1/ff/SVR4H88474/state",

    #InstantAction
    "fts/v1/ff/ylK4/instantAction", # Auto clearn und factsheet abgrufen
    "module/v1/ff/SVR4H92774/instantAction", #AIQS


    #Statusmeldungen
    "/j1/txt/1/i/broadcast",
}



def filter_topics(input_file, output_file):
    # ganze Datei laden (Liste von Events)
    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # nur Events behalten, deren Topic NICHT in der Blockliste steht
    filtered = [event for event in data if event.get("topic") not in BLOCKLIST] # and not str(event.get("timestamp","")).startswith("2025-10-17T09") and not str(event.get("timestamp","")).startswith ("2025-10-24")]

    # zurückschreiben
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(filtered, f, indent=2, ensure_ascii=False)

    print(f"Fertig! {len(filtered)} Events gespeichert in: {output_file}")


if __name__ == "__main__":
    filter_topics(INPUT, OUTPUT)
