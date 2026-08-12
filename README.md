# Telugu Story Video Generator V7 — MP4 / 60 FPS / Telugu Fixed

## What is fixed
- Telugu glyph/ottu rendering uses the bundled Noto Telugu font through FFmpeg/libass instead of FFmpeg drawtext.
- Preview wrapping is calculated in the browser and the exact wrapped lines are sent to the MP4 renderer.
- Line spacing is controlled explicitly and stays consistent during scrolling.
- Output is MP4 (H.264), 60 FPS.
- YouTube Shorts: 1080x1920 (9:16).
- Normal YouTube: 1920x1080 (16:9).
- Play/Pause is one button.
- Scroll speed and font size have slider + manual number input.
- Text colors, background image and 50,000-character story input are included.
- Generation progress is shown from 0–100%.

## Local Windows run

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open:

`http://127.0.0.1:10000`

For another device on the same Wi-Fi, use the PC's LAN IP, for example:

`http://192.168.1.7:10000`

## GitHub update

Keep this folder structure exactly:

```text
final_project/
  app.py
  requirements.txt
  Dockerfile
  render.yaml
  templates/index.html
  static/fonts/NotoSansTelugu-Bold.ttf
```

Replace the old project's `app.py`, `templates/index.html`, `requirements.txt`, `Dockerfile`, `render.yaml`, and `static/fonts/NotoSansTelugu-Bold.ttf` with these files. Commit and push to GitHub.

## Render deployment

Create/connect a Render Web Service from the GitHub repository. The included Dockerfile installs the Python dependencies and starts Gunicorn on Render's `$PORT` (10000 by default). After GitHub push, Render can redeploy from the new commit.

No separate FFmpeg installation is required: `imageio-ffmpeg` supplies the FFmpeg executable used by the app.
