# =============================================================
# mailer.py
# Automated Email Alert System for FedZTA Attack Detection
# Uses Gmail SMTP to send Claude-generated threat reports
# =============================================================

import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()  # load credentials from .env

# ── Credentials loaded securely from .env ─────────────────────
SENDER_EMAIL    = os.getenv("SENDER_EMAIL")
SENDER_PASSWORD = os.getenv("SENDER_PASSWORD")
RECEIVER_EMAIL  = os.getenv("RECEIVER_EMAIL")


def send_alert_email(claude_report: str, sensor_values: dict):
    """
    Fire off a professional HTML threat alert email.
    Called automatically by the FastAPI backend when an attack is detected.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Build sensor reading rows for HTML table
    sensor_rows = "".join(
        f"<tr><td style='padding:6px 12px;color:#aaa;'>{k}</td>"
        f"<td style='padding:6px 12px;color:#ff4444;font-weight:bold;'>{v}</td></tr>"
        for k, v in sensor_values.items()
    )

    html_body = f"""
    <html>
    <body style="background:#0a0a1a;font-family:Arial,sans-serif;color:#e0e0e0;padding:30px;">
      <div style="max-width:680px;margin:auto;background:#111827;border-radius:12px;
                  border:1px solid #ff4444;padding:30px;">

        <div style="background:#ff0844;border-radius:8px;padding:14px 20px;margin-bottom:24px;">
          <h1 style="margin:0;font-size:22px;color:#fff;">
            ⚠️ FedZTA CRITICAL SECURITY ALERT
          </h1>
          <p style="margin:4px 0 0;font-size:13px;color:#ffcccc;">
            Detected at: {timestamp}
          </p>
        </div>

        <h2 style="color:#ff6666;font-size:16px;">Anomalous Sensor Readings</h2>
        <table style="width:100%;border-collapse:collapse;background:#0d1117;
                      border-radius:8px;overflow:hidden;margin-bottom:24px;">
          <thead>
            <tr style="background:#1a1a2e;">
              <th style="padding:8px 12px;text-align:left;color:#888;">Sensor</th>
              <th style="padding:8px 12px;text-align:left;color:#888;">Value</th>
            </tr>
          </thead>
          <tbody>{sensor_rows}</tbody>
        </table>

        <h2 style="color:#ff6666;font-size:16px;">AI Threat Analysis (Claude)</h2>
        <div style="background:#0d1117;border-left:4px solid #ff4444;
                    padding:16px 20px;border-radius:6px;font-size:14px;
                    line-height:1.7;color:#ccc;">
          {claude_report.replace(chr(10), '<br>')}
        </div>

        <div style="margin-top:24px;padding-top:16px;border-top:1px solid #333;
                    font-size:12px;color:#555;text-align:center;">
          FedZTA Zero Trust Architecture — Automated Incident Response System
        </div>
      </div>
    </body>
    </html>
    """

    msg                    = MIMEMultipart("alternative")
    msg["Subject"]         = f"🚨 [FedZTA ALERT] Cyberattack Detected — {timestamp}"
    msg["From"]            = SENDER_EMAIL
    msg["To"]              = RECEIVER_EMAIL
    msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.sendmail(SENDER_EMAIL, RECEIVER_EMAIL, msg.as_string())
        print(f"[MAILER] ✅ Alert email sent to {RECEIVER_EMAIL}")
    except Exception as e:
        print(f"[MAILER] ❌ Email failed: {e}")
