# =============================================================
# agents.py
# Industrial Agent simulation for FedZTA
# Each agent holds a local CNN-MLP trust model and trains on
# its own data partition. Response latency simulates real-world
# ICS device heterogeneity (5–20 s, uniform distribution).
# Based on: Lv et al., Computer Networks 269 (2025) 111459
# =============================================================

import torch
import torch.optim as optim
import numpy as np
import copy
import time
from torch.utils.data import DataLoader, TensorDataset, WeightedRandomSampler
from model import TrustEvaluationModel, FedZTALoss
from config import Config


class IndustrialAgent:
    """
    Simulates a single industrial agent in the FedZTA system.

    Attributes
    ----------
    agent_id      : int   — unique agent index k
    local_model   : TrustEvaluationModel — local CNN-MLP policy engine
    group_id      : int   — group the agent belongs to (C_k), 0 = ungrouped
    response_lat  : float — simulated training latency L_A (seconds)
    staleness     : int   — τ_k = t - R_k (rounds since last global update)
    last_round    : int   — R_k, round when agent last received global model
    """

    def __init__(self, agent_id, X_local, y_local,
                 device='cpu', seed=None):
        if seed is not None:
            torch.manual_seed(seed + agent_id)
            np.random.seed(seed + agent_id)

        self.agent_id     = agent_id
        self.device       = device
        self.local_model  = TrustEvaluationModel().to(device)
        self.group_id     = 0          # 0 = ungrouped initially
        self.staleness    = 0
        self.last_round   = 0

        # Simulate uniform response latency in [5, 20] s (paper Section 4.3)
        self.response_lat = np.random.uniform(Config.MIN_LATENCY,
                                              Config.MAX_LATENCY)

        # Build local DataLoader with stratified (balanced) sampling
        # so every batch always contains both Normal and Attack samples.
        # This is critical when attack samples are scarce per agent.
        X_t = torch.tensor(X_local, dtype=torch.float32)
        y_t = torch.tensor(y_local, dtype=torch.long)
        ds  = TensorDataset(X_t, y_t)

        # Compute per-sample weights: inverse class frequency
        n_normal = max((y_local == 0).sum(), 1)
        n_attack = max((y_local == 1).sum(), 1)
        w_normal = 1.0 / n_normal
        w_attack = 1.0 / n_attack
        sample_weights = np.where(y_local == 0, w_normal, w_attack)
        sampler = WeightedRandomSampler(
            weights     = torch.tensor(sample_weights, dtype=torch.float32),
            num_samples = len(y_local),
            replacement = True
        )
        self.train_loader = DataLoader(ds, batch_size=32,
                                       sampler=sampler, drop_last=True)

        self.criterion = FedZTALoss()
        self.optimizer = optim.SGD(self.local_model.parameters(),
                                   lr=Config.LEARNING_RATE,
                                   momentum=0.9, weight_decay=1e-4)

        # Track per-agent training history
        self.train_losses = []
        self.local_acc    = []

    # ──────────────────────────────────────────────────────────
    # Receive global model from Parameter Server
    # ──────────────────────────────────────────────────────────
    def receive_global_model(self, global_params, current_round):
        """
        ω_k ← ω^t  (copy global model to local before training)
        Updates last_round R_k and resets staleness.
        """
        self.local_model.load_state_dict(
            copy.deepcopy(global_params))
        self.last_round = current_round
        self.staleness  = 0

    # ──────────────────────────────────────────────────────────
    # Local Training  (Algorithm 1 inner loop)
    # ──────────────────────────────────────────────────────────
    def local_train(self, num_epochs=Config.LOCAL_EPOCHS):
        """
        Train local model for l epochs on private data D_k.
        Gradient update: ω_k ← ω_k + η∇F_k(ω_k)   [Eq. 3]
        Returns training loss and simulated latency.
        """
        self.local_model.train()
        total_loss = 0.0
        n_batches  = 0

        for epoch in range(num_epochs):
            for X_batch, y_batch in self.train_loader:
                X_batch = X_batch.to(self.device)
                y_batch = y_batch.to(self.device)

                self.optimizer.zero_grad()
                preds = self.local_model(X_batch)
                loss  = self.criterion(preds, y_batch)
                loss.backward()
                self.optimizer.step()

                total_loss += loss.item()
                n_batches  += 1

        avg_loss = total_loss / max(n_batches, 1)
        self.train_losses.append(avg_loss)
        # Debug: print loss for first agent on first few epochs so we can verify
        # the model is actually learning (loss should decrease over rounds)
        if self.agent_id == 0 and len(self.train_losses) <= 3:
            print(f"    [Agent 0 debug] avg_loss={avg_loss:.4f}  "
                  f"(batches={n_batches})")
        return avg_loss, self.response_lat

    # ──────────────────────────────────────────────────────────
    # Local Evaluation
    # ──────────────────────────────────────────────────────────
    def evaluate_local(self):
        """Evaluate local model on its own training data."""
        self.local_model.eval()
        correct, total = 0, 0
        with torch.no_grad():
            for X_batch, y_batch in self.train_loader:
                X_batch = X_batch.to(self.device)
                y_batch = y_batch.to(self.device)
                preds   = self.local_model(X_batch)
                pred_labels = preds.argmax(dim=1)
                correct += (pred_labels == y_batch).sum().item()
                total   += y_batch.size(0)
        acc = correct / total if total > 0 else 0.0
        self.local_acc.append(acc)
        return acc

    # ──────────────────────────────────────────────────────────
    # Get local model parameters for upload to PS
    # ──────────────────────────────────────────────────────────
    def get_model_params(self):
        """Return a deep copy of local model state_dict."""
        return copy.deepcopy(self.local_model.state_dict())

    def get_data_size(self):
        """Return number of local training samples |D_k|."""
        return len(self.train_loader.dataset)

    def update_staleness(self, current_round):
        """τ_k = t - R_k  (how stale this agent's model is)"""
        self.staleness = current_round - self.last_round
        return self.staleness

    def __repr__(self):
        return (f"Agent(id={self.agent_id}, group={self.group_id}, "
                f"latency={self.response_lat:.1f}s, "
                f"staleness={self.staleness})")


# ──────────────────────────────────────────────────────────────
# Agent Pool Factory
# ──────────────────────────────────────────────────────────────

def create_agents(data_partitions, device='cpu', seed=Config.SEED):
    """
    Create a pool of IndustrialAgent instances, one per partition.

    Parameters
    ----------
    data_partitions : list of (X, y) tuples — one per agent
    device          : torch device string
    seed            : random seed for reproducibility
    """
    agents = []
    for k, (X_k, y_k) in enumerate(data_partitions):
        agent = IndustrialAgent(agent_id=k, X_local=X_k, y_local=y_k,
                                device=device, seed=seed)
        agents.append(agent)
    print(f"Created {len(agents)} industrial agents.")
    print(f"Response latencies: "
          f"min={min(a.response_lat for a in agents):.1f}s, "
          f"max={max(a.response_lat for a in agents):.1f}s, "
          f"mean={np.mean([a.response_lat for a in agents]):.1f}s")
    return agents
