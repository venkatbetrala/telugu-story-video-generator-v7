import os, re, time, uuid, shutil, subprocess, threading, html
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory
from PIL import ImageFont
import imageio_ffmpeg

BASE = Path(__file__).resolve().parent
UPLOADS = BASE / 'uploads'
OUTPUTS = BASE / 'outputs'
WORK = BASE / 'work'
FONT_DIR = BASE / 'static' / 'fonts'
FONT = FONT_DIR / 'NotoSansTelugu-Bold.ttf'
for d in (UPLOADS, OUTPUTS, WORK, FONT_DIR):
    d.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
JOBS = {}
LOCK = threading.Lock()


def ffmpeg_exe():
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    if not os.path.exists(exe):
        raise FileNotFoundError('Bundled FFmpeg executable was not found.')
    return exe


def setjob(jid, **kw):
    with LOCK:
        JOBS.setdefault(jid, {}).update(kw)


def ass_color(hex_color):
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', hex_color or ''):
        hex_color = '#FFFFFF'
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return f'&H00{b:02X}{g:02X}{r:02X}'


def ass_time(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f'{h}:{m:02d}:{s:05.2f}'


def escape_ass_text(s):
    # Prevent user text from becoming ASS override tags.
    return s.replace('\\', r'\\').replace('{', r'\\{').replace('}', r'\\}')


def make_ass(lines, W, H, font_size, line_height, duration, color, out_ass):
    # One moving event per line gives exact, fixed line spacing and avoids
    # FFmpeg drawtext's Telugu shaping/line-spacing inconsistencies.
    total_h = max(line_height, len(lines) * line_height)
    start_y = H
    end_base = -total_h
    primary = ass_color(color)
    # The bundled font's internal family name is Noto Sans Telugu Black.
    header = f'''[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nScaledBorderAndShadow: yes\nWrapStyle: 2\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Story,Noto Sans Telugu Black,{font_size},{primary},{primary},&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,2,8,0,0,0,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    rows = []
    for i, line in enumerate(lines):
        if not line:
            continue
        y1 = start_y + i * line_height
        y2 = end_base + i * line_height
        rows.append(
            f'Dialogue: 0,0:00:00.00,{ass_time(duration)},Story,,0,0,0,,'
            f'{{\\move({W//2},{y1},{W//2},{y2},0,{int(duration*1000)})}}'
            f'{escape_ass_text(line)}'
        )
    out_ass.write_text(header + '\n'.join(rows) + '\n', encoding='utf-8')
    return total_h


def prepare_background(src, W, H, out_path):
    if src:
        return str(src)
    # No background image: use a clean black background in FFmpeg.
    return None


def generate_video(story, ratio, speed, render_fontsize, line_height, wrapped_lines,
                   text_color, bg_path, out_path, jid):
    W, H = (1080, 1920) if ratio == '9:16' else (1920, 1080)
    speed = float(speed)
    render_fontsize = int(render_fontsize)
    line_height = int(line_height)
    lines = [str(x) for x in wrapped_lines]
    if not lines:
        lines = ['']

    setjob(jid, progress=3, stage='Preparing Telugu text')
    total_h = max(line_height, len(lines) * line_height)
    duration = max(2.0, (H + total_h) / speed)

    jobdir = WORK / jid
    jobdir.mkdir(exist_ok=True)
    ass_file = jobdir / 'story.ass'
    make_ass(lines, W, H, render_fontsize, line_height, duration, text_color, ass_file)

    setjob(jid, progress=8, stage='Preparing background', duration=duration)
    ff = ffmpeg_exe()
    ass_path = str(ass_file).replace('\\', '/').replace(':', r'\\:')
    font_dir = str(FONT_DIR).replace('\\', '/').replace(':', r'\\:')

    if bg_path:
        bg_input = str(bg_path)
        # Cover crop to exact target ratio.
        vf = (
            f"scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},"
            f"subtitles='{ass_path}':fontsdir='{font_dir}'"
        )
        cmd = [ff, '-y', '-loglevel', 'error', '-loop', '1', '-i', bg_input,
               '-vf', vf, '-t', f'{duration:.3f}', '-r', '60',
               '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
               '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
               '-progress', 'pipe:1', '-nostats', str(out_path)]
    else:
        vf = f"subtitles='{ass_path}':fontsdir='{font_dir}'"
        cmd = [ff, '-y', '-loglevel', 'error', '-f', 'lavfi',
               '-i', f'color=c=black:s={W}x{H}:r=60', '-vf', vf,
               '-t', f'{duration:.3f}', '-c:v', 'libx264', '-preset', 'veryfast',
               '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
               '-progress', 'pipe:1', '-nostats', str(out_path)]

    setjob(jid, progress=10, stage='Rendering MP4')
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, bufsize=1)
    err = []

    def readerr():
        for line in p.stderr:
            err.append(line)

    threading.Thread(target=readerr, daemon=True).start()
    for line in p.stdout:
        line = line.strip()
        if line.startswith('out_time_ms='):
            try:
                out_ms = int(line.split('=', 1)[1])
                pct = 10 + min(88, (min(duration, out_ms / 1_000_000) / duration) * 88)
                setjob(jid, progress=round(pct, 1), stage='Rendering MP4')
            except ValueError:
                pass
        elif line == 'progress=end':
            setjob(jid, progress=99, stage='Finalizing MP4')
    rc = p.wait()
    if rc != 0:
        raise RuntimeError(''.join(err)[-4000:] or 'FFmpeg rendering failed.')
    setjob(jid, progress=100, stage='Completed')
    shutil.rmtree(jobdir, ignore_errors=True)
    return duration


def worker(jid, story, ratio, speed, render_fontsize, line_height, lines, color, bg_path, out_path):
    try:
        dur = generate_video(story, ratio, speed, render_fontsize, line_height,
                             lines, color, bg_path, out_path, jid)
        if bg_path:
            try:
                Path(bg_path).unlink()
            except Exception:
                pass
        setjob(jid, status='done', progress=100, filename=out_path.name,
               duration=round(dur, 2),
               resolution='1080x1920' if ratio == '9:16' else '1920x1080',
               fps=60, format='MP4', stage='Completed')
    except Exception as e:
        if bg_path:
            try:
                Path(bg_path).unlink()
            except Exception:
                pass
        setjob(jid, status='error', progress=0,
               error=f'{type(e).__name__}: {e}', stage='Failed')


@app.get('/')
def index():
    return render_template('index.html')


@app.post('/generate')
def generate():
    try:
        story = request.form.get('story', '').strip()
        if not story:
            return jsonify(error='Please enter Telugu story text.'), 400
        if len(story) > 50000:
            return jsonify(error='Maximum 50,000 characters allowed.'), 400

        ratio = request.form.get('ratio', '9:16')
        if ratio not in ('9:16', '16:9'):
            ratio = '9:16'
        speed = max(20, min(120, int(float(request.form.get('speed', 53)))))
        render_fontsize = max(30, min(400, int(float(request.form.get('render_fontsize', 80)))))
        line_height = max(40, min(600, int(float(request.form.get('line_height', 123)))))
        color = request.form.get('color', '#FFFFFF')

        try:
            lines = request.form.get('wrapped_lines', '').split('\n')
        except Exception:
            lines = []
        if not lines or not any(lines):
            lines = [story]

        bg = request.files.get('background')
        bg_path = None
        if bg and bg.filename:
            ext = Path(bg.filename).suffix.lower()
            if ext not in ('.jpg', '.jpeg', '.png', '.webp'):
                return jsonify(error='Background must be JPG, PNG or WEBP.'), 400
            bg_path = UPLOADS / f'{uuid.uuid4().hex}{ext}'
            bg.save(bg_path)

        jid = uuid.uuid4().hex
        out_path = OUTPUTS / f'telugu_story_{jid}.mp4'
        with LOCK:
            JOBS[jid] = {'status': 'running', 'progress': 1, 'stage': 'Queued'}
        threading.Thread(target=worker,
                         args=(jid, story, ratio, speed, render_fontsize, line_height,
                               lines, color, bg_path, out_path), daemon=True).start()
        return jsonify(success=True, job_id=jid)
    except Exception as e:
        return jsonify(error=f'{type(e).__name__}: {e}'), 500


@app.get('/status/<job_id>')
def status(job_id):
    with LOCK:
        job = dict(JOBS.get(job_id, {}))
    if not job:
        return jsonify(error='Job not found'), 404
    return jsonify(job)


@app.get('/download/<path:name>')
def download(name):
    return send_from_directory(OUTPUTS, name, as_attachment=True, download_name=name)


@app.get('/video/<path:name>')
def video(name):
    return send_from_directory(OUTPUTS, name, mimetype='video/mp4')


def cleanup_old_files():
    cutoff = time.time() - 3 * 60 * 60
    for folder in (OUTPUTS, UPLOADS):
        for p in folder.iterdir():
            try:
                if p.is_file() and p.stat().st_mtime < cutoff:
                    p.unlink()
            except Exception:
                pass


if __name__ == '__main__':
    cleanup_old_files()
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', '10000')), debug=False)
