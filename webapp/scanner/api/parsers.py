# =============================================================
# parsers.py — ICS File Parsers
# Supports: draw.io XML, PLC/SCADA XML, JSON, CSV, PDF
# Returns a normalised dict: { file_type, graph, devices, summary }
# =============================================================

import xml.etree.ElementTree as ET
import json
import csv
import io
import re
from typing import Dict, Any, List


# ── DEVICE TYPE CLASSIFIER ──────────────────────────────────────

DEVICE_KEYWORDS = {
    "plc":            ["plc", "programmable logic", "siemens s7", "s7-", "allen bradley",
                       "controllogix", "modicon", "omron", "mitsubishi fx", "beckhoff"],
    "hmi":            ["hmi", "human machine interface", "scada terminal", "wonderware",
                       "ignition", "factorytalk view", "intouch"],
    "scada":          ["scada", "dcs", "distributed control", "ovation", "deltav",
                       "centum", "experion"],
    "historian":      ["historian", "osisoft", "pi server", "data historian",
                       "ip21", "aspen", "odbc bridge"],
    "firewall":       ["firewall", "palo alto", "fortinet", "checkpoint", "cisco asa",
                       "ngfw", "dmz", "idmz", "tofino"],
    "switch":         ["switch", "managed switch", "ethernet switch", "stratix",
                       "scalance", "layer 2", "layer 3"],
    "router":         ["router", "gateway", "cisco", "juniper", "wan router"],
    "engineering_ws": ["engineering workstation", "ews", "engineering station",
                       "programming terminal", "tia portal pc", "rslogix pc"],
    "rtu":            ["rtu", "remote terminal unit", "outstation", "ied",
                       "intelligent electronic"],
    "server":         ["server", "domain controller", "active directory", "jump server",
                       "application server", "web server", "patch server"],
    "corporate":      ["corporate", "office network", "it network", "business network",
                       "enterprise", "level 4", "level 5"],
    "internet":       ["internet", "cloud", "wan", "external network", "public", "isp"],
    "sensor":         ["sensor", "transmitter", "pt-", "ft-", "lt-", "at-",
                       "flow meter", "pressure transmitter", "level sensor"],
    "actuator":       ["valve", "pump", "motor", "vfd", "drive", "actuator",
                       "solenoid", "positioner"],
    "safety":         ["safety plc", "sis", "safety instrumented", "esd", "f&g",
                       "emergency shutdown", "triconex", "hima"],
}

IT_TYPES  = {"server", "corporate", "internet", "engineering_ws"}
OT_TYPES  = {"plc", "rtu", "hmi", "scada", "historian", "actuator", "sensor", "safety"}
NET_TYPES = {"firewall", "switch", "router"}


def classify_node(label: str, style: str = "") -> str:
    combined = (label + " " + style).lower()
    for node_type, keywords in DEVICE_KEYWORDS.items():
        if any(kw in combined for kw in keywords):
            return node_type
    return "generic"


# ── MAIN ROUTER ─────────────────────────────────────────────────

def parse_file(filename: str, content: bytes) -> Dict[str, Any]:
    """Route uploaded file to the correct parser."""

    fname = filename.lower()

    if fname.endswith(".drawio"):
        return parse_drawio(content.decode("utf-8", errors="ignore"))

    if fname.endswith(".xml"):
        text = content.decode("utf-8", errors="ignore")
        if "mxGraphModel" in text or "mxCell" in text:
            return parse_drawio(text)
        return parse_generic_xml(text)

    if fname.endswith(".json"):
        return parse_json(content.decode("utf-8", errors="ignore"))

    if fname.endswith(".csv"):
        return parse_csv(content.decode("utf-8", errors="ignore"))

    if fname.endswith(".pdf"):
        return parse_pdf(content)

    # Fallback: try as plain text
    try:
        return parse_generic_text(content.decode("utf-8", errors="ignore"), filename)
    except Exception:
        raise ValueError(f"Unsupported or unreadable file type: {filename}")


# ── DRAW.IO XML PARSER ──────────────────────────────────────────

def parse_drawio(xml_text: str) -> Dict[str, Any]:
    """Parse draw.io / mxGraph XML → exact topology with positions."""

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ValueError(f"Invalid XML in draw.io file: {e}")

    nodes, edges, devices, protocols = [], [], [], []

    for cell in root.iter("mxCell"):
        cell_id = cell.get("id", "")
        value   = (cell.get("value") or "").strip()
        style   = cell.get("style", "")

        if cell_id in ("0", "1") or not value:
            continue

        # ── Node ──
        if cell.get("vertex") == "1":
            geo = cell.find("mxGeometry")
            x = float(geo.get("x", 0)) if geo is not None else 0.0
            y = float(geo.get("y", 0)) if geo is not None else 0.0

            ntype = classify_node(value, style)
            nodes.append({
                "data": {
                    "id":       cell_id,
                    "label":    value,
                    "type":     ntype,
                    "severity": "clean",
                },
                "position": {"x": x, "y": y},
            })
            devices.append(value)

        # ── Edge ──
        elif cell.get("edge") == "1":
            src = cell.get("source", "")
            tgt = cell.get("target", "")
            if src and tgt:
                edges.append({
                    "data": {
                        "id":        cell_id,
                        "source":    src,
                        "target":    tgt,
                        "label":     value,
                        "dangerous": False,
                    }
                })
                if value:
                    protocols.append(value)

    node_labels    = ", ".join(list(dict.fromkeys(n["data"]["label"] for n in nodes))[:20])
    proto_labels   = ", ".join(list(dict.fromkeys(protocols))[:10]) or "None labeled"
    type_summary   = ", ".join(list(dict.fromkeys(n["data"]["type"] for n in nodes)))

    summary = (
        f"draw.io network topology diagram.\n"
        f"Devices ({len(nodes)} total): {node_labels}\n"
        f"Connections: {len(edges)} links\n"
        f"Protocols/labels on edges: {proto_labels}\n"
        f"Node types identified: {type_summary}"
    )

    return {
        "file_type": "network_diagram",
        "graph":     {"nodes": nodes, "edges": edges},
        "devices":   devices,
        "protocols": protocols,
        "summary":   summary,
        "has_positions": True,
    }


# ── GENERIC XML (PLC / SCADA CONFIG) ────────────────────────────

def parse_generic_xml(xml_text: str) -> Dict[str, Any]:
    """Parse PLC/SCADA XML exports — extracts devices, protocols, key values."""

    devices, protocols = [], []

    # Device model patterns — specific enough to avoid false matches
    device_re = [
        r"S7-\d+[\w-]*",              # S7-1500, S7-300, S7-400
        r"ControlLogix\s+\d+\w*",     # ControlLogix 5580
        r"Modicon\s+[A-Z]\d+\w*",     # Modicon M340, M580 (capital + digit)
        r"Siemens\s+S\d+[\w-]*",      # Siemens S7-1500 (dash included)
        r"Omron\s+C[A-Z]\d+\w*",      # Omron CJ2M etc
        r"Schneider\s+Modicon\s+\w+", # Schneider Modicon full name
        r"ABB\s+AC\d+\w*",            # ABB AC500 etc
        r"Beckhoff\s+C[A-Z]\d+\w*",   # Beckhoff CX series
        r"Rockwell\s+\w+\s+\d+\w*",   # Rockwell + model + number
    ]
    for pat in device_re:
        devices.extend(re.findall(pat, xml_text, re.IGNORECASE))

    # Protocol mentions
    for proto in ["Modbus", "DNP3", "EtherNet/IP", "PROFINET", "OPC UA",
                  "OPC DA", "IEC 61850", "BACnet", "HART", "Profibus", "Telnet",
                  "FTP", "HTTP", "RDP"]:
        if proto.lower() in xml_text.lower():
            protocols.append(proto)

    # Key-value pairs
    kv = re.findall(r"<(\w+)>([^<]{1,80})</\1>", xml_text)
    kv_str = "; ".join(f"{k}={v.strip()}" for k, v in kv[:25])

    # Auto-layout nodes from found devices
    nodes = []
    for i, dev in enumerate(list(dict.fromkeys(devices))[:12]):
        nodes.append({
            "data": {"id": str(i + 1), "label": dev,
                     "type": classify_node(dev), "severity": "clean"},
            "position": {"x": 0, "y": 0},
        })

    summary = (
        f"PLC/SCADA configuration export (XML).\n"
        f"Devices identified: {', '.join(dict.fromkeys(devices)) or 'None named explicitly'}\n"
        f"Protocols detected: {', '.join(protocols) or 'None'}\n"
        f"Key config entries: {kv_str[:600]}\n"
        f"Raw excerpt:\n{xml_text[:1200]}"
    )

    return {
        "file_type":  "plc_config",
        "graph":      {"nodes": nodes, "edges": []},
        "devices":    list(dict.fromkeys(devices)),
        "protocols":  protocols,
        "summary":    summary,
        "has_positions": False,
    }


# ── JSON CONFIG / SENSOR LOG ─────────────────────────────────────

def parse_json(json_text: str) -> Dict[str, Any]:
    """Parse JSON — detects whether it's a config or sensor log."""

    try:
        data = json.loads(json_text)
    except json.JSONDecodeError:
        return parse_generic_text(json_text, "file.json")

    # Sensor log heuristic: array of arrays or array of dicts with mostly numeric values
    if isinstance(data, list) and len(data) > 5:
        sample = data[0]
        if isinstance(sample, list):
            rows = [r for r in data[:1000] if isinstance(r, list)]
            return _sensor_result(rows, len(data))
        if isinstance(sample, dict):
            vals = list(sample.values())
            numeric_ratio = sum(1 for v in vals if isinstance(v, (int, float))) / max(len(vals), 1)
            if numeric_ratio > 0.6:
                rows = [[v for v in row.values() if isinstance(v, (int, float))]
                        for row in data[:1000] if isinstance(row, dict)]
                return _sensor_result(rows, len(data))

    # Otherwise treat as config
    json_str = json.dumps(data, indent=2)
    return parse_generic_text(json_str, "config.json")


def _sensor_result(rows: list, total: int) -> Dict[str, Any]:
    feat_count = len(rows[0]) if rows else 0
    return {
        "file_type":   "sensor_log",
        "graph":       {"nodes": [], "edges": []},
        "devices":     [],
        "sensor_data": rows,
        "summary":     f"Sensor log: {total} records, {feat_count} features per record.",
        "has_positions": False,
    }


# ── CSV SENSOR LOG ───────────────────────────────────────────────

def parse_csv(csv_text: str) -> Dict[str, Any]:
    """Parse CSV sensor log for FedZTA anomaly detection."""

    reader  = csv.reader(io.StringIO(csv_text))
    rows    = list(reader)

    if not rows:
        raise ValueError("CSV file is empty.")

    header    = rows[0]
    data_rows = rows[1:]

    # Parse each cell individually — non-numeric values (timestamps, labels)
    # are replaced with 0.5 (neutral) instead of dropping the whole row
    numeric_rows = []
    for row in data_rows[:1000]:
        numeric = []
        for v in row:
            try:
                numeric.append(float(v.strip()) if v.strip() else 0.5)
            except (ValueError, TypeError):
                numeric.append(0.5)   # timestamp / string column → neutral value
        if numeric:
            numeric_rows.append(numeric)

    summary = (
        f"ICS sensor log (CSV).\n"
        f"Features ({len(header)}): {', '.join(header[:25])}"
        f"{'...' if len(header) > 25 else ''}\n"
        f"Total records: {len(data_rows)}"
    )

    return {
        "file_type":   "sensor_log",
        "graph":       {"nodes": [], "edges": []},
        "devices":     [],
        "sensor_data": numeric_rows,
        "summary":     summary,
        "has_positions": False,
    }


# ── PDF PARSER ───────────────────────────────────────────────────

def parse_pdf(content: bytes) -> Dict[str, Any]:
    """Extract text from PDF (requires pdfplumber)."""

    try:
        import pdfplumber
        text_pages = []
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages[:12]:
                t = page.extract_text()
                if t:
                    text_pages.append(t)
        text = "\n".join(text_pages)
    except ImportError:
        # Fallback: raw bytes decode
        text = content.decode("utf-8", errors="ignore")
    except Exception as e:
        raise ValueError(f"PDF parsing error: {e}")

    if not text.strip():
        raise ValueError(
            "Could not extract text from this PDF. "
            "If it is a scanned image, please use a text-based PDF or draw.io XML instead."
        )

    return parse_generic_text(text, "document.pdf")


# ── GENERIC TEXT FALLBACK ────────────────────────────────────────

def parse_generic_text(text: str, filename: str) -> Dict[str, Any]:
    """Parse any text document — extract devices, protocols, build minimal graph."""

    devices, protocols = [], []

    device_re = [
        r"Siemens\s+S\d+[\w-]*",   # Siemens S7-1500 — more specific, listed first
        r"S7-\d+[\w-]*",            # S7-1500 fallback when "Siemens" prefix not present
        r"ControlLogix\s+\d+\w*",   # ControlLogix 5580
        r"Modicon\s+[A-Z]\d+\w*",   # Modicon M340 (capital + digit, avoids "Modicon auth")
    ]
    raw_devices = []
    for pat in device_re:
        raw_devices.extend(re.findall(pat, text, re.IGNORECASE))

    # Deduplicate: if match A is a substring of match B, discard A
    # e.g. "S7-1500" is dropped because "Siemens S7-1500" contains it
    deduped = []
    for d in raw_devices:
        dominated = any(
            d.lower() != other.lower() and d.lower() in other.lower()
            for other in raw_devices
        )
        if not dominated:
            deduped.append(d)
    devices = list(dict.fromkeys(deduped))  # preserve order, remove exact dupes

    for proto in ["Modbus", "DNP3", "EtherNet/IP", "PROFINET", "OPC UA",
                  "IEC 61850", "BACnet", "HART", "Telnet", "FTP", "HTTP", "RDP"]:
        if proto.lower() in text.lower():
            protocols.append(proto)

    nodes = []
    for i, dev in enumerate(devices[:10]):
        nodes.append({
            "data": {"id": str(i + 1), "label": dev,
                     "type": classify_node(dev), "severity": "clean"},
            "position": {"x": 0, "y": 0},
        })

    summary = (
        f"ICS document ({filename}).\n"
        f"Devices found: {', '.join(dict.fromkeys(devices)) or 'None named'}\n"
        f"Protocols: {', '.join(protocols) or 'None detected'}\n"
        f"Document text:\n{text[:2500]}"
    )

    return {
        "file_type":  "generic_doc",
        "graph":      {"nodes": nodes, "edges": []},
        "devices":    list(dict.fromkeys(devices)),
        "protocols":  protocols,
        "summary":    summary,
        "has_positions": False,
    }
