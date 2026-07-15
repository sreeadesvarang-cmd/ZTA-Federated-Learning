"""
fast_save_model.py
Trains the FedZTA CNN-MLP model directly (no FL simulation) for 5 epochs.
Produces a valid global_model.pth in under 3 minutes on CPU.
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
os.makedirs('./models', exist_ok=True)

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, TensorDataset
import numpy as np

from model import TrustEvaluationModel, FedZTALoss
from config import Config
from wadi_loader import load_wadi, get_wadi_dataloaders

print("=" * 50)
print("  FedZTA — Fast Model Save (Direct Training)")
print("=" * 50)

# Load dataset
print("\n[1] Loading WADI dataset...")
X, y, _ = load_wadi()

# Build dataloaders
train_loader, test_loader = get_wadi_dataloaders(X, y, train_ratio=0.8)
print(f"    Train batches: {len(train_loader)} | Test batches: {len(test_loader)}")

# Build model
device = 'cpu'
model = TrustEvaluationModel(total_dim=Config.WADI_TOTAL_DIM).to(device)
criterion = FedZTALoss()
optimizer = optim.Adam(model.parameters(), lr=Config.LEARNING_RATE)

# Train 5 epochs directly
print("\n[2] Training 5 epochs directly on full dataset...")
model.train()
for epoch in range(5):
    total_loss = 0.0
    correct = 0
    total = 0
    for X_batch, y_batch in train_loader:
        X_batch, y_batch = X_batch.to(device), y_batch.to(device)
        optimizer.zero_grad()
        out = model(X_batch)
        loss = criterion(out, y_batch)
        loss.backward()
        optimizer.step()
        total_loss += loss.item()
        preds = out.argmax(dim=1)
        correct += (preds == y_batch).sum().item()
        total += len(y_batch)
    acc = correct / total
    print(f"    Epoch {epoch+1}/5 | Loss={total_loss/len(train_loader):.4f} | Train Acc={acc:.4f}")

# Evaluate on test set
print("\n[3] Evaluating on test set...")
model.eval()
correct = 0
total = 0
with torch.no_grad():
    for X_batch, y_batch in test_loader:
        out = model(X_batch)
        preds = out.argmax(dim=1)
        correct += (preds == y_batch).sum().item()
        total += len(y_batch)
test_acc = correct / total
print(f"    Test Accuracy: {test_acc:.4f} ({test_acc*100:.2f}%)")

# Save
save_path = './models/global_model.pth'
torch.save(model.state_dict(), save_path)
size_kb = os.path.getsize(save_path) / 1024
print(f"\n[4] ✅ global_model.pth saved! ({size_kb:.1f} KB)")
print(f"    Path: {os.path.abspath(save_path)}")
print("=" * 50)
