# predict_order_timeline.py
import sqlite3
import math
from pathlib import Path
from datetime import timedelta

import torch
import pandas as pd

import numpy as np

from dataset_step1 import OrderStepsDataset
from encoding_maps import build_encoding_map, build_module_encoding_map, build_command_encoding_map
from collate_fn import collate_orders
from model_step1 import OrderTransformer



#HOLDOUT_ORDER = "e60bf16c-d15e-402c-bc3b-5a46f56e54b6"
EVAL_LIMIT = 50  
SKIP_SYNTH = True
BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"
MODEL_DIR = Path(__file__).resolve().parent

WITHOUT_SYNTH_BEST = MODEL_DIR / "transformer_duration_without_synth_best.pt"
WITHOUT_SYNTH_LAST = MODEL_DIR / "transformer_duration_without_synth.pt"

WITH_SYNTH_BEST = MODEL_DIR / "transformer_duration_with_synth_best.pt"
WITH_SYNTH_LAST = MODEL_DIR / "transformer_duration_with_synth.pt"

MODEL_PATH_WITHOUT_SYNTH = WITHOUT_SYNTH_BEST if WITHOUT_SYNTH_BEST.exists() else WITHOUT_SYNTH_LAST
MODEL_PATH_WITH_SYNTH = WITH_SYNTH_BEST if WITH_SYNTH_BEST.exists() else WITH_SYNTH_LAST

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

def evaluate_orders(ds, order_ids, type_map, state_map, module_map, command_map, model, device, skip_synth: bool):
    all_out = []

    for oid in order_ids:
        idx = ds.order_ids.index(oid)
        sample = ds[idx]
        steps = list(sample["steps"])

        if skip_synth:
            src0 = steps[0].get("src") if steps else None
            if src0 != "canonical":
                continue

        df = evaluate_one_order(
            oid, ds, type_map, state_map, module_map, command_map, model, device
        )
        if df is not None:
            all_out.append(df)

    if not all_out:
        return pd.DataFrame(), pd.DataFrame()

    step_preds = pd.concat(all_out, ignore_index=True)

    order_preds = (
        step_preds.groupby("orderId", as_index=False)
        .agg(
            true_order_duration=("true_duration_sec", "sum"),
            pred_order_duration=("pred_duration_sec", "sum"),
        )
    )

    return step_preds, order_preds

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

    # Maps
    type_map = build_encoding_map("type")
    state_map = build_encoding_map("state")
    module_map = build_module_encoding_map()
    command_map = build_command_encoding_map()


        # Dataset
    ds = OrderStepsDataset(DB_PATH)

    # denselben Split wie im Training nachbauen
    SEED = 42
    VAL_RATIO = 0.15
    TEST_RATIO = 0.3
    FORCE_TEST_ORDER = "45db9263-86fb-44a9-9a74-0363f24ac95c"

    def is_canonical_order(ds_obj, idx):
        sample = ds_obj[idx]
        steps = sample.get("steps", [])
        if not steps:
            return False
        return steps[0].get("src") == "canonical"

    canonical_idx = []
    forced_test_idx = None

    for i, oid in enumerate(ds.order_ids):
        if not is_canonical_order(ds, i):
            continue

        if oid == FORCE_TEST_ORDER:
            forced_test_idx = i
            continue

        canonical_idx.append(i)

    g = torch.Generator()
    g.manual_seed(SEED)
    perm = torch.randperm(len(canonical_idx), generator=g).tolist()
    canonical_idx = [canonical_idx[i] for i in perm]

    n = len(canonical_idx)
    n_test = max(1, int(n * TEST_RATIO))
    n_val = max(1, int(n * VAL_RATIO))
    n_train = n - n_val - n_test

    train_idx = canonical_idx[:n_train]
    val_idx = canonical_idx[n_train:n_train + n_val]
    test_idx = canonical_idx[n_train + n_val:]

    if forced_test_idx is not None:
        test_idx = [forced_test_idx] + test_idx

    test_order_ids = [ds.order_ids[i] for i in test_idx]

    print("Anzahl test_idx:", len(test_idx))
    print("Anzahl test_order_ids:", len(test_order_ids))
    print("test_order_ids:", test_order_ids)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def load_model(model_path, type_map, state_map, module_map, command_map, device):
        model = OrderTransformer(
            num_types=len(type_map),
            num_states=len(state_map),
            num_modules=len(module_map),
            num_commands=len(command_map),
            d_model=32,
        ).to(device)

        model.load_state_dict(torch.load(model_path, map_location=device))
        model.eval()
        return model

    canonical_order_ids = list(test_order_ids)

    if FORCE_SHOW_ORDER in canonical_order_ids:
        canonical_order_ids.remove(FORCE_SHOW_ORDER)
        canonical_order_ids.insert(0, FORCE_SHOW_ORDER)
    else:
        print("WARN: FORCE_SHOW_ORDER not in test_order_ids:", FORCE_SHOW_ORDER)

    if EVAL_LIMIT is not None:
        canonical_order_ids = canonical_order_ids[:EVAL_LIMIT]

        print("loading model WITHOUT synth:", MODEL_PATH_WITHOUT_SYNTH)
    print("loading model WITH synth:", MODEL_PATH_WITH_SYNTH)

    model_without_synth = load_model(
        MODEL_PATH_WITHOUT_SYNTH, type_map, state_map, module_map, command_map, device
    )
    model_with_synth = load_model(
        MODEL_PATH_WITH_SYNTH, type_map, state_map, module_map, command_map, device
    )

    # Beide Modelle auf exakt dem gleichen canonical Testset evaluieren
    step_preds_without_synth, order_preds_without_synth = evaluate_orders(
        ds=ds,
        order_ids=canonical_order_ids,
        type_map=type_map,
        state_map=state_map,
        module_map=module_map,
        command_map=command_map,
        model=model_without_synth,
        device=device,
        skip_synth=True,
    )

    step_preds_with_synth, order_preds_with_synth = evaluate_orders(
        ds=ds,
        order_ids=canonical_order_ids,
        type_map=type_map,
        state_map=state_map,
        module_map=module_map,
        command_map=command_map,
        model=model_with_synth,
        device=device,
        skip_synth=True,
    )

    print()
    print("===== OHNE SYNTH TRAINIERT =====")
    print("Step-MAE:", np.mean(np.abs(step_preds_without_synth["true_duration_sec"] - step_preds_without_synth["pred_duration_sec"])))
    print("Step-RMSE:", np.sqrt(np.mean((step_preds_without_synth["true_duration_sec"] - step_preds_without_synth["pred_duration_sec"]) ** 2)))
    print("Order-MAE:", np.mean(np.abs(order_preds_without_synth["true_order_duration"] - order_preds_without_synth["pred_order_duration"])))
    print("Order-RMSE:", np.sqrt(np.mean((order_preds_without_synth["true_order_duration"] - order_preds_without_synth["pred_order_duration"]) ** 2)))

    print()
    print("===== MIT SYNTH TRAINIERT =====")
    print("Step-MAE:", np.mean(np.abs(step_preds_with_synth["true_duration_sec"] - step_preds_with_synth["pred_duration_sec"])))
    print("Step-RMSE:", np.sqrt(np.mean((step_preds_with_synth["true_duration_sec"] - step_preds_with_synth["pred_duration_sec"]) ** 2)))
    print("Order-MAE:", np.mean(np.abs(order_preds_with_synth["true_order_duration"] - order_preds_with_synth["pred_order_duration"])))
    print("Order-RMSE:", np.sqrt(np.mean((order_preds_with_synth["true_order_duration"] - order_preds_with_synth["pred_order_duration"]) ** 2)))

    print()
    print("===== STEP-VORHERSAGEN OHNE SYNTH =====")
    print(
        step_preds_without_synth[
            ["orderId", "step_index", "true_duration_sec", "pred_duration_sec"]
        ].head(90)
    )

    print()
    print("===== STEP-VORHERSAGEN MIT SYNTH =====")
    print(
        step_preds_with_synth[
            ["orderId", "step_index", "true_duration_sec", "pred_duration_sec"]
        ].head(90)
    )

if __name__ == "__main__":
    main()
