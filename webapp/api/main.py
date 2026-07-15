# =============================================================
# main.py — FedZTA FastAPI Backend
# Detect → Analyze → Auto-Remediate (Self-Healing ICS)
# =============================================================

import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../ag'))

import torch
import torch.nn.functional as F
import numpy as np
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from openai import OpenAI          # Grok uses OpenAI-compatible SDK
from dotenv import load_dotenv
from mailer import send_alert_email

load_dotenv()   # loads .env file automatically
from model import TrustEvaluationModel
from config import Config

# ── CONFIG — loaded securely from .env ───────────────────────────
GROQ_API_KEY    = os.getenv("GROQ_API_KEY")          # from .env  (free at console.groq.com)
MODEL_PATH      = "../../ag/models/global_model.pth"   # path to downloaded .pth file
DEVICE          = "cpu"
# ──────────────────────────────────────────────────────────────

app = FastAPI(title="FedZTA Security API", version="1.0")

# Allow WebApp (any origin) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Load Model at Startup ──────────────────────────────────────
print("[FedZTA API] Loading trust evaluation model...")
model = TrustEvaluationModel(total_dim=Config.WADI_TOTAL_DIM)

if os.path.exists(MODEL_PATH):
    model.load_state_dict(torch.load(MODEL_PATH, map_location=DEVICE))
    print(f"[FedZTA API] ✅ Model loaded from {MODEL_PATH}")
else:
    print(f"[FedZTA API] ⚠️  global_model.pth not found at {MODEL_PATH}")
    print("[FedZTA API]    Running in DEMO MODE — predictions will be simulated.")

model.eval()

# ── Groq Client — Free tier, OpenAI-compatible ────────────────────
grok = OpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
)

# ── System State (simulated ICS environment) ─────────────────
system_state = {
    "water_pressure": 50.0,    # PSI  — safe baseline
    "flow_rate": 50.0,         # L/s
    "network_traffic": 250.0,  # Mbps
    "valve_status": 0.5,       # partially open
    "status": "NOMINAL",
}

# Safe target values for auto-remediation
SAFE_VALUES = {
    "water_pressure": 50.0,
    "flow_rate": 50.0,
    "network_traffic": 250.0,
    "valve_status": 0.5,
}

# ── Request Schema ─────────────────────────────────────────────
class SensorInput(BaseModel):
    water_pressure: float    # PSI  (Normal: 20–80)
    flow_rate: float         # L/s  (Normal: 10–100)
    network_traffic: float   # Mbps (Normal: 50–500)
    valve_status: float      # 0.0=Closed, 1.0=Open
    # All other 123 WADI features are held at safe baseline values


def build_feature_vector(data: SensorInput) -> torch.Tensor:
    """
    Build a 127-dim WADI feature vector from the 4 sandbox sliders.
    The remaining 123 features are filled with normalised safe values (0.5).
    The 4 key features are normalised to [0, 1] based on realistic ranges.
    """
    features = np.full(127, 0.5, dtype=np.float32)   # safe baseline
    features[0]  = np.clip(data.water_pressure / 1000.0, 0.0, 1.0)
    features[1]  = np.clip(data.flow_rate / 200.0,       0.0, 1.0)
    features[10] = np.clip(data.network_traffic / 1000.0, 0.0, 1.0)
    features[20] = float(data.valve_status)
    return torch.tensor(features, dtype=torch.float32).unsqueeze(0)  # (1, 127)


def call_groq_dual(data: SensorInput) -> dict:
    """
    Calls Groq to get BOTH:
    1. Human-readable incident report
    2. Machine-readable JSON remediation action
    Returns: { "report": str, "remediation": dict }
    """
    system_prompt = """You are an ICS Security AI for a water distribution network protected by 
Federated Zero Trust Architecture (FedZTA). An anomaly has been detected.
You MUST respond with ONLY a raw JSON object (no markdown, no ``` blocks) in exactly this format:
{
  "threat_classification": "PLC Override",
  "severity": "CRITICAL",
  "affected_subsystems": "Water Valve Control, Pressure Monitoring",
  "threat_analysis": "2-3 sentence professional description of the threat",
  "recommended_actions": "Brief bullet-point actions",
  "remediation_action": "decrease_pressure",
  "target_component": "Valve_V2",
  "safe_water_pressure": 50,
  "safe_flow_rate": 50,
  "safe_network_traffic": 250,
  "safe_valve_status": 0.5
}"""

    user_prompt = (
        f"ATTACK DETECTED — Current Sensor Readings:\n"
        f"  Water Pressure : {data.water_pressure:.1f} PSI  (Safe: 20–80 PSI)\n"
        f"  Flow Rate      : {data.flow_rate:.1f} L/s   (Safe: 10–100 L/s)\n"
        f"  Network Traffic: {data.network_traffic:.1f} Mbps (Safe: 50–500 Mbps)\n"
        f"  Valve Status   : {'OPEN' if data.valve_status > 0.5 else 'CLOSED'}\n\n"
        "Analyze and return the JSON remediation plan."
    )

    response = grok.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        max_tokens=400,
    )

    raw = response.choices[0].message.content.strip()
    # Strip any accidental markdown fences
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        ai_json = json.loads(raw)
    except json.JSONDecodeError:
        # Fallback: return raw text as report only
        ai_json = {
            "threat_analysis": raw,
            "threat_classification": "Unknown",
            "severity": "HIGH",
            "affected_subsystems": "Unknown",
            "recommended_actions": "Manual investigation required.",
            "remediation_action": "manual_review",
            "safe_water_pressure": 50,
            "safe_flow_rate": 50,
            "safe_network_traffic": 250,
            "safe_valve_status": 0.5,
        }

    # Build human-readable report from the structured JSON
    report = (
        f"**Threat Classification:** {ai_json.get('threat_classification', 'Unknown')}\n"
        f"**Severity:** {ai_json.get('severity', 'HIGH')}\n"
        f"**Affected Subsystems:** {ai_json.get('affected_subsystems', '')}\n\n"
        f"{ai_json.get('threat_analysis', '')}\n\n"
        f"**Recommended Actions:**\n{ai_json.get('recommended_actions', '')}"
    )

    return {"report": report, "remediation": ai_json}


# ── API Endpoints ──────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "online", "model": "FedZTA CNN-MLP", "device": DEVICE}


@app.post("/predict")
def predict(data: SensorInput):
    """
    Main prediction endpoint.
    Returns: { status, confidence, report, remediation }
    """
    global system_state
    features = build_feature_vector(data)

    with torch.no_grad():
        logits     = model(features)
        probs      = F.softmax(logits, dim=1)
        pred       = torch.argmax(probs, dim=1).item()
        confidence = probs[0][pred].item()

    # Update system state with incoming readings
    system_state.update({
        "water_pressure":  data.water_pressure,
        "flow_rate":       data.flow_rate,
        "network_traffic": data.network_traffic,
        "valve_status":    data.valve_status,
    })

    if pred == 1:  # ATTACK detected
        system_state["status"] = "ATTACK"
        print(f"[FedZTA API] 🚨 ATTACK DETECTED — confidence={confidence:.3f}")

        # Generate Groq dual-output (report + remediation JSON)
        try:
            groq_result = call_groq_dual(data)
            report      = groq_result["report"]
            remediation = groq_result["remediation"]
        except Exception as e:
            report      = f"Groq API unavailable: {e}. Manual investigation required."
            remediation = {"remediation_action": "manual_review",
                           "safe_water_pressure": 50, "safe_flow_rate": 50,
                           "safe_network_traffic": 250, "safe_valve_status": 0.5}

        # Fire email alert
        sensor_dict = {
            "Water Pressure":  f"{data.water_pressure:.1f} PSI",
            "Flow Rate":       f"{data.flow_rate:.1f} L/s",
            "Network Traffic": f"{data.network_traffic:.1f} Mbps",
            "Valve Status":    "OPEN" if data.valve_status > 0.5 else "CLOSED",
        }
        send_alert_email(report, sensor_dict)

        return {
            "status":      "ATTACK",
            "confidence":  round(confidence, 4),
            "report":      report,
            "remediation": remediation,   # ← NEW: machine-readable fix instructions
        }

    else:
        system_state["status"] = "NOMINAL"
        print(f"[FedZTA API] ✅ NORMAL — confidence={confidence:.3f}")
        return {"status": "NORMAL", "confidence": round(confidence, 4),
                "report": "", "remediation": None}


@app.post("/remediate")
def remediate():
    """
    Called by frontend after auto-fix animation completes.
    Resets system state to nominal.
    """
    global system_state
    system_state.update(SAFE_VALUES)
    system_state["status"] = "NOMINAL"
    print("[FedZTA API] ✅ System remediated — state reset to NOMINAL")
    return {"status": "NOMINAL", "message": "System auto-remediated successfully.",
            "new_state": system_state}


@app.get("/state")
def get_state():
    """Returns current simulated system state."""
    return system_state


# ── Run ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
