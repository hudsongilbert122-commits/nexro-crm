"""Nexro HQ — CRM, website hosting, Cloudflare deploy, the whole business."""

import json
import os
import time
import subprocess
import requests
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

# Load .env
_env = Path(__file__).parent / ".env"
if _env.exists():
    for line in _env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

CF_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "")
CF_ACCOUNT = os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
SITES_DIR = Path("/Users/mvsd/client-sites")
SITES_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Nexro HQ")

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)

MEETINGS_FILE = DATA_DIR / "meetings.json"
LEADS_FILE = DATA_DIR / "leads.json"

static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)


@app.get("/")
async def index():
    return FileResponse(str(static_dir / "index.html"))


# ═══════════════════════════════════════
# WEBSITE AUDITOR
# ═══════════════════════════════════════

@app.post("/api/audit")
async def audit_website(data: dict):
    """Audit a website URL and return issues found."""
    url = data.get("url", "").strip()
    if not url:
        return {"error": "No URL provided"}
    if not url.startswith("http"):
        url = "https://" + url

    issues = []
    scores = {}
    info = {"url": url}

    try:
        # 1. Load time check
        start = time.time()
        resp = requests.get(url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
        }, allow_redirects=True)
        load_time = round(time.time() - start, 2)
        info["load_time"] = load_time
        info["status_code"] = resp.status_code

        if load_time > 5:
            issues.append({"severity": "high", "issue": f"Very slow — took {load_time}s to load", "fix": "Optimize images, enable compression, reduce scripts"})
        elif load_time > 3:
            issues.append({"severity": "medium", "issue": f"Slow — took {load_time}s to load (should be under 3s)", "fix": "Compress images, minimize CSS/JS"})
        scores["speed"] = max(0, 100 - int(load_time * 15))

        html = resp.text.lower()

        # 2. Mobile viewport
        has_viewport = 'viewport' in html
        if not has_viewport:
            issues.append({"severity": "high", "issue": "No mobile viewport — site will look broken on phones", "fix": "Add <meta name='viewport'> tag"})
        scores["mobile"] = 100 if has_viewport else 20

        # 3. SSL/HTTPS
        is_https = resp.url.startswith("https")
        if not is_https:
            issues.append({"severity": "high", "issue": "No HTTPS — browser shows 'Not Secure' warning", "fix": "Install SSL certificate (free with Let's Encrypt)"})
        scores["security"] = 100 if is_https else 10

        # 4. Title tag
        import re
        title_match = re.search(r'<title>([^<]+)</title>', html)
        title = title_match.group(1).strip() if title_match else ""
        info["title"] = title
        if not title:
            issues.append({"severity": "high", "issue": "No page title — invisible to Google", "fix": "Add a descriptive <title> tag"})
        elif len(title) < 15:
            issues.append({"severity": "medium", "issue": f"Title too short: '{title}'", "fix": "Write a descriptive title with keywords (50-60 chars)"})
        scores["seo_title"] = 100 if title and len(title) > 15 else (50 if title else 0)

        # 5. Meta description
        has_desc = 'meta' in html and 'description' in html
        if not has_desc:
            issues.append({"severity": "medium", "issue": "No meta description — Google will write one for you (badly)", "fix": "Add a meta description tag (150-160 chars)"})
        scores["seo_desc"] = 100 if has_desc else 20

        # 6. Heading structure
        has_h1 = '<h1' in html
        if not has_h1:
            issues.append({"severity": "medium", "issue": "No H1 heading — hurts SEO and accessibility", "fix": "Add one clear H1 heading with your main keyword"})
        scores["headings"] = 100 if has_h1 else 30

        # 7. Images without alt text
        img_count = html.count('<img')
        img_no_alt = html.count('<img') - html.count('alt=')
        if img_count > 0 and img_no_alt > 0:
            issues.append({"severity": "low", "issue": f"{img_no_alt} of {img_count} images missing alt text", "fix": "Add descriptive alt attributes to all images"})
        scores["images"] = max(0, 100 - img_no_alt * 15) if img_count > 0 else 100

        # 8. Modern design indicators
        has_flexbox = 'flex' in html or 'grid' in html
        has_old_tables = '<table' in html and 'layout' in html
        has_flash = 'flash' in html or 'swf' in html
        has_comic_sans = 'comic sans' in html
        has_marquee = '<marquee' in html
        has_blink = '<blink' in html

        design_issues = []
        if has_old_tables: design_issues.append("uses table-based layout")
        if has_flash: design_issues.append("uses Flash (dead technology)")
        if has_comic_sans: design_issues.append("uses Comic Sans font")
        if has_marquee: design_issues.append("has scrolling marquee text")
        if has_blink: design_issues.append("has blinking text")

        if design_issues:
            issues.append({"severity": "high", "issue": f"Outdated design: {', '.join(design_issues)}", "fix": "Full redesign needed — modern CSS with flexbox/grid"})
        scores["design"] = max(0, 100 - len(design_issues) * 25)

        # 9. Contact info visibility
        has_phone = bool(re.search(r'\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}', html))
        has_email = '@' in html and '.' in html
        if not has_phone and not has_email:
            issues.append({"severity": "high", "issue": "No visible phone number or email — customers can't contact you", "fix": "Add phone number and email prominently in the header"})
        scores["contact"] = 100 if (has_phone or has_email) else 15

        # 10. CTA buttons
        has_cta = any(word in html for word in ['book now', 'call now', 'get quote', 'contact us', 'schedule', 'free estimate', 'get started'])
        if not has_cta:
            issues.append({"severity": "medium", "issue": "No clear call-to-action — visitors don't know what to do", "fix": "Add prominent CTA buttons: 'Book Now', 'Get a Quote', 'Call Us'"})
        scores["cta"] = 100 if has_cta else 20

        # 11. Page size
        page_size_kb = len(resp.content) / 1024
        info["page_size_kb"] = round(page_size_kb)
        if page_size_kb > 3000:
            issues.append({"severity": "medium", "issue": f"Page is {page_size_kb/1024:.1f}MB — very heavy", "fix": "Compress images, remove unused code"})

        # Overall score
        overall = round(sum(scores.values()) / len(scores)) if scores else 0
        grade = "A" if overall >= 90 else "B" if overall >= 75 else "C" if overall >= 60 else "D" if overall >= 40 else "F"

    except requests.exceptions.ConnectionError:
        return {"error": f"Can't reach {url} — site may be down", "issues": [{"severity": "high", "issue": "Website is completely unreachable", "fix": "Check if the domain is active and hosting is working"}], "score": 0, "grade": "F"}
    except requests.exceptions.Timeout:
        return {"error": f"Timed out after 15 seconds", "issues": [{"severity": "high", "issue": "Site takes 15+ seconds to load", "fix": "Needs complete hosting/performance overhaul"}], "score": 0, "grade": "F"}
    except Exception as e:
        return {"error": str(e)[:200]}

    # Sort by severity
    sev_order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda x: sev_order.get(x["severity"], 3))

    return {
        "url": url,
        "score": overall,
        "grade": grade,
        "scores": scores,
        "issues": issues,
        "issue_count": len(issues),
        "info": info,
    }


# ═══════════════════════════════════════
# MEETINGS / SCHEDULER
# ═══════════════════════════════════════

MEETINGS_BACKUP = DATA_DIR / "meetings_backup.json"

def _load_meetings():
    try:
        if MEETINGS_FILE.exists():
            return json.loads(MEETINGS_FILE.read_text())
    except Exception:
        # Try backup if main file is corrupted
        try:
            if MEETINGS_BACKUP.exists():
                data = json.loads(MEETINGS_BACKUP.read_text())
                MEETINGS_FILE.write_text(json.dumps(data, indent=2))
                return data
        except Exception:
            pass
    return []

def _save_meetings(meetings):
    # Save to both main file and backup
    content = json.dumps(meetings, indent=2)
    MEETINGS_FILE.write_text(content)
    MEETINGS_BACKUP.write_text(content)


@app.get("/api/meetings")
async def get_meetings():
    return _load_meetings()


@app.post("/api/meetings")
async def add_meeting(data: dict):
    meetings = _load_meetings()
    meeting = {
        "id": int(time.time() * 1000),
        "client": data.get("client", ""),
        "date": data.get("date", ""),
        "time": data.get("time", ""),
        "phone": data.get("phone", ""),
        "notes": data.get("notes", ""),
        "status": "scheduled",
        "created": datetime.now(timezone.utc).isoformat(),
    }
    meetings.append(meeting)
    _save_meetings(meetings)

    # Telegram alert
    try:
        msg = f"📅 NEW MEETING SCHEDULED\n\nClient: {meeting['client']}\nDate: {meeting['date']} at {meeting['time']}\nPhone: {meeting['phone']}\nNotes: {meeting['notes']}"
        requests.post(
            "https://api.telegram.org/bot8214365550:AAEh3kELwvLGgVs4SL8oMEW_XNJK9QSO4yc/sendMessage",
            json={"chat_id": "7939961929", "text": msg},
            timeout=5,
        )
    except Exception:
        pass

    return meeting


@app.post("/api/meetings/complete")
async def complete_meeting(data: dict):
    mid = data.get("id")
    meetings = _load_meetings()
    for m in meetings:
        if m["id"] == mid:
            m["status"] = "completed"
    _save_meetings(meetings)
    return {"ok": True}


@app.post("/api/meetings/delete")
async def delete_meeting(data: dict):
    mid = data.get("id")
    meetings = [m for m in _load_meetings() if m["id"] != mid]
    _save_meetings(meetings)
    return {"ok": True}


# ═══════════════════════════════════════
# LOCAL BUSINESS SCANNER
# ═══════════════════════════════════════

@app.post("/api/scan-leads")
async def scan_leads(data: dict):
    """Search for local businesses and check if they have websites."""
    query = data.get("query", "")  # e.g. "plumber Methow Valley"
    if not query:
        return {"error": "No search query"}

    leads = []

    # Use Google Maps / Places text search via a web scrape approach
    # Since we don't have a Google API key, we'll search DuckDuckGo
    try:
        resp = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )

        import re
        # Extract result titles and URLs
        results = re.findall(
            r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.+?)</a>',
            resp.text,
        )

        for url, title in results[:15]:
            # Clean up title (remove HTML tags)
            clean_title = re.sub(r'<[^>]+>', '', title).strip()

            # Check if it's a business listing vs a directory
            is_directory = any(d in url.lower() for d in [
                'yelp.com', 'yellowpages', 'facebook.com', 'mapquest',
                'bbb.org', 'angi.com', 'thumbtack', 'nextdoor',
                'google.com/maps', 'tripadvisor',
            ])

            if is_directory:
                # Business listed on directory but may not have own site
                leads.append({
                    "name": clean_title,
                    "url": None,
                    "source": url,
                    "has_website": False,
                    "opportunity": "Listed on directory only — needs their own website",
                })
            else:
                # Has their own website — audit it
                leads.append({
                    "name": clean_title,
                    "url": url,
                    "source": url,
                    "has_website": True,
                    "opportunity": "Has website — may need redesign",
                })

    except Exception as e:
        return {"error": str(e)[:200]}

    return {
        "query": query,
        "total": len(leads),
        "no_website": sum(1 for l in leads if not l["has_website"]),
        "has_website": sum(1 for l in leads if l["has_website"]),
        "leads": leads,
    }


# ═══════════════════════════════════════
# LEADS DATABASE
# ═══════════════════════════════════════

def _load_leads():
    try:
        if LEADS_FILE.exists():
            return json.loads(LEADS_FILE.read_text())
    except Exception:
        pass
    return []

def _save_leads(leads):
    LEADS_FILE.write_text(json.dumps(leads, indent=2))


@app.get("/api/leads")
async def get_leads():
    return _load_leads()


@app.post("/api/leads")
async def add_lead(data: dict):
    leads = _load_leads()
    lead = {
        "id": int(time.time() * 1000),
        "business": data.get("business", ""),
        "contact": data.get("contact", ""),
        "phone": data.get("phone", ""),
        "email": data.get("email", ""),
        "website": data.get("website", ""),
        "status": data.get("status", "new"),
        "notes": data.get("notes", ""),
        "created": datetime.now(timezone.utc).isoformat(),
    }
    leads.append(lead)
    _save_leads(leads)
    return lead


@app.post("/api/leads/update")
async def update_lead(data: dict):
    lid = data.get("id")
    leads = _load_leads()
    for l in leads:
        if l["id"] == lid:
            for k, v in data.items():
                if k != "id":
                    l[k] = v
    _save_leads(leads)
    return {"ok": True}


# ═══════════════════════════════════════
# CLIENT PIPELINE
# ═══════════════════════════════════════

CLIENTS_FILE = DATA_DIR / "clients.json"
CLIENTS_BACKUP = DATA_DIR / "clients_backup.json"

def _load_clients():
    try:
        if CLIENTS_FILE.exists():
            return json.loads(CLIENTS_FILE.read_text())
    except Exception:
        try:
            if CLIENTS_BACKUP.exists():
                return json.loads(CLIENTS_BACKUP.read_text())
        except Exception:
            pass
    return []

def _save_clients(clients):
    content = json.dumps(clients, indent=2)
    CLIENTS_FILE.write_text(content)
    CLIENTS_BACKUP.write_text(content)


@app.get("/api/clients")
async def get_clients():
    return _load_clients()


@app.post("/api/clients")
async def add_client(data: dict):
    clients = _load_clients()
    client = {
        "id": int(time.time() * 1000),
        "business": data.get("business", ""),
        "contact": data.get("contact", ""),
        "phone": data.get("phone", ""),
        "email": data.get("email", ""),
        "website": data.get("website", ""),
        "stage": data.get("stage", "lead"),  # lead → called → mockup → closed → building → delivered → hosting
        "package": data.get("package", ""),
        "price": data.get("price", 0),
        "monthly": data.get("monthly", 0),
        "notes": data.get("notes", ""),
        "created": datetime.now(timezone.utc).isoformat(),
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    clients.append(client)
    _save_clients(clients)

    # Telegram alert for new clients
    try:
        msg = f"📋 NEW CLIENT ADDED\n\n{client['business']}\nStage: {client['stage']}\nPackage: {client['package']}\nPrice: ${client['price']}"
        requests.post(
            "https://api.telegram.org/bot8214365550:AAEh3kELwvLGgVs4SL8oMEW_XNJK9QSO4yc/sendMessage",
            json={"chat_id": "7939961929", "text": msg}, timeout=5,
        )
    except Exception:
        pass

    return client


@app.post("/api/clients/update")
async def update_client(data: dict):
    cid = data.get("id")
    clients = _load_clients()
    for c in clients:
        if c["id"] == cid:
            for k, v in data.items():
                if k != "id":
                    c[k] = v
            c["updated"] = datetime.now(timezone.utc).isoformat()

            # Telegram alert on stage change
            if "stage" in data:
                try:
                    msg = f"🔄 CLIENT UPDATE\n\n{c['business']}\nStage: {data['stage']}"
                    requests.post(
                        "https://api.telegram.org/bot8214365550:AAEh3kELwvLGgVs4SL8oMEW_XNJK9QSO4yc/sendMessage",
                        json={"chat_id": "7939961929", "text": msg}, timeout=5,
                    )
                except Exception:
                    pass
    _save_clients(clients)
    return {"ok": True}


@app.post("/api/clients/delete")
async def delete_client(data: dict):
    cid = data.get("id")
    clients = [c for c in _load_clients() if c["id"] != cid]
    _save_clients(clients)
    return {"ok": True}


@app.get("/api/revenue")
async def get_revenue():
    """Calculate total revenue from client pipeline."""
    clients = _load_clients()
    total_onetime = sum(c.get("price", 0) for c in clients if c.get("stage") in ("delivered", "hosting"))
    total_monthly = sum(c.get("monthly", 0) for c in clients if c.get("stage") == "hosting")
    pipeline_value = sum(c.get("price", 0) for c in clients if c.get("stage") in ("closed", "building"))

    by_stage = {}
    for c in clients:
        s = c.get("stage", "lead")
        if s not in by_stage:
            by_stage[s] = 0
        by_stage[s] += 1

    return {
        "total_earned": total_onetime,
        "monthly_recurring": total_monthly,
        "annual_recurring": total_monthly * 12,
        "pipeline_value": pipeline_value,
        "total_clients": len(clients),
        "by_stage": by_stage,
    }


# ═══════════════════════════════════════
# MONEY — Invoices, Payments, Tracking
# ═══════════════════════════════════════

INVOICES_FILE = DATA_DIR / "invoices.json"
INVOICES_BACKUP = DATA_DIR / "invoices_backup.json"
EXPENSES_FILE = DATA_DIR / "expenses.json"

def _load_invoices():
    try:
        if INVOICES_FILE.exists():
            return json.loads(INVOICES_FILE.read_text())
    except Exception:
        try:
            if INVOICES_BACKUP.exists():
                return json.loads(INVOICES_BACKUP.read_text())
        except Exception:
            pass
    return []

def _save_invoices(invoices):
    content = json.dumps(invoices, indent=2)
    INVOICES_FILE.write_text(content)
    INVOICES_BACKUP.write_text(content)

def _load_expenses():
    try:
        if EXPENSES_FILE.exists():
            return json.loads(EXPENSES_FILE.read_text())
    except Exception:
        pass
    return []

def _save_expenses(expenses):
    EXPENSES_FILE.write_text(json.dumps(expenses, indent=2))


@app.get("/api/invoices")
async def get_invoices():
    return _load_invoices()


@app.post("/api/invoices")
async def create_invoice(data: dict):
    invoices = _load_invoices()
    inv_num = len(invoices) + 1001
    invoice = {
        "id": int(time.time() * 1000),
        "number": f"INV-{inv_num}",
        "client": data.get("client", ""),
        "email": data.get("email", ""),
        "items": data.get("items", []),  # [{description, amount}]
        "subtotal": sum(i.get("amount", 0) for i in data.get("items", [])),
        "total": sum(i.get("amount", 0) for i in data.get("items", [])),
        "status": "unpaid",  # unpaid, sent, paid, overdue
        "due_date": data.get("due_date", ""),
        "notes": data.get("notes", ""),
        "created": datetime.now(timezone.utc).isoformat(),
        "paid_date": None,
    }
    invoices.append(invoice)
    _save_invoices(invoices)

    # Telegram alert
    try:
        msg = f"📄 INVOICE CREATED\n\n{invoice['number']}\nClient: {invoice['client']}\nTotal: ${invoice['total']}\nStatus: {invoice['status']}"
        requests.post(
            "https://api.telegram.org/bot8214365550:AAEh3kELwvLGgVs4SL8oMEW_XNJK9QSO4yc/sendMessage",
            json={"chat_id": "7939961929", "text": msg}, timeout=5,
        )
    except Exception:
        pass

    return invoice


@app.post("/api/invoices/update")
async def update_invoice(data: dict):
    iid = data.get("id")
    invoices = _load_invoices()
    for inv in invoices:
        if inv["id"] == iid:
            for k, v in data.items():
                if k != "id":
                    inv[k] = v
            if data.get("status") == "paid" and not inv.get("paid_date"):
                inv["paid_date"] = datetime.now(timezone.utc).isoformat()
                # Telegram alert
                try:
                    msg = f"💰 INVOICE PAID!\n\n{inv['number']}\nClient: {inv['client']}\nAmount: ${inv['total']}"
                    requests.post(
                        "https://api.telegram.org/bot8214365550:AAEh3kELwvLGgVs4SL8oMEW_XNJK9QSO4yc/sendMessage",
                        json={"chat_id": "7939961929", "text": msg}, timeout=5,
                    )
                except Exception:
                    pass
    _save_invoices(invoices)
    return {"ok": True}


@app.post("/api/invoices/delete")
async def delete_invoice(data: dict):
    iid = data.get("id")
    invoices = [i for i in _load_invoices() if i["id"] != iid]
    _save_invoices(invoices)
    return {"ok": True}


@app.get("/api/invoices/pay/{invoice_id}")
async def pay_invoice_page(invoice_id: int):
    """Public payment page for a client to see their invoice."""
    invoices = _load_invoices()
    inv = next((i for i in invoices if i["id"] == invoice_id), None)
    if not inv:
        return HTMLResponse("<h1>Invoice not found</h1>")

    items_html = ""
    for item in inv.get("items", []):
        items_html += f"<tr><td style='padding:10px;border-bottom:1px solid #eee'>{item.get('description','')}</td><td style='padding:10px;border-bottom:1px solid #eee;text-align:right'>${item.get('amount',0):,.2f}</td></tr>"

    status_color = "#22c55e" if inv["status"] == "paid" else "#f59e0b" if inv["status"] == "sent" else "#ef4444"
    paid_msg = "<div style='background:#22c55e;color:white;padding:16px;border-radius:8px;text-align:center;font-weight:700;font-size:1.2em;margin-top:24px'>PAID — Thank you!</div>" if inv["status"] == "paid" else ""

    html = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
    <title>Invoice {inv['number']} — Nexro Marketing</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap" rel="stylesheet">
    <style>body{{font-family:'Inter',sans-serif;background:#f8f8f8;margin:0;padding:20px}}
    .inv{{max-width:600px;margin:0 auto;background:white;border-radius:12px;padding:40px;box-shadow:0 2px 20px rgba(0,0,0,.08)}}</style></head>
    <body><div class="inv">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:32px">
    <div><div style="font-size:1.4em;font-weight:800">Nexro Marketing</div><div style="color:#888;font-size:.85em">Hudson Gilbert</div></div>
    <div style="text-align:right"><div style="font-size:1.2em;font-weight:700">{inv['number']}</div>
    <div style="color:{status_color};font-weight:700;text-transform:uppercase;font-size:.82em">{inv['status']}</div></div></div>
    <div style="display:flex;justify-content:space-between;margin-bottom:24px;font-size:.88em">
    <div><div style="color:#888;font-size:.75em;text-transform:uppercase">Bill To</div><div style="font-weight:600">{inv['client']}</div><div style="color:#888">{inv.get('email','')}</div></div>
    <div style="text-align:right"><div style="color:#888;font-size:.75em;text-transform:uppercase">Due Date</div><div>{inv.get('due_date','Upon receipt')}</div></div></div>
    <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
    <tr style="background:#f8f8f8"><th style="padding:10px;text-align:left;font-size:.78em;text-transform:uppercase;color:#888">Description</th>
    <th style="padding:10px;text-align:right;font-size:.78em;text-transform:uppercase;color:#888">Amount</th></tr>
    {items_html}</table>
    <div style="text-align:right;font-size:1.4em;font-weight:800;margin-bottom:8px">Total: ${inv['total']:,.2f}</div>
    {f"<div style='color:#888;font-size:.85em;margin-bottom:16px'>{inv.get('notes','')}</div>" if inv.get('notes') else ""}
    {paid_msg}
    {f"<div style='margin-top:24px;text-align:center'><div style='color:#888;font-size:.82em;margin-bottom:12px'>Payment Methods</div><div style='font-size:.88em'><strong>Venmo:</strong> @HudsonGilbert<br><strong>Apple Pay:</strong> Hudson.gilbert122@gmail.com</div></div>" if inv['status'] != 'paid' else ""}
    <div style="margin-top:32px;padding-top:16px;border-top:1px solid #eee;text-align:center;color:#888;font-size:.75em">Nexro Marketing &bull; Hudson Gilbert &bull; nexromarketing.com</div>
    </div></body></html>"""
    return HTMLResponse(html)


# ── Expenses ──

@app.get("/api/expenses")
async def get_expenses():
    return _load_expenses()


@app.post("/api/expenses")
async def add_expense(data: dict):
    expenses = _load_expenses()
    expense = {
        "id": int(time.time() * 1000),
        "description": data.get("description", ""),
        "amount": data.get("amount", 0),
        "category": data.get("category", "other"),  # domain, hosting, tools, ads, other
        "date": data.get("date", datetime.now(timezone.utc).strftime("%Y-%m-%d")),
        "client": data.get("client", ""),
        "created": datetime.now(timezone.utc).isoformat(),
    }
    expenses.append(expense)
    _save_expenses(expenses)
    return expense


@app.post("/api/expenses/delete")
async def delete_expense(data: dict):
    eid = data.get("id")
    expenses = [e for e in _load_expenses() if e["id"] != eid]
    _save_expenses(expenses)
    return {"ok": True}


@app.get("/api/money")
async def get_money_summary():
    """Full financial overview."""
    invoices = _load_invoices()
    expenses = _load_expenses()
    clients = _load_clients()

    total_invoiced = sum(i["total"] for i in invoices)
    total_paid = sum(i["total"] for i in invoices if i["status"] == "paid")
    total_unpaid = sum(i["total"] for i in invoices if i["status"] in ("unpaid", "sent"))
    total_overdue = sum(i["total"] for i in invoices if i["status"] == "overdue")
    total_expenses = sum(e["amount"] for e in expenses)
    monthly_recurring = sum(c.get("monthly", 0) for c in clients if c.get("stage") == "hosting")
    profit = total_paid - total_expenses

    # By month
    by_month = {}
    for i in invoices:
        if i["status"] == "paid" and i.get("paid_date"):
            month = i["paid_date"][:7]
            by_month[month] = by_month.get(month, 0) + i["total"]

    return {
        "total_invoiced": total_invoiced,
        "total_paid": total_paid,
        "total_unpaid": total_unpaid,
        "total_overdue": total_overdue,
        "total_expenses": total_expenses,
        "profit": profit,
        "monthly_recurring": monthly_recurring,
        "annual_recurring": monthly_recurring * 12,
        "invoices_count": len(invoices),
        "paid_count": sum(1 for i in invoices if i["status"] == "paid"),
        "unpaid_count": sum(1 for i in invoices if i["status"] in ("unpaid", "sent")),
        "by_month": dict(sorted(by_month.items())),
    }


# ═══════════════════════════════════════
# CLIENT SITES & CLOUDFLARE DEPLOY
# ═══════════════════════════════════════

SITES_FILE = DATA_DIR / "sites.json"

def _load_sites():
    try:
        if SITES_FILE.exists():
            return json.loads(SITES_FILE.read_text())
    except Exception:
        pass
    return []

def _save_sites(sites):
    SITES_FILE.write_text(json.dumps(sites, indent=2))


# Serve client sites locally for preview
app.mount("/sites", StaticFiles(directory=str(SITES_DIR), html=True), name="client-sites")


@app.post("/api/sites/build")
async def build_site_ai(data: dict):
    """Build a website from a text prompt using Claude."""
    prompt = data.get("prompt", "").strip()
    folder = data.get("folder", "").strip().lower().replace(" ", "-").replace("'", "")

    if not prompt or not folder:
        return {"error": "Need both a prompt and folder name"}

    site_path = SITES_DIR / folder
    site_path.mkdir(exist_ok=True)

    # Build the full website prompt
    full_prompt = f"""Build a complete, modern, single-page website based on this description:

{prompt}

REQUIREMENTS:
- Single HTML file with ALL CSS inline (no external stylesheets except Google Fonts)
- Dark, modern theme — professional and impressive
- Inter font from Google Fonts
- Mobile-first responsive design
- Click-to-call phone links on mobile
- Smooth scroll navigation
- Fade-in animations on scroll
- SEO meta tags (title, description, og tags)
- Sections: Hero, About, Services (card grid), Reviews/Testimonials (placeholder), Contact with Google Maps, Footer
- Clear call-to-action buttons throughout
- Must look like a $500+ custom website, not a template

Output ONLY the complete HTML code, nothing else. No markdown, no explanation, just the HTML starting with <!DOCTYPE html>."""

    try:
        # Use Anthropic API if available, otherwise use a template approach
        import anthropic
        client = anthropic.Anthropic()
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=8000,
            messages=[{"role": "user", "content": full_prompt}],
        )
        html = response.content[0].text.strip()

        # Clean up — remove markdown code fences if present
        if html.startswith("```"):
            html = html.split("\n", 1)[1]
        if html.endswith("```"):
            html = html.rsplit("```", 1)[0]
        html = html.strip()

        if not html.startswith("<!DOCTYPE") and not html.startswith("<html"):
            return {"error": "AI didn't return valid HTML. Try again with a more specific prompt."}

    except ImportError:
        # No Anthropic SDK — build a template site instead
        html = _build_template_site(prompt, folder)
    except Exception as e:
        return {"error": f"AI build failed: {str(e)[:200]}"}

    # Save
    (site_path / "index.html").write_text(html)

    # Update sites DB
    sites = _load_sites()
    if not any(s["folder"] == folder for s in sites):
        sites.append({
            "id": int(time.time() * 1000),
            "folder": folder,
            "name": folder.replace("-", " ").title(),
            "url": None,
            "cloudflare_project": None,
            "status": "local",
            "created": datetime.now(timezone.utc).isoformat(),
        })
        _save_sites(sites)

    return {
        "success": True,
        "folder": folder,
        "preview": f"/sites/{folder}/",
        "size": len(html),
    }


def _build_template_site(prompt: str, folder: str) -> str:
    """Fallback: build a template site from the prompt without AI."""
    import re
    # Extract basic info from prompt
    name = folder.replace("-", " ").title()
    phone_match = re.search(r'\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}', prompt)
    phone = phone_match.group(0) if phone_match else "(555) 000-0000"
    phone_clean = re.sub(r'[^\d]', '', phone)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{name}</title>
<meta name="description" content="{name} — Professional services. Call {phone} today.">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
:root{{--bg:#0a0f1a;--card:#111827;--border:#1e293b;--text:#e2e8f0;--muted:#64748b;--accent:#6366f1;--accent2:#818cf8}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',sans-serif;background:var(--bg);color:var(--text)}}
nav{{display:flex;justify-content:space-between;align-items:center;padding:16px 32px;border-bottom:1px solid var(--border)}}
.logo{{font-size:1.2em;font-weight:800}}.logo span{{color:var(--accent)}}
.cta{{background:var(--accent);color:#fff;padding:10px 22px;border-radius:8px;font-weight:700;font-size:.85em;text-decoration:none}}
.hero{{padding:100px 32px;max-width:800px;margin:0 auto;text-align:center}}
.hero h1{{font-size:2.8em;font-weight:900;letter-spacing:-0.03em;line-height:1.1;margin-bottom:16px}}
.hero h1 span{{color:var(--accent)}}
.hero p{{font-size:1.1em;color:var(--muted);margin-bottom:32px;line-height:1.6}}
.btn{{display:inline-block;padding:14px 28px;border-radius:8px;font-weight:700;text-decoration:none;transition:all .2s}}
.btn-primary{{background:var(--accent);color:#fff}}.btn-primary:hover{{background:var(--accent2)}}
section{{padding:60px 32px;max-width:800px;margin:0 auto}}
.section-title{{font-size:1.8em;font-weight:800;text-align:center;margin-bottom:32px}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}
.card{{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:28px;text-align:center}}
.card h3{{font-size:1em;font-weight:700;margin-bottom:6px}}
.card p{{font-size:.82em;color:var(--muted)}}
.cta-section{{text-align:center;background:var(--card);border-radius:16px;padding:60px 32px;margin:40px 32px}}
.cta-section h2{{font-size:2em;font-weight:800;margin-bottom:12px}}
.cta-section p{{color:var(--muted);margin-bottom:24px}}
.cta-phone{{font-size:1.6em;font-weight:900;color:var(--accent);text-decoration:none;display:block;margin-bottom:16px}}
footer{{padding:32px;text-align:center;border-top:1px solid var(--border);color:var(--muted);font-size:.78em}}
@media(max-width:768px){{.grid{{grid-template-columns:1fr}}.hero h1{{font-size:2em}}section{{padding:40px 20px}}}}
</style>
</head>
<body>
<nav><div class="logo">{name.split()[0]} <span>{' '.join(name.split()[1:]) or 'Co.'}</span></div><a href="tel:{phone_clean}" class="cta">Call Now</a></nav>
<div class="hero">
<h1>Welcome to <span>{name}</span></h1>
<p>{prompt[:200]}</p>
<a href="tel:{phone_clean}" class="btn btn-primary">Call {phone}</a>
</div>
<section><h2 class="section-title">Our Services</h2>
<div class="grid">
<div class="card"><h3>Service 1</h3><p>Description here</p></div>
<div class="card"><h3>Service 2</h3><p>Description here</p></div>
<div class="card"><h3>Service 3</h3><p>Description here</p></div>
</div></section>
<div class="cta-section"><h2>Ready to get started?</h2><p>Call us today for a free consultation.</p>
<a href="tel:{phone_clean}" class="cta-phone">{phone}</a>
<a href="tel:{phone_clean}" class="btn btn-primary">Call Now</a></div>
<footer>&copy; 2026 {name}. All rights reserved.</footer>
</body></html>"""


@app.get("/api/sites")
async def get_sites():
    """List all client sites."""
    sites = _load_sites()
    # Also scan the directory for sites not in the DB
    for folder in SITES_DIR.iterdir():
        if folder.is_dir() and not any(s["folder"] == folder.name for s in sites):
            sites.append({
                "id": int(time.time() * 1000),
                "folder": folder.name,
                "name": folder.name.replace("-", " ").title(),
                "url": None,
                "cloudflare_project": None,
                "status": "local",
                "created": datetime.now(timezone.utc).isoformat(),
            })
    _save_sites(sites)
    return sites


@app.post("/api/sites/create")
async def create_site(data: dict):
    """Create a new client site folder."""
    name = data.get("name", "").strip()
    if not name:
        return {"error": "Name required"}
    folder = name.lower().replace(" ", "-").replace("'", "")
    site_path = SITES_DIR / folder
    site_path.mkdir(exist_ok=True)

    # Create placeholder index.html
    if not (site_path / "index.html").exists():
        (site_path / "index.html").write_text(f"""<!DOCTYPE html>
<html><head><title>{name}</title></head>
<body><h1>{name}</h1><p>Site coming soon.</p></body></html>""")

    sites = _load_sites()
    site = {
        "id": int(time.time() * 1000),
        "folder": folder,
        "name": name,
        "url": None,
        "cloudflare_project": None,
        "status": "local",
        "created": datetime.now(timezone.utc).isoformat(),
    }
    sites.append(site)
    _save_sites(sites)
    return site


@app.post("/api/sites/deploy")
async def deploy_site(data: dict):
    """Deploy a client site to Cloudflare Pages."""
    folder = data.get("folder", "")
    site_path = SITES_DIR / folder

    if not site_path.exists() or not (site_path / "index.html").exists():
        return {"error": f"Site folder '{folder}' not found or missing index.html"}

    if not CF_TOKEN or not CF_ACCOUNT:
        return {"error": "Cloudflare API token not configured. Add to .env"}

    project_name = folder[:30]  # Cloudflare limits project names

    # Step 1: Create the Pages project (ignore if exists)
    create_resp = requests.post(
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT}/pages/projects",
        headers={"Authorization": f"Bearer {CF_TOKEN}", "Content-Type": "application/json"},
        json={"name": project_name, "production_branch": "main"},
        timeout=15,
    )

    # Step 2: Deploy using Direct Upload API
    # Collect all files
    import io
    files_to_upload = []
    for f in site_path.rglob("*"):
        if f.is_file():
            rel = str(f.relative_to(site_path))
            files_to_upload.append(("file", (rel, f.read_bytes())))

    if not files_to_upload:
        return {"error": "No files to deploy"}

    # Upload
    deploy_resp = requests.post(
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT}/pages/projects/{project_name}/deployments",
        headers={"Authorization": f"Bearer {CF_TOKEN}"},
        files=files_to_upload,
        timeout=60,
    )

    deploy_data = deploy_resp.json()

    if not deploy_data.get("success"):
        errors = deploy_data.get("errors", [])
        return {"error": f"Deploy failed: {errors}"}

    result = deploy_data.get("result", {})
    live_url = result.get("url", "")
    project_url = f"https://{project_name}.pages.dev"

    # Update site record
    sites = _load_sites()
    for s in sites:
        if s["folder"] == folder:
            s["url"] = project_url
            s["cloudflare_project"] = project_name
            s["status"] = "live"
            s["last_deployed"] = datetime.now(timezone.utc).isoformat()
    _save_sites(sites)

    # Telegram alert
    try:
        msg = f"🚀 SITE DEPLOYED\n\n{folder}\n{project_url}\n{live_url}"
        requests.post(
            "https://api.telegram.org/bot8214365550:AAEh3kELwvLGgVs4SL8oMEW_XNJK9QSO4yc/sendMessage",
            json={"chat_id": "7939961929", "text": msg}, timeout=5,
        )
    except Exception:
        pass

    return {
        "success": True,
        "project": project_name,
        "url": project_url,
        "deploy_url": live_url,
    }


@app.post("/api/sites/delete")
async def delete_site(data: dict):
    folder = data.get("folder", "")
    sites = [s for s in _load_sites() if s["folder"] != folder]
    _save_sites(sites)
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=3001)
