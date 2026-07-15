# =============================================================
# parameter_server.py
# Parameter Server (PS) for FedZTA
# Handles intra-group and global aggregation.
# Implements Equations (8)-(14) from Lv et al. (2025)
# =============================================================

import torch
import copy
import numpy as np
from collections import defaultdict
from model import TrustEvaluationModel
from config import Config


class ParameterServer:
    """
    Central Parameter Server responsible for:
    1. Receiving local models uploaded by agents
    2. Performing intra-group aggregation  [Eq. 11]
    3. Performing global aggregation       [Eq. 12]
    4. Returning updated global model to agents

    Key attributes per agent stored in buffer:
    - ω_k        : local model parameters
    - C_k        : group index
    - R_k        : round when model was generated
    - |D_k|      : local dataset size
    - d_k        : degree of model change
    """

    def __init__(self, initial_model_params, device='cpu'):
        self.device        = device
        self.global_params = copy.deepcopy(initial_model_params)  # ω^t
        self.buffer        = {}     # {agent_id: agent_info_dict}
        self.round         = 0      # current aggregation round t
        self.alpha         = Config.ALPHA_INIT
        self.b             = Config.STALE_LIMIT
        self.history       = []     # track global model accuracy per round

    # ──────────────────────────────────────────────────────────
    # Receive model upload from agent
    # ──────────────────────────────────────────────────────────
    def receive_model(self, agent_id, local_params,
                      group_id, aggregation_round,
                      data_size, prev_global_params=None):
        """
        Store agent's upload in the PS buffer.
        Compute d_k = (1/ω^0_k) ||ω^0_k - ω_k|| (degree of change).
        """
        # Degree of change d_k [used in intra-group aggregation Eq.11]
        d_k = self._compute_model_change(
            local_params,
            prev_global_params if prev_global_params else self.global_params)

        self.buffer[agent_id] = {
            'params'    : copy.deepcopy(local_params),
            'group_id'  : group_id,
            'round'     : aggregation_round,   # R_k
            'data_size' : data_size,
            'd_k'       : d_k,
            'staleness' : self.round - aggregation_round,  # τ_k
        }

    def _compute_model_change(self, local_params, global_params):
        """d_k = mean absolute parameter change (simplified)."""
        total_change = 0.0
        total_params = 0
        for key in local_params:
            if local_params[key].dtype.is_floating_point:
                diff = (local_params[key].float() -
                        global_params[key].float()).abs().sum().item()
                total_change += diff
                total_params += local_params[key].numel()
        return total_change / max(total_params, 1)

    # ──────────────────────────────────────────────────────────
    # Intra-group Aggregation [Eq. 11]
    # ──────────────────────────────────────────────────────────
    def intra_group_aggregate(self, group_id):
        """
        Aggregate models within the same group using d_k weights:
            ω_i = Σ_k (d_k / Σ d_k) * ω_k    for all k in group i
        Returns group model params.
        """
        group_agents = {k: v for k, v in self.buffer.items()
                        if v['group_id'] == group_id}
        if not group_agents:
            return None

        total_d = sum(v['d_k'] + 1e-8 for v in group_agents.values())
        group_params = None

        for agent_id, info in group_agents.items():
            weight = (info['d_k'] + 1e-8) / total_d
            if group_params is None:
                group_params = {k: weight * v.float().clone()
                                for k, v in info['params'].items()}
            else:
                for k in group_params:
                    group_params[k] += weight * info['params'][k].float()

        return group_params

    # ──────────────────────────────────────────────────────────
    # Global Aggregation [Eq. 12 + Eq. 13]
    # ──────────────────────────────────────────────────────────
    def global_aggregate(self, group_models, group_training_speeds,
                         total_budget):
        """
        Global aggregation using dynamic group weights:
            ω^t = (1 - a_i^t) * ω^{t-1} + a_i^t * ω_i    [Eq. 12]

        Weight factor a_i based on staleness:
            a_k = α                         if τ_k ≤ b
            a_k = α * 1/(α(τ-b)+1)          if τ_k > b    [Eq. 10]

        Group weight ρ_i based on training speed:
            ρ_i = 1 - (E/L_i) / Σ(E/L_j)                  [Eq. 14]
        """
        if not group_models:
            return

        # Compute ρ_i for each group [Eq. 14]
        speeds     = np.array([s for s in group_training_speeds.values()])
        inv_speeds = total_budget / (speeds + 1e-8)
        rho        = 1.0 - inv_speeds / (inv_speeds.sum() + 1e-8)
        rho        = np.maximum(rho, 1e-8)
        rho        = rho / rho.sum()  # normalise

        # Compute a_i^t [Eq. 13]: a_i = (1 - (g-1)/m)^{-1} * ρ_i
        g = len(group_models)
        m = Config.NUM_AGENTS
        base_weight = 1.0 / max((1 - (g - 1) / m), 1e-8)

        new_global = None
        for idx, (gid, gparams) in enumerate(group_models.items()):
            a_i = base_weight * rho[idx]
            a_i = min(a_i, 1.0)  # clamp

            if new_global is None:
                new_global = {k: (1 - a_i) * self.global_params[k].float()
                                  + a_i * v.float()
                              for k, v in gparams.items()}
            else:
                for k in new_global:
                    new_global[k] = ((1 - a_i) * new_global[k]
                                     + a_i * gparams[k].float())

        if new_global is not None:
            self.global_params = new_global
            self.round += 1

    # ──────────────────────────────────────────────────────────
    # Async single-agent aggregation (unconditional AFL)
    # ──────────────────────────────────────────────────────────
    def async_aggregate_single(self, agent_id):
        """
        FedZTA async update: ω^t = (1-a_k^t)ω^{t-1} + a_k^t * ω_k
        Used when GS sends aggregation command for one agent.  [Eq. 9]
        """
        if agent_id not in self.buffer:
            return

        info      = self.buffer[agent_id]
        tau_k     = info['staleness']
        alpha     = self.alpha
        b         = self.b

        # a_k^t [Eq. 10]
        if tau_k <= b:
            a_k = alpha
        else:
            a_k = alpha / (alpha * (tau_k - b) + 1)

        local_p = info['params']
        new_global = {}
        for k in self.global_params:
            new_global[k] = ((1 - a_k) * self.global_params[k].float()
                             + a_k * local_p[k].float())
        self.global_params = new_global
        self.round += 1

    # ──────────────────────────────────────────────────────────
    # FedAvg aggregation (baseline SFL)
    # ──────────────────────────────────────────────────────────
    def fedavg_aggregate(self, selected_agents=None):
        """Standard FedAvg: weighted average by data size. [Eq. 8]"""
        agents = (self.buffer if selected_agents is None
                  else {k: self.buffer[k] for k in selected_agents
                        if k in self.buffer})
        if not agents:
            return

        total_data = sum(v['data_size'] for v in agents.values())
        new_global = None

        for agent_id, info in agents.items():
            w = info['data_size'] / total_data
            if new_global is None:
                new_global = {k: w * v.float().clone()
                              for k, v in info['params'].items()}
            else:
                for k in new_global:
                    new_global[k] += w * info['params'][k].float()

        if new_global is not None:
            self.global_params = new_global
            self.round += 1
        self.buffer.clear()

    # ──────────────────────────────────────────────────────────
    # Getters
    # ──────────────────────────────────────────────────────────
    def get_global_params(self):
        return copy.deepcopy(self.global_params)

    def clear_buffer(self, group_id=None):
        if group_id is None:
            self.buffer.clear()
        else:
            keys = [k for k, v in self.buffer.items()
                    if v['group_id'] == group_id]
            for k in keys:
                del self.buffer[k]

    def get_variance(self):
        """Compute variance of local test accuracy (fairness metric)."""
        if len(self.history) < 2:
            return 0.0
        return float(np.var(self.history[-10:]))
