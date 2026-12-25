<div align="center">

# 🔓 CNKI Research Helper

**Batch retrieval of CNKI (China National Knowledge Infrastructure) papers · REST API · research-tooling**

[![MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.8+-green.svg)]()
[![Node.js](https://img.shields.io/badge/Node.js-16+-yellow.svg)]()
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-cyan.svg)]()
[![paper-ai](https://img.shields.io/badge/paper--ai-v1.0+-orange.svg)]()

*Open source · free · runs entirely on your own machine*

</div>

---

## 💡 What problem does this solve?

A single CNKI download costs **¥2–20**, a monthly membership **¥30**, and institutional accounts need a VPN.

While reading the network traffic I noticed that **the PDF endpoint itself is a plain public URL**:

```
a.cnki.net/gw/api/get/pdf/ads/v1/pdf/2025/11/xxxxx.pdf
```

The security check in front of it guards the *page*, not the file. So this tool does exactly one thing:

**let a real browser session (Chrome) carry the request → fetch papers in batches → hand them to any research tool over HTTP**

---

## ⚡ Quick start

```bash
# clone
git clone https://github.com/chonpszhou/cnki-research-helper.git
cd cnki-research-helper

# one-shot start (Chrome + CDP proxy + API service)
chmod +x start.sh
./start.sh

# sign in once in the browser that opens
open https://login.cnki.net/
```

Then point [paper-ai](https://github.com/chonpszhou/paper-ai) at it and choose **CNKI** as the paper source.

---

## ⚡ Running it standalone

### 1. Start Chrome with a debugging port

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port=9222 \
  --user-data-dir="$HOME/Library/Application Support/Google/Chrome-Debug-CNKI" \
  --no-first-run --no-default-browser-check &
```

### 2. Start the proxy

```bash
cd ~/cnki-research-helper
node scripts/cdp-proxy.mjs 3456 9222 &
```

### 3. Sign in to CNKI (one time)

Open `https://login.cnki.net/` in that Chrome window and sign in with your own account.

### 4. Use it

**A — command line**

```bash
python3 scripts/cnki_downloader.py -k "virtual power plant" -p 2
```

**B — REST API, callable from any tool**

```bash
python3 scripts/cnki_api.py --port 8080 &
curl "http://localhost:8080/search?kw=virtual%20power%20plant&pages=1"
```

**C — bulk metadata collection (no account needed)**

Metadata can be scraped straight from the search-results page and written into Obsidian notes:

```bash
# Step 1 — open the search results page (one manual captcha)
# Chrome → https://kns.cnki.net/kns8s/defaultresult/index?kw=<keyword>

# Step 2 — extract metadata through the CDP proxy
curl "http://127.0.0.1:3456/eval?target=<TAB_ID>&script=$(python3 -c 'import urllib.parse; print(urllib.parse.quote("""(function(){var rs=[];document.querySelectorAll(\".result-list li,.article-list li\").forEach(function(li){var t=li.querySelector(\".title a\")||li.querySelector(\"a.title\");if(t)rs.push({title:t.textContent.trim(),url:t.href,author:(li.querySelector(\".author\")||{textContent:\"\"}).textContent.trim(),source:(li.querySelector(\".source\")||{textContent:\"\"}).textContent.trim(),year:(li.querySelector(\".year\")||{textContent:\"\"}).textContent.trim(),dbtype:(li.querySelector(\".db\")||{textContent:\"\"}).textContent.trim()});});return JSON.stringify(rs);})()"""))'"

# Step 3 — papers.json → the classification script → Obsidian notes
# see docs/workflow.md for the worked example
```

**Measured on 2026-05-14:** one topic, **151 papers collected with a single manual verification**.

---

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Your browser                                             │
│  ┌─────────────┐    ┌──────────────┐    ┌────────────┐  │
│  │  paper-ai   │    │  Claude/CLI  │    │  CLI tool  │  │
│  │  (Next.js)  │    │ (any AI tool)│    │ cnki_down- │  │
│  └──────┬──────┘    └──────┬───────┘    │  loader.py │  │
│         │                  │             └──────┬─────┘  │
│         └────────┬─────────┘──────────────────┘         │
│                  │ localhost:8080                       │
│                  ▼                                      │
│         ┌────────────────┐                             │
│         │  CNKI API      │  cnki_api.py (FastAPI)      │
│         │  /search       │  /paper   /pdf              │
│         └────────┬────────┘                             │
│                  │ localhost:3456                       │
│                  ▼                                      │
│         ┌────────────────┐                              │
│         │  CDP Proxy     │  cdp-proxy.mjs (Node.js)    │
│         │  HTTP → WS     │                              │
│         └────────┬────────┘                              │
│                  │ localhost:9222                       │
│                  ▼                                      │
│         ┌────────────────┐                              │
│         │ Chrome Debug   │  (already signed in)        │
│         │ kns.cnki.net  │                              │
│         └────────┬────────┘                              │
│                  │  public, no auth required            │
│                  ▼                                      │
│         ┌────────────────┐                              │
│         │ a.cnki.net     │  PDF download                │
│         └────────────────┘                              │
└─────────────────────────────────────────────────────────┘
```

**Three layers:**

- **Chrome debugging** (required) — keeps the signed-in session and renders search and detail pages
- **CDP proxy** (Node.js) — HTTP ↔ WebSocket bridge
- **REST API / Python scripts** (optional) — the programmable interface for batch work

---

## 📡 REST API

Service runs on `http://localhost:8080/`.

| Method | Endpoint | Purpose |
|------|------|------|
| `GET` | `/health` | Health check, returns Chrome tab status |
| `GET` | `/targets` | List all Chrome tabs |
| `GET` | `/search?kw=<keyword>&pages=1` | Search CNKI papers |
| `GET` | `/paper?url=<detail-url>` | Resolve the PDF URL of one paper |
| `POST` | `/pdf` | Download the PDF to disk |

**Examples**

```bash
curl http://localhost:8080/health
curl "http://localhost:8080/search?kw=virtual%20power%20plant&pages=2"
curl "http://localhost:8080/paper?url=https://kns.cnki.net/kcms/detail/detail.aspx?dbcode=SCDB..."
curl -X POST "http://localhost:8080/pdf" \
  -d "pdf_url=https://a.cnki.net/gw/api/get/pdf/ads/v1/pdf/2025/11/xxxxx.pdf"
```

**Sample response (`/search`)**

```json
{
  "keyword": "virtual power plant",
  "total": 40,
  "journal_count": 38,
  "newspaper_count": 2,
  "papers": [
    {
      "seq": "1",
      "title": "Market-oriented trading of virtual power plants towards carbon peaking and neutrality",
      "url": "https://kns.cnki.net/kcms/detail/detail.aspx?dbcode=SCDB...",
      "source": "Proceedings of the CSEE",
      "date": "2025",
      "dbtype": "journal"
    }
  ]
}
```

---

## 🤝 paper-ai integration

This service is designed to sit behind [paper-ai](https://github.com/chonpszhou/paper-ai):

```
paper-ai paper sources:  [ arxiv | semantic scholar | pubmed | CNKI ]
```

**What you get**

- ✅ Search CNKI papers directly inside paper-ai
- ✅ Metadata extracted automatically (title / source / year)
- ✅ PDFs saved to `~/Desktop/paper-ai/cnki_papers/`
- ✅ Citations inserted into the draft and numbered automatically

**Setup**

```bash
git clone https://github.com/chonpszhou/paper-ai.git
cd paper-ai && npm install

cd ~/cnki-research-helper && ./start.sh     # start the CNKI API

cd ~/paper-ai && npm run dev                 # start paper-ai
```

---

## 📁 Project layout

```
cnki-research-helper/
├── README.md               # this file
├── README.zh.md            # Chinese version
├── LICENSE                 # MIT
├── start.sh                # one-shot start (Chrome + CDP proxy + API)
├── scripts/
│   ├── cdp-proxy.mjs       # CDP proxy (HTTP → WebSocket bridge)
│   ├── cnki_downloader.py  # command-line downloader
│   └── cnki_api.py         # REST API service (FastAPI)
└── docs/
    ├── setup-guide.md       # detailed configuration
    └── workflow.md          # how it works
```

---

## 📊 Measured behaviour

| Metric | Value |
|------|------|
| Results for a search | 112 papers |
| Journal articles (with PDF) | 41 |
| Newspaper articles (no PDF) | 70 |
| Time per paper | ~6 s |
| Time for 100 papers | ~10 min |
| Cookie lifetime | ~30 days |
| PDF download success rate | **>90%** (excluding newspapers) |
| API response time | <500 ms (excluding CDP wait) |

---

## ❓ FAQ

**"Cannot find a signed-in CNKI Chrome tab"**
> Start Chrome in debugging mode and open and sign in to `https://login.cnki.net/`.

**Many PDF downloads fail**
> Restart the service: `./start.sh`.

**Newspaper articles fail to download**
> Expected — CNKI does not provide PDFs for newspaper articles (CAJ only, unsupported on macOS).

**"CNKI search failed" in paper-ai**
> Make sure `./start.sh` is running and `curl http://localhost:8080/health` responds.

**Port already in use**
> `./start.sh --port 8081`

**How long do cookies last?**
> About 30 days. After that, sign in to Chrome again.

---

## ⚠️ Disclaimer and scope

- This tool is for **personal research use only**. Please follow CNKI's terms of service.
- Keep batch downloads for individual study and research; **do not use them commercially**.
- Article copyrights belong to the authors and journals; CNKI only provides distribution.
- The tool does not modify or crack any CNKI security mechanism — it reuses a session you signed into yourself, and the PDF URLs it resolves are publicly reachable.

---

## 🙏 Acknowledgements

- [eze-is/web-access](https://github.com/eze-is/web-access) — CDP proxy architecture
- [Chrome DevTools Protocol](https://chromedevtools.github.io/devtools-protocol/) — browser automation infrastructure
- [paper-ai](https://github.com/14790897/paper-ai) — AI academic writing tool

---

<div align="center">

English · <a href="./README.zh.md">中文</a>

</div>
