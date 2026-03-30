"""Nexro CRM — Call assistant, website auditor, meeting scheduler, lead finder."""

import json
import time
import requests
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="Nexro CRM")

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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=3001)
