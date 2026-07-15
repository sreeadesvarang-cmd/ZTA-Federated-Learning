# =============================================================
# train.py
# Main training script for FedZTA
# Supports: WADI dataset (real) and GPN synthetic dataset
# Switch modes via Config.DATASET = 'WADI' or 'GPN'
# Based on: Lv et al., Computer Networks 269 (2025) 111459
# =============================================================

import os
import json
import time
import torch
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from config import Config
from agents import create_agents
from federated_learning import (run_FedZTA, run_FedAvg,
                                 run_FedAsync, run_Fedbuff,
                                 evaluate_global_model)
from model import TrustEvaluationModel

# ── Seed & Device ──────────────────────────────────────────────
torch.manual_seed(Config.SEED)
np.random.seed(Config.SEED)
device = 'cuda' if torch.cuda.is_available() else 'cpu'
print(f"Device : {device}")
print(f"Mode   : {Config.DATASET}")

os.makedirs(Config.DATA_DIR,   exist_ok=True)
os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
os.makedirs(Config.MODEL_DIR,  exist_ok=True)
os.makedirs(Config.LOG_DIR,    exist_ok=True)


# ══════════════════════════════════════════════════════════════
# 1.  Load Dataset
# ══════════════════════════════════════════════════════════════
print("\n[1] Loading dataset...")

if Config.DATASET == 'WADI':
    # ── Real WADI dataset ─────────────────────────────────────
    from wadi_loader import load_wadi, get_wadi_dataloaders, partition_wadi_iid

    if not os.path.exists(Config.WADI_ATTACK_FILE):
        raise FileNotFoundError(
            f"\n[ERROR] WADI attack file not found at:\n"
            f"  {Config.WADI_ATTACK_FILE}\n\n"
            f"Please copy your WADI CSV files into the ./data/ folder:\n"
            f"  - WADI_attackdata.csv   (2-day attack data)\n"
            f"  - WADI_14days.csv       (14-day normal data, optional)\n"
            f"\nOr update Config.WADI_ATTACK_FILE / Config.WADI_NORMAL_FILE "
            f"in config.py to point to your files."
        )

    normal_path = (Config.WADI_NORMAL_FILE
                   if Config.WADI_NORMAL_FILE and
                      os.path.exists(Config.WADI_NORMAL_FILE)
                   else None)

    X, y, feature_cols = load_wadi(
        attack_file_path   = Config.WADI_ATTACK_FILE,
        normal_file_path   = normal_path,
        use_sliding_window = True,
        window_size        = Config.WADI_WINDOW_SIZE,
        step_size          = Config.WADI_STEP_SIZE,
        sample_ratio       = Config.WADI_SAMPLE_RATIO,
    )

    # Update TOTAL_DIM dynamically based on actual WADI feature count
    actual_dim = X.shape[1]
    Config.TOTAL_DIM = actual_dim
    print(f"  WADI features used : {actual_dim}")

    _, test_loader = get_wadi_dataloaders(X, y, batch_size=64)
    n_train = int(len(X) * Config.TRAIN_RATIO)
    partitions = partition_wadi_iid(X[:n_train], y[:n_train],
                                    num_agents=Config.NUM_AGENTS)

else:
    # ── Synthetic GPN dataset ─────────────────────────────────
    from data_generator import (ICSDataGenerator, get_dataloaders,
                                 partition_data_iid)

    Config.TOTAL_DIM = Config.GPN_TOTAL_DIM  # = 32
    gen = ICSDataGenerator(num_samples=Config.NUM_SAMPLES, seed=Config.SEED)
    X, y = gen.generate(save_dir=Config.DATA_DIR)
    _, test_loader = get_dataloaders(X, y, batch_size=64)
    n_train = int(len(X) * Config.TRAIN_RATIO)
    partitions = partition_data_iid(X[:n_train], y[:n_train],
                                    num_agents=Config.NUM_AGENTS)
    print(f"  GPN features used  : {Config.TOTAL_DIM}")

print(f"  Train samples      : {sum(len(p[0]) for p in partitions)}")
print(f"  Test  samples      : {len(test_loader.dataset)}")
print(f"  Input dimension    : {Config.TOTAL_DIM}")


# ══════════════════════════════════════════════════════════════
# 2.  Run All Algorithms
# ══════════════════════════════════════════════════════════════

def make_agents():
    """Fresh set of agents for each algorithm run."""
    return create_agents(partitions, device=device, seed=Config.SEED)

print("\n[2] Running FL algorithms...")
results = {}

results['FedZTA']   = run_FedZTA(make_agents(),  test_loader,
                                  num_rounds   = Config.NUM_ROUNDS,
                                  local_epochs = Config.LOCAL_EPOCHS,
                                  device=device)

results['FedAvg']   = run_FedAvg(make_agents(),  test_loader,
                                  num_rounds   = Config.NUM_ROUNDS,
                                  local_epochs = Config.LOCAL_EPOCHS,
                                  device=device)

results['FedAsync'] = run_FedAsync(make_agents(), test_loader,
                                    num_rounds   = Config.NUM_ROUNDS,
                                    local_epochs = Config.LOCAL_EPOCHS,
                                    device=device)

results['Fedbuff']  = run_Fedbuff(make_agents(),  test_loader,
                                   num_rounds   = Config.NUM_ROUNDS,
                                   local_epochs = Config.LOCAL_EPOCHS,
                                   device=device)


# ══════════════════════════════════════════════════════════════
# 3.  Results Summary
# ══════════════════════════════════════════════════════════════
print("\n" + "="*70)
print(f"{'Algorithm':<12} {'Accuracy':>10} {'Precision':>10} "
      f"{'Recall':>10} {'F1':>10} {'Variance':>10}")
print("-"*70)
for algo, hist in results.items():
    print(f"{algo:<12} "
          f"{hist['accuracy'][-1]:>10.4f} "
          f"{hist['precision'][-1]:>10.4f} "
          f"{hist['recall'][-1]:>10.4f} "
          f"{hist['f1'][-1]:>10.4f} "
          f"{float(np.mean(hist['variance'][-10:])):>10.4f}")
print("="*70)

# Save JSON
results_path = os.path.join(Config.OUTPUT_DIR, 'results.json')
serialisable = {algo: {k: [float(v) for v in vals]
                        for k, vals in hist.items()}
                for algo, hist in results.items()}
with open(results_path, 'w') as f:
    json.dump(serialisable, f, indent=2)
print(f"\nResults saved → {results_path}")


# ══════════════════════════════════════════════════════════════
# 4.  Plots
# ══════════════════════════════════════════════════════════════
colours = {'FedZTA':'#1f77b4','FedAvg':'#2ca02c',
           'FedAsync':'#d62728','Fedbuff':'#ff7f0e'}
markers = {'FedZTA':'D','FedAvg':'s','FedAsync':'o','Fedbuff':'^'}

fig, axes = plt.subplots(1, 2, figsize=(14, 5))
dataset_label = Config.DATASET

# Accuracy vs Rounds
ax = axes[0]
for algo, hist in results.items():
    rounds = list(range(1, len(hist['accuracy']) + 1))
    ax.plot(rounds, hist['accuracy'], label=algo,
            color=colours[algo], marker=markers[algo],
            markevery=5, linewidth=1.8)
ax.set_xlabel('Rounds', fontsize=12)
ax.set_ylabel('Accuracy', fontsize=12)
ax.set_title(f'Accuracy vs Rounds ({dataset_label} Dataset)', fontsize=13)
ax.legend(fontsize=10)
ax.set_ylim(0.5, 1.02)
ax.grid(True, alpha=0.3)
final = results['FedZTA']['accuracy'][-1]
ax.annotate(f"FedZTA: {final:.4f}",
            xy=(Config.NUM_ROUNDS, final),
            xytext=(-60, -15), textcoords='offset points',
            fontsize=9, color=colours['FedZTA'])

# Variance vs Rounds
ax2 = axes[1]
for algo, hist in results.items():
    rounds = list(range(1, len(hist['variance']) + 1))
    ax2.plot(rounds, hist['variance'], label=algo,
             color=colours[algo], marker=markers[algo],
             markevery=5, linewidth=1.8)
ax2.set_xlabel('Rounds', fontsize=12)
ax2.set_ylabel('Variance', fontsize=12)
ax2.set_title(f'Fairness (Variance) vs Rounds ({dataset_label})', fontsize=13)
ax2.legend(fontsize=10)
ax2.grid(True, alpha=0.3)

plt.tight_layout()
fig_path = os.path.join(Config.OUTPUT_DIR, f'accuracy_{dataset_label}.png')
plt.savefig(fig_path, dpi=150, bbox_inches='tight')
plt.close()
print(f"Plot saved → {fig_path}")

# Metrics bar chart
fig2, ax3 = plt.subplots(figsize=(10, 5))
algos   = list(results.keys())
metrics = ['accuracy', 'precision', 'recall', 'f1']
x       = np.arange(len(algos))
width   = 0.2
palette = ['#4878d0','#ee854a','#6acc65','#d65f5f']

for i, metric in enumerate(metrics):
    vals = [results[a][metric][-1] for a in algos]
    ax3.bar(x + i * width, vals, width,
            label=metric.capitalize(), color=palette[i], alpha=0.85)
    for j, v in enumerate(vals):
        ax3.text(x[j] + i * width, v + 0.005, f"{v:.3f}",
                 ha='center', fontsize=7)

ax3.set_xticks(x + width * 1.5)
ax3.set_xticklabels(algos, fontsize=11)
ax3.set_ylabel('Score', fontsize=12)
ax3.set_title(f'Final Metrics — {dataset_label} Dataset', fontsize=13)
ax3.set_ylim(0.4, 1.08)
ax3.legend(fontsize=10)
ax3.grid(True, alpha=0.3, axis='y')
plt.tight_layout()
bar_path = os.path.join(Config.OUTPUT_DIR, f'metrics_{dataset_label}.png')
plt.savefig(bar_path, dpi=150, bbox_inches='tight')
plt.close()
print(f"Bar chart saved → {bar_path}")

# ══════════════════════════════════════════════════════════════
# 5.  Final Summary
# ══════════════════════════════════════════════════════════════
best_algo = max(results, key=lambda a: results[a]['accuracy'][-1])
print(f"\n[3] Done.")
print(f"  Dataset   : {Config.DATASET}")
print(f"  Best algo : {best_algo}  "
      f"Acc={results[best_algo]['accuracy'][-1]:.4f}  "
      f"F1={results[best_algo]['f1'][-1]:.4f}")
print(f"  Outputs   : {os.path.abspath(Config.OUTPUT_DIR)}")
