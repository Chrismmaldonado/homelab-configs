from pathlib import Path

out = Path(r"C:\Users\chris\Desktop\Employment\Christopher Maldonado Resume REDACTED.pdf")
text_path = Path(r"C:\Users\chris\Desktop\Employment\Christopher Maldonado Resume REDACTED.txt")
content = """Christopher Maldonado
Network Operations Technician
contact@chrismaldonado.net | Radcliffe, IA | Phone redacted
lab.chrismaldonado.net | github.com/Chrismmaldonado/homelabconfigs | LinkedIn

SUMMARY
Network operations technician with 20 months of circuit monitoring, outage triage, trouble tickets, and escalation for a regional telecom. Restored fiber ONTs, reset circuits and routers, and wrote the telemetry Tier 2 and Tier 3 used. Now on a federal service desk under Public Trust Tier 4, with hands-on uptime and log monitoring on Linux.

CORE SKILLS
Network operations: circuit monitoring, outage detection, trouble tickets, tiered escalation, circuit and router resets, MAC authentication, fiber ONT restoration, DNS (A, MX, CNAME), DHCP, TCP/IP
Monitoring: telemetry and log review, Maintenant health checks, Wazuh alerts, CrowdSec, ntfy, ServiceNow ticket lifecycle
Access and endpoints: Active Directory account lifecycle, Group Policy support, Entra ID, Microsoft 365, Zscaler, Cisco AnyConnect, NinjaOne, Workspace ONE
Platforms: Ubuntu Server, Docker Compose, Tailscale, Caddy, Cloudflare Tunnel

NETWORK OPERATIONS
Technical Support Agent (Network Tier) | Aureon | Radcliffe, IA | 10/2023 - 06/2025
- Monitored client network circuits continuously for outages, opened trouble tickets, and escalated incidents through tiered support.
- Reset circuits and routers, authenticated network devices by MAC address, and followed diagnostic procedures to restore service.
- Restored fiber-to-the-premises optical network terminals and completed network diagnostics before engineering handoff.
- Compiled incident reports with telemetry and log analysis for Tier 2 and Tier 3 review. Held 96 percent schedule adherence and over 90 percent QA.
- Configured client routers remotely. Managed DNS A, MX, and CNAME records, spam filtering, and NetINS mail flow.

ADDITIONAL EXPERIENCE
Computer Operator (Service Desk, Tier I) | GovCIO | Remote | 04/2026 - Present
- Resolve access and endpoint connectivity incidents in ServiceNow for VA video tools, and escalate government equipment issues through required channels.
- Protect PII and PHI under Public Trust Tier 4. Document diagnostic steps to meet QA and ticket-ownership standards.

Service Desk Analyst (Infrastructure Support) | CAI | Remote | 09/2025 - 04/2026
- Remote endpoint and VPN support with NinjaOne, Workspace ONE, TeamViewer, Zscaler, and Cisco AnyConnect.
- Active Directory account lifecycle and Microsoft 365 incident handling, with over 99 percent QA on ServiceNow documentation.

Advanced Repair Agent (Bench Technician) | Best Buy | Lady Lake, FL | 11/2022 - 09/2023
- Diagnosed hardware and operating system failures across Windows, macOS, and Android, including imaging, bootloader repair, and firmware flashing.

Remote Online Notary | Notarize | Remote | 01/2020 - 01/2025
- Verified identity for over 600 remote sessions with a 4.97 rating.

TECHNICAL PROJECT
Self-hosted homelab | Ubuntu and Docker | lab.chrismaldonado.net | Ongoing
- Monitor 20+ Docker services for HTTP, TCP, host, container, and TLS health, with log alerts through Wazuh and ntfy.
- DNS filtering with AdGuard and Unbound. Remote access through Tailscale. No inbound ports open for admin UIs, using Caddy and Cloudflare Tunnel.

EDUCATION AND CREDENTIALS
University High School, Orange City, FL | GPA 3.98 | Public Trust Tier 4 | Certified Remote Notary Public

Note: Phone redacted. Email contact@chrismaldonado.net for the unredacted resume if you do not already have it.
"""
text_path.write_text(content, encoding="utf-8")
made_pdf = False
try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    from reportlab.lib.units import inch

    c = canvas.Canvas(str(out), pagesize=letter)
    width, height = letter
    y = height - 0.75 * inch
    c.setFont("Helvetica-Bold", 16)
    c.drawString(0.75 * inch, y, "Christopher Maldonado")
    y -= 18
    c.setFont("Helvetica", 11)
    c.drawString(0.75 * inch, y, "Network Operations Technician")
    y -= 16
    c.setFont("Helvetica", 9)
    for line in content.splitlines()[2:]:
        if y < 0.75 * inch:
            c.showPage()
            y = height - 0.75 * inch
            c.setFont("Helvetica", 9)
        c.drawString(0.75 * inch, y, line[:110])
        y -= 12
    c.save()
    made_pdf = True
except Exception as e:
    print("reportlab failed", e)

if not made_pdf:
    try:
        from fpdf import FPDF

        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(True, 15)
        pdf.set_font("Helvetica", size=10)
        for line in content.splitlines():
            pdf.multi_cell(0, 5, line)
        pdf.output(str(out))
        made_pdf = True
    except Exception as e:
        print("fpdf failed", e)

print("txt", text_path)
print("pdf", out if made_pdf else "NONE")
print("pdf_exists", out.exists() if made_pdf else False)
