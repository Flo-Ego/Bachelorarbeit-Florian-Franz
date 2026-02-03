import sqlite3

from pathlib import Path

# Projektwurzel
BASE_DIR = Path(__file__).resolve().parents[2]


DB_PATH = BASE_DIR / "data" / "db" / "events.db"



def build_encoding_map(column):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(f"""
        SELECT DISTINCT {column}
        FROM order_steps_canonical
        WHERE {column} IS NOT NULL
        ORDER BY {column}
    """)
    values = [row[0] for row in cur.fetchall()]
    conn.close()

    return {val: i + 1 for i, val in enumerate(values)}  # 0 = PAD


def build_module_encoding_map():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        SELECT DISTINCT moduleType
        FROM order_steps_canonical
        WHERE moduleType IS NOT NULL
        ORDER BY moduleType
    """)
    modules = [row[0] for row in cur.fetchall()]
    conn.close()

    module_map = {
        "__CAR__": 1,
        "__START__": 2
    }

    next_id = 3
    for m in modules:
        module_map[m] = next_id
        next_id += 1

    return module_map

def build_command_encoding_map():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        SELECT DISTINCT command
        FROM order_steps_canonical
        WHERE command IS NOT NULL AND TRIM(command) != ''
        ORDER BY command
    """)
    commands = [row[0] for row in cur.fetchall()]
    conn.close()

    command_map = {
        "__TRANSPORT__": 1
    }

    next_id = 2
    for c in commands:
        command_map[c] = next_id
        next_id += 1

    return command_map


if __name__ == "__main__":
    type_map = build_encoding_map("type")
    state_map = build_encoding_map("state")
    command_map = build_command_encoding_map()
    module_map = build_module_encoding_map()

    print("type_map:", type_map)
    print("state_map:", state_map)
    print("module_map:", module_map)
    print("command_map:", command_map)
