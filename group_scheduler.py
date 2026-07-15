# =============================================================
# group_scheduler.py
# Group Scheduler (GS) for FedZTA
# Dynamically groups agents by response latency similarity.
# Implements the grouping algorithm described in Section 3.3
# of Lv et al. (2025) — no pre-collection of latencies needed.
# =============================================================

import numpy as np
from config import Config


class GroupScheduler:
    """
    Group Scheduler monitors agent uploads and dynamically assigns
    agents to groups based on when they arrive at the PS buffer.

    Grouping logic (from paper Section 3.3):
    - Initially all agents are ungrouped (C_k = 0, g = 0)
    - When the first model arrives (agent A), open a time window T
    - All agents uploading within T of agent A → same group
    - GS sends aggregation command to PS when:
        (1) All N_i agents in group have arrived, OR
        (2) Response latency exceeds L_i = L_A + T
    """

    def __init__(self, num_agents=Config.NUM_AGENTS,
                 T_wait=Config.T_WAIT):
        self.num_agents    = num_agents
        self.T_wait        = T_wait        # Max waiting delay T (seconds)
        self.groups        = {}            # {group_id: GroupInfo}
        self.agent_groups  = {}            # {agent_id: group_id}
        self.current_group = 0            # current group counter g
        self.ungrouped     = set(range(num_agents))  # C_k = 0 initially
        self.window_open   = False
        self.window_start  = None
        self.window_limit  = None         # L_i = L_A + T

    def reset(self):
        """Reset scheduler for new FL round."""
        self.groups       = {}
        self.agent_groups = {}
        self.current_group = 0
        self.ungrouped    = set(range(self.num_agents))
        self.window_open  = False
        self.window_start = None
        self.window_limit = None

    def agent_arrives(self, agent_id, arrival_time):
        """
        Called when agent uploads model to PS buffer.
        Returns group_id assigned to this agent.
        """
        if agent_id not in self.ungrouped:
            return self.agent_groups.get(agent_id, -1)

        if not self.window_open:
            # First arrival → open new group window
            self.current_group += 1
            gid = self.current_group
            self.window_open   = True
            self.window_start  = arrival_time
            self.window_limit  = arrival_time + self.T_wait

            self.groups[gid] = {
                'members'        : [agent_id],
                'open_time'      : arrival_time,
                'limit_time'     : self.window_limit,
                'aggregated'     : False,
                'training_speed' : None,
            }
        else:
            gid = self.current_group
            if arrival_time <= self.window_limit:
                # Within window → same group
                self.groups[gid]['members'].append(agent_id)
            else:
                # Exceeded window → close current group, open new one
                self._close_window(gid)
                self.current_group += 1
                gid = self.current_group
                self.window_open  = True
                self.window_start = arrival_time
                self.window_limit = arrival_time + self.T_wait
                self.groups[gid] = {
                    'members'        : [agent_id],
                    'open_time'      : arrival_time,
                    'limit_time'     : self.window_limit,
                    'aggregated'     : False,
                    'training_speed' : None,
                }

        self.agent_groups[agent_id] = gid
        self.ungrouped.discard(agent_id)
        return gid

    def _close_window(self, group_id):
        """Mark a group window as closed."""
        self.window_open = False

    def should_aggregate(self, group_id, current_time):
        """
        Returns True if PS should trigger aggregation for group_id.
        Conditions (either):
        (1) All N_i agents in the group have arrived
        (2) current_time >= L_i (window deadline exceeded)
        """
        if group_id not in self.groups:
            return False
        info = self.groups[group_id]
        if info['aggregated']:
            return False
        all_arrived = len(info['members']) >= max(
            1, int(self.num_agents / max(self.current_group, 1)))
        time_exceeded = current_time >= info['limit_time']
        return all_arrived or time_exceeded

    def mark_aggregated(self, group_id, training_speed):
        """Mark group as aggregated and record its training speed."""
        if group_id in self.groups:
            self.groups[group_id]['aggregated']     = True
            self.groups[group_id]['training_speed'] = training_speed

    def get_group_members(self, group_id):
        """Return list of agent_ids in this group."""
        return self.groups.get(group_id, {}).get('members', [])

    def get_all_groups(self):
        return dict(self.groups)

    def get_training_speeds(self):
        """
        Return {group_id: speed} for aggregated groups.
        Speed = E / L_i  (from Eq. 14, inversely proportional to latency)
        """
        speeds = {}
        for gid, info in self.groups.items():
            if info['aggregated'] and info['training_speed'] is not None:
                speeds[gid] = info['training_speed']
        return speeds

    def simulate_arrivals(self, agents):
        """
        Simulate agent arrival times based on their response latencies.
        Used in the training loop to mimic async behaviour.
        Returns sorted list of (arrival_time, agent_id).
        """
        arrivals = []
        for agent in agents:
            # Add small jitter to simulate real network variability
            jitter   = np.random.uniform(-0.5, 0.5)
            arr_time = agent.response_lat + jitter
            arrivals.append((max(arr_time, 0.1), agent.agent_id))
        return sorted(arrivals)

    def assign_groups_from_latencies(self, agents):
        """
        Full grouping pass: simulate arrivals and assign groups.
        Returns {agent_id: group_id} mapping.
        """
        self.reset()
        arrivals = self.simulate_arrivals(agents)
        for arrival_time, agent_id in arrivals:
            gid = self.agent_arrives(agent_id, arrival_time)
            agents[agent_id].group_id = gid
        return self.agent_groups

    def get_num_groups(self):
        return self.current_group

    def summary(self):
        print(f"\nGroup Scheduler Summary:")
        print(f"  Total groups formed: {self.current_group}")
        for gid, info in self.groups.items():
            print(f"  Group {gid}: agents={info['members']}, "
                  f"window=[{info['open_time']:.1f}, {info['limit_time']:.1f}]s, "
                  f"aggregated={info['aggregated']}")
