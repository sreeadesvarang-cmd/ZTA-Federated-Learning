# =============================================================
# utils.py
# Utility functions for FedZTA project
# =============================================================

import torch
import numpy as np
import json
import os
import logging
import copy
from datetime import datetime
from config import Config


# ── Logging ────────────────────────────────────────────────────

def setup_logger(name='FedZTA', log_dir=Config.LOG_DIR):
    os.makedirs(log_dir, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    log_file  = os.path.join(log_dir, f'{name}_{timestamp}.log')

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    fh = logging.FileHandler(log_file)
    fh.setLevel(logging.INFO)
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING)

    fmt = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
    fh.setFormatter(fmt)
    ch.setFormatter(fmt)

    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


# ── Model Utilities ────────────────────────────────────────────

def save_model(model_params, path):
    """Save model state_dict."""
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else '.', exist_ok=True)
    torch.save(model_params, path)


def load_model(path, device='cpu'):
    """Load model state_dict."""
    return torch.load(path, map_location=device)


def model_param_count(model):
    return sum(p.numel() for p in model.parameters() if p.requires_grad)


def compute_model_diff(params_a, params_b):
    """L2 norm of difference between two param dicts."""
    total = 0.0
    for k in params_a:
        if params_a[k].dtype.is_floating_point:
            diff   = (params_a[k].float() - params_b[k].float())
            total += diff.pow(2).sum().item()
    return total ** 0.5


# ── Metrics Utilities ─────────────────────────────────────────

def compute_staleness_weight(staleness, alpha=Config.ALPHA_INIT,
                              stale_limit=Config.STALE_LIMIT):
    """
    Compute aggregation weight a_k based on staleness [Eq. 10]:
        a_k = α                      if τ_k ≤ b
        a_k = α / (α(τ-b) + 1)      if τ_k > b
    """
    if staleness <= stale_limit:
        return alpha
    return alpha / (alpha * (staleness - stale_limit) + 1)


def print_metrics_table(results):
    """Print a formatted comparison table of all algorithms."""
    header = f"{'Algorithm':<12} {'Accuracy':>10} {'Precision':>10} {'Recall':>10} {'F1':>10} {'Variance':>10}"
    print("\n" + "="*65)
    print(header)
    print("-"*65)
    for algo, hist in results.items():
        print(f"{algo:<12} "
              f"{hist['accuracy'][-1]:>10.4f} "
              f"{hist['precision'][-1]:>10.4f} "
              f"{hist['recall'][-1]:>10.4f} "
              f"{hist['f1'][-1]:>10.4f} "
              f"{float(np.mean(hist['variance'][-10:])):>10.4f}")
    print("="*65)


def save_results(results, output_dir=Config.OUTPUT_DIR):
    """Save results dict to JSON."""
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, 'results.json')
    serialisable = {}
    for algo, hist in results.items():
        serialisable[algo] = {k: [float(v) for v in vals]
                              for k, vals in hist.items()}
    with open(path, 'w') as f:
        json.dump(serialisable, f, indent=2)
    print(f"Results saved → {path}")
    return path


def load_results(output_dir=Config.OUTPUT_DIR):
    path = os.path.join(output_dir, 'results.json')
    with open(path) as f:
        return json.load(f)


# ── Data Utilities ────────────────────────────────────────────

def set_seed(seed=Config.SEED):
    torch.manual_seed(seed)
    np.random.seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def flatten_params(state_dict):
    """Flatten all parameters into a single 1-D tensor."""
    return torch.cat([v.view(-1).float() for v in state_dict.values()])


def unflatten_params(flat_tensor, reference_state_dict):
    """Reconstruct state_dict from flat tensor using reference structure."""
    new_state = {}
    offset = 0
    for k, v in reference_state_dict.items():
        numel = v.numel()
        new_state[k] = flat_tensor[offset:offset+numel].view(v.shape).to(v.dtype)
        offset += numel
    return new_state


def average_state_dicts(state_dicts, weights=None):
    """Weighted average of a list of state_dicts."""
    if weights is None:
        weights = [1.0 / len(state_dicts)] * len(state_dicts)
    avg = copy.deepcopy(state_dicts[0])
    for k in avg:
        avg[k] = sum(w * sd[k].float() for w, sd in
                     zip(weights, state_dicts))
    return avg
