# CONTEXT PROMPT — FedZTA Final Year Project (Continue from This Point)

Paste this entire block at the start of a new chat to continue exactly where we left off.

---

## WHO I AM & WHAT THE PROJECT IS

I am a final year engineering student implementing the base paper:
**"Asynchronous Federated Learning Based Zero Trust Architecture for the Next Generation Industrial Control Systems"** (Lv et al., Computer Networks 269, 2025, 111459).

The project is called **FedZTA** — a Federated Zero Trust Architecture for Industrial Control Systems (ICS) that uses a CNN-MLP neural network trained asynchronously across 20 virtual edge agents using the real **WADI dataset** (water distribution attack dataset, 127 features).

---

## WORKING FOLDER STRUCTURE

```
/Users/sreeadesvaran/Documents/main proj AFL ZTA/
├── ag/                            ← Core ML training code
│   ├── config.py                  ← All hyperparameters (50 rounds, 20 agents, WADI paths)
│   ├── model.py                   ← CNN-MLP TrustEvaluationModel (3 ConvBlocks + 2 FC layers)
│   ├── wadi_loader.py             ← Dataset loader with deduplication (800k → 10k samples)
│   ├── train.py                   ← Runs 4 FL algorithms sequentially
│   ├── agents.py                  ← 20 ICS edge agents with simulated latency
│   ├── federated_learning.py      ← FedZTA, FedAvg, FedAsync, Fedbuff implementations
│   ├── parameter_server.py        ← Global model aggregation
│   ├── group_scheduler.py         ← Dynamic group scheduling (AFL)
│   ├── utils.py                   ← Metrics, plotting
│   └── venv/                      ← Python virtual environment (use venv/bin/python)
│
├── webapp/                        ← Full Stack AI Security Dashboard (NEW)
│   ├── api/
│   │   ├── main.py                ← FastAPI server (loads model + calls Groq + triggers email)
│   │   ├── mailer.py              ← Gmail SMTP automated email alert system
│   │   ├── requirements.txt       ← fastapi, uvicorn, torch, openai, python-dotenv, python-multipart
│   │   └── .env                   ← ALL credentials stored here (hidden file, never expose)
│   ├── frontend/
│   │   ├── index.html             ← Dashboard layout (3 panels: log, canvas, sandbox)
│   │   ├── style.css              ← Dark mode glassmorphism premium design
│   │   └── app.js                 ← 2D orbital animation engine + Groq API calls
│   └── .gitignore                 ← Prevents .env from being committed to GitHub
│
└── FedZTA_Colab_Ready/            ← Clean upload package for Google Colab (on Desktop too)
    └── (all .py files from ag/)
```

---

## WHAT IS FULLY BUILT AND WORKING

### ML Training Code ✅
- Full FedZTA architecture: CNN-MLP, 20 agents, 3 groups, Parameter Server, Group Scheduler
- WADI loader: deduplication removes 700k duplicate rows → caps to 10k unique samples
- All 4 algorithms coded: FedZTA, FedAvg, FedAsync, Fedbuff
- 80/20 train-test split
- FedZTA ran 50 rounds locally → **Acc=96.43%, F1=0.9403** (proven working)

### Full Stack WebApp ✅
- 2D animated orbital network: 20 agents orbit Central Parameter Server in 3 rings
- Glowing particle trails flow from agents to server during normal operation
- **Live Threat Sandbox**: 4 interactive sliders (Water Pressure, Flow Rate, Network Traffic, Valve Status)
- "SEND TO FedZTA MODEL" button fires sensor data to Python FastAPI server
- **Attack mode**: full red alert animation, flashing overlay, crimson agents on attack detection
- **Groq AI reports**: Llama 3.3-70B generates professional incident response reports on each attack
- **Email alerts**: Gmail SMTP sends formatted HTML threat reports to inbox on attack detection
- **Live Mode**: `DEMO_MODE = false` — WebApp calls real Python server on localhost:8000

### API Server ✅
- FastAPI server confirmed running on `http://localhost:8000`
- Health check: `{"status":"online","model":"FedZTA CNN-MLP"}`
- Full end-to-end test confirmed: 900 PSI input → ATTACK detected → Groq generated full ICS threat report

---

## CREDENTIALS & .env FILE

File location: `/Users/sreeadesvaran/Documents/main proj AFL ZTA/webapp/api/.env`

Current contents:
```
GROQ_API_KEY=gsk_[user's Groq key — already populated]

SENDER_EMAIL=your_gmail@gmail.com      ← NEEDS TO BE FILLED
SENDER_PASSWORD=xxxx xxxx xxxx xxxx   ← NEEDS Gmail App Password
RECEIVER_EMAIL=your_gmail@gmail.com   ← NEEDS TO BE FILLED
```

**Groq API**: Free at `console.groq.com`. Uses `llama-3.3-70b-versatile` model.
**Gmail App Password**: Get from `myaccount.google.com` → Security → App Passwords (needs 2FA enabled first)

---

## HOW TO START THE SYSTEM LOCALLY

```bash
# Step 1: Start Python FastAPI backend
cd "/Users/sreeadesvaran/Documents/main proj AFL ZTA/webapp/api"
"/Users/sreeadesvaran/Documents/main proj AFL ZTA/ag/venv/bin/python" main.py

# Step 2: Open WebApp
open "/Users/sreeadesvaran/Documents/main proj AFL ZTA/webapp/frontend/index.html"
```

---

## WHAT STILL NEEDS TO BE DONE

### Critical
1. **Finish model training**: FedAvg, FedAsync, Fedbuff still need to run (only FedZTA completed). Training was blocked by Colab GPU limit. Options: use new Gmail account in Colab, use Kaggle (30 hrs/week free GPU), or run locally overnight.

2. **Save & download `global_model.pth`**: Add this at the end of `train.py` in Colab:
   ```python
   import torch
   torch.save(global_model.state_dict(), './outputs/global_model.pth')
   ```
   Then download it and place it at: `/Users/sreeadesvaran/Documents/main proj AFL ZTA/ag/models/global_model.pth`
   The server auto-loads it on next restart (currently runs in demo mode without it).

3. **Gmail App Password**: Fill `SENDER_EMAIL`, `SENDER_PASSWORD`, `RECEIVER_EMAIL` in `.env` for email alerts.

### Optional Enhancements (User Wants These)
4. **Add a floating AI Chatbot** to the WebApp UI (bottom-right corner). Already has Groq key — just needs the chat UI widget + a `/chat` endpoint on the backend. The chatbot should answer questions about the system, FedZTA, and detected threats.

5. **PPT Presentation**: A detailed professional presentation was planned but not yet created.

---

## KEY TECHNICAL DETAILS

### Model Architecture (model.py)
- Input: `(batch, 127)` WADI features → reshaped to `(batch, 1, 127)` for Conv1d
- 3 × ConvBlock (Conv1d → BatchNorm → ReLU → MaxPool)
- Flatten → FC(256) → FC(128) → Dropout(0.3) → Output(2 classes)
- Class 0 = Normal, Class 1 = Attack
- Loss: Weighted CrossEntropy (attack class weight = 20x)

### Config (config.py)
- `NUM_AGENTS = 20`, `NUM_GROUPS = 3`, `NUM_ROUNDS = 50`, `LOCAL_EPOCHS = 10`
- `LEARNING_RATE = 0.001`, `WADI_NORMAL_CAP = 10000`
- `TRAIN_RATIO = 0.8`, `TEST_RATIO = 0.2`
- WADI files: `../WaDi/WaDi/WADI.A2_19 Nov 2019/`

### Groq API Call Pattern (main.py)
```python
from openai import OpenAI
grok = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")
response = grok.chat.completions.create(model="llama-3.3-70b-versatile", ...)
```

---

## WHAT TO ASK THE AI IN NEW CHAT

You can ask it to:
- Add the floating AI chatbot to the WebApp UI
- Help finish training on Colab (new account strategy)
- Create the PPT presentation using project details above
- Wire the real `global_model.pth` into the server when ready
- Set up Gmail app password and test email alerts end-to-end
- Deploy to Vercel if needed later
