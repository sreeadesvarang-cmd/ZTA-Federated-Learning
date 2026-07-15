# =============================================================
# groq_analyzer.py — Groq LLM Expert Analysis
# Model: llama-3.3-70b-versatile (free tier)
# Token budget: ~1,500 input + ~800 output per scan
# =============================================================

import os
import json
from openai import OpenAI
from typing import List, Dict
from dotenv import load_dotenv

# Load from the main webapp .env
_env_path = os.path.join(os.path.dirname(__file__), "../../api/.env")
load_dotenv(_env_path)

_client = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY not found in .env. "
                "Add it to webapp/api/.env — get a free key at console.groq.com"
            )
        _client = OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
        )
    return _client


SYSTEM_PROMPT = """You are an elite ICS/OT cybersecurity expert equivalent to a senior analyst at Dragos, Claroty, or Nozomi Networks. You have deep expertise in IEC 62443, NERC CIP, NIST SP 800-82, and the MITRE ATT&CK for ICS framework.

You MUST respond with ONLY a raw JSON object — no markdown, no ``` code blocks, no preamble. Exactly this format:
{
  "overall_risk": "CRITICAL",
  "risk_score": 8.5,
  "executive_summary": "2-3 sentence plain-language summary for a plant manager with no security background. Explain the business and safety risk, not technical details.",
  "technical_summary": "2-3 sentence technical summary for a security engineer. Mention specific protocols, attack vectors, and affected components.",
  "key_findings": [
    {
      "title": "Finding title",
      "detail": "Specific technical detail about why this is dangerous in THIS architecture",
      "impact": "What an attacker could concretely do — be specific about physical consequences",
      "mitre_technique": "T0886 or similar ATT&CK for ICS technique ID if applicable"
    }
  ],
  "top_remediation_priorities": [
    "Priority 1: Immediate (0-30 days) — specific actionable step",
    "Priority 2: Short-term (1-3 months) — specific actionable step",
    "Priority 3: Medium-term (3-6 months) — specific actionable step"
  ],
  "compliance_gaps": [
    "IEC 62443-3-3 SR 5.1: Network Segmentation not implemented",
    "NERC CIP-005: Electronic Security Perimeter not defined"
  ],
  "estimated_remediation_effort": "e.g. 2-4 weeks with 1 security engineer + network team"
}

overall_risk must be one of: CRITICAL, HIGH, MEDIUM, LOW
risk_score must be a float from 0.0 to 10.0
key_findings: provide 2-4 findings maximum
compliance_gaps: provide 2-3 gaps maximum"""


FILE_TYPE_CONTEXT = {
    "network_diagram": "a draw.io network topology diagram of the ICS infrastructure",
    "plc_config":      "a PLC/SCADA configuration export file",
    "sensor_log":      "ICS sensor log data analysed by a trained anomaly detection model",
    "generic_doc":     "an ICS architecture or network design document",
}


def analyze_with_groq(file_summary: str, findings: List[Dict], file_type: str) -> Dict:
    """
    Send condensed file summary + rule findings to Groq for expert contextual analysis.
    Returns a structured report dict.
    """
    context = FILE_TYPE_CONTEXT.get(file_type, "an ICS file")

    # Build findings text (cap at 10 to control tokens)
    findings_text = ""
    for f in findings[:10]:
        sev   = f.get("severity", "?")
        title = f.get("title", "?")
        desc  = f.get("description", "")[:180]
        cve   = f" [{f['cve']}]" if f.get("cve") else ""
        findings_text += f"\n• [{sev}]{cve} {title}: {desc}"

    user_prompt = (
        f"Analyse this ICS security assessment. The user uploaded {context}.\n\n"
        f"FILE ANALYSIS SUMMARY:\n{file_summary[:1800]}\n\n"
        f"AUTOMATED SCANNER FINDINGS ({len(findings)} total):"
        f"{findings_text if findings_text else chr(10) + 'No specific rule violations detected — analyse the architecture for contextual risks and best-practice gaps.'}\n\n"
        f"Provide your expert ICS security assessment as the JSON object specified in the system prompt."
    )

    try:
        client   = _get_client()
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": user_prompt},
            ],
            max_tokens=900,
            temperature=0.2,
        )

        raw = response.choices[0].message.content.strip()
        raw = raw.replace("```json", "").replace("```", "").strip()

        # Strip any leading/trailing text outside the JSON
        start = raw.find("{")
        end   = raw.rfind("}") + 1
        if start != -1 and end > start:
            raw = raw[start:end]

        return json.loads(raw)

    except json.JSONDecodeError as e:
        return _fallback_report(
            f"Groq returned non-JSON response. Rule-based findings above are still valid. "
            f"JSON error: {e}"
        )
    except Exception as e:
        return _fallback_report(str(e))


def _fallback_report(error_msg: str) -> Dict:
    return {
        "overall_risk":   "UNKNOWN",
        "risk_score":     0.0,
        "executive_summary": (
            "AI analysis could not be completed. "
            "The automated rule scanner findings above are still accurate and actionable. "
            f"Error: {error_msg[:200]}"
        ),
        "technical_summary": (
            "Groq LLM analysis unavailable. Review the rule-based and CVE findings "
            "in the findings panel for specific vulnerabilities and remediation steps."
        ),
        "key_findings":               [],
        "top_remediation_priorities": [],
        "compliance_gaps":            [],
        "estimated_remediation_effort": "Unknown — consult a qualified ICS security engineer.",
    }
