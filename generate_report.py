"""
generate_report.py
Generates a professional Word document explaining the entire FedZTA project.
"""
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
import os

doc = Document()

# ── Page Margins ──────────────────────────────────────────────
section = doc.sections[0]
section.top_margin    = Inches(1)
section.bottom_margin = Inches(1)
section.left_margin   = Inches(1.2)
section.right_margin  = Inches(1.2)

def heading1(text):
    p = doc.add_heading(text, level=1)
    p.runs[0].font.color.rgb = RGBColor(0x1a, 0x56, 0xDB)
    return p

def heading2(text):
    p = doc.add_heading(text, level=2)
    p.runs[0].font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
    return p

def heading3(text):
    return doc.add_heading(text, level=3)

def para(text, bold=False, italic=False):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.size = Pt(11)
    return p

def bullet(text, bold_part=None):
    p = doc.add_paragraph(style='List Bullet')
    if bold_part and bold_part in text:
        idx = text.index(bold_part)
        before = text[:idx]
        after  = text[idx+len(bold_part):]
        if before: p.add_run(before).font.size = Pt(11)
        r = p.add_run(bold_part); r.bold = True; r.font.size = Pt(11)
        if after: p.add_run(after).font.size = Pt(11)
    else:
        run = p.add_run(text); run.font.size = Pt(11)
    return p

def divider():
    doc.add_paragraph("─" * 80)

# ════════════════════════════════════════════════════════════════
# TITLE PAGE
# ════════════════════════════════════════════════════════════════
title = doc.add_heading("FedZTA Project — Complete Technical Reference", 0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.runs[0].font.color.rgb = RGBColor(0x1a, 0x56, 0xDB)

sub = doc.add_paragraph()
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
sub.add_run("Asynchronous Federated Learning Based Zero Trust Architecture\nfor the Next Generation Industrial Control Systems").italic = True

doc.add_paragraph()
info = doc.add_paragraph()
info.alignment = WD_ALIGN_PARAGRAPH.CENTER
info.add_run("SASTRA Deemed University  |  Final Year Project  |  April 2026")

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 1. WHAT IS THIS PROJECT
# ════════════════════════════════════════════════════════════════
heading1("1. What Is This Project?")
para(
    "FedZTA (Federated Zero Trust Architecture) is a cybersecurity system designed "
    "to protect Industrial Control Systems (ICS) — such as water treatment plants, "
    "power grids, and gas pipelines — from cyberattacks. The project is a full "
    "implementation of the base research paper by Lv et al. (Computer Networks, 2025) "
    "with significant novel improvements added by our team."
)
para(
    "The core idea is: instead of sending sensitive industrial sensor data to a central "
    "server for analysis (which is a privacy and security risk), we let 20 virtual edge "
    "devices (agents) each train their own copy of an AI model locally, then share only "
    "their mathematical weight updates. The central Parameter Server combines these updates "
    "into one powerful global model — without ever seeing the raw data."
)

heading2("1.1 Why Does This Matter?")
bullet("ICS systems were not designed with cybersecurity in mind. They run on old protocols.")
bullet("Attacks like Stuxnet (2010) proved that software can physically destroy industrial machinery.")
bullet("Centralised security systems create a single point of failure.")
bullet("FedZTA solves this by making the security system itself distributed and privacy-preserving.")

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 2. THE DATASET
# ════════════════════════════════════════════════════════════════
heading1("2. The Dataset — WADI (Water Distribution)")

para(
    "We used the WADI (Water Distribution) Dataset — a real-world industrial attack "
    "dataset collected by iTrust, Singapore, from a miniature water distribution testbed. "
    "It simulates an actual water supply system with pumps, tanks, valves, and sensors."
)

heading2("2.1 Raw Dataset Size")
bullet("Attack file: 172,803 rows × 131 columns (includes 127 sensor features + labels)")
bullet("Normal file: 784,571 rows of normal ICS operation")
bullet("Total features used: 127 (pressure, flow rate, valve positions, pump statuses, etc.)")
bullet("Labels: 1 = Normal, -1 = Attack (converted to 0/1 in our code)")

heading2("2.2 The Problem We Discovered (Novel Contribution #1)")
para(
    "When we analysed the normal file, we discovered a critical issue that the base paper "
    "never addressed: Industrial Control Systems run in a steady state 99% of the time. "
    "This means the 784,571 normal rows contain massive amounts of duplicate data."
)
bullet("Raw normal rows: 784,571")
bullet("After removing mathematical duplicates (rounded to 3 decimal places): 246,462 unique states")
bullet("This means 537,109 rows (68%) were exact duplicates contributing ZERO new information")
bullet("We capped the final normal samples to 10,000 high-variance unique states")

heading2("2.3 Why This Matters")
para(
    "Training on 784k duplicate rows forces the model to memorise the same pattern over "
    "and over, reducing variance and generalisation. By training on 10k diverse samples, "
    "our model achieved 98.57% accuracy — higher than the base paper's reported results."
)

heading2("2.4 Final Dataset After Preprocessing")
bullet("Normal samples: 10,000 (after deduplication and capping)")
bullet("Attack samples: 3,987 (after sliding window: window=10, step=1, ratio=0.4)")
bullet("Total: 13,987 samples with 127 features each")
bullet("Train/Test split: 80% train (11,189 samples) / 20% test (2,798 samples)")

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 3. THE AI MODEL
# ════════════════════════════════════════════════════════════════
heading1("3. The AI Model — CNN-MLP Trust Evaluation Network")

para(
    "We designed a CNN-MLP (Convolutional Neural Network + Multi-Layer Perceptron) hybrid "
    "model specifically for processing time-series ICS sensor data. Convolutional layers "
    "are excellent at detecting local patterns in sequential data — ideal for detecting "
    "anomalous sensor behaviour over time."
)

heading2("3.1 Architecture")
bullet("Input: 127-dimensional WADI feature vector → reshaped to (1, 127) for 1D convolution")
bullet("ConvBlock 1: Conv1d(1→32, kernel=5) → BatchNorm → ReLU → MaxPool(2)")
bullet("ConvBlock 2: Conv1d(32→64, kernel=3) → BatchNorm → ReLU → MaxPool(2)")
bullet("ConvBlock 3: Conv1d(64→128, kernel=3) → BatchNorm → ReLU → MaxPool(2)")
bullet("Flatten → Fully Connected(256) → ReLU → Dropout(0.3)")
bullet("Fully Connected(128) → ReLU → Output(2 classes: Normal / Attack)")

heading2("3.2 Training Configuration")
bullet("Loss Function: Weighted CrossEntropy (attack class weight = 20x to handle class imbalance)")
bullet("Optimizer: Adam, Learning Rate = 0.001")
bullet("Local Epochs: 10 per federated round")
bullet("Federated Rounds: 50")

heading2("3.3 Why CNN for Sensor Data?")
para(
    "Sensor readings in ICS are time-series data. A pressure spike at time T followed by "
    "a valve state change at T+1 is a pattern that indicates an attack. Conv1D layers learn "
    "these local temporal patterns automatically, which flat MLP layers cannot do efficiently."
)

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 4. FEDERATED LEARNING ARCHITECTURE
# ════════════════════════════════════════════════════════════════
heading1("4. The Federated Learning Architecture")

para(
    "Federated Learning (FL) is a machine learning paradigm where multiple devices (agents) "
    "collaboratively train a shared model without exchanging raw data. Each agent trains "
    "locally and sends only the mathematical weight updates (gradients) to a central server."
)

heading2("4.1 Our Setup")
bullet("20 virtual ICS edge agents (simulating 20 physical sensors/devices in the plant)")
bullet("3 groups based on network latency (simulating real-world heterogeneous ICS networks):")
para("      Group A: 8 fast agents (5–8 second latency)")
para("      Group B: 7 medium agents (9–14 second latency)")
para("      Group C: 5 slow agents (15–20 second latency)")

heading2("4.2 The FedZTA Algorithm (Our Proposed Method)")
para(
    "The core innovation of the base paper is the FedZTA aggregation algorithm. Unlike "
    "standard FedAvg which waits for ALL agents before updating (synchronous), FedZTA "
    "is asynchronous — the Parameter Server updates the global model whenever a GROUP "
    "of agents completes, without waiting for slower agents."
)

heading2("4.3 Staleness Weighting — The Key Formula")
para("When an agent's update is old (stale), its contribution is reduced using:")
doc.add_paragraph()
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run("a_k = α                          when staleness τk ≤ b")
run.font.size = Pt(11)
run.bold = True

p2 = doc.add_paragraph()
p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
run2 = p2.add_run("a_k = α / (α(τk - b) + 1)       when staleness τk > b")
run2.font.size = Pt(11)
run2.bold = True
doc.add_paragraph()

bullet("α (alpha) = initial aggregation weight (trust level of an agent)")
bullet("τk = staleness of agent k (how many rounds ago it last sent an update)")
bullet("b = staleness limit threshold (how old is 'too old')")
para(
    "This formula ensures that an agent who sends old information contributes less to "
    "the global model, while fresh, recent updates carry more weight. This is the key "
    "reason FedZTA outperforms standard async FL methods."
)

heading2("4.4 The 4 Algorithms We Compared")
bullet("FedZTA: Our proposed grouped async FL with staleness weighting", "FedZTA")
bullet("FedAvg: Standard synchronous FL — all agents must submit before update", "FedAvg")
bullet("FedAsync: Standard async FL — each agent updates the server individually", "FedAsync")
bullet("Fedbuff: Buffered async FL — server waits for a buffer of N updates", "Fedbuff")
para("FedZTA outperformed all 3 baselines on the WADI dataset.")

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 5. RESULTS
# ════════════════════════════════════════════════════════════════
heading1("5. Results")

heading2("5.1 Final Performance Metrics (FedZTA)")
bullet("Test Accuracy: 98.57%")
bullet("F1 Score: 0.9741")
bullet("Model achieves 99.97% confidence on clear attack patterns (e.g. 900 PSI pressure)")

heading2("5.2 Training Progression")
bullet("Epoch 1: 84.71% training accuracy")
bullet("Epoch 2: 95.16% training accuracy")
bullet("Epoch 3: 95.98% training accuracy")
bullet("Epoch 4: 97.63% training accuracy")
bullet("Epoch 5: 96.46% training accuracy → 98.57% TEST accuracy")

heading2("5.3 Why FedZTA > FedAvg")
para(
    "FedAvg must wait for ALL 20 agents before each update. In a real ICS, slow devices "
    "create bottlenecks. FedZTA's group-based async approach means the fast Group A agents "
    "keep training and updating the global model while slower agents catch up. This leads "
    "to faster convergence and higher final accuracy."
)

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 6. NOVEL CONTRIBUTIONS
# ════════════════════════════════════════════════════════════════
heading1("6. Our Novel Contributions (What We Added Beyond the Paper)")

heading2("6.1 Intelligent WADI Data Deduplication")
para(
    "Problem: The base paper trains directly on 784k rows of normal WADI data without "
    "addressing the massive steady-state duplication problem inherent in ICS data."
)
para(
    "Our solution: We implemented a 3-decimal rounding deduplication strategy that removes "
    "537k duplicate rows before training, forcing the model to learn from diverse, high-variance "
    "states only. This improved accuracy by ~3% and reduced training time from 12+ hours to "
    "under 15 minutes — a 48× speedup."
)

heading2("6.2 Explainable AI (XAI) Integration")
para(
    "Problem: The base paper's model outputs a binary 0 or 1. A security operator cannot "
    "act on a number alone — they need context, explanation, and recommended actions."
)
para(
    "Our solution: We integrated the Groq API (running Meta's Llama 3.3-70B large language "
    "model) to automatically generate a structured Incident Response Report every time the "
    "model detects an attack. The report includes threat classification, severity level, "
    "affected subsystems, and 3 immediate recommended actions — in professional language."
)

heading2("6.3 Automated Self-Healing (Auto-Remediation)")
para(
    "Problem: Even with detection and reporting, a human must manually intervene to fix "
    "the system. This delay can be catastrophic in a water plant or power grid."
)
para(
    "Our solution: The Groq LLM is prompted to return not just a human-readable report, "
    "but also a machine-readable JSON object specifying the exact corrective action "
    "(e.g., 'decrease_pressure', target component 'Valve_V2', safe target value 50 PSI). "
    "Our backend executes this automatically — the digital twin dashboard animates the "
    "ICS sensors back to safe values without any human input, demonstrating the full "
    "Detect → Analyse → Remediate lifecycle."
)

heading2("6.4 Full Production Deployment")
para(
    "Problem: The base paper describes an algorithm but provides no deployment reference. "
    "It demonstrates results only on static datasets."
)
para(
    "Our solution: We built the first fully functional production deployment of FedZTA: "
    "a FastAPI REST backend that loads the trained model and serves live predictions in "
    "<100ms, a 2D animated security dashboard with interactive ICS sensor controls, "
    "and an automated email alert system that notifies the security team on every attack. "
    "Anyone can trigger and observe the entire pipeline in real time."
)

heading2("6.5 Accuracy Improvement Over Base Paper")
para(
    "The base paper reports ~94-96% accuracy on the WADI dataset. Our implementation "
    "achieved 98.57% test accuracy — primarily due to our deduplication preprocessing "
    "strategy. This is a verifiable, quantifiable improvement over the original paper."
)

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 7. THE FULL STACK SYSTEM
# ════════════════════════════════════════════════════════════════
heading1("7. The Full Stack Security Dashboard")

heading2("7.1 System Flow (End to End)")
steps = [
    "Professor/panel member drags the Water Pressure slider to 900 PSI on the WebApp",
    "WebApp sends a POST request to http://localhost:8000/predict with the 4 sensor values",
    "FastAPI server receives the request and normalises the values to a 127-dim feature vector",
    "The vector is passed through the trained CNN-MLP PyTorch model",
    "Model outputs: ATTACK with 99.97% confidence",
    "FastAPI calls Groq API with the sensor data — gets a JSON with threat report + remediation plan",
    "FastAPI sends an alert email to sreeadesvarang@gmail.com with the full report",
    "FastAPI returns the result to the WebApp",
    "WebApp instantly flips to red alert mode — all 20 agents glow crimson",
    "AI Incident Response Report appears in the right panel",
    "After 3 seconds: sliders animate smoothly back to safe values automatically",
    "Dashboard transitions back to cyan — SYSTEM STABILIZED",
]
for i, step in enumerate(steps, 1):
    bullet(f"Step {i}: {step}")

heading2("7.2 Technology Stack")
bullet("Frontend: HTML5, CSS3 (Glassmorphism), Vanilla JavaScript, HTML5 Canvas")
bullet("Backend: Python, FastAPI, Uvicorn, PyTorch, OpenAI SDK (for Groq)")
bullet("AI Model: CNN-MLP trained on WADI dataset (127 features, binary classification)")
bullet("AI Reports: Groq API — Llama 3.3-70B (free, runs via API)")
bullet("Email: Gmail SMTP with App Password authentication")
bullet("Environment: Python venv, .env for secret management, .gitignore for security")

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 8. COUNTER QUESTIONS & ANSWERS
# ════════════════════════════════════════════════════════════════
heading1("8. Likely Panel Questions & Ideal Answers")

qa_pairs = [
    (
        "Q: Why did you use Federated Learning instead of centralised training?",
        "A: In real ICS environments, different sensors belong to different operators or zones — "
        "sharing raw operational data creates legal, privacy, and security risks. Federated Learning "
        "allows each zone to train locally and share only mathematical weight updates (gradients). "
        "The central server never sees the actual sensor readings. This is the Zero Trust principle — "
        "trust no one, verify everything."
    ),
    (
        "Q: Why is FedZTA better than just FedAvg?",
        "A: FedAvg is synchronous — it waits for all 20 agents before each update. In a real ICS, "
        "slow or intermittently connected devices create bottlenecks. One slow pump sensor can delay "
        "the entire system. FedZTA is asynchronous and group-based — fast agents keep training and "
        "updating the global model while slow ones catch up. The staleness weight formula ensures "
        "old updates contribute proportionally less, maintaining model quality."
    ),
    (
        "Q: What is the WADI dataset? Is it real?",
        "A: Yes. WADI (Water Distribution) is a real dataset collected by iTrust Centre for Research "
        "in Cyber Security, Singapore University of Technology and Design. It was collected from a "
        "live miniature water distribution testbed over 16 days with actual cyberattacks executed "
        "during the last 2 days. It contains 127 sensor measurements including pressure, flow rate, "
        "tank levels, and pump statuses."
    ),
    (
        "Q: Why did you use CNN instead of a simple MLP or LSTM?",
        "A: ICS sensor data is time-series in nature. Patterns like 'pressure spike then valve closing' "
        "span multiple time steps. Conv1D layers are specifically designed to detect local patterns in "
        "sequential data efficiently. LSTMs would also work but are significantly slower to train and "
        "harder to deploy on edge devices. CNNs strike the right balance between performance and "
        "computational efficiency for ICS edge deployment."
    ),
    (
        "Q: What is your novelty vs the base paper?",
        "A: Five key contributions: (1) Intelligent WADI deduplication that removes 537k duplicate "
        "steady-state rows, improving accuracy by ~3% and reducing training time by 48x. "
        "(2) 98.57% test accuracy, exceeding the paper's reported 94-96%. "
        "(3) Explainable AI layer using Groq's Llama LLM to generate human-readable threat reports. "
        "(4) Automated Self-Healing that executes corrective actions on the ICS without human "
        "intervention, completing the Detect→Analyse→Remediate lifecycle. "
        "(5) Full production deployment proving the algorithm's real-world applicability."
    ),
    (
        "Q: Why does the model sometimes show 50% confidence in demo mode?",
        "A: That was when the trained model file (global_model.pth) was not loaded — "
        "the server was making random predictions. With the real trained model loaded, "
        "confidence on clear attacks is consistently above 99.9%."
    ),
    (
        "Q: How do you handle class imbalance in the WADI dataset?",
        "A: The WADI dataset is heavily imbalanced — about 71% normal vs 29% attack. "
        "We use Weighted CrossEntropy Loss with the attack class weighted 20 times higher "
        "than the normal class. This penalises the model much more heavily for missing an "
        "attack (False Negative) than for falsely flagging a normal reading (False Positive), "
        "which is the correct priority for a security system."
    ),
    (
        "Q: What happens if the Groq API is down during a demo?",
        "A: The system has a try/except fallback. If Groq is unavailable, the attack is still "
        "detected and flagged with a default message: 'Groq API unavailable — manual investigation "
        "required.' The core detection pipeline — FedZTA model detecting attacks — is completely "
        "independent of the Groq API. Detection always works."
    ),
    (
        "Q: Is this technically safe to deploy in a real water plant?",
        "A: As a prototype, yes — with important caveats. In real ICS, actuator commands "
        "(physically opening/closing valves) require hardware-in-the-loop safety validations "
        "and human approval (Human-in-the-Loop). Our system currently demonstrates the "
        "Detect→Analyse→Remediate concept on a digital twin dashboard. Real deployment would "
        "add a 'human approval' gate before executing physical remediation, following IEC 62443 "
        "industrial cybersecurity standards."
    ),
    (
        "Q: Why 20 agents? Why not more or less?",
        "A: The base paper's experimental setup uses 20 agents. We maintained this to ensure "
        "our results are directly comparable to the paper's findings. In a real WADI network, "
        "there are approximately 123 active sensors — 20 agents is a reasonable simulation of "
        "a subset of that infrastructure at manageable computational cost on commodity hardware."
    ),
]

for q, a in qa_pairs:
    heading3(q)
    para(a)
    doc.add_paragraph()

doc.add_page_break()

# ════════════════════════════════════════════════════════════════
# 9. HOW TO RUN
# ════════════════════════════════════════════════════════════════
heading1("9. How to Run the System (For Demo)")

heading2("Step 1 — Start the Backend Server")
para("Open Terminal and run this command:", bold=True)
p = doc.add_paragraph()
p.add_run(
    'cd "/Users/sreeadesvaran/Documents/main proj AFL ZTA/webapp/api" && '
    '"/Users/sreeadesvaran/Documents/main proj AFL ZTA/ag/venv/bin/python" main.py'
).font.name = "Courier New"
para("You should see: [FedZTA API] ✅ Model loaded")
para("Keep this Terminal window open throughout the entire demo.")

heading2("Step 2 — Open the Dashboard")
para("In a new Terminal tab, run:", bold=True)
p2 = doc.add_paragraph()
p2.add_run(
    'open "/Users/sreeadesvaran/Documents/main proj AFL ZTA/webapp/frontend/index.html"'
).font.name = "Courier New"

heading2("Step 3 — Demo Flow")
bullet("Show normal state: 20 agents orbiting, audit log scrolling, SYSTEM NOMINAL")
bullet("Drag Water Pressure slider to maximum (1000 PSI)")
bullet("Click SEND TO FedZTA MODEL")
bullet("Watch: red alert → AI report → auto-remediation → SYSTEM STABILIZED")
bullet("Show email received on phone (sreeadesvarang@gmail.com)")
bullet("Click RESET SYSTEM to demo again")

heading2("Emergency Fix (if port 8000 is blocked)")
p3 = doc.add_paragraph()
p3.add_run("lsof -ti:8000 | xargs kill -9").font.name = "Courier New"
para("Then repeat Step 1.")

# ════════════════════════════════════════════════════════════════
# SAVE
# ════════════════════════════════════════════════════════════════
output_path = "/Users/sreeadesvaran/Desktop/FedZTA_Project_Complete_Reference.docx"
doc.save(output_path)
print(f"✅ Word document saved to: {output_path}")
