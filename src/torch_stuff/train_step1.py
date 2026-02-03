import math
from pathlib import Path

import torch
from torch.utils.data import DataLoader, Subset

from dataset_step1 import OrderStepsDataset
from encoding_maps import build_encoding_map, build_module_encoding_map, build_command_encoding_map
from collate_fn import collate_orders
from model_step1 import OrderTransformer

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "db" / "events.db"

FORCE_TEST_ORDER = "45db9263-86fb-44a9-9a74-0363f24ac95c"

SEED = 42
BATCH_SIZE = 8
LR = 1e-3
NUM_EPOCHS = 10

VAL_RATIO = 0.15
TEST_RATIO = 0.15

# Optional: nur echte Orders trainieren/evaluieren
ONLY_CANONICAL = False

MODEL_DIR = Path(__file__).resolve().parent
MODEL_PATH = MODEL_DIR / "transformer_duration.pt"
BEST_MODEL_PATH = MODEL_DIR / "transformer_duration_best.pt"



type_map = build_encoding_map("type")
state_map = build_encoding_map("state")
module_map = build_module_encoding_map()
command_map = build_command_encoding_map()


ds = OrderStepsDataset(DB_PATH)


def is_canonical_order(ds_obj: OrderStepsDataset, idx: int) -> bool:
    """
    Prüft anhand des ersten Steps, aus welcher Quelle die Order kommt.
    (dataset_step1.py fügt 'src' hinzu: canonical / backup_deleted / synth)
    """
    sample = ds_obj[idx]
    steps = sample.get("steps", [])
    if not steps:
        return False
    return steps[0].get("src") == "canonical"



idx_all = []
forced_test_idx = None
for i, oid in enumerate(ds.order_ids):
    if ONLY_CANONICAL and not is_canonical_order(ds, i):
        continue

    # diese Order merken wir uns als forced test
    if oid == FORCE_TEST_ORDER:
        forced_test_idx = i
        continue  # nicht in idx_all, damit sie nie in train/val landet

    idx_all.append(i)


if len(idx_all) < 3:
    raise ValueError(
        f"Zu wenig Orders nach Filter/Split. idx_all={len(idx_all)} "
        f"(ONLY_CANONICAL={ONLY_CANONICAL})"
    )

# deterministisch shufflen
g = torch.Generator()
g.manual_seed(SEED)
perm = torch.randperm(len(idx_all), generator=g).tolist()
idx_all = [idx_all[i] for i in perm]

n = len(idx_all)
n_test = max(1, int(n * TEST_RATIO))
n_val = max(1, int(n * VAL_RATIO))
n_train = n - n_val - n_test
if n_train < 1:
    raise ValueError(f"Split ergibt n_train={n_train}. Reduziere VAL_RATIO/TEST_RATIO.")

train_idx = idx_all[:n_train]
val_idx = idx_all[n_train:n_train + n_val]
test_idx = idx_all[n_train + n_val:]
test_idx = [forced_test_idx] + test_idx

train_ds = Subset(ds, train_idx)
val_ds = Subset(ds, val_idx)
test_ds = Subset(ds, test_idx)

print("Orders total (filtered):", n)
print("Train/Val/Test:", len(train_ds), len(val_ds), len(test_ds))


def _collate(batch):
    return collate_orders(batch, type_map, state_map, module_map, command_map)


train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True, collate_fn=_collate)
val_loader = DataLoader(val_ds, batch_size=BATCH_SIZE, shuffle=False, collate_fn=_collate)
test_loader = DataLoader(test_ds, batch_size=BATCH_SIZE, shuffle=False, collate_fn=_collate)


# ---------------------------
# Model + Optimizer
# ---------------------------
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

model = OrderTransformer(
    num_types=len(type_map),
    num_states=len(state_map),
    num_modules=len(module_map),
    num_commands=len(command_map),
    d_model=32
).to(device)

optimizer = torch.optim.Adam(model.parameters(), lr=LR)

best_val_loss = float("inf")


def masked_mse(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    # mask: True = valid step
    diff2 = (pred - target) ** 2
    return diff2[mask].mean()


def eval_loader(loader: DataLoader) -> float:
    model.eval()
    running = 0.0
    seen = 0
    with torch.no_grad():
        for batch in loader:
            x = batch["x"].to(device)
            attn = batch["attention_mask"].to(device)
            y = batch["y_duration"].to(device)

            pred = model(x, attn)
            loss = masked_mse(pred, y, attn)

            running += float(loss.item())
            seen += 1
    return running / max(seen, 1)



for epoch in range(NUM_EPOCHS):
    model.train()
    running = 0.0
    seen = 0

    for step, batch in enumerate(train_loader):
        x = batch["x"].to(device)
        attn = batch["attention_mask"].to(device)
        y = batch["y_duration"].to(device)

        pred = model(x, attn)
        loss = masked_mse(pred, y, attn)

        optimizer.zero_grad()
        loss.backward()
        optimizer.step()

        running += float(loss.item())
        seen += 1

        if step % 50 == 0:
            print(f"epoch={epoch} step={step} train_loss={loss.item():.4f}")

    train_loss = running / max(seen, 1)
    val_loss = eval_loader(val_loader)
    test_loss = eval_loader(test_loader)

    print(f"epoch={epoch} train_loss={train_loss:.4f} val_loss={val_loss:.4f} test_loss={test_loss:.4f}")

    if val_loss < best_val_loss:
        best_val_loss = val_loss
        torch.save(model.state_dict(), BEST_MODEL_PATH)
        print("saved best:", BEST_MODEL_PATH)

torch.save(model.state_dict(), MODEL_PATH)
print("saved last:", MODEL_PATH)
print("best_val_loss:", best_val_loss)
