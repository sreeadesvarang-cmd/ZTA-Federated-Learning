# =============================================================
# rule_scanner.py — ICS Security Rule Engine
# 10 deterministic rules covering architecture, protocol,
# credential, and availability risks.
# =============================================================

from typing import List, Dict, Any

# Node type groupings
OT_TYPES  = {"plc", "rtu", "hmi", "scada", "historian", "actuator", "sensor", "safety"}
IT_TYPES  = {"server", "corporate", "internet", "engineering_ws"}
NET_TYPES = {"firewall", "switch", "router"}

# Dangerous protocol definitions: keyword → (rule_id, title, severity, description, remediation)
DANGEROUS_PROTOCOLS = {
    "modbus": (
        "PROTO-001",
        "Modbus TCP Without Authentication",
        "HIGH",
        "Modbus TCP has no built-in authentication or encryption. Any device on the same network "
        "segment can read or write PLC register values, allowing an attacker to manipulate "
        "physical process setpoints (pressure, flow, valve positions) without credentials.",
        "Wrap Modbus TCP inside a VPN tunnel between zones, or replace with OPC UA (which has "
        "certificate-based auth). Deploy a Modbus-aware firewall (e.g. Tofino Xenon) that "
        "enforces read-only rules from untrusted subnets."
    ),
    "dnp3": (
        "PROTO-002",
        "DNP3 Without Secure Authentication (SA5)",
        "HIGH",
        "Unauthenticated DNP3 is vulnerable to replay attacks and spoofed commands. An attacker "
        "on the OT network can send forged OPERATE commands to field RTUs (open valves, "
        "trip breakers, change setpoints) with no credentials required.",
        "Upgrade to DNP3 Secure Authentication v5 (SA5) per IEEE 1815-2012. If SA5 is not "
        "supported by legacy devices, isolate DNP3 segments behind a unidirectional gateway "
        "(data diode) so commands can only flow from the master outstation."
    ),
    "telnet": (
        "PROTO-003",
        "Telnet — Cleartext Remote Access",
        "CRITICAL",
        "Telnet transmits all credentials and commands in cleartext. A single packet capture "
        "on the OT LAN reveals PLC/HMI passwords. Nation-state ICS malware (Industroyer, "
        "Triton) leverages cleartext management protocols as a lateral movement vector.",
        "Disable Telnet on all ICS devices immediately. Replace with SSH. If a device does "
        "not support SSH, it should be replaced or isolated behind a terminal server that "
        "provides SSH-to-Telnet translation with strict ACLs."
    ),
    "ftp": (
        "PROTO-004",
        "FTP — Cleartext File Transfer",
        "HIGH",
        "FTP transmits authentication credentials and file contents in cleartext. Firmware "
        "updates and PLC program transfers via FTP are susceptible to man-in-the-middle "
        "attacks that can inject malicious logic into control programs.",
        "Replace FTP with SFTP or SCP for all file transfers. Disable the FTP service on "
        "PLCs and HMIs through the device configuration interface. Verify FTP is not "
        "re-enabled by vendor default on firmware updates."
    ),
    "http": (
        "PROTO-005",
        "Unencrypted HTTP on HMI/SCADA Web Interface",
        "MEDIUM",
        "HTTP exposes HMI session tokens, operator credentials, and SCADA process values "
        "in cleartext. An attacker on the control network can hijack an authenticated "
        "HMI session and issue commands as a legitimate operator.",
        "Enforce HTTPS with a valid TLS certificate on all HMI web interfaces. Configure "
        "HTTP-to-HTTPS redirect. Use TLS 1.2 minimum — disable SSLv3, TLS 1.0/1.1. "
        "Consider certificate pinning for HMI clients."
    ),
    "rdp": (
        "PROTO-006",
        "RDP Exposed in OT Network",
        "HIGH",
        "RDP has a documented history of critical vulnerabilities (BlueKeep CVE-2019-0708, "
        "DejaBlue CVE-2019-1182). RDP exposed on OT hosts is actively scanned by threat "
        "actors via Shodan and is a common ransomware entry point into ICS environments.",
        "Restrict RDP to jump server only. Enable Network Level Authentication (NLA). "
        "Apply all Microsoft patches. Consider replacing RDP with a purpose-built "
        "ICS remote access solution with MFA (e.g., Claroty SRA, Tosibox)."
    ),
    "vnc": (
        "PROTO-007",
        "VNC Remote Desktop Detected",
        "MEDIUM",
        "VNC often uses weak or no authentication in ICS deployments. VNC traffic can "
        "also be intercepted to capture screen content showing process values and HMI layouts.",
        "Restrict VNC to maintenance periods only. Require password authentication. "
        "Tunnel VNC over SSH. Prefer vendor-provided remote support tools with audit logging."
    ),
}


def run_rules(parsed: Dict[str, Any]) -> List[Dict]:
    """Run all security rules against the parsed file data. Returns list of findings."""

    findings  = []
    graph     = parsed.get("graph", {"nodes": [], "edges": []})
    nodes     = graph.get("nodes", [])
    edges     = graph.get("edges", [])
    summary   = parsed.get("summary", "").lower()
    protocols = [p.lower() for p in parsed.get("protocols", [])]
    node_map  = {n["data"]["id"]: n["data"] for n in nodes}

    # ── RULE 1: Direct IT-OT Connection ─────────────────────────
    for edge in edges:
        src_d = node_map.get(edge["data"].get("source", ""), {})
        tgt_d = node_map.get(edge["data"].get("target", ""), {})
        st, tt = src_d.get("type", ""), tgt_d.get("type", "")

        if (st in IT_TYPES and tt in OT_TYPES) or (st in OT_TYPES and tt in IT_TYPES):
            findings.append(_finding(
                "ARCH-001", "CRITICAL",
                "Direct IT-OT Connection — No Firewall or DMZ",
                f"A direct connection exists between '{src_d.get('label', '?')}' ({st}) and "
                f"'{tgt_d.get('label', '?')}' ({tt}) with no firewall or DMZ in the path. "
                "This violates the Purdue Model and IEC 62443 Zone/Conduit model. "
                "A single phishing email in the IT network becomes a direct path to PLC control.",
                "Insert an ICS-aware NGFW (Fortinet, Palo Alto, Cisco ASA) between IT and OT. "
                "Implement a DMZ with a historian using the data diode pattern: "
                "OT → Historian → DMZ → IT (one-way). Enforce strict allowlisting on the firewall.",
                [edge["data"].get("source", ""), edge["data"].get("target", "")],
                edge=edge
            ))

    # ── RULE 2: Internet-Facing OT Device ───────────────────────
    for edge in edges:
        src_d = node_map.get(edge["data"].get("source", ""), {})
        tgt_d = node_map.get(edge["data"].get("target", ""), {})
        st, tt = src_d.get("type", ""), tgt_d.get("type", "")

        if (st == "internet" and tt in OT_TYPES) or (st in OT_TYPES and tt == "internet"):
            ot = tgt_d if tt in OT_TYPES else src_d
            findings.append(_finding(
                "ARCH-002", "CRITICAL",
                f"OT Device Directly Internet-Accessible: {ot.get('label', '?')}",
                f"'{ot.get('label', '?')}' appears to have a direct or near-direct internet "
                "connection. Internet-exposed ICS devices are indexed on Shodan within minutes "
                "of coming online. CISA reports >50% of ICS incidents start with internet-exposed "
                "devices. This is an immediate, active threat.",
                "Remove all direct internet connectivity from OT devices immediately. "
                "If remote access is operationally required: implement a jump server in the DMZ, "
                "enforce MFA, use site-to-site VPN only, and log all sessions. "
                "Never expose Modbus (502), DNP3 (20000), or EtherNet/IP (44818) to the internet.",
                [edge["data"].get("source", ""), edge["data"].get("target", "")],
                cve="CVE-2020-10136",
                edge=edge
            ))

    # ── RULE 3: No Firewall / DMZ Detected ──────────────────────
    has_firewall = any(n["data"]["type"] == "firewall" for n in nodes)
    if nodes and not has_firewall:
        findings.append(_finding(
            "ARCH-003", "HIGH",
            "No Firewall or DMZ Zone in Architecture",
            f"The diagram shows {len(nodes)} devices but no firewall or DMZ node is present. "
            "Without network segmentation, compromise of any single device (HMI phishing, "
            "infected USB, vendor remote access) gives an attacker flat access to every PLC, "
            "RTU, and field device in the network.",
            "Deploy a dedicated OT/ICS firewall implementing Purdue Model zones: "
            "Enterprise (L4/5) → DMZ → SCADA Zone (L3) → Control Zone (L1/2) → Field Zone (L0). "
            "Recommended products: Fortinet FortiGate (ICS bundle), Palo Alto PA-Series, "
            "Cisco ASA with FirePOWER, or Tofino Xenon for simple Layer-2 enforcement.",
            []
        ))

    # ── RULE 4: Flat Network — No Segmentation ──────────────────
    node_types = {n["data"]["type"] for n in nodes}
    has_segmentation = bool(node_types & NET_TYPES)
    if len(nodes) > 4 and not has_segmentation:
        findings.append(_finding(
            "ARCH-004", "MEDIUM",
            "Flat Network — No Segmentation Devices Detected",
            f"Network contains {len(nodes)} ICS devices but no switches, routers, or firewalls "
            "are shown, indicating a flat (unsegmented) network. Flat OT networks allow an attacker "
            "who compromises one device to reach every other device via ARP broadcast without any "
            "additional barriers. This is a Level 0 ICS security failure.",
            "Implement VLANs to segment the control network by function and risk level: "
            "Safety (SIS), Process Control (PLCs), Supervisory (SCADA/HMI), and Historian. "
            "Enforce ACLs on inter-VLAN routing. Use 802.1X port authentication on managed switches "
            "to prevent unauthorized device connection.",
            []
        ))

    # ── RULE 5: Dangerous Protocol Detection (graph edges) ──────
    for edge in edges:
        label = edge["data"].get("label", "").lower()
        for proto, (rid, title, sev, desc, rem) in DANGEROUS_PROTOCOLS.items():
            if proto in label:
                if not any(f["id"] == rid for f in findings):
                    findings.append(_finding(
                        rid, sev, title, desc, rem,
                        [edge["data"].get("source", ""), edge["data"].get("target", "")],
                        edge=edge
                    ))

    # ── RULE 5b: Dangerous Protocol Detection (text summary) ────
    for proto, (rid, title, sev, desc, rem) in DANGEROUS_PROTOCOLS.items():
        if proto in summary and not any(f["id"] == rid for f in findings):
            findings.append(_finding(rid, sev, title, desc, rem, [], source="Rule Scanner (text)"))

    # ── RULE 6: EWS Directly Connected to PLC ───────────────────
    for edge in edges:
        src_d = node_map.get(edge["data"].get("source", ""), {})
        tgt_d = node_map.get(edge["data"].get("target", ""), {})
        st, tt = src_d.get("type", ""), tgt_d.get("type", "")

        if (st == "engineering_ws" and tt == "plc") or (st == "plc" and tt == "engineering_ws"):
            findings.append(_finding(
                "ARCH-005", "MEDIUM",
                "Engineering Workstation Directly Connected to PLC",
                f"A direct connection exists between '{src_d.get('label', 'EWS')}' and "
                f"'{tgt_d.get('label', 'PLC')}'. If the workstation is compromised via a "
                "spear-phishing email or malicious USB (as in the Stuxnet attack vector), "
                "an attacker gains direct PLC programming access without traversing any "
                "additional security controls.",
                "Apply application whitelisting (e.g. Carbon Black, ThreatLocker) on the EWS. "
                "Enforce USB port controls (disable or whitelist-only). "
                "Route EWS–PLC communication through the control network with firewall inspection. "
                "Require a second approval step for PLC program downloads (four-eyes principle).",
                [edge["data"].get("source", ""), edge["data"].get("target", "")]
            ))

    # ── RULE 7: Default Credentials Mentioned ───────────────────
    cred_patterns = [
        "default password", "admin/admin", "admin:admin", "password123",
        "default credential", "factory default", "1234", "0000",
    ]
    for pat in cred_patterns:
        if pat in summary:
            findings.append(_finding(
                "CRED-001", "CRITICAL",
                "Default Credentials Referenced in Configuration",
                f"Default credential pattern '{pat}' found in the configuration. "
                "Default ICS credentials are publicly documented in vendor manuals and are the "
                "first credentials tested by automated scanners (Shodan, Masscan) and ICS malware. "
                "Triton/TRISIS used default Triconex credentials to reach the Safety Instrumented System.",
                "Change all vendor default passwords immediately using the manufacturer's "
                "hardening guide. Implement a privileged access management (PAM) system "
                "(e.g. CyberArk, BeyondTrust) for ICS credential vaulting and rotation. "
                "Audit all devices against the ICS default credential database (CISA ICS advisories).",
                [], cve="CVE-2023-29158"
            ))
            break

    # ── RULE 8: Single Point of Failure on Critical Node ─────────
    edge_count: Dict[str, int] = {}
    for edge in edges:
        for nid in [edge["data"].get("source", ""), edge["data"].get("target", "")]:
            if nid:
                edge_count[nid] = edge_count.get(nid, 0) + 1

    for node in nodes:
        nid   = node["data"]["id"]
        ntype = node["data"]["type"]
        label = node["data"]["label"]
        count = edge_count.get(nid, 0)

        if ntype == "historian" and count <= 1:
            findings.append(_finding(
                "AVAIL-001", "MEDIUM",
                f"Single Point of Failure — Historian: {label}",
                f"The Historian '{label}' has only {count} network connection(s). Loss of this "
                "connection causes loss of all process data archiving, which can also break "
                "SCADA alarm logging, regulatory compliance recording, and forensic audit trails.",
                "Implement dual-homed historian with redundant NIC connections to both the "
                "OT network and DMZ. Consider a mirrored standby historian. "
                "Use ring or mesh topology for the historian's network segment.",
                [nid]
            ))

        if ntype in ("plc", "safety") and count <= 1:
            findings.append(_finding(
                "AVAIL-002", "MEDIUM",
                f"Single Point of Failure — Critical Controller: {label}",
                f"'{label}' ({ntype.upper()}) has only {count} communication path(s). "
                "Network failure at this single connection point causes complete loss of "
                "supervisory control and visibility for the associated field devices.",
                "Implement redundant communication paths using PROFINET MRP (Media Redundancy "
                "Protocol), HSR (High-availability Seamless Redundancy), or PRP for critical "
                "PLCs and Safety PLCs. Consider hardware redundancy (hot standby controller).",
                [nid]
            ))

    # ── RULE 9: No Safety System (SIS) Detected ─────────────────
    has_safety = any(n["data"]["type"] == "safety" for n in nodes)
    has_ot     = any(n["data"]["type"] in OT_TYPES for n in nodes)
    if has_ot and not has_safety and len(nodes) > 5:
        if "safety" not in summary and "sis" not in summary and "esd" not in summary:
            findings.append(_finding(
                "SAFE-001", "LOW",
                "No Safety Instrumented System (SIS) Detected",
                "No Safety PLC, SIS, or Emergency Shutdown (ESD) system is visible in the "
                "architecture. For critical infrastructure (water, power, oil & gas), "
                "IEC 61511 requires independent safety layers separate from the BPCS "
                "(Basic Process Control System).",
                "Document and verify the Safety Instrumented System architecture. "
                "Ensure SIS is on an air-gapped or one-way data flow network, "
                "physically separate from the control network. "
                "Reference IEC 61511 and ANSI/ISA-84 for SIS design requirements.",
                []
            ))

    # ── RULE 10: Unencrypted OPC DA (legacy) ─────────────────────
    if "opc da" in summary or "opc classic" in summary:
        if "opc ua" not in summary:
            findings.append(_finding(
                "PROTO-008", "MEDIUM",
                "Legacy OPC DA — Unencrypted DCOM Protocol",
                "OPC DA (Classic) uses Windows DCOM, which requires opening many dynamic "
                "firewall ports and transmits data without encryption. DCOM is vulnerable "
                "to relay attacks and has a long history of critical Windows RPC vulnerabilities.",
                "Migrate from OPC DA to OPC UA, which uses standard TCP port 4840 with "
                "TLS encryption and certificate-based authentication. "
                "OPC UA tunnellers (e.g. Cogent DataHub, Kepware) can bridge legacy OPC DA "
                "devices without replacing hardware.",
                []
            ))

    # Deduplicate by rule ID
    seen, unique = set(), []
    for f in findings:
        if f["id"] not in seen:
            seen.add(f["id"])
            unique.append(f)

    return unique


# ── HELPER ──────────────────────────────────────────────────────

def _finding(rule_id, severity, title, description, remediation,
             node_ids=None, cve=None, edge=None, source="Rule Scanner") -> Dict:
    if edge is not None:
        edge["data"]["dangerous"] = True
    return {
        "id":          rule_id,
        "severity":    severity,
        "title":       title,
        "description": description,
        "remediation": remediation,
        "node_ids":    node_ids or [],
        "cve":         cve,
        "source":      source,
    }
