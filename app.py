from flask import Flask, request, jsonify, send_from_directory, abort
import yt_dlp
from pathlib import Path
import os

app = Flask(__name__)

DOWNLOAD_FOLDER = Path("downloads")
DOWNLOAD_FOLDER.mkdir(exist_ok=True)

def fmt_mb(size):
    try:
        size = int(size)
        return f"{round(size/1048576)} MB"
    except:
        return ""

def safe_inside_downloads(filename: str) -> bool:
    # منع ../ أو مسارات
    if "/" in filename or "\\" in filename or ".." in filename:
        return False
    fp = (DOWNLOAD_FOLDER / filename).resolve()
    base = DOWNLOAD_FOLDER.resolve()
    return base in fp.parents and fp.exists() and fp.is_file()

def probe_info(url: str):
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        return ydl.extract_info(url, download=False)

def build_audio_options(info):
    audios = []
    for f in info.get("formats", []):
        # صوت فقط
        if f.get("vcodec") == "none" and f.get("acodec") != "none":
            abr = f.get("abr") or 0
            ext = f.get("ext") or "audio"
            fid = f.get("format_id")
            size = f.get("filesize") or f.get("filesize_approx") or 0
            audios.append({
                "format_id": fid,
                "note": f"🎵 {int(abr)}kbps - {ext}" if abr else f"🎵 {ext}",
                "filesize": int(size) if size else 0
            })
    # ترتيب من الأعلى للأقل bitrate
    audios.sort(key=lambda x: (int(x.get("filesize", 0)), int(''.join([c for c in x["note"] if c.isdigit()]) or 0)), reverse=True)

    # خيار MP3 (تحويل) — يحتاج ffmpeg
    audios.insert(0, {
        "format_id": "mp3",
        "note": "🎧 MP3 192kbps (تحويل عبر FFmpeg)",
        "filesize": 0
    })
    # خيار أفضل صوت بدون تحويل
    audios.insert(0, {
        "format_id": "bestaudio",
        "note": "⭐ أفضل صوت تلقائيًا (بدون تحويل)",
        "filesize": 0
    })
    return audios

def build_video_options(info):
    videos = []
    for f in info.get("formats", []):
        # فيديو فقط أو فيديو مع صوت — نعرض الفيديوهات المفيدة
        vcodec = f.get("vcodec")
        if not vcodec or vcodec == "none":
            continue

        height = f.get("height") or 0
        ext = f.get("ext") or "video"
        fid = f.get("format_id")
        fps = f.get("fps") or ""
        size = f.get("filesize") or f.get("filesize_approx") or 0

        # قلل الخيارات الضعيفة جدًا
        if height and height < 360:
            continue

        label = f"🎬 {height}p" if height else "🎬 video"
        if fps:
            label += f" {int(fps)}fps"
        label += f" - {ext}"

        videos.append({
            "format_id": fid,
            "note": label,
            "height": int(height) if height else 0,
            "filesize": int(size) if size else 0
        })

    # ترتيب من الأعلى للأقل جودة
    videos.sort(key=lambda x: (x.get("height", 0), x.get("filesize", 0)), reverse=True)

    # خيار أفضل فيديو+صوت دمج تلقائي
    videos.insert(0, {
        "format_id": "best",
        "note": "⭐ أفضل جودة (فيديو + صوت تلقائيًا)",
        "height": 0,
        "filesize": 0
    })
    return videos

def ydl_opts_for_choice(choice: str):
    # اسم ملف ثابت وآمن ويقلل مشاكل الرموز
    outtmpl = str(DOWNLOAD_FOLDER / "%(title).80s_%(id)s.%(ext)s")

    if choice == "best":
        return {
            "format": "bestvideo+bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "quiet": True,
            "merge_output_format": "mp4",
        }

    if choice == "bestaudio":
        return {
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "quiet": True,
        }

    if choice == "mp3":
        return {
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "quiet": True,
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        }

    # لو اختار format_id من قائمة الفيديو/الصوت
    return {
        "format": choice,
        "outtmpl": outtmpl,
        "noplaylist": True,
        "quiet": True,
    }

@app.route("/")
def index():
    return """
<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Abdo Downloader</title>
  <style>
    :root{
      --card: rgba(255,255,255,.10);
      --border: rgba(255,255,255,.18);
      --text: #fff;
    }
    body{
      margin:0;
      font-family: Arial, sans-serif;
      min-height:100vh;
      color: var(--text);
      background: radial-gradient(circle at 10% 10%, #7c3aed 0%, transparent 35%),
                  radial-gradient(circle at 90% 20%, #06b6d4 0%, transparent 35%),
                  radial-gradient(circle at 50% 90%, #22c55e 0%, transparent 40%),
                  #0b1020;
      display:flex;
      align-items:center;
      justify-content:center;
      padding:22px;
    }
    .wrap{ width:min(980px, 100%); }
    .card{
      background: var(--card);
      border:1px solid var(--border);
      backdrop-filter: blur(12px);
      border-radius:18px;
      padding:18px;
      box-shadow: 0 10px 40px rgba(0,0,0,.35);
    }
    h1{ margin:0 0 10px; font-size: 26px; }
    .muted{ opacity:.9; margin:0 0 16px; }
    input, select, button{
      width:100%;
      padding:12px;
      margin:10px 0;
      border-radius:14px;
      border:1px solid rgba(255,255,255,.18);
      background: rgba(0,0,0,.25);
      color:#fff;
      outline:none;
    }
    button{
      cursor:pointer;
      font-weight:bold;
      background: linear-gradient(90deg, rgba(124,58,237,.95), rgba(6,182,212,.95));
      border: none;
    }
    button.secondary{
      background: rgba(255,255,255,.12);
      border:1px solid rgba(255,255,255,.18);
    }
    .grid{
      display:grid;
      grid-template-columns: 1fr 1fr;
      gap:12px;
    }
    @media(max-width:700px){ .grid{ grid-template-columns: 1fr; } }
    .tabs{
      display:flex;
      gap:10px;
      margin-top: 8px;
    }
    .tab{
      flex:1;
      padding:12px;
      text-align:center;
      border-radius:14px;
      border:1px solid rgba(255,255,255,.18);
      background: rgba(255,255,255,.10);
      cursor:pointer;
      user-select:none;
      font-weight:bold;
    }
    .tab.active{
      background: rgba(0,0,0,.35);
      box-shadow: inset 0 0 0 1px rgba(255,255,255,.18);
    }
    .box{
      margin-top:12px;
      padding:12px;
      border-radius:14px;
      border:1px solid rgba(255,255,255,.18);
      background: rgba(0,0,0,.20);
    }
    .msg{
      margin-top:10px;
      padding:12px;
      border-radius:14px;
      border:1px solid rgba(255,255,255,.18);
      background: rgba(0,0,0,.25);
    }
    footer{
      margin-top:14px;
      text-align:center;
      opacity:.95;
      font-weight:bold;
    }
    footer a{ color:#fff; text-decoration:none; border-bottom:1px dashed rgba(255,255,255,.5); }
    .small{ font-size: 13px; opacity: .85; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>⬇️ Abdo Downloader</h1>
      <p class="muted">ضع رابط الفيديو، ثم اختر (فيديو) أو (صوت) وبعدها اختر الجودة.</p>

      <input type="url" id="url" placeholder="أدخل رابط YouTube" required/>

      <div class="grid">
        <button class="secondary" onclick="loadInfo()">📋 جلب المعلومات + الجودات</button>
        <button onclick="quickBest()">⭐ تحميل أفضل جودة مباشرة</button>
      </div>

      <div class="tabs">
        <div id="tabVideo" class="tab active" onclick="switchMode('video')">🎬 فيديو</div>
        <div id="tabAudio" class="tab" onclick="switchMode('audio')">🎵 صوت</div>
      </div>

      <div class="box" id="videoBox">
        <div class="small">اختر جودة الفيديو (وسيتم تحميله حسب الخيار):</div>
        <select id="videoSelect"></select>
        <button onclick="downloadFrom('video')">⬇️ تحميل فيديو</button>
      </div>

      <div class="box" id="audioBox" style="display:none;">
        <div class="small">اختر جودة الصوت (ويمكن اختيار MP3):</div>
        <select id="audioSelect"></select>
        <button onclick="downloadFrom('audio')">⬇️ تحميل صوت</button>
      </div>

      <div class="msg" id="message">جاهز ✅</div>

      <footer>
        Instagram: <a href="https://instagram.com/abdo.ofc.01" target="_blank">@abdo.ofc.01</a>
      </footer>
    </div>
  </div>

<script>
let MODE = 'video';

function setMsg(t){ document.getElementById('message').innerHTML = t; }

function switchMode(m){
  MODE = m;
  document.getElementById('tabVideo').classList.toggle('active', m==='video');
  document.getElementById('tabAudio').classList.toggle('active', m==='audio');
  document.getElementById('videoBox').style.display = (m==='video') ? 'block' : 'none';
  document.getElementById('audioBox').style.display = (m==='audio') ? 'block' : 'none';
}

function loadInfo(){
  const url = document.getElementById('url').value.trim();
  if(!url){ setMsg("❌ ضع الرابط أولاً"); return; }
  setMsg("⏳ جاري جلب الجودات...");

  fetch('/info', {
    method:'POST',
    headers:{'Content-Type':'application/x-www-form-urlencoded'},
    body:'url=' + encodeURIComponent(url)
  })
  .then(r => r.json())
  .then(data => {
    if(!data.success){ setMsg("❌ خطأ: " + data.error); return; }

    const vSel = document.getElementById('videoSelect');
    const aSel = document.getElementById('audioSelect');
    vSel.innerHTML = '';
    aSel.innerHTML = '';

    // فيديو
    data.videos.forEach(f => {
      const opt = document.createElement('option');
      opt.value = f.format_id;
      const size = f.filesize ? ` • ${Math.round(f.filesize/1048576)} MB` : '';
      opt.textContent = f.note + size;
      vSel.appendChild(opt);
    });

    // صوت
    data.audios.forEach(f => {
      const opt = document.createElement('option');
      opt.value = f.format_id;
      const size = f.filesize ? ` • ${Math.round(f.filesize/1048576)} MB` : '';
      opt.textContent = f.note + size;
      aSel.appendChild(opt);
    });

    setMsg(`📹 "${data.title}" ✅ (تم تحميل الجودات)`);
  })
  .catch(e => setMsg("❌ خطأ: " + e));
}

function quickBest(){
  const url = document.getElementById('url').value.trim();
  if(!url){ setMsg("❌ ضع الرابط أولاً"); return; }
  doDownload(url, 'best');
}

function downloadFrom(kind){
  const url = document.getElementById('url').value.trim();
  if(!url){ setMsg("❌ ضع الرابط أولاً"); return; }
  const choice = (kind==='video')
    ? document.getElementById('videoSelect').value
    : document.getElementById('audioSelect').value;
  if(!choice){ setMsg("❌ اختر الجودة"); return; }
  doDownload(url, choice);
}

function doDownload(url, choice){
  setMsg("⏳ جاري التحميل... انتظر");
  fetch('/download', {
    method:'POST',
    headers:{'Content-Type':'application/x-www-form-urlencoded'},
    body:'url=' + encodeURIComponent(url) + '&format=' + encodeURIComponent(choice)
  })
  .then(r => r.json())
  .then(data => {
    if(data.success){
      setMsg(`✅ تم التحميل! <a href="/get_file/${encodeURIComponent(data.filename)}" target="_blank">اضغط هنا للتنزيل</a>`);
    } else {
      setMsg("❌ خطأ: " + data.error);
    }
  })
  .catch(e => setMsg("❌ خطأ: " + e));
}
</script>
</body>
</html>
"""

@app.route("/info", methods=["POST"])
def info():
    url = (request.form.get("url") or "").strip()
    if not url:
        return jsonify({"success": False, "error": "الرابط فارغ"})
    try:
        info = probe_info(url)
        title = info.get("title", "video")
        videos = build_video_options(info)
        audios = build_audio_options(info)
        return jsonify({"success": True, "title": title, "videos": videos, "audios": audios})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route("/download", methods=["POST"])
def download():
    url = (request.form.get("url") or "").strip()
    choice = (request.form.get("format") or "best").strip()
    if not url:
        return jsonify({"success": False, "error": "الرابط فارغ"})

    try:
        ydl_opts = ydl_opts_for_choice(choice)

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)

            # بعد التحويل لـ mp3 نبحث عن أحدث ملف نزل في downloads
            # (حل عملي لتفادي اختلاف الامتداد)
            latest = max(DOWNLOAD_FOLDER.glob("*"), key=lambda p: p.stat().st_mtime, default=None)
            if latest and latest.is_file():
                filename = latest.name
            else:
                prepared = ydl.prepare_filename(info)
                filename = os.path.basename(prepared)

        return jsonify({"success": True, "filename": filename})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route("/get_file/<path:filename>")
def get_file(filename):
    # دعم أسماء عربية + منع path traversal
    if not safe_inside_downloads(filename):
        abort(404)
    return send_from_directory(str(DOWNLOAD_FOLDER), filename, as_attachment=True)

if __name__ == "__main__":
    # تشغيل على أي منصة:
    # افتراضيًا: محلي فقط 127.0.0.1
    # لو تريد فتحه من أي جهاز على نفس الشبكة: HOST=0.0.0.0
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    app.run(host=host, port=port, debug=False)