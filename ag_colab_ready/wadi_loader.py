# =============================================================
# wadi_loader.py
# WADI Dataset Loader — specifically built for WADI.A2 (Nov 2019)
#
# File format (WADI.A2):
#   WADI_attackdataLABLE.csv:
#     Row 0  → numeric column indices (0,1,...130)
#     Row 1  → actual column names (127 sensor/actuator features
#               + Row, Date, Time + label column)
#     Row 2+ → data (172,803 rows)
#     Label  → 'Attack LABLE (1:No Attack, -1:Attack)'
#               1 = Normal,  -1 = Attack
#
#   WADI_14days_new.csv:
#     Row 0  → column names (127 features + Row, Date, Time)
#     Row 1+ → data (784,571 rows, all normal, no label column)
#
# Total features after preprocessing: 127
# Paper method: sliding window sampling, 20% of attack data used
# =============================================================

import os
import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset, DataLoader, random_split
from config import Config


LABEL_COL = 'Attack LABLE (1:No Attack, -1:Attack)'
SKIP_COLS = ['Row', 'Date', 'Time', 'Row ', 'Date ', LABEL_COL]


# ──────────────────────────────────────────────────────────────
# Main Loader
# ──────────────────────────────────────────────────────────────

def load_wadi(attack_file_path=Config.WADI_ATTACK_FILE,
              normal_file_path=Config.WADI_NORMAL_FILE,
              use_sliding_window=True,
              window_size=Config.WADI_WINDOW_SIZE,
              step_size=Config.WADI_STEP_SIZE,
              sample_ratio=Config.WADI_SAMPLE_RATIO):
    """
    Load and preprocess WADI.A2 dataset files.

    Returns
    -------
    X            : np.ndarray  (N, 127)  — normalised feature matrix
    y            : np.ndarray  (N,)      — 0=Normal, 1=Attack
    feature_cols : list of str           — feature column names
    """
    print("\n" + "="*60)
    print("  Loading WADI.A2 Dataset (Nov 2019)")
    print("="*60)

    # ── Load attack file ───────────────────────────────────────
    print(f"\n  [1] Reading attack file...")
    attack_df = _read_attack_file(attack_file_path)
    print(f"      Rows: {len(attack_df):,}  |  Columns: {len(attack_df.columns)}")

    # ── Extract feature columns ────────────────────────────────
    feature_cols = _get_feature_cols(attack_df)
    print(f"      Feature columns: {len(feature_cols)}")

    # ── Clean features ─────────────────────────────────────────
    attack_df = _clean_features(attack_df, feature_cols)

    # ── Extract label ──────────────────────────────────────────
    # WADI.A2 label: 1 = Normal, -1 = Attack
    raw_label     = pd.to_numeric(attack_df[LABEL_COL], errors='coerce').fillna(1)
    attack_labels = (raw_label == -1).astype(int).values  # 1=attack, 0=normal

    normal_mask = attack_labels == 0
    attack_mask = attack_labels == 1

    X_attack_raw = attack_df.loc[attack_mask, feature_cols].values.astype(np.float32)
    X_normal_atk = attack_df.loc[normal_mask, feature_cols].values.astype(np.float32)

    print(f"      Normal rows in attack file : {normal_mask.sum():,}")
    print(f"      Attack rows                : {attack_mask.sum():,}")

    # ── Load normal file ───────────────────────────────────────
    print(f"\n  [2] Reading normal file...")
    if normal_file_path and os.path.exists(normal_file_path):
        normal_df   = _read_normal_file(normal_file_path)
        normal_df   = _clean_features(normal_df, feature_cols)
        X_normal_14 = normal_df[feature_cols].values.astype(np.float32)
        print(f"      Rows: {len(normal_df):,}")
        X_normal = np.vstack([X_normal_14, X_normal_atk])
    else:
        X_normal = X_normal_atk
        print("      Normal file not found — using normal rows from attack file only.")

    # ── Deduplicate & Cap normal samples for speed ────────────
    # The normal file has ~800k rows. Most are physically identical states.
    print("      removing duplicates to preserve maximum variance...")
    orig_normal = len(X_normal)
    df_normal = pd.DataFrame(X_normal)
    # Use rounded values to eliminate micro-jitter duplicate rows
    X_normal = X_normal[~df_normal.round(3).duplicated().values]
    print(f"      Unique normal states: {len(X_normal):,} (down from {orig_normal:,})")

    cap = getattr(Config, 'WADI_NORMAL_CAP', None)
    if cap and len(X_normal) > cap:
        pre_cap = len(X_normal)
        rng = np.random.RandomState(Config.SEED)
        idx = rng.choice(len(X_normal), cap, replace=False)
        X_normal = X_normal[idx]
        print(f"      Normal samples capped to: {cap:,} (down from {pre_cap:,})")

    y_normal = np.zeros(len(X_normal), dtype=np.int64)
    print(f"      Total normal samples: {len(X_normal):,}")

    # ── Sliding window on attack data (paper Section 4.2) ─────
    print(f"\n  [3] Applying sliding window to attack data...")
    print(f"      window_size={window_size}, step={step_size}, ratio={sample_ratio}")

    if use_sliding_window and len(X_attack_raw) >= window_size:
        X_attack, y_attack = _sliding_window(
            X_attack_raw, window_size, step_size, sample_ratio)
    else:
        n = max(1, int(len(X_attack_raw) * sample_ratio))
        idx = np.random.choice(len(X_attack_raw), n, replace=False)
        X_attack = X_attack_raw[idx]
        y_attack = np.ones(len(X_attack), dtype=np.int64)

    print(f"      Attack samples after windowing: {len(X_attack):,}")

    # ── Combine ────────────────────────────────────────────────
    X = np.vstack([X_normal, X_attack])
    y = np.concatenate([y_normal, y_attack])

    # Shuffle
    idx = np.random.RandomState(Config.SEED).permutation(len(y))
    X, y = X[idx], y[idx]

    # ── Normalise to [0, 1] ────────────────────────────────────
    X_min   = X.min(axis=0)
    X_max   = X.max(axis=0)
    X_range = np.where(X_max - X_min == 0, 1.0, X_max - X_min)
    X       = (X - X_min) / X_range
    # Safety net: kill any residual NaN / Inf that survived cleaning
    X       = np.nan_to_num(X, nan=0.0, posinf=1.0, neginf=0.0)

    print(f"\n  [4] Final dataset")
    print(f"      Shape   : X={X.shape}, y={y.shape}")
    print(f"      Normal  : {np.sum(y==0):,}")
    print(f"      Attack  : {np.sum(y==1):,}")
    print(f"      Features: {X.shape[1]}")
    print("="*60)

    return X, y, feature_cols


# ──────────────────────────────────────────────────────────────
# File Readers
# ──────────────────────────────────────────────────────────────

def _read_attack_file(path):
    """
    WADI_attackdataLABLE.csv:
      Row 0 = numeric indices → skip
      Row 1 = actual column names
      Row 2+ = data
    """
    # Skip row 0 (numeric index row), use row 1 as header
    df = pd.read_csv(path, skiprows=1, header=0, low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how='all')
    return df


def _read_normal_file(path):
    """
    WADI_14days_new.csv:
      Row 0 = column names
      Row 1+ = data (all normal, no label column)
    """
    df = pd.read_csv(path, header=0, low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how='all')
    return df


# ──────────────────────────────────────────────────────────────
# Feature Utilities
# ──────────────────────────────────────────────────────────────

def _get_feature_cols(df):
    """Return 127 sensor/actuator feature columns (exclude meta + label)."""
    exclude = set(SKIP_COLS)
    cols = [c for c in df.columns if c not in exclude]
    # Keep only columns that have mostly numeric data
    valid = []
    for c in cols:
        try:
            pd.to_numeric(df[c], errors='coerce')
            valid.append(c)
        except Exception:
            pass
    return valid


def _clean_features(df, feature_cols):
    """Convert to numeric, fill NaN with column median, then 0 as fallback
    (handles columns that are entirely NaN whose median is also NaN)."""
    for c in feature_cols:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    medians = df[feature_cols].median()
    df[feature_cols] = df[feature_cols].fillna(medians).fillna(0)
    return df


def _sliding_window(X, window_size, step_size, sample_ratio):
    """
    Apply sliding window to attack time-series data.
    Each window is represented by its mean (mean-pooling).
    Selects sample_ratio fraction of the resulting windows.
    """
    windows = []
    for start in range(0, len(X) - window_size + 1, step_size):
        window = X[start:start + window_size]
        windows.append(window.mean(axis=0))

    windows = np.array(windows, dtype=np.float32)
    n_sample = max(1, int(len(windows) * sample_ratio))
    idx = np.random.RandomState(Config.SEED).choice(
        len(windows), n_sample, replace=False)
    return windows[idx], np.ones(n_sample, dtype=np.int64)


# ──────────────────────────────────────────────────────────────
# PyTorch Dataset and DataLoaders
# ──────────────────────────────────────────────────────────────

class WADIDataset(Dataset):
    def __init__(self, X, y):
        self.X = torch.tensor(X, dtype=torch.float32)
        self.y = torch.tensor(y, dtype=torch.long)

    def __len__(self):
        return len(self.y)

    def __getitem__(self, idx):
        return self.X[idx], self.y[idx]


def get_wadi_dataloaders(X, y, train_ratio=Config.TRAIN_RATIO,
                          batch_size=64, seed=Config.SEED):
    """Return train and test DataLoaders for the WADI dataset."""
    dataset   = WADIDataset(X, y)
    n_train   = int(len(dataset) * train_ratio)
    n_test    = len(dataset) - n_train
    generator = torch.Generator().manual_seed(seed)
    train_ds, test_ds = random_split(dataset, [n_train, n_test],
                                     generator=generator)
    train_loader = DataLoader(train_ds, batch_size=batch_size,
                              shuffle=True, drop_last=True)
    test_loader  = DataLoader(test_ds,  batch_size=batch_size,
                              shuffle=False, drop_last=False)
    return train_loader, test_loader


def partition_wadi_iid(X, y, num_agents=Config.NUM_AGENTS, seed=Config.SEED):
    """IID partition of WADI training data across all agents."""
    rng    = np.random.RandomState(seed)
    idx    = rng.permutation(len(y))
    splits = np.array_split(idx, num_agents)
    return [(X[s], y[s]) for s in splits]


# ──────────────────────────────────────────────────────────────
# Quick test
# ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    X, y, cols = load_wadi()
    print(f"\nFeature names (first 5): {cols[:5]}")
    print(f"Feature names (last  5): {cols[-5:]}")
