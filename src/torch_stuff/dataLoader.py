from torch.utils.data import DataLoader
from dataset_step1 import OrderStepsDataset
from encoding_maps import build_encoding_map, build_module_encoding_map, build_command_encoding_map
from collate_fn import collate_orders

type_map = build_encoding_map("type")
state_map = build_encoding_map("state")
module_map = build_module_encoding_map()
command_map = build_command_encoding_map()

ds = OrderStepsDataset("events.db")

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
print(batch["x"].shape)
print(batch["attention_mask"].shape)
