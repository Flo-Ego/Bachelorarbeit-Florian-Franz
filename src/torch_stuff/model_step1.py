import torch
import torch.nn as nn


class OrderTransformer(nn.Module):
    def __init__(
        self,
        num_types,
        num_states,
        num_modules,
        num_commands,
        d_model=32,
        max_len=512
    ):
        super().__init__()

        self.type_emb = nn.Embedding(num_types + 1, d_model, padding_idx=0)
        self.state_emb = nn.Embedding(num_states + 1, d_model, padding_idx=0)
        self.module_emb = nn.Embedding(num_modules + 1, d_model, padding_idx=0)

        self.source_emb = nn.Embedding(num_modules + 1, d_model, padding_idx=0)
        self.target_emb = nn.Embedding(num_modules + 1, d_model, padding_idx=0)

        self.command_emb = nn.Embedding(num_commands + 1, d_model, padding_idx=0)

        self.pos_emb = nn.Embedding(max_len, d_model)

        # numerisch: step_index_norm (1) + dt_from_prev (1) + has_dependency (1) + 8 FTS = 11
        self.num_proj = nn.Linear(11, d_model)

        self.duration_head = nn.Linear(d_model, 1)

        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=4,
            batch_first=True
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=2)

    def forward(self, x, attention_mask):
        """
        x: (B, L, 17)
        Indizes:
          0 type_id
          1 state_id
          2 module_id
          3 command_id
          4 source_id
          5 step_index_norm          (numeric)
          6 target_id
          7 dt_from_prev_log         (numeric)
          8 has_dependency           (numeric)
          9..16 FTS numeric features (8)
        attention_mask: (B, L) True=valid, False=pad
        """

        B, L, F = x.shape
        if L > self.pos_emb.num_embeddings:
            raise ValueError(
                f"Sequence length {L} > max_len {self.pos_emb.num_embeddings}. "
                f"Increase max_len in OrderTransformer."
            )

        # --- categorical IDs ---
        type_id = x[:, :, 0].long()
        state_id = x[:, :, 1].long()
        module_id = x[:, :, 2].long()
        command_id = x[:, :, 3].long()
        source_id = x[:, :, 4].long()
        target_id = x[:, :, 6].long()

        # --- numeric features (11 dims) ---
        num_feat = torch.cat([
            x[:, :, 5:6],     # step_index_norm
            x[:, :, 7:8],     # dt_from_prev_log, has_dependency
            x[:, :, 8:16],    # 8x FTS features
            x[:, :, 16:17],
        ], dim=-1).float()

        emb = (
            self.type_emb(type_id)
            + self.state_emb(state_id)
            + self.module_emb(module_id)
            + self.command_emb(command_id)
            + self.source_emb(source_id)
            + self.target_emb(target_id)
            + self.num_proj(num_feat)
        )

        positions = torch.arange(L, device=x.device).unsqueeze(0).expand(B, L)
        emb = emb + self.pos_emb(positions)

        key_padding_mask = ~attention_mask

        out = self.encoder(
            emb,
            src_key_padding_mask=key_padding_mask
        )

        pred_duration = self.duration_head(out).squeeze(-1)  # (B, L)
        return pred_duration
