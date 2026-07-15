# =============================================================
# model.py
# CNN-MLP Trust Evaluation Model (Local Model for each Agent)
# Architecture: 3 ConvBlocks → Flatten → 2 FC + Dropout → Softmax
# Based on: Lv et al., Computer Networks 269 (2025) 111459
# =============================================================

import torch
import torch.nn as nn
import torch.nn.functional as F
import copy
from config import Config


class ConvBlock(nn.Module):
    """Single convolutional block: Conv1d → BatchNorm → ReLU → MaxPool"""
    def __init__(self, in_channels, out_channels, kernel_size=3):
        super(ConvBlock, self).__init__()
        self.conv   = nn.Conv1d(in_channels, out_channels, kernel_size,
                                padding=kernel_size // 2)
        self.bn     = nn.BatchNorm1d(out_channels)
        self.pool   = nn.MaxPool1d(kernel_size=2, stride=1, padding=1)

    def forward(self, x):
        return self.pool(F.relu(self.bn(self.conv(x))))


class TrustEvaluationModel(nn.Module):
    """
    FedZTA local trust evaluation model.

    Input  : x of shape (batch, 1, total_features)
             — GPN mode : 32 features (Subject+Object+Cyber+Physical)
             — WADI mode: 127 features (Cyber+Physical only)
    Output : trust class probabilities (batch, num_classes)
             0 = Trusted (normal access), 1 = Untrusted (attack/anomaly)

    total_dim is set dynamically based on whichever dataset is loaded,
    so the same model architecture works for both GPN and WADI.
    """
    def __init__(self,
                 total_dim   = Config.TOTAL_DIM,   # 32 (GPN) or 127 (WADI)
                 cnn_channels= Config.CNN_CHANNELS,
                 mlp_hidden  = Config.MLP_HIDDEN,
                 dropout_rate= Config.DROPOUT_RATE,
                 num_classes = Config.NUM_CLASSES):
        super(TrustEvaluationModel, self).__init__()

        # ── CNN Module (3 ConvBlocks) ──────────────────────────
        self.conv_block1 = ConvBlock(1,               cnn_channels[0])
        self.conv_block2 = ConvBlock(cnn_channels[0], cnn_channels[1])
        self.conv_block3 = ConvBlock(cnn_channels[1], cnn_channels[2])

        # Compute flattened size after conv blocks dynamically
        self._flat_size = self._get_flat_size(total_dim)

        # ── MLP Module (2 FC layers + Dropout) ────────────────
        self.fc1     = nn.Linear(self._flat_size,  mlp_hidden[0])
        self.fc2     = nn.Linear(mlp_hidden[0],    mlp_hidden[1])
        self.dropout = nn.Dropout(p=dropout_rate)

        # ── Output Layer (logits) ─────────────────────────────
        # NOTE: CrossEntropyLoss applies log_softmax internally,
        # so forward() returns raw logits (not probabilities).
        # Call F.softmax(model(x), dim=1) only when you need probabilities.
        self.out     = nn.Linear(mlp_hidden[1], num_classes)

    def _get_flat_size(self, total_dim):
        """Pass a dummy tensor through conv blocks to get flattened size."""
        with torch.no_grad():
            dummy = torch.zeros(1, 1, total_dim)
            h1 = self.conv_block1(dummy)
            h2 = self.conv_block2(h1)
            h3 = self.conv_block3(h2)
            return h3.view(1, -1).shape[1]

    def forward(self, x):
        # x: (batch, total_dim) → reshape for Conv1d
        if x.dim() == 2:
            x = x.unsqueeze(1)          # (batch, 1, total_dim)

        # CNN blocks  →  h1, h2, h3
        h1 = self.conv_block1(x)
        h2 = self.conv_block2(h1)
        h3 = self.conv_block3(h2)

        # Flatten (v1 in paper)
        v1 = h3.view(h3.size(0), -1)

        # MLP (h1', h2', v2 in paper)
        h1p = F.relu(self.fc1(v1))
        h2p = F.relu(self.fc2(h1p))
        v2  = self.dropout(h2p)

        # Return raw logits (ŷ_logits).
        # CrossEntropyLoss handles log_softmax during training.
        # For probabilities at inference time: F.softmax(model(x), dim=1)
        return self.out(v2)

    def get_flat_params(self):
        """Return all parameters as a single flattened vector."""
        return torch.cat([p.data.view(-1) for p in self.parameters()])

    def set_flat_params(self, flat_params):
        """Set all parameters from a flattened vector."""
        offset = 0
        for p in self.parameters():
            numel = p.numel()
            p.data.copy_(flat_params[offset:offset + numel].view(p.shape))
            offset += numel

    def clone(self):
        return copy.deepcopy(self)


class FedZTALoss(nn.Module):
    """
    Weighted cross-entropy loss for multi-class trust evaluation.
    Equation (6) in the paper:
        L = -(1/B) * sum_{b,z} y_{b,z} * log(ŷ_{b,z})
    Class weights handle the WADI imbalance (normal >> attack).
    Weight for attack class = n_normal / n_attack (penalise misses heavily).
    """
    def __init__(self, class_weights=None):
        super(FedZTALoss, self).__init__()
        if class_weights is not None:
            w = torch.tensor(class_weights, dtype=torch.float32)
        else:
            # Attack class weighted 15x — combined with stratified sampler
            # this ensures the model learns to detect attacks
            w = torch.tensor([1.0, 15.0], dtype=torch.float32)
        self.ce = nn.CrossEntropyLoss(weight=w)

    def forward(self, predictions, targets):
        # Move weights to same device as predictions
        self.ce.weight = self.ce.weight.to(predictions.device)
        return self.ce(predictions, targets)


def count_parameters(model):
    return sum(p.numel() for p in model.parameters() if p.requires_grad)


if __name__ == "__main__":
    model = TrustEvaluationModel()
    print("=== FedZTA Trust Evaluation Model ===")
    print(model)
    print(f"\nTotal trainable parameters: {count_parameters(model):,}")
    x = torch.randn(8, Config.TOTAL_DIM)
    out = model(x)
    print(f"Input shape : {x.shape}")
    print(f"Output shape: {out.shape}")
    print(f"Sample output (probabilities):\n{out[:3]}")
