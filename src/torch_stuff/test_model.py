from torch.utils.data import DataLoader
from dataset_step1 import OrderStepsDataset
from encoding_maps import build_encoding_map, build_module_encoding_map, build_command_encoding_map
from collate_fn import collate_orders
from model_step1 import OrderTransformer

from pathlib import Path

# Projektwurzel
BASE_DIR = Path(__file__).resolve().parents[2]


DB_PATH = BASE_DIR / "data" / "db" / "events.db"


type_map = build_encoding_map("type")
state_map = build_encoding_map("state")
module_map = build_module_encoding_map()
command_map = build_command_encoding_map()

ds = OrderStepsDataset(DB_PATH)

loader = DataLoader(
    ds,
    batch_size=4,
    shuffle=True,
    collate_fn=lambda batch: collate_orders(
        batch,
        type_map,
        state_map,
        module_map,
        command_map
    )
)

batch = next(iter(loader))

model = OrderTransformer(
    num_types=len(type_map),
    num_states=len(state_map),
    num_modules=len(module_map),
    num_commands=len(command_map),
    d_model=32,
    max_len=512
)

out = model(batch["x"], batch["attention_mask"])

print("Transformer output shape:", out.shape)
 