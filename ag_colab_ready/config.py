# =============================================================
# config.py
# FedZTA: Asynchronous Federated Learning based Zero Trust
# Architecture for Next-Generation Industrial Control Systems
# Based on: Lv et al., Computer Networks 269 (2025) 111459
# =============================================================

class Config:
    # ── Federated Learning ─────────────────────────────────────
    NUM_AGENTS         = 20        # Total industrial agents (m)
    NUM_GROUPS         = 3         # Initial groups (g), dynamic
    NUM_ROUNDS         = 50        # Global aggregation rounds (h)
    LOCAL_EPOCHS       = 10        # Local training iterations (l) — increased for WADI
    LEARNING_RATE      = 0.001      # SGD learning rate (lr)
    TIME_BUDGET        = 200       # Total time budget E (seconds)

    # ── FedZTA Grouping Parameters ─────────────────────────────
    T_WAIT             = 3         # Max waiting delay T (seconds)
    ALPHA_INIT         = 0.6       # Initial aggregation weight (a)
    STALENESS_FACTOR   = 10        # Staleness factor (b)
    STALE_LIMIT        = 4         # Stale limit for weight decay
    MIN_LATENCY        = 5         # Fastest agent latency (s)
    MAX_LATENCY        = 20        # Slowest agent latency (s)

    # ── Model Architecture ─────────────────────────────────────
    # CNN blocks: 3 conv + maxpool blocks → Flatten → MLP
    CNN_CHANNELS       = [32, 64, 128]   # Output channels per block
    KERNEL_SIZE        = 3
    MLP_HIDDEN         = [256, 128]      # FC layer sizes
    DROPOUT_RATE       = 0.3
    NUM_CLASSES        = 2               # Normal (0) / Attack (1)

    # ── Dataset Mode ───────────────────────────────────────────
    # Set DATASET = 'WADI' to use the real WADI dataset
    # Set DATASET = 'GPN'  to use the synthetic GPN-like dataset
    DATASET            = 'WADI'   # <-- Change to 'GPN' for synthetic mode

    # ── WADI Dataset Paths (WADI.A2 - Nov 2019 version) ───────
    # Using WADI.A2 which matches paper description (127 features, labelled)
    WADI_ATTACK_FILE   = "../WaDi/WaDi/WADI.A2_19 Nov 2019/WADI_attackdataLABLE.csv"
    WADI_NORMAL_FILE   = "../WaDi/WaDi/WADI.A2_19 Nov 2019/WADI_14days_new.csv"
    # WADI.A2 format notes:
    #   - Attack file: row0=numeric index, row1=col names, data from row2
    #   - Label col: 'Attack LABLE (1:No Attack, -1:Attack)'
    #   - Normal file: row0=col names, data from row1, no label col

    # ── WADI Preprocessing ─────────────────────────────────────
    WADI_WINDOW_SIZE   = 10     # Sliding window rows per sample
    WADI_STEP_SIZE     = 1      # Step between windows
    WADI_SAMPLE_RATIO  = 0.40   # Use 20% of attack windows (paper)
    WADI_NORMAL_CAP    = 10000   # Cap normal samples — keeps ~3:1 ratio with ~2k attacks

    # ── Feature Dimensions ─────────────────────────────────────
    # GPN synthetic dataset (Tables 8-11 in paper)
    SUBJECT_DIM        = 9    # UserID, Role, Location, Time, OsVer,
                               # SwVer, GeoCred, Frequency, Delay
    OBJECT_DIM         = 2    # Address, Importance
    CYBER_DIM          = 15   # Network traffic features
    PHYSICAL_DIM       = 6    # Gas flow, Temp, Pressure, Valves
    GPN_TOTAL_DIM      = SUBJECT_DIM + OBJECT_DIM + CYBER_DIM + PHYSICAL_DIM  # = 32

    # WADI dataset: 127 features (Cyber + Physical only, no Subject/Object)
    # The model input dim is set dynamically based on dataset chosen.
    # Default set here; overridden at runtime by wadi_loader.
    WADI_TOTAL_DIM     = 127

    # Active total_dim — updated at runtime
    TOTAL_DIM          = WADI_TOTAL_DIM   # change to GPN_TOTAL_DIM if using GPN

    TRAIN_RATIO        = 0.8
    TEST_RATIO         = 0.2
    NUM_SAMPLES        = 20000   # Only used in GPN synthetic mode
    NORMAL_RATIO       = 6       # Normal:Abnormal = 6:1 (from paper)

    # ── Evaluation ─────────────────────────────────────────────
    EVAL_INTERVAL      = 1       # Evaluate every N rounds
    SEED               = 42

    # ── Comparison Algorithms ──────────────────────────────────
    # SFL: FedAvg, TiFL, FedMgda+, SCAFFOLD
    # AFL: FedAsync, Fedbuff, FedZTA (ours)
    FEDBUFF_K          = 5       # Fedbuff buffer size
    TIFL_TIERS         = 2       # TiFL number of tiers
    TIFL_INTERVAL      = 10      # TiFL tier change interval

    # ── Paths ──────────────────────────────────────────────────
    DATA_DIR           = "./data"
    OUTPUT_DIR         = "./outputs"
    MODEL_DIR          = "./models"
    LOG_DIR            = "./logs"
