#!/usr/bin/env python3
"""Create the editable architecture SVGs; no third-party Python packages needed.

SVGs are the editable masters. PNG previews can be produced with an SVG renderer,
for example: rsvg-convert -w 2400 -o output.png input.svg.
"""
from pathlib import Path
from html import escape

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "diagrams"
INK = "#152D46"
MUTED = "#506780"
BLUE = "#2868D7"
GREEN = "#087F67"
PURPLE = "#7553B8"
AMBER = "#B57812"
TEAL = "#167D92"


class SVG:
    def __init__(self, width, height, title, description):
        self.w, self.h = width, height
        self.parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>
<defs>
  <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,4 L0,8 Z" fill="#607A94"/></marker>
  <marker id="greenArrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,4 L0,8 Z" fill="#087F67"/></marker>
  <marker id="purpleArrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,4 L0,8 Z" fill="#7553B8"/></marker>
</defs>
<rect width="100%" height="100%" fill="#F7FAFD"/>
<style>text {{ font-family: Arial, Helvetica, sans-serif; }} .title {{font-size:40px;font-weight:700;fill:{INK};}} .subtitle {{font-size:21px;fill:{MUTED};}} .heading {{font-size:22px;font-weight:700;fill:{INK};}} .body {{font-size:20px;fill:{MUTED};}} .small {{font-size:17px;fill:{MUTED};}} .tiny {{font-size:15px;fill:{MUTED};}} .eyebrow {{font-size:17px;font-weight:700;letter-spacing:1.7px;}} </style>''']

    def raw(self, s): self.parts.append(s)

    def rect(self, x, y, w, h, fill="#FFFFFF", stroke="#D7E2EC", rx=18, sw=1.5):
        self.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, x, y, text, cls="body", fill=None, anchor="start", weight=None, size=None):
        attrs = f'class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"'
        styles = []
        if fill: styles.append(f"fill:{fill}")
        if weight: styles.append(f"font-weight:{weight}")
        if size: styles.append(f"font-size:{size}px")
        if styles: attrs += ' style="' + ';'.join(styles) + '"'
        self.raw(f'<text {attrs}>{escape(text)}</text>')

    def lines(self, x, y, lines, cls="body", gap=28, **kwargs):
        for i, line in enumerate(lines): self.text(x, y + i * gap, line, cls, **kwargs)

    def path(self, points, color="#607A94", dashed=False, arrow=True, width=2.3, marker="arrow"):
        d = "M" + " L".join(f"{x},{y}" for x, y in points)
        self.raw(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"' + (' stroke-dasharray="7 6"' if dashed else '') + (f' marker-end="url(#{marker})"' if arrow else '') + '/>')

    def dot(self, x, y, color, radius=6):
        self.raw(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{color}"/>')

    def card(self, x, y, w, h, title, lines, color=BLUE, fill="#FFFFFF", number=None):
        self.rect(x, y, w, h, fill=fill)
        self.raw(f'<rect x="{x}" y="{y+18}" width="5" height="{h-36}" rx="2.5" fill="{color}"/>')
        offset = 24
        if number:
            self.raw(f'<circle cx="{x+35}" cy="{y+35}" r="15" fill="{color}"/>')
            self.text(x+35, y+41, str(number), "small", fill="#FFFFFF", anchor="middle", weight="700")
            offset = 61
        self.text(x+offset, y+42, title, "heading")
        self.lines(x+24, y+78, lines, "body", gap=27)

    def footer(self, y):
        self.path([(64,y-25),(1536,y-25)], color="#D7E2EC", arrow=False, width=1)
        self.text(64, y, "DESIGN REFERENCE · Konnect-managed control plane + self-hosted data planes", "tiny")
        self.text(64, y+24, "Kong official docs: developer.konghq.com/ai-gateway/architecture/ · developer.konghq.com/kongctl/declarative/environments/", "tiny")
        self.text(1536, y, "10 DEC 2026", "tiny", anchor="end")

    def save(self, filename):
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / filename).write_text("\n".join(self.parts) + "\n</svg>\n")


def pipeline():
    s = SVG(1600, 1515, "Kong AI Gateway delivery architecture", "One immutable release feeds five independent environment workflows. Shared kongctl plan, approval, apply and verification logic is separate from optional Terraform gateway lookup.")
    s.text(64, 73, "Kong AI Gateway · Delivery architecture", "title")
    s.text(64, 112, "Build once. Promote the same release. Deploy each environment independently.", "subtitle")
    for x, c, label in [(72,BLUE,"GitHub Actions"),(345,GREEN,"kongctl configuration"),(695,PURPLE,"Terraform reference check"),(1090,AMBER,"Review / approval")]:
        s.dot(x,155,c); s.text(x+17,161,label,"small")

    s.card(64,205,392,152,"Version-controlled source",["LLM, MCP and A2A contracts","Versioned environment inputs"],BLUE,"#EEF4FF")
    s.card(530,205,440,152,"Pull request validation",["Schema + contract checks","Offline validation + review"],BLUE,"#EEF4FF")
    s.card(1044,205,492,152,"Immutable configuration release",["One source SHA + bundle digest","Includes all five non-secret overlays"],GREEN,"#EAF7F1")
    s.path([(456,281),(525,281)])
    s.path([(970,281),(1039,281)])

    s.text(64,407,"FIVE INDEPENDENT ENTRY POINTS", "eyebrow", fill=BLUE)
    s.text(1536,407,"Choose one environment and release ID per run", "small", anchor="end")
    centers = []
    envs = ["SANDBOX","DEV","TEST","PREPROD","PROD"]
    fills = ["#E8F8F5","#EAF3FF","#EEF0FF","#F5EDFF","#FFF4E2"]
    colors = [GREEN,BLUE,"#5367C0",PURPLE,AMBER]
    for i,name in enumerate(envs):
        x=64+i*298; centers.append(x+140)
        s.rect(x,455,280,110,fill=fills[i],stroke="#D7E2EC")
        s.text(x+140,491,name,"heading",fill=colors[i],anchor="middle")
        s.text(x+140,526,"Independent dispatch", "body", anchor="middle")
        s.path([(x+140,565),(x+140,600)], arrow=False)
    s.path([(1290,357),(1290,435),(204,435)], arrow=False)
    s.path([(1290,435),(1396,435)], arrow=False)
    for x in centers: s.path([(x,435),(x,449)])
    s.path([(204,600),(1396,600)],arrow=False)
    s.path([(800,600),(800,640)])

    s.rect(64,646,1472,390,fill="#FFFFFF",stroke="#A4CDBE",sw=2)
    s.text(92,689,"CONFIGURATION WORKFLOW", "eyebrow", fill=GREEN)
    s.text(1508,689,"Shared code · isolated target execution", "small", anchor="end")
    steps = [
        ("Verify release",["Digest + target gateway","Prior success receipt"],GREEN,"#EFF8F4"),
        ("Plan + diff",["Fresh environment plan","Read-only planning identity"],GREEN,"#EFF8F4"),
        ("Review + apply",["GitHub Environment gate","Execute approved plan"],AMBER,"#FFF8E8"),
        ("Verify + receipt",["LLM, MCP + A2A smoke tests","Record successful release"],GREEN,"#EFF8F4")]
    for i,(title,lines,color,fill) in enumerate(steps):
        x=96+i*356
        s.card(x,733,320,166,title,lines,color,fill,i+1)
        if i<3: s.path([(x+320,816),(x+350,816)],color=GREEN,marker="greenArrow")
    s.rect(96,937,1408,58,fill="#F1F6FA",stroke="none",rx=10)
    s.text(800,973,"Same bundle digest  •  Per-environment lock  •  Target-specific plans  •  Scoped credentials", "body",anchor="middle")

    s.rect(64,1105,1058,230,fill="#F4F0FB",stroke="#CBBCE2",sw=2)
    s.text(88,1144,"OPTIONAL TERRAFORM REFERENCE CHECK", "eyebrow", fill=PURPLE)
    s.card(88,1170,298,131,"Existing gateway",["Regional Konnect API","Read-only identity"],PURPLE)
    s.card(420,1170,288,131,"Verify identity",["Name and gateway UUID","Region and namespace"],PURPLE)
    s.card(742,1170,356,131,"Environment contract",["Verified gateway binding","Control-plane runtime floor"],PURPLE)
    s.path([(386,1234),(414,1234)],color=PURPLE,marker="purpleArrow")
    s.path([(708,1234),(736,1234)],color=PURPLE,marker="purpleArrow")
    s.path([(920,1105),(920,1071),(800,1071),(800,1042)],color=PURPLE,dashed=True,marker="purpleArrow")
    s.text(898,1087,"Optional reference check", "tiny", fill=PURPLE, anchor="end")

    s.rect(1150,1105,386,230,fill="#EDF7FA",stroke="#B8D7E0",sw=2)
    s.text(1174,1144,"ENVIRONMENT BINDINGS", "eyebrow", fill=TEAL)
    s.lines(1174,1187,["Versioned non-secret variables","Scoped Konnect access tokens","Existing provider credentials","Dedicated gateway identity"],"body",gap=34)
    s.path([(1343,1105),(1343,1042)],color=TEAL,dashed=True)

    s.text(64,1390,"PROMOTION POLICY", "eyebrow", fill=BLUE)
    s.text(338,1390,"Sandbox  →  Dev  →  Test  →  Preprod  →  Prod", "heading")
    s.text(64,1425,"Each target verifies the same release passed its predecessor; workflows are independently started and retried.","body")
    s.footer(1470)
    s.save("delivery-architecture.svg")


def runtime():
    s=SVG(1600,1450,"Kong AI Gateway runtime isolation", "Five separate Konnect AI Gateways connect over mTLS to five isolated existing self-hosted data-plane fleets. The application request path stays in the data plane, separate from Konnect management.")
    s.text(64,73,"Kong AI Gateway · Runtime architecture", "title")
    s.text(64,112,"One gateway and one isolated data-plane fleet per environment.","subtitle")
    s.rect(64,153,720,68,fill="#F2EDFA",stroke="#D8CBEA",rx=12)
    s.text(88,181,"TERRAFORM READS", "eyebrow", fill=PURPLE)
    s.text(88,207,"Existing gateway identity and compatibility settings", "small")
    s.rect(816,153,720,68,fill="#EAF7F1",stroke="#B9DCCB",rx=12)
    s.text(840,181,"KONGCTL OWNS", "eyebrow", fill=GREEN)
    s.text(840,207,"LLM models, MCP endpoints and A2A agents", "small")

    s.rect(64,260,1472,229,fill="#EAF7F1",stroke="#9FCDB9",sw=2)
    s.text(88,300,"KONG KONNECT · MANAGED CONTROL PLANES", "eyebrow", fill=GREEN)
    envs=["Sandbox","Dev","Test","Preprod","Prod"]
    for i,e in enumerate(envs):
        x=88+i*290
        s.rect(x,326,264,135,fill="#FFFFFF",stroke="#BDD8CC",rx=14)
        s.text(x+132,362,e,"heading",fill=GREEN,anchor="middle")
        s.text(x+132,400,"Dedicated AI Gateway", "body",anchor="middle")
        s.text(x+132,433,"LLM · MCP · A2A", "small",anchor="middle")

    s.text(800,537,"CONTROL PLANE CONNECTIONS · mTLS configuration + health / telemetry", "small",anchor="middle")
    for i in range(5):
        x=220+i*290
        s.path([(x,489),(x,514)],color=GREEN,dashed=True,arrow=False)
        s.path([(x,551),(x,603)],color=GREEN,dashed=True,marker="greenArrow")

    s.rect(64,609,1472,228,fill="#EDF4FF",stroke="#A8C4EC",sw=2)
    s.text(88,650,"YOUR INFRASTRUCTURE · EXISTING SELF-HOSTED DATA PLANES", "eyebrow", fill=BLUE)
    for i,e in enumerate(envs):
        x=88+i*290
        s.rect(x,677,264,130,fill="#FFFFFF",stroke="#BED0E6",rx=14)
        s.text(x+132,711,e+" fleet","heading",fill=BLUE,anchor="middle")
        s.text(x+132,750,"Existing proxy nodes", "body",anchor="middle")
        s.text(x+132,781,"Separate identity + secrets", "small",anchor="middle")

    s.text(64,902,"TRAFFIC PATH INSIDE EACH ENVIRONMENT", "eyebrow", fill=BLUE)
    s.text(1536,902,"Konnect is outside the application request path", "small",anchor="end")
    s.card(64,945,270,148,"Applications",["AI apps / agents","LLM · MCP · A2A"],BLUE,"#EEF4FF")
    s.card(400,945,290,148,"Load balancer",["Environment DNS + TLS","Existing proxy endpoint"],BLUE,"#EEF4FF")
    s.card(756,945,354,148,"AI Gateway data planes",["Authentication + policy checks","Routing + quotas + guardrails"],GREEN,"#EAF7F1")
    s.card(1176,945,360,148,"Upstream services",["LLM providers","MCP servers / A2A agents"],TEAL,"#EDF7FA")
    for a,b in [(334,400),(690,756),(1110,1176)]:
        s.path([(a,1018),(b-7,1018)],color=GREEN,marker="greenArrow",width=3)
    s.rect(400,1170,350,119,fill="#FFF6E6",stroke="#E7D1AA",rx=14)
    s.text(424,1208,"Secret manager / PKI", "heading", fill=AMBER)
    s.lines(424,1241,["Provider credentials + private keys","Mounted or resolved at runtime"],"small",gap=25)
    s.rect(1176,1170,360,119,fill="#F2EDFA",stroke="#D8CBEA",rx=14)
    s.text(1200,1208,"Observability", "heading", fill=PURPLE)
    s.lines(1200,1241,["Metrics · health · cost · alerts","Payload logging requires opt-in"],"small",gap=25)
    s.path([(750,1229),(848,1229),(848,1099)],color=AMBER,dashed=True)
    s.path([(1027,1093),(1027,1229),(1170,1229)],color=PURPLE,dashed=True,marker="purpleArrow")
    s.path([(65,1340),(115,1340)],color=GREEN,marker="greenArrow",width=3)
    s.text(132,1347,"Application traffic", "small")
    s.path([(395,1340),(445,1340)],dashed=True)
    s.text(462,1347,"Configuration / secrets / telemetry", "small")
    s.text(1536,1347,"No shared gateway or data-plane fleet between environments", "small",anchor="end")
    s.footer(1403)
    s.save("runtime-architecture.svg")


if __name__ == "__main__":
    pipeline()
    runtime()
    print(f"Wrote SVG masters to {OUT}")
