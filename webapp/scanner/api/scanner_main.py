# =============================================================
# scanner_main.py — ICS Vulnerability Scanner API
# FastAPI on port 8001 (FedZTA main API runs on 8000)
#
# POST /scan   — upload a file, get vulnerability report + graph
# GET  /health — liveness check
# =============================================================

import sys
import os
import json

# Make the ag/ folder importable for FedZTA model
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../ag"))

import torch
import torch.nn.functional as F
import numpy as np

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "../../api/.env"))

from parsers      import parse_file
from rule_scanner import run_rules
from groq_analyzer import analyze_with_groq
from cve_lookup   import lookup_cves


# ── FedZTA Model (optional — only used for sensor CSV/JSON) ────
MODEL_AVAILABLE = False
fedzta_model    = None

try:
    from model  import TrustEvaluationModel
    from config import Config

    MODEL_PATH  = os.path.join(os.path.dirname(__file__), "../../../ag/models/global_model.pth")
    fedzta_model = TrustEvaluationModel(total_dim=Config.WADI_TOTAL_DIM)

    if os.path.exists(MODEL_PATH):
        fedzta_model.load_state_dict(torch.load(MODEL_PATH, map_location="cpu"))
        MODEL_AVAILABLE = True
        print(f"[Scanner] ✅ FedZTA model loaded — sensor anomaly detection active")
    else:
        print(f"[Scanner] ⚠️  global_model.pth not found at {MODEL_PATH}")
        print("[Scanner]    Sensor log analysis will be skipped (no model).")

    fedzta_model.eval()

except Exception as e:
    print(f"[Scanner] ⚠️  FedZTA model unavailable: {e}")


# ── FastAPI App ─────────────────────────────────────────────────

app = FastAPI(title="ICS Vulnerability Scanner", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Endpoints ───────────────────────────────────────────────────

@app.get("/health")
def health():
    return {
        "status":        "online",
        "fedzta_model":  MODEL_AVAILABLE,
        "version":       "1.0",
    }


@app.post("/scan")
async def scan(file: UploadFile = File(...)):
    """
    Accepts an ICS file upload and returns a full vulnerability analysis:
    - graph JSON with annotated nodes (severity colour overlay)
    - list of findings (rule-based + CVE + FedZTA model)
    - Groq LLM expert report
    - severity stats

    Supported file types:
      .xml / .drawio  — network topology diagrams
      .xml            — PLC/SCADA config exports (detected automatically)
      .json           — ICS configs or sensor logs
      .csv            — sensor log data
      .pdf            — P&ID or architecture documents
    """

    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    content  = await file.read()
    filename = file.filename.lower()

    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if len(content) > 20 * 1024 * 1024:  # 20MB limit
        raise HTTPException(status_code=413, detail="File too large. Maximum size is 20MB.")

    print(f"\n[Scanner] ── New scan ─────────────────────────────────────")
    print(f"[Scanner] File: {file.filename}  ({len(content):,} bytes)")

    # ── 1. Parse ─────────────────────────────────────────────────
    try:
        parsed = parse_file(filename, content)
        print(f"[Scanner] ✅ Parsed as: {parsed['file_type']}  "
              f"({len(parsed['graph']['nodes'])} nodes, "
              f"{len(parsed['graph']['edges'])} edges)")
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Failed to parse file: {e}")

    # ── 2. Rule-based scan ────────────────────────────────────────
    rule_findings = run_rules(parsed)
    print(f"[Scanner] 🔍 Rules: {len(rule_findings)} findings")

    # ── 3. CVE lookup ─────────────────────────────────────────────
    cve_findings = []
    if parsed.get("devices"):
        cve_findings = lookup_cves(parsed["devices"])
        print(f"[Scanner] 🗄️  CVEs: {len(cve_findings)} matched")

    # ── 4. FedZTA model (sensor logs only) ───────────────────────
    sensor_findings = []
    if parsed["file_type"] == "sensor_log":
        if MODEL_AVAILABLE and fedzta_model:
            sensor_findings = _run_fedzta(parsed.get("sensor_data", []))
            print(f"[Scanner] 🤖 FedZTA: {len(sensor_findings)} anomaly findings")
        else:
            print("[Scanner] ⚠️  Sensor log uploaded but FedZTA model not available.")

    # ── 5. Groq LLM analysis ──────────────────────────────────────
    combined_findings = rule_findings + cve_findings
    groq_report = analyze_with_groq(
        parsed["summary"],
        combined_findings,
        parsed["file_type"],
    )
    print(f"[Scanner] 🧠 Groq: overall_risk={groq_report.get('overall_risk', '?')}, "
          f"score={groq_report.get('risk_score', '?')}")

    # ── 6. Annotate graph ─────────────────────────────────────────
    all_findings = combined_findings + sensor_findings
    graph = _annotate_graph(parsed["graph"], all_findings)

    # ── 7. Stats ──────────────────────────────────────────────────
    stats = {
        "critical":   sum(1 for f in all_findings if f["severity"] == "CRITICAL"),
        "high":       sum(1 for f in all_findings if f["severity"] == "HIGH"),
        "medium":     sum(1 for f in all_findings if f["severity"] == "MEDIUM"),
        "low":        sum(1 for f in all_findings if f["severity"] == "LOW"),
        "total":      len(all_findings),
        "cve_count":  len(cve_findings),
        "node_count": len(graph["nodes"]),
        "edge_count": len(graph["edges"]),
    }
    print(f"[Scanner] 📊 Stats: {stats}")
    print(f"[Scanner] ── Scan complete ─────────────────────────────────\n")

    return {
        "file_type":  parsed["file_type"],
        "filename":   file.filename,
        "graph":      graph,
        "findings":   all_findings,
        "report":     groq_report,
        "stats":      stats,
        "has_fedzta": MODEL_AVAILABLE and parsed["file_type"] == "sensor_log",
    }


# ── Internal helpers ─────────────────────────────────────────────

def _run_fedzta(sensor_rows: list) -> list:
    """Run FedZTA CNN-MLP on sensor rows. Returns attack finding if anomalies detected."""

    if not sensor_rows:
        return []

    attack_indices = []
    total = min(len(sensor_rows), 500)

    for i in range(total):
        try:
            feat = np.array(sensor_rows[i], dtype=np.float32)
            if len(feat) < 127:
                feat = np.pad(feat, (0, 127 - len(feat)), constant_values=0.5)
            elif len(feat) > 127:
                feat = feat[:127]

            tensor = torch.tensor(feat).unsqueeze(0)
            with torch.no_grad():
                logits = fedzta_model(tensor)
                probs  = F.softmax(logits, dim=1)
                pred   = torch.argmax(probs, dim=1).item()

            if pred == 1:
                attack_indices.append(i)
        except Exception:
            pass

    if not attack_indices:
        return []

    pct      = (len(attack_indices) / total) * 100
    severity = "CRITICAL" if pct > 20 else "HIGH" if pct > 5 else "MEDIUM"
    idx_str  = str(attack_indices[:10]) + ("..." if len(attack_indices) > 10 else "")

    return [{
        "id":          "FEDZTA-001",
        "severity":    severity,
        "title":       "Anomalous Sensor Behaviour — FedZTA Model Detection",
        "description": (
            f"The FedZTA CNN-MLP model (trained on WADI water distribution attack dataset) "
            f"flagged {len(attack_indices)} of {total} sensor readings as attack patterns "
            f"({pct:.1f}%). Anomalous sample indices: {idx_str}. "
            "This indicates historical or active cyber-physical attacks in the sensor data."
        ),
        "remediation": (
            "1. Isolate and inspect the flagged time windows against physical plant records.\n"
            "2. Cross-reference with SCADA historian for corroborating alarms.\n"
            "3. Verify physical sensor integrity — check for spoofing or tampering.\n"
            "4. Trigger incident response procedure per your ICS-IR playbook.\n"
            "5. Preserve all logs for forensic analysis before any remediation."
        ),
        "node_ids":   [],
        "cve":        None,
        "source":     "FedZTA Model (WADI-trained CNN-MLP)",
    }]


def _annotate_graph(graph: dict, findings: list) -> dict:
    """Add severity field to each node based on worst finding referencing it.
    For text-based files (no edge data), also match CVE findings to nodes
    by comparing device keywords in the finding title against node labels."""

    rank = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFO": 0}
    node_sev: dict = {}

    # Pass 1: direct node_id references (draw.io graphs)
    for f in findings:
        for nid in f.get("node_ids", []):
            cur = node_sev.get(nid, "INFO")
            if rank.get(f["severity"], 0) > rank.get(cur, 0):
                node_sev[nid] = f["severity"]

    # Pass 2: fuzzy label match for CVE findings on auto-generated nodes
    # (text-parsed files: PDF, XML, JSON where node_ids is always [])
    nodes = graph.get("nodes", [])
    for f in findings:
        if f.get("node_ids"):
            continue  # already handled above
        title_lower = f.get("title", "").lower()
        for node in nodes:
            label = node.get("data", {}).get("label", "").lower()
            # Match if any significant word in the node label appears in the finding title
            words = [w for w in label.split() if len(w) > 3]
            if any(w in title_lower for w in words):
                nid = node.get("data", {}).get("id", "")
                cur = node_sev.get(nid, "INFO")
                if rank.get(f["severity"], 0) > rank.get(cur, 0):
                    node_sev[nid] = f["severity"]

    for node in nodes:
        nid = node.get("data", {}).get("id", "")
        node["data"]["severity"] = node_sev.get(nid, "clean")

    return graph


# ── Entry point ─────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    print("=" * 60)
    print(" ICS Vulnerability Scanner API")
    print(" Listening on: http://localhost:8001")
    print(" FedZTA main API:  http://localhost:8000")
    print("=" * 60)
    uvicorn.run("scanner_main:app", host="0.0.0.0", port=8001, reload=False)
