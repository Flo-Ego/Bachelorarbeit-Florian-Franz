# predict_order_timeline.py
import sqlite3
import math
from pathlib import Path
from datetime import timedelta

import torch
import pandas as pd

from dataset_step1 import OrderStepsDataset
from encoding_maps import build_encoding_map, build_module_encoding_map, build_command_encoding_map
from collate_fn import collate_orders
from model_step1 import OrderTransformer



#HOLDOUT_ORDER = "e60bf16c-d15e-402c-bc3b-5a46f56e54b6"
EVAL_LIMIT = 50  
SKIP_SYNTH = False
BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"
MODEL_DIR = Path(__file__).resolve().parent

BEST_MODEL_PATH = MODEL_DIR / "transformer_duration_best.pt"
LAST_MODEL_PATH = MODEL_DIR / "transformer_duration.pt"
MODEL_PATH = BEST_MODEL_PATH if BEST_MODEL_PATH.exists() else LAST_MODEL_PATH

FORCE_SHOW_ORDER = "07f98b75-ab44-4dd3-8de8-33a8e2985902"

def safe_gap_seconds(step) -> float:
    """Gap (Stop->Start) in seconds, from DB field dt_end_to_start."""
    g = step.get("dt_end_to_start")
    if g is None:
        return 0.0
    g = float(g)
    if g < 0:
        return 0.0
    return g


def get_t0_step(order_id: str) -> pd.Timestamp:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        """
        SELECT orderId, t0_step
        FROM orders
        WHERE orderId = ?
        """,
        conn,
        params=(order_id,),
    )
    conn.close()

    if df.empty:
        raise ValueError(f"Order nicht in orders Tabelle gefunden: {order_id}")

    t0 = pd.to_datetime(df.loc[0, "t0_step"], errors="coerce")
    if pd.isna(t0):
        raise ValueError("t0_step ist NULL oder nicht parsebar.")
    return t0


def build_prereq_graph(steps):
    """
    prereq[i] = list of indices that must finish before i can start,
    based on dependentActionId referencing a stepId.
    """
    action_to_idx = {}
    for i, s in enumerate(steps):
        key = s.get("stepId")
        if key is None:
            key = s.get("step_index")
        if key is None:
            key = i
        action_to_idx[key] = i

    prereq = {i: [] for i in range(len(steps))}
    missing = 0

    for i, s in enumerate(steps):
        dep = s.get("dependentActionId")
        if dep is None:
            continue
        if dep in action_to_idx:
            prereq[i].append(action_to_idx[dep])
        else:
            missing += 1

    return prereq, missing


def compute_timeline(steps, pred_sec, t0_dt, prereq):
    """
    Timeline rule:
    - Step 0 starts at t0_dt
    - Step i>0 starts after previous step end + dt_end_to_start[i]
    - plus: starts after all dependency ends (max)
    """
    n = len(steps)
    started = [None] * n
    stopped = [None] * n
    visiting = set()

    def compute_times(i: int):
        if started[i] is not None:
            return started[i], stopped[i]

        if i in visiting:
            st = t0_dt
            en = st + timedelta(seconds=float(max(pred_sec[i], 0.0)))
            started[i], stopped[i] = st, en
            return st, en

        visiting.add(i)

        # base sequential start + gap
        if i == 0:
            st = t0_dt
        else:
            _, prev_end = compute_times(i - 1)
            st = prev_end

        # deps barrier
        for p in prereq[i]:
            _, p_end = compute_times(p)
            if p_end > st:
                st = p_end

        dur = float(max(pred_sec[i], 0.0))
        en = st + timedelta(seconds=dur)

        visiting.remove(i)
        started[i], stopped[i] = st, en
        return st, en

    for i in range(n):
        compute_times(i)

    return started, stopped



def evaluate_one_order(order_id: str, ds, type_map, state_map, module_map, command_map, model, device):
    idx = ds.order_ids.index(order_id)
    sample = ds[idx]
    steps = list(sample["steps"])

    if SKIP_SYNTH:
        src0 = steps[0].get("src") if steps else None
        if src0 != "canonical":
            return None  

    batch = collate_orders([sample], type_map, state_map, module_map, command_map)
    x = batch["x"].to(device)
    attention_mask = batch["attention_mask"].to(device)

    with torch.no_grad():
        pred_log_full = model(x, attention_mask)[0]  # (L,)

    pred_sec_full = torch.expm1(pred_log_full).clamp_min(0).cpu().numpy()
    mask = attention_mask[0].cpu().numpy()
    pred_sec = pred_sec_full[mask]

    steps = steps[:len(pred_sec)]

    true_duration_sec = (
        pd.Series([s.get("duration") for s in steps], dtype="object")
          .pipe(pd.to_numeric, errors="coerce")
          .fillna(0.0).clip(lower=0.0)
          .to_numpy()
    )


    try:
        t0_dt = get_t0_step(order_id).to_pydatetime()
        prereq, _ = build_prereq_graph(steps)
        started, stopped = compute_timeline(steps, pred_sec, t0_dt, prereq)
    except Exception:
        started = [pd.NaT] * len(steps)
        stopped = [pd.NaT] * len(steps)


    out = pd.DataFrame({
        "orderId": order_id,
        "src": [s.get("src") for s in steps],
        "step_index": [s.get("step_index") for s in steps],
        "type": [s.get("type") for s in steps],
        "command": [s.get("command") for s in steps],
        "source": [s.get("source") for s in steps],
        "target": [s.get("target") for s in steps],
        "pred_duration_sec": pred_sec,
        "true_duration_sec": true_duration_sec,
        "startedAt_prediction": started,
        "stoppedAt_prediction": stopped,
    })

    out["abs_error_sec"] = (out["pred_duration_sec"] - out["true_duration_sec"]).abs()
    out["sq_error_sec2"] = (out["pred_duration_sec"] - out["true_duration_sec"]) ** 2
    return out


def main():
   

 #   t0 = get_t0_step(HOLDOUT_ORDER)
    print("RUNNING FILE:", __file__)
    print("DB_PATH:", DB_PATH)
    print("loading model:", MODEL_PATH)

    # Maps
    type_map = build_encoding_map("type")
    state_map = build_encoding_map("state")
    module_map = build_module_encoding_map()
    command_map = build_command_encoding_map()

    # Dataset
    ds = OrderStepsDataset(DB_PATH)

    # Model
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = OrderTransformer(
        num_types=len(type_map),
        num_states=len(state_map),
        num_modules=len(module_map),
        num_commands=len(command_map),
        d_model=32,
    ).to(device)

    model.load_state_dict(torch.load(MODEL_PATH, map_location=device))
    model.eval()

    order_ids = list(ds.order_ids)

    if FORCE_SHOW_ORDER in order_ids:
        order_ids.remove(FORCE_SHOW_ORDER)
        order_ids.insert(0, FORCE_SHOW_ORDER)
    else:
        print("WARN: FORCE_SHOW_ORDER not in ds.order_ids:", FORCE_SHOW_ORDER)

    if EVAL_LIMIT is not None:
        order_ids = order_ids[:EVAL_LIMIT]

    all_out = []
    for oid in order_ids:
        df = evaluate_one_order(oid, ds, type_map, state_map, module_map, command_map, model, device)
        if df is None:
            continue
        all_out.append(df)

    if not all_out:
        print("No orders evaluated (maybe filtered out).")
        return

    results = pd.concat(all_out, ignore_index=True)

    # Aggregierte Metriken (das brauchst du für deine Arbeit)
    mae = results["abs_error_sec"].mean()
    rmse = math.sqrt(results["sq_error_sec2"].mean())
    print("Evaluated orders:", results["orderId"].nunique())
    print("Evaluated steps:", len(results))
    print("MAE sec:", mae)
    print("RMSE sec:", rmse)

    print("\nMAE by type:")
    print(results.groupby("type")["abs_error_sec"].mean().sort_values())

    print("\nMAE by order (worst 5):")
    print(results.groupby("orderId")["abs_error_sec"].mean().sort_values(ascending=False).head(5))

   # --- FORCED ORDER OUTPUT ---
    if FORCE_SHOW_ORDER in results["orderId"].unique():
        print("\n--- FORCED ORDER VIEW ---")
        print("orderId:", FORCE_SHOW_ORDER)
        print(
            results[results["orderId"] == FORCE_SHOW_ORDER]
            .sort_values("step_index")
            .reset_index(drop=True)
        )
    else:
        print(f"\nOrder {FORCE_SHOW_ORDER} war nicht in den evaluierten Orders enthalten.")

    # Beispielausgabe: erste evaluierte Order
    first_order = results["orderId"].iloc[0]
    print("\nExample order:", first_order)
    print(results[results["orderId"] == first_order].head(50))

if __name__ == "__main__":
    main()
