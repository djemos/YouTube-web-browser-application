import os
import re
import html
import json
import base64
import glob
import hashlib
import logging
from urllib.parse import unquote
from typing import Optional
from fastapi import FastAPI, Query, BackgroundTasks, Request, HTTPException, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse
from yt_dlp import YoutubeDL

app = FastAPI()

# --- VISITOR LOGGING CONFIGURATION ---
LOG_FILE = "/var/log/ytapp_visitors.log"
IP_MAP_FILE = "/var/log/ytapp_ipmap.json"

with open("/home/djemos/.ytapp_secret", "r", encoding="utf-8") as f:
    ADMIN_SECRET = f.read().strip()

SESSION_TOKEN = hashlib.sha256(ADMIN_SECRET.encode()).hexdigest()

visitor_logger = logging.getLogger("visitor_logger")
visitor_logger.setLevel(logging.INFO)
file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
file_handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
visitor_logger.addHandler(file_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("log-play")
def log_play(id: str = Query(""), title: str = Query("")):
    return {"status": "ok"}

# Load saved IPv6 -> IPv4 mappings from disk so they survive server restarts
def load_ip_map():
    if os.path.exists(IP_MAP_FILE):
        try:
            with open(IP_MAP_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_ip_map(data):
    try:
        with open(IP_MAP_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass

ip_map = load_ip_map()

@app.middleware("http")
async def log_visitors(request: Request, call_next):
    if request.url.path not in ["/progress", "/admin/logs", "/admin/clear-logs", "/admin/logout", "/log-v4"]:
        forwarded_for = request.headers.get("X-Forwarded-For")
        client_ip = forwarded_for.split(",")[0].strip() if forwarded_for else (request.client.host if request.client else "Unknown")
        user_agent = request.headers.get("user-agent", "Unknown")
        
        raw_path = f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path
        full_path = unquote(raw_path)
        
        known_v4 = ip_map.get(client_ip)
        ip_display = f"IPv4: {known_v4} | IPv6: {client_ip}" if known_v4 else f"IP: {client_ip}"
        
        visitor_logger.info(f"{ip_display} | Path: {full_path} | Device: {user_agent}")
        
    response = await call_next(request)
    return response

download_progress = {}
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads_temp")
os.makedirs(OUTPUT_DIR, exist_ok=True)

MAX_RESULTS = 200
MAX_CACHE_SIZE = 100
search_cache = {}

try:
    for old_file in glob.glob(os.path.join(OUTPUT_DIR, "*")):
        os.remove(old_file)
    print("🔥 The downloads_temp folder was successfully cleared on startup!")
except Exception as e:
    print(f"Cleanup error: {e}")

@app.get("/", response_class=HTMLResponse)
def read_root():
    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()
            
        ipv4_script = """
        <script>
        fetch("https://api.ipify.org")
          .then(res => res.text())
          .then(ip => fetch(`/ytapp/log-v4?ipv4=${ip.trim()}`))
          .catch(err => console.error("IPv4 log error:", err));
        </script>
        """
        if "</body>" in content:
            content = content.replace("</body>", f"{ipv4_script}\n</body>", 1)
        else:
            content += ipv4_script
        return content
    return "<h3>The index.html file was not found!</h3>"

@app.get("/log-v4")
def log_ipv4(request: Request, ipv4: str = Query(..., description="Visitor IPv4 address")):
    if re.match(r'^(\d{1,3}\.){3}\d{1,3}$', ipv4):
        forwarded_for = request.headers.get("X-Forwarded-For")
        connection_ip = forwarded_for.split(",")[0].strip() if forwarded_for else (request.client.host if request.client else "Unknown")
        
        if connection_ip != ipv4:
            user_agent = request.headers.get("user-agent", "Unknown")
            
            if len(ip_map) >= 1000:
                ip_map.pop(next(iter(ip_map)))
            ip_map[connection_ip] = ipv4
            save_ip_map(ip_map)
            
            visitor_logger.info(f"IPv4: {ipv4} | IPv6: {connection_ip} | Path: /log-v4 | Device: {user_agent}")
    return {"status": "ok"}

def render_login_page(error_msg: str = "") -> str:
    error_html = f'<div style="color:#f87171; margin-top:12px; font-size:0.9em;">{html.escape(error_msg)}</div>' if error_msg else ""
    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>YTApp Admin Login</title>
        <style>
            body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #f8fafc; display: flex; justify-content: center; align-items: center; height: 100vh; margin: 0; }}
            .login-box {{ background: #1e293b; padding: 30px; border-radius: 10px; box-shadow: 0 4px 20px rgba(0,0,0,0.4); width: 100%; max-width: 340px; text-align: center; }}
            h2 {{ margin-top: 0; margin-bottom: 20px; font-size: 1.4em; }}
            input {{ width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 6px; border: 1px solid #334155; background: #0f172a; color: #fff; margin-bottom: 15px; font-size: 1em; }}
            button {{ width: 100%; padding: 10px; border-radius: 6px; border: none; background: #2563eb; color: white; font-weight: 600; font-size: 1em; cursor: pointer; }}
            button:hover {{ background: #1d4ed8; }}
        </style>
    </head>
    <body>
        <div class="login-box">
            <h2>🔒 Admin Access</h2>
            <form method="post" action="/ytapp/admin/logs">
                <input type="password" name="password" placeholder="Enter admin password" required autofocus>
                <button type="submit">Login</button>
            </form>
            {error_html}
        </div>
    </body>
    </html>
    """

def render_logs_dashboard(limit: int, cleared: Optional[str]) -> str:
    rows_html = ""
    total = 0
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
        lines.reverse()  # Show newest entries at the top
        total = len(lines)
        
        for line in lines:
            clean_line = unquote(line.strip())
            parts = [p.strip() for p in clean_line.split("|")]
            timestamp = html.escape(parts[0]) if len(parts) > 0 else ""
            
            # Extract IP(s), Path, and Device cleanly
            ip_info = " | ".join(html.escape(p) for p in parts[1:] if p.startswith(("IP:", "IPv4:", "IPv6:")))
            path_info = next((html.escape(p.replace("Path:", "", 1).strip()) for p in parts[1:] if p.startswith("Path:")), "")
            device_info = next((html.escape(p.replace("Device:", "", 1).strip()) for p in parts[1:] if p.startswith("Device:")), "")
            
            rows_html += f"""
            <tr>
                <td style="white-space:nowrap;">{timestamp}</td>
                <td style="font-family:monospace; color:#38bdf8;">{ip_info}</td>
                <td style="color:#4ade80; font-weight:500;">{path_info}</td>
                <td style="font-size:0.85em; color:#94a3b8;">{device_info}</td>
            </tr>
            """

    banner = '<div style="background:#166534;color:#dcfce7;padding:10px 15px;border-radius:6px;margin-bottom:15px;">Logs cleared successfully!</div>' if cleared else ""

    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>YTApp Visitor Logs</title>
        <style>
            body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; }}
            .container {{ max-width: 1300px; margin: 0 auto; }}
            .header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 20px; }}
            h2 {{ margin: 0; }}
            .actions {{ display: flex; flex-wrap: wrap; gap: 10px; }}
            input {{ padding: 8px 12px; border-radius: 6px; border: 1px solid #334155; background: #1e293b; color: #fff; }}
            button {{ padding: 8px 14px; border-radius: 6px; border: none; cursor: pointer; font-weight: 600; }}
            .btn-refresh {{ background: #2563eb; color: white; }}
            .btn-clear {{ background: #dc2626; color: white; }}
            .btn-logout {{ background: #475569; color: white; }}
            table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 8px; overflow: hidden; }}
            th, td {{ padding: 12px 15px; text-align: left; border-bottom: 1px solid #334155; }}
            th {{ background: #020617; color: #cbd5e1; font-size: 0.9em; text-transform: uppercase; }}
            tr:hover {{ background: #263349; }}
        </style>
    </head>
    <body>
        <div class="container">
            {banner}
            <div class="header">
                <h2>📊 YTApp Visitor Logs ({total} shown)</h2>
                <div class="actions">
                    <input type="text" id="filterInput" onkeyup="filterTable()" placeholder="Filter IP, search, device...">
                    <button class="btn-refresh" onclick="location.href='/ytapp/admin/logs'">🔄 Refresh</button>
                    <form method="post" action="/ytapp/admin/clear-logs" onsubmit="return confirm('Clear all visitor logs?');" style="margin:0;">
                        <button type="submit" class="btn-clear">🗑 Clear Logs</button>
                    </form>
                    <form method="post" action="/ytapp/admin/logout" style="margin:0;">
                        <button type="submit" class="btn-logout">🚪 Logout</button>
                    </form>
                </div>
            </div>
            <div style="overflow-x:auto;">
                <table id="logsTable">
                    <thead>
                        <tr>
                            <th>Time</th>
                            <th>Visitor IP(s)</th>
                            <th>Action / Path</th>
                            <th>Device / Browser</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows_html if rows_html else '<tr><td colspan="4" style="text-align:center;color:#94a3b8;">No logs recorded yet.</td></tr>'}
                    </tbody>
                </table>
            </div>
        </div>
        <script>
            function filterTable() {{
                const filter = document.getElementById("filterInput").value.toLowerCase();
                const rows = document.querySelectorAll("#logsTable tbody tr");
                rows.forEach(row => {{
                    row.style.display = row.textContent.toLowerCase().includes(filter) ? "" : "none";
                }});
            }}
        </script>
    </body>
    </html>
    """

@app.get("/admin/logs", response_class=HTMLResponse)
def view_logs(
    request: Request,
    limit: int = Query(200, ge=1, le=2000),
    cleared: Optional[str] = Query(None)
):
    if request.cookies.get("ytapp_admin") != SESSION_TOKEN:
        return HTMLResponse(content=render_login_page())
    return HTMLResponse(content=render_logs_dashboard(limit, cleared))

@app.post("/admin/logs", response_class=HTMLResponse)
def login_logs(password: str = Form(...)):
    if password == ADMIN_SECRET:
        response = RedirectResponse(url="/ytapp/admin/logs", status_code=303)
        response.set_cookie(key="ytapp_admin", value=SESSION_TOKEN, httponly=True, samesite="lax")
        return response
    return HTMLResponse(content=render_login_page("Invalid password!"), status_code=401)

@app.post("/admin/clear-logs")
def clear_logs(request: Request):
    if request.cookies.get("ytapp_admin") != SESSION_TOKEN:
        raise HTTPException(status_code=403, detail="Unauthorized")
        
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.truncate(0)
    return RedirectResponse(url="/ytapp/admin/logs?cleared=1", status_code=303)

@app.post("/admin/logout")
def logout_logs():
    response = RedirectResponse(url="/ytapp/admin/logs", status_code=303)
    response.delete_cookie("ytapp_admin")
    return response
def search_youtube_with_ytdlp(query: str, limit: int = MAX_RESULTS):
    ydl_opts = {
        'extract_flat': True,
        'skip_download': True,
        'quiet': True,
        'playlistend': limit
    }
    results = []
    s_prefix = base64.b64decode("eXRzZWFyY2g=").decode("utf-8")
    search_url = f"{s_prefix}{limit}:{query}"
    
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(search_url, download=False)
            if info and 'entries' in info:
                for entry in info['entries']:
                    if not entry:
                        continue
                    video_id = entry.get('id')
                    if not video_id:
                        continue
                    clean_match = re.match(r'^([a-zA-Z0-9_-]{11})$', video_id)
                    if not clean_match:
                        continue
                    video_id = clean_match.group(1)
                    
                    raw_duration = entry.get('duration') or 0
                    mins, secs = divmod(int(raw_duration), 60)
                    
                    results.append({
                        "id": video_id,
                        "title": entry.get('title', 'Unknown Title'),
                        "channel": entry.get('uploader', 'Unknown Channel'),
                        "duration": f"{mins}:{secs:02d}" if raw_duration else "N/A"
                    })
        return results
    except Exception:
        return []

def download_youtube_video(video_id: str, mode: str):
    v_prefix = base64.b64decode("aHR0cHM6Ly93d3cueW91dHViZS5jb20vd2F0Y2g/dj0=").decode("utf-8")
    url = f"{v_prefix}{video_id}"
    
    download_progress[video_id] = {"status": "downloading", "percent": 0, "file": ""}

    def progress_hook(d):
        if d['status'] == 'downloading':
            percent_str = re.sub(r'\x1b\[[0-9;]*m', '', d.get('_percent_str', '0%')).strip().replace('%', '')
            try:
                download_progress[video_id]["percent"] = int(float(percent_str))
            except ValueError:
                pass
        elif d['status'] == 'finished':
            download_progress[video_id]["percent"] = 100

    ydl_opts = {
        'outtmpl': os.path.join(OUTPUT_DIR, f"{video_id}_%(title)s.%(ext)s"),
        'progress_hooks': [progress_hook],
        'quiet': True
    }
    
    if mode == 'mp3':
        ydl_opts.update({
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '0',
            }],
        })
    else:
        ydl_opts.update({
            'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
        })
        
    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        
        search_pattern = os.path.join(OUTPUT_DIR, f"{video_id}_*")
        found = glob.glob(search_pattern)
        if found:
            download_progress[video_id] = {"status": "finished", "percent": 100, "file": os.path.basename(found[0])}
        else:
            download_progress[video_id] = {"status": "error", "percent": 0, "file": ""}
    except Exception:
        download_progress[video_id] = {"status": "error", "percent": 0, "file": ""}

@app.get("/search")
def search(q: str = Query(..., description="Search query string")):
    videos = search_youtube_with_ytdlp(q)
    if videos:
        if len(search_cache) >= MAX_CACHE_SIZE:
            search_cache.pop(next(iter(search_cache)))
        search_cache[q] = videos
    return {"status": "success" if videos else "error", "results": videos}

@app.get("/next")
def play_next_video(
    current_id: str = Query(..., description="The ID of the video currently playing"),
    q: Optional[str] = Query(None, description="The original search query to find the list"),
    list_type: str = Query("search", description="Context list type: 'search' or 'favorites'"),
    fav_ids_string: Optional[str] = Query(None, description="Comma-separated string of favorite IDs")
):
    videos = []
    
    if list_type == "favorites" and fav_ids_string:
        id_list = [vid_id.strip() for vid_id in fav_ids_string.split(",") if vid_id.strip()]
        for vid_id in id_list:
            videos.append({"id": vid_id, "title": "Favorite Track", "channel": "", "duration": ""})
    else:
        if q:
            videos = search_cache.get(q)
            if not videos:
                videos = search_youtube_with_ytdlp(q)
                if videos:
                    if len(search_cache) >= MAX_CACHE_SIZE:
                        search_cache.pop(next(iter(search_cache)))
                    search_cache[q] = videos

    if not videos:
        return {"status": "error", "message": f"No active queue playlist found for list type: {list_type}"}

    current_idx = next((i for i, video in enumerate(videos) if video["id"] == current_id), -1)

    if current_idx == -1:
        return {"status": "error", "message": "Current video not found in active playlist view context"}
        
    if current_idx + 1 >= len(videos):
        return {"status": "end_of_playlist", "message": "You have reached the end of the tracking list"}

    return {"status": "success", "next_video": videos[current_idx + 1]}

@app.get("/download")
def download(video_id: str, mode: str, background_tasks: BackgroundTasks):
    if not re.match(r'^[a-zA-Z0-9_-]{11}$', video_id):
        raise HTTPException(status_code=400, detail="Invalid video_id")
    if mode not in ["mp3", "mp4"]:
        raise HTTPException(status_code=400, detail="Invalid mode")
    if download_progress.get(video_id, {}).get("status") == "downloading":
        return {"status": "already_downloading"}
        
    background_tasks.add_task(download_youtube_video, video_id, mode)
    return {"status": "started"}

@app.get("/progress")
def get_progress(video_id: str = Query(..., description="The ID of the video to check")):
    return download_progress.get(video_id, {"status": "idle", "percent": 0, "file": ""})

@app.get("/get-file")
def get_file(file_name: str, background_tasks: BackgroundTasks):
    safe_name = os.path.basename(file_name)
    file_path = os.path.join(OUTPUT_DIR, safe_name)
    
    if os.path.exists(file_path) and os.path.isfile(file_path):
        background_tasks.add_task(lambda path: os.remove(path) if os.path.exists(path) else None, file_path)
        clean_name = re.sub(r'^[a-zA-Z0-9_-]{11}_', '', safe_name)
        return FileResponse(path=file_path, filename=clean_name, media_type='application/octet-stream')
    return {"status": "error", "message": "File expired or not found"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8090)
