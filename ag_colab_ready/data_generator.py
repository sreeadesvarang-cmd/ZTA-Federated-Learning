# =============================================================
# data_generator.py
# Synthetic ICS dataset generator matching GPN dataset structure
# described in Appendix A of Lv et al. (2025)
# Features: Subject | Object | Cyber | Physical (Tables 8-11)
# =============================================================

import numpy as np
import pandas as pd
import torch
from torch.utils.data import Dataset, DataLoader, random_split
import os
from config import Config


# ──────────────────────────────────────────────────────────────
# Synthetic Data Generator
# ──────────────────────────────────────────────────────────────

class ICSDataGenerator:
    """
    Generates synthetic GPN-style ICS dataset.
    Normal:Abnormal ratio = 6:1 (from paper, Section 4.2)
    Three attack types: DoS, Theft, Tampering (Table 12)
    """

    def __init__(self, num_samples=Config.NUM_SAMPLES, seed=Config.SEED):
        np.random.seed(seed)
        self.num_samples  = num_samples
        self.normal_ratio = Config.NORMAL_RATIO
        self.n_normal     = int(num_samples * self.normal_ratio /
                                (self.normal_ratio + 1))
        self.n_attack     = num_samples - self.n_normal

    # ── Subject Features (Table 8) ──────────────────────────
    def _gen_subject(self, n, is_attack=False):
        """
        9 features: UserID, Role, Location, Time, OsVer,
                    SwVer, GeoCred, Frequency, Delay
        Normal : User1–45, WorkPlace 95%, Home 4.9%, Strange 0.1%
        Attack : User1–45 random, Strange 95%, WorkPlace 4%, Home 1%
        """
        if not is_attack:
            user_id   = np.random.randint(1, 46, n)
            role      = np.random.randint(0, 3, n)         # Temp/Role1-3
            location  = np.random.choice([0, 1, 2],        # WP/Home/Strange
                            n, p=[0.950, 0.049, 0.001])
            time_slot = np.random.choice([0, 1, 2],        # 8-20h/7-8h/else
                            n, p=[0.95, 0.04, 0.01])
            os_ver    = np.random.choice([0, 1], n, p=[0.95, 0.05])  # new/old
            sw_ver    = np.random.choice([0, 1], n, p=[0.95, 0.05])
            geo_cred  = np.random.uniform(0.7, 1.0, n)
            frequency = np.random.poisson(5, n).clip(0, 20)
            delay     = np.random.exponential(2, n).clip(0, 10)
        else:
            user_id   = np.random.randint(1, 46, n)
            role      = np.random.randint(0, 3, n)
            location  = np.random.choice([0, 1, 2],
                            n, p=[0.04, 0.01, 0.95])
            time_slot = np.random.choice([0, 1, 2],
                            n, p=[0.01, 0.04, 0.95])
            os_ver    = np.random.choice([0, 1], n, p=[0.05, 0.95])
            sw_ver    = np.random.choice([0, 1], n, p=[0.05, 0.95])
            geo_cred  = np.random.uniform(0.0, 0.4, n)
            frequency = np.random.poisson(15, n).clip(0, 50)
            delay     = np.random.exponential(8, n).clip(0, 30)

        return np.column_stack([user_id, role, location, time_slot,
                                os_ver, sw_ver, geo_cred, frequency, delay])

    # ── Object Features (Table 9) ────────────────────────────
    def _gen_object(self, n, is_attack=False):
        """2 features: Address (PLC memory), Importance"""
        address    = np.random.randint(0, 1000, n)
        importance = np.random.choice([0, 1, 2], n,
                         p=[0.6, 0.3, 0.1] if not is_attack else [0.1, 0.3, 0.6])
        return np.column_stack([address, importance])

    # ── Cyber Features (Table 10) ────────────────────────────
    def _gen_cyber(self, n, attack_type=None):
        """
        15 features: frame timestamps, IPs, ports, protocol,
                     TCP stats — from network traffic captures
        """
        base = {
            'frame_time_utc'     : np.random.uniform(0, 86400, n),
            'ip_src'             : np.random.randint(1, 256, n),
            'tcp_srcport'        : np.random.randint(1024, 65535, n),
            'ip_dst'             : np.random.randint(1, 256, n),
            'tcp_dstport'        : np.random.choice([502, 102, 20000, 44818], n),
            'frame_protocols'    : np.random.randint(0, 5, n),
            'frame_time_delta'   : np.random.exponential(0.01, n),
            'frame_time_relative': np.random.uniform(0, 300, n),
            'frame_time_delta_d' : np.random.exponential(0.01, n),
            'frame_len'          : np.random.randint(60, 1500, n),
            'eth_src_oui'        : np.random.randint(0, 1000, n),
            'eth_dst_oui'        : np.random.randint(0, 1000, n),
            'tcp_len'            : np.random.randint(0, 1460, n),
            'tcp_ack'            : np.random.randint(0, 2**16, n),
            'tcp_bytes_in_flight': np.random.randint(0, 65535, n),
        }
        feats = np.column_stack(list(base.values()))

        if attack_type == 'dos':
            # DoS: high frequency, large packets, many bytes in flight
            feats[:, 2]  = np.random.randint(1024, 65535, n)   # high srcport churn
            feats[:, 6]  = np.random.exponential(0.0001, n)    # very fast delta
            feats[:, 13] = np.random.randint(50000, 2**16, n)  # high tcp_ack
            feats[:, 14] = np.random.randint(30000, 65535, n)  # bytes in flight
        elif attack_type == 'theft':
            # Theft: unusual ports, different destination
            feats[:, 4] = np.random.randint(40000, 65535, n)   # unusual dstport
            feats[:, 3] = np.random.randint(200, 256, n)       # external IP range
        elif attack_type == 'tampering':
            # Tampering: falsified status reports, modified frame content
            feats[:, 9]  = np.random.randint(1400, 1500, n)    # max frame len
            feats[:, 12] = np.random.randint(1000, 1460, n)    # large tcp_len

        return feats

    # ── Physical Features (Table 11) ─────────────────────────
    def _gen_physical(self, n, is_attack=False, attack_type=None):
        """
        6 features: Gas flow, Temperature, MedPressure, HighPressure,
                    MedShutoffValve, HighShutoffValve
        """
        if not is_attack:
            gas_flow   = np.random.normal(50, 5, n).clip(30, 70)
            temp       = np.random.normal(25, 3, n).clip(15, 40)
            med_press  = np.random.normal(5, 0.5, n).clip(3, 8)
            high_press = np.random.normal(10, 1, n).clip(7, 15)
            med_valve  = np.random.choice([0, 1], n, p=[0.1, 0.9])
            high_valve = np.random.choice([0, 1], n, p=[0.1, 0.9])
        else:
            # Simulate physical tampering effects
            if attack_type == 'tampering':
                gas_flow   = np.random.normal(80, 15, n).clip(0, 120)  # abnormal flow
                temp       = np.random.normal(60, 10, n).clip(40, 100) # high temp
                med_press  = np.random.normal(2, 1, n).clip(0, 5)      # low pressure
                high_press = np.random.normal(20, 5, n).clip(10, 35)   # high pressure
                med_valve  = np.random.choice([0, 1], n, p=[0.7, 0.3]) # valves flipped
                high_valve = np.random.choice([0, 1], n, p=[0.7, 0.3])
            else:
                gas_flow   = np.random.normal(50, 10, n).clip(20, 80)
                temp       = np.random.normal(30, 8, n).clip(15, 60)
                med_press  = np.random.normal(5, 2, n).clip(1, 10)
                high_press = np.random.normal(10, 3, n).clip(5, 20)
                med_valve  = np.random.choice([0, 1], n, p=[0.3, 0.7])
                high_valve = np.random.choice([0, 1], n, p=[0.3, 0.7])

        return np.column_stack([gas_flow, temp, med_press,
                                high_press, med_valve, high_valve])

    # ── Full Dataset Generation ─────────────────────────────
    def generate(self, save_dir=None):
        """Generate full dataset: Normal + Attack samples."""
        print(f"Generating ICS dataset: {self.n_normal} normal, "
              f"{self.n_attack} attack samples...")

        attack_types = ['dos', 'theft', 'tampering']
        n_per_type   = self.n_attack // 3
        remainders   = self.n_attack - n_per_type * 3

        X_parts, y_parts = [], []

        # Normal samples
        sub = self._gen_subject(self.n_normal, is_attack=False)
        obj = self._gen_object(self.n_normal,  is_attack=False)
        cyb = self._gen_cyber(self.n_normal,   attack_type=None)
        phy = self._gen_physical(self.n_normal, is_attack=False)
        X_parts.append(np.hstack([sub, obj, cyb, phy]))
        y_parts.append(np.zeros(self.n_normal, dtype=int))

        # Attack samples (3 types)
        for i, atype in enumerate(attack_types):
            n = n_per_type + (1 if i < remainders else 0)
            sub = self._gen_subject(n, is_attack=True)
            obj = self._gen_object(n,  is_attack=True)
            cyb = self._gen_cyber(n,   attack_type=atype)
            phy = self._gen_physical(n, is_attack=True, attack_type=atype)
            X_parts.append(np.hstack([sub, obj, cyb, phy]))
            y_parts.append(np.ones(n, dtype=int))

        X = np.vstack(X_parts).astype(np.float32)
        y = np.concatenate(y_parts).astype(np.int64)

        # Shuffle
        idx = np.random.permutation(len(y))
        X, y = X[idx], y[idx]

        print(f"Dataset shape : X={X.shape}, y={y.shape}")
        print(f"Class balance : Normal={np.sum(y==0)}, Attack={np.sum(y==1)}")

        # Normalise features to [0, 1]
        X_min = X.min(axis=0)
        X_max = X.max(axis=0) + 1e-8
        X = (X - X_min) / (X_max - X_min)

        if save_dir:
            os.makedirs(save_dir, exist_ok=True)
            df = pd.DataFrame(X, columns=self._feature_names())
            df['label'] = y
            path = os.path.join(save_dir, 'ics_dataset.csv')
            df.to_csv(path, index=False)
            print(f"Saved to {path}")

        return X, y

    def _feature_names(self):
        sub = ['user_id','role','location','time_slot','os_ver',
               'sw_ver','geo_cred','frequency','delay']
        obj = ['address','importance']
        cyb = ['frame_time_utc','ip_src','tcp_srcport','ip_dst','tcp_dstport',
               'frame_protocols','frame_time_delta','frame_time_relative',
               'frame_time_delta_d','frame_len','eth_src_oui','eth_dst_oui',
               'tcp_len','tcp_ack','tcp_bytes_in_flight']
        phy = ['gas_flow','temperature','med_pressure','high_pressure',
               'med_shutoff_valve','high_shutoff_valve']
        return sub + obj + cyb + phy


# ──────────────────────────────────────────────────────────────
# PyTorch Dataset
# ──────────────────────────────────────────────────────────────

class ICSDataset(Dataset):
    def __init__(self, X, y):
        self.X = torch.tensor(X, dtype=torch.float32)
        self.y = torch.tensor(y, dtype=torch.long)

    def __len__(self):
        return len(self.y)

    def __getitem__(self, idx):
        return self.X[idx], self.y[idx]


def get_dataloaders(X, y, train_ratio=Config.TRAIN_RATIO,
                    batch_size=64, seed=Config.SEED):
    """Split dataset and return train/test DataLoaders."""
    dataset   = ICSDataset(X, y)
    n_train   = int(len(dataset) * train_ratio)
    n_test    = len(dataset) - n_train
    generator = torch.Generator().manual_seed(seed)
    train_ds, test_ds = random_split(dataset, [n_train, n_test],
                                     generator=generator)
    train_loader = DataLoader(train_ds, batch_size=batch_size,
                              shuffle=True,  drop_last=True)
    test_loader  = DataLoader(test_ds,  batch_size=batch_size,
                              shuffle=False, drop_last=False)
    return train_loader, test_loader


def partition_data_iid(X, y, num_agents=Config.NUM_AGENTS, seed=Config.SEED):
    """Partition data IID across agents (each agent gets equal share)."""
    np.random.seed(seed)
    n = len(y)
    idx = np.random.permutation(n)
    splits = np.array_split(idx, num_agents)
    return [(X[s], y[s]) for s in splits]


if __name__ == "__main__":
    gen = ICSDataGenerator()
    X, y = gen.generate(save_dir="./data")
    train_loader, test_loader = get_dataloaders(X, y)
    print(f"Train batches: {len(train_loader)}, Test batches: {len(test_loader)}")
