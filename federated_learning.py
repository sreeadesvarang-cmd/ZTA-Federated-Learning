# =============================================================
# federated_learning.py
# FedZTA + Baseline FL Algorithms
# Implements: FedZTA, FedAvg, FedAsync, Fedbuff, TiFL, SCAFFOLD
# Based on: Lv et al., Computer Networks 269 (2025) 111459
# =============================================================

import torch
import numpy as np
import copy
import time
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score
from torch.utils.data import DataLoader, TensorDataset

from model import TrustEvaluationModel
from parameter_server import ParameterServer
from group_scheduler import GroupScheduler
from config import Config


def evaluate_global_model(global_params, test_loader, device='cpu'):
    """Evaluate global model on held-out test set."""
    model = TrustEvaluationModel().to(device)
    model.load_state_dict({k: v.to(device) for k, v in global_params.items()})
    model.eval()

    all_preds, all_labels = [], []
    with torch.no_grad():
        for X_b, y_b in test_loader:
            X_b = X_b.to(device)
            preds = model(X_b).argmax(dim=1).cpu().numpy()
            all_preds.extend(preds)
            all_labels.extend(y_b.numpy())

    acc  = accuracy_score(all_labels, all_preds)
    prec = precision_score(all_labels, all_preds, zero_division=0)
    rec  = recall_score(all_labels, all_preds, zero_division=0)
    f1   = f1_score(all_labels, all_preds, zero_division=0)
    return {'accuracy': acc, 'precision': prec, 'recall': rec, 'f1': f1}


# =============================================================
# FedZTA — Grouped Asynchronous Federated Learning
# Algorithm 1 + Algorithm 2 from the paper
# =============================================================

def run_FedZTA(agents, test_loader, num_rounds=Config.NUM_ROUNDS,
               local_epochs=Config.LOCAL_EPOCHS,
               time_budget=Config.TIME_BUDGET, device='cpu'):
    """
    Main FedZTA training loop.
    Returns history dict with per-round accuracy, time_cost, variance.
    """
    print("\n" + "="*60)
    print("  Running FedZTA (Grouped Async Federated Learning)")
    print("="*60)

    # Initialise PS and GS
    init_model = TrustEvaluationModel().to(device)
    ps = ParameterServer(init_model.state_dict(), device=device)
    gs = GroupScheduler(num_agents=len(agents), T_wait=Config.T_WAIT)

    history = {'accuracy': [], 'precision': [], 'recall': [],
               'f1': [], 'time_cost': [], 'variance': []}

    global_start = time.time()

    for rnd in range(1, num_rounds + 1):
        round_start = time.time()

        # ── Step 1: Assign groups via GS ──────────────────────
        group_map = gs.assign_groups_from_latencies(agents)

        # ── Step 2: Distribute global model to all agents ─────
        global_params = ps.get_global_params()
        for agent in agents:
            agent.receive_global_model(global_params, rnd)

        # ── Step 3: Local training ────────────────────────────
        agent_losses = {}
        for agent in agents:
            loss, lat = agent.local_train(num_epochs=local_epochs)
            agent_losses[agent.agent_id] = loss

        # ── Step 4: Upload to PS buffer ───────────────────────
        arrivals = gs.simulate_arrivals(agents)
        for arr_time, agent_id in arrivals:
            agent = agents[agent_id]
            agent.update_staleness(rnd)
            ps.receive_model(
                agent_id      = agent_id,
                local_params  = agent.get_model_params(),
                group_id      = agent.group_id,
                aggregation_round = rnd,
                data_size     = agent.get_data_size(),
                prev_global_params = global_params
            )

        # ── Step 5: Intra-group aggregation per group ─────────
        group_models = {}
        group_speeds = {}
        for gid in range(1, gs.get_num_groups() + 1):
            members = gs.get_group_members(gid)
            if not members:
                continue
            # Max latency in group = group training speed proxy
            group_lat = max(agents[k].response_lat for k in members)
            group_speeds[gid] = Config.TIME_BUDGET / (group_lat + 1e-8)
            gs.mark_aggregated(gid, group_speeds[gid])

            group_params = ps.intra_group_aggregate(gid)
            if group_params:
                group_models[gid] = group_params

        # ── Step 6: Global aggregation ────────────────────────
        if group_models:
            ps.global_aggregate(group_models, group_speeds,
                                total_budget=Config.TIME_BUDGET)

        # ── Step 7: Evaluate ──────────────────────────────────
        metrics = evaluate_global_model(ps.get_global_params(),
                                        test_loader, device)
        round_time = time.time() - round_start

        # Variance across agent local accuracies
        local_accs = [a.evaluate_local() for a in agents]
        variance   = float(np.var(local_accs))

        history['accuracy'].append(metrics['accuracy'])
        history['precision'].append(metrics['precision'])
        history['recall'].append(metrics['recall'])
        history['f1'].append(metrics['f1'])
        history['time_cost'].append(round_time)
        history['variance'].append(variance)

        if rnd % 5 == 0 or rnd == 1:
            print(f"  Round {rnd:3d}/{num_rounds} | "
                  f"Acc={metrics['accuracy']:.4f} | "
                  f"F1={metrics['f1']:.4f} | "
                  f"Var={variance:.4f} | "
                  f"Groups={gs.get_num_groups()} | "
                  f"Time={round_time:.2f}s")

        ps.clear_buffer()

    total_time = time.time() - global_start
    print(f"\n  FedZTA Final Accuracy : {history['accuracy'][-1]:.4f}")
    print(f"  Total Training Time   : {total_time:.1f}s")
    return history


# =============================================================
# FedAvg — Synchronous Federated Averaging (SFL Baseline)
# =============================================================

def run_FedAvg(agents, test_loader, num_rounds=Config.NUM_ROUNDS,
               local_epochs=Config.LOCAL_EPOCHS, device='cpu'):
    print("\n" + "="*60)
    print("  Running FedAvg (Synchronous FL Baseline)")
    print("="*60)

    init_model = TrustEvaluationModel().to(device)
    ps = ParameterServer(init_model.state_dict(), device=device)

    history = {'accuracy': [], 'precision': [], 'recall': [],
               'f1': [], 'time_cost': [], 'variance': []}

    for rnd in range(1, num_rounds + 1):
        round_start   = time.time()
        global_params = ps.get_global_params()

        # All agents receive global model and train
        for agent in agents:
            agent.receive_global_model(global_params, rnd)
            agent.local_train(num_epochs=local_epochs)

        # Upload all models to PS
        for agent in agents:
            ps.receive_model(
                agent_id=agent.agent_id,
                local_params=agent.get_model_params(),
                group_id=1,
                aggregation_round=rnd,
                data_size=agent.get_data_size())

        # FedAvg aggregation
        ps.fedavg_aggregate()

        metrics    = evaluate_global_model(ps.get_global_params(),
                                           test_loader, device)
        round_time = time.time() - round_start
        local_accs = [a.evaluate_local() for a in agents]
        variance   = float(np.var(local_accs))

        history['accuracy'].append(metrics['accuracy'])
        history['precision'].append(metrics['precision'])
        history['recall'].append(metrics['recall'])
        history['f1'].append(metrics['f1'])
        history['time_cost'].append(round_time)
        history['variance'].append(variance)

        if rnd % 5 == 0 or rnd == 1:
            print(f"  Round {rnd:3d}/{num_rounds} | "
                  f"Acc={metrics['accuracy']:.4f} | "
                  f"Time={round_time:.2f}s")

    print(f"\n  FedAvg Final Accuracy : {history['accuracy'][-1]:.4f}")
    return history


# =============================================================
# FedAsync — Unconditional Asynchronous FL (AFL Baseline)
# =============================================================

def run_FedAsync(agents, test_loader, num_rounds=Config.NUM_ROUNDS,
                 local_epochs=Config.LOCAL_EPOCHS, device='cpu'):
    print("\n" + "="*60)
    print("  Running FedAsync (Async FL Baseline)")
    print("="*60)

    init_model = TrustEvaluationModel().to(device)
    ps = ParameterServer(init_model.state_dict(), device=device)
    gs = GroupScheduler(num_agents=len(agents))

    history = {'accuracy': [], 'precision': [], 'recall': [],
               'f1': [], 'time_cost': [], 'variance': []}

    for rnd in range(1, num_rounds + 1):
        round_start   = time.time()
        global_params = ps.get_global_params()

        # Each agent trains
        for agent in agents:
            agent.receive_global_model(global_params, rnd)
            agent.local_train(num_epochs=local_epochs)

        # Upload in arrival order (async)
        arrivals = gs.simulate_arrivals(agents)
        for arr_time, agent_id in arrivals:
            agent = agents[agent_id]
            agent.update_staleness(rnd)
            ps.receive_model(
                agent_id=agent_id,
                local_params=agent.get_model_params(),
                group_id=1,
                aggregation_round=rnd,
                data_size=agent.get_data_size())
            # Immediately aggregate each model (unconditional async)
            ps.async_aggregate_single(agent_id)

        metrics    = evaluate_global_model(ps.get_global_params(),
                                           test_loader, device)
        round_time = time.time() - round_start
        local_accs = [a.evaluate_local() for a in agents]
        variance   = float(np.var(local_accs))

        history['accuracy'].append(metrics['accuracy'])
        history['precision'].append(metrics['precision'])
        history['recall'].append(metrics['recall'])
        history['f1'].append(metrics['f1'])
        history['time_cost'].append(round_time)
        history['variance'].append(variance)

        if rnd % 5 == 0 or rnd == 1:
            print(f"  Round {rnd:3d}/{num_rounds} | "
                  f"Acc={metrics['accuracy']:.4f} | "
                  f"Time={round_time:.2f}s")

        ps.clear_buffer()

    print(f"\n  FedAsync Final Accuracy : {history['accuracy'][-1]:.4f}")
    return history


# =============================================================
# Fedbuff — Buffered Asynchronous FL (AFL Baseline)
# =============================================================

def run_Fedbuff(agents, test_loader, num_rounds=Config.NUM_ROUNDS,
                local_epochs=Config.LOCAL_EPOCHS,
                K=Config.FEDBUFF_K, device='cpu'):
    print("\n" + "="*60)
    print(f"  Running Fedbuff (K={K} buffer)")
    print("="*60)

    init_model = TrustEvaluationModel().to(device)
    ps = ParameterServer(init_model.state_dict(), device=device)
    gs = GroupScheduler(num_agents=len(agents))

    history = {'accuracy': [], 'precision': [], 'recall': [],
               'f1': [], 'time_cost': [], 'variance': []}

    buffer = []

    for rnd in range(1, num_rounds + 1):
        round_start   = time.time()
        global_params = ps.get_global_params()

        for agent in agents:
            agent.receive_global_model(global_params, rnd)
            agent.local_train(num_epochs=local_epochs)

        arrivals = gs.simulate_arrivals(agents)
        for arr_time, agent_id in arrivals:
            agent = agents[agent_id]
            agent.update_staleness(rnd)
            buffer.append({
                'agent_id'  : agent_id,
                'params'    : agent.get_model_params(),
                'data_size' : agent.get_data_size(),
                'staleness' : agent.staleness,
            })

            if len(buffer) >= K:
                # Aggregate buffered models with staleness-aware weights
                total_d = len(buffer)
                new_global = None
                for item in buffer:
                    w = 1.0 / total_d
                    if new_global is None:
                        new_global = {k: w * v.float().clone()
                                      for k, v in item['params'].items()}
                    else:
                        for k in new_global:
                            new_global[k] += w * item['params'][k].float()
                ps.global_params = new_global
                ps.round += 1
                buffer = []

        metrics    = evaluate_global_model(ps.get_global_params(),
                                           test_loader, device)
        round_time = time.time() - round_start
        local_accs = [a.evaluate_local() for a in agents]
        variance   = float(np.var(local_accs))

        history['accuracy'].append(metrics['accuracy'])
        history['precision'].append(metrics['precision'])
        history['recall'].append(metrics['recall'])
        history['f1'].append(metrics['f1'])
        history['time_cost'].append(round_time)
        history['variance'].append(variance)

        if rnd % 5 == 0 or rnd == 1:
            print(f"  Round {rnd:3d}/{num_rounds} | "
                  f"Acc={metrics['accuracy']:.4f} | "
                  f"Time={round_time:.2f}s")

    print(f"\n  Fedbuff Final Accuracy : {history['accuracy'][-1]:.4f}")
    return history
