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



SEED = 42
BATCH_SIZE = 8
LR = 1e-3
NUM_EPOCHS = 10

VAL_RATIO = 0.15
TEST_RATIO = 0.15

# Optional: nur echte Orders trainieren/evaluieren
ONLY_CANONICAL = True

MODEL_DIR = Path(__file__).resolve().parent

TRAIN_WITH_SYNTH = True
if TRAIN_WITH_SYNTH:
    MODEL_PATH = MODEL_DIR / "transformer_duration_with_synth.pt"
    BEST_MODEL_PATH = MODEL_DIR / "transformer_duration_with_synth_best.pt"
else:
    MODEL_PATH = MODEL_DIR / "transformer_duration_without_synth.pt"
    BEST_MODEL_PATH = MODEL_DIR / "transformer_duration_without_synth_best.pt"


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



# ---------------------------
# Split-Logik:
# Train darf synth enthalten
# Val/Test nur canonical
# ---------------------------

canonical_idx = []
synthetic_idx = []

for i in range(len(ds)):
    if is_canonical_order(ds, i):
        canonical_idx.append(i)
    else:
        synthetic_idx.append(i)

if len(canonical_idx) < 3:
    raise ValueError(
        f"Zu wenig kanonische Orders für Val/Test-Split. canonical_idx={len(canonical_idx)}"
    )

# Nur canonical Orders für Val/Test aufteilen
g = torch.Generator()
g.manual_seed(SEED)
perm_canonical = torch.randperm(len(canonical_idx), generator=g).tolist()
canonical_idx = [canonical_idx[i] for i in perm_canonical]

n_canonical = len(canonical_idx)
n_test = max(1, int(n_canonical * TEST_RATIO))
n_val = max(1, int(n_canonical * VAL_RATIO))

if n_canonical - n_val - n_test < 1:
    raise ValueError(
        f"Zu wenig kanonische Orders nach Split. "
        f"canonical={n_canonical}, n_val={n_val}, n_test={n_test}"
    )

canonical_train_idx = canonical_idx[: n_canonical - n_val - n_test]
val_idx = canonical_idx[n_canonical - n_val - n_test : n_canonical - n_test]
test_idx = canonical_idx[n_canonical - n_test :]

# Train je nach Modus:
# ohne Synth  -> nur canonical
# mit Synth   -> canonical + synthetic
if TRAIN_WITH_SYNTH:
    train_idx = canonical_train_idx + synthetic_idx
else:
    train_idx = canonical_train_idx.copy()

# Train nochmal separat deterministisch mischen
perm_train = torch.randperm(len(train_idx), generator=g).tolist()
train_idx = [train_idx[i] for i in perm_train]

train_ds = Subset(ds, train_idx)
val_ds = Subset(ds, val_idx)
test_ds = Subset(ds, test_idx)

print("TRAIN_WITH_SYNTH:", TRAIN_WITH_SYNTH)
print("Canonical orders:", len(canonical_idx))
print("Synthetic/non-canonical orders:", len(synthetic_idx))
print("Canonical train orders:", len(canonical_train_idx))
print("Train/Val/Test:", len(train_ds), len(val_ds), len(test_ds))
print("Saving best model to:", BEST_MODEL_PATH)
print("Saving last model to:", MODEL_PATH)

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
