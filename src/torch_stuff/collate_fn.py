import torch
import math

PAD_VALUE = 0.0


def collate_orders(batch, type_map, state_map, module_map, command_map):
    batch_size = len(batch)
    seq_lengths = [len(sample["steps"]) for sample in batch]
    max_len = max(seq_lengths)

    # vorher 9, jetzt +8 FTS Features = 17
    feature_dim = 17

    x = torch.full(
        (batch_size, max_len, feature_dim),
        PAD_VALUE,
        dtype=torch.float32
    )

    attention_mask = torch.zeros(
        (batch_size, max_len),
        dtype=torch.bool
    )

    y_duration = torch.full(
        (batch_size, max_len),
        PAD_VALUE,
        dtype=torch.float32
    )

    for i, sample in enumerate(batch):
        for j, step in enumerate(sample["steps"]):

            # --- Encoding ---
            type_id = type_map.get(step.get("type"), 0)

            raw_state = step.get("state")
            if step.get("_force_finished"):
                raw_state = "FINISHED"
            state_id = state_map.get(raw_state, 0)

            raw_module = step.get("moduleType")
            if raw_module is None:
                module_id = module_map.get("__CAR__", 0)
            else:
                module_id = module_map.get(raw_module, 0)

            raw_command = step.get("command")
            if raw_command is None or (isinstance(raw_command, str) and raw_command.strip() == ""):
                raw_command = "__TRANSPORT__"
            command_id = command_map.get(raw_command, 0)

            raw_source = step.get("source")
            raw_target = step.get("target")

            if raw_source == "START":
                raw_source = "__START__"
            if raw_target == "START":
                raw_target = "__START__"

            source_id = module_map.get(raw_source, 0) if raw_source is not None else 0
            target_id = module_map.get(raw_target, 0) if raw_target is not None else 0

            has_dependency = 1.0 if step.get("dependentActionId") is not None else 0.0

            # --- Target: duration (log1p) ---
            duration = step.get("duration") or 0.0
            if not isinstance(duration, (int, float)) or not math.isfinite(duration):
                duration = 0.0
            duration = max(0.0, float(duration))
            duration = math.log1p(duration)
            y_duration[i, j] = float(duration)

            # --- dt_from_prev (log1p) ---
            dt_from_prev = step.get("dt_from_prev")
            if dt_from_prev is None or (isinstance(dt_from_prev, float) and not math.isfinite(dt_from_prev)):
                dt_from_prev = 0.0
            dt_from_prev = max(0.0, float(dt_from_prev))
            dt_from_prev = math.log1p(dt_from_prev)

            # --- step_index_norm ---
            seq_len_i = len(sample["steps"])
            step_index_norm = (j / (seq_len_i - 1)) if seq_len_i > 1 else 0.0

            # --- FTS Features (NEW) ---
            fts_snapshot = float(step.get("fts_snapshot_count", 0) or 0)
            fts_node_changes = float(step.get("fts_node_change_count", 0) or 0)
            fts_unique_nodes = float(step.get("fts_unique_nodes_count", 0) or 0)

            fts_driving_false_ratio = float(step.get("fts_driving_false_ratio", 0.0) or 0.0)
            fts_waiting_ratio = float(step.get("fts_waiting_ratio", 0.0) or 0.0)

            fts_turn = float(step.get("fts_turn_count", 0) or 0)
            fts_pass = float(step.get("fts_pass_count", 0) or 0)
            fts_dock = float(step.get("fts_dock_count", 0) or 0)

            fts_span_sec = step.get("fts_span_sec") or 0.0
            fts_span_sec = max(0.0, float(fts_span_sec))
            fts_span_sec_log = math.log1p(fts_span_sec)


            # Ratios clampen (Sicherheit)
            fts_driving_false_ratio = min(1.0, max(0.0, fts_driving_false_ratio))
            fts_waiting_ratio = min(1.0, max(0.0, fts_waiting_ratio))

            fts_snapshot = math.log1p(max(0.0, fts_snapshot))
            fts_node_changes = math.log1p(max(0.0, fts_node_changes))
            fts_unique_nodes = math.log1p(max(0.0, fts_unique_nodes))
            fts_turn = math.log1p(max(0.0, fts_turn))
            fts_pass = math.log1p(max(0.0, fts_pass))
            fts_dock = math.log1p(max(0.0, fts_dock))

            x[i, j] = torch.tensor([
                float(type_id),
                float(state_id),
                float(module_id),
                float(command_id),
                float(source_id),
                float(step_index_norm),
                float(target_id),
                float(has_dependency),

                float(fts_snapshot),
                float(fts_node_changes),
                float(fts_unique_nodes),
                float(fts_driving_false_ratio),
                float(fts_waiting_ratio),
                float(fts_turn),
                float(fts_pass),
                float(fts_dock),

                float(fts_span_sec_log),
            ], dtype=torch.float32)

            attention_mask[i, j] = True

    return {
        "x": x,
        "y_duration": y_duration,
        "attention_mask": attention_mask,
        "seq_lengths": torch.tensor(seq_lengths, dtype=torch.long)
    }
