"""Record the offline sample. From the repository root run python scripts/record_demo.py."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import wave
from array import array
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from math import cos, sin, tau
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from PIL import ImageFont
from playwright.sync_api import Locator, Page, expect, sync_playwright

from capture_screenshots import SIZE, SampleApp, capture
from demo_sample import NOTE, ROOT, TARGET, seed_demo, workbook_card

Scene = dict[str, Any]
WORK = ROOT / "exports/demo_work"
MEDIA = ROOT / "docs/media"
STAGING = ROOT.parent / "_staging"
FPS = 30


def ffmpeg(*args: object, report: bool = False) -> str | None:
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel",
         "info" if report else "error", *map(str, args)],
        cwd=WORK, check=True, text=True, stderr=subprocess.PIPE if report else None,
    ).stderr


def duration(path: Path) -> float:
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", path,
    ]))


def narrate(voice: str) -> list[Scene]:
    """Fit one Piper clip per scene, adding frame-aligned pauses to the voice track."""
    scenes = json.loads((ROOT / "scripts/demo_narration.json").read_text())
    model = Path(voice)
    if not model.is_file():
        model = STAGING / "voices" / model.with_suffix(".onnx")
    piper = STAGING / "tts/bin/piper"
    # Piper writes one timestamped file per line. Load the model only once.
    with TemporaryDirectory(dir=WORK) as tmp:
        subprocess.run([
            piper if piper.exists() else "piper", "-m", model.resolve(),
            "-d", tmp, "--sentence-silence", "0.13",
        ], input="\n".join(s["narration"] for s in scenes), text=True, check=True)
        clips = sorted(Path(tmp).glob("*.wav"), key=lambda p: int(p.stem))
        seconds = sum(map(duration, clips))
        # Allow for different speaking rates while keeping the pauses natural.
        padding = .8 * len(scenes)
        tempo = 1 if 62 <= seconds + padding <= 88 else seconds / (76 - padding)
        with wave.open(str(WORK / "voice.wav"), "wb") as track:
            track.setparams((1, 2, 48000, 0, "NONE", ""))
            frame = 0
            for scene, clip in zip(scenes, clips, strict=True):
                if len(scene["caption"]) > 65:
                    raise ValueError(f"Caption too long in {scene['id']}")
                path = WORK / f"{scene['id']}.wav"
                ffmpeg("-i", clip, "-af", f"atempo={tempo}" if tempo != 1 else "anull",
                       "-ar", 48000, "-ac", 1, path)
                with wave.open(str(path)) as wav:
                    n = wav.getnframes()
                    frames = round((n / 48000 + .8) * FPS)
                    scene.update(start=frame / FPS, end=(frame + frames) / FPS,
                                 narration_seconds=n / 48000)
                    frame += frames
                    lead = 14400  # 300 ms
                    track.writeframes(bytes(lead * 2))
                    track.writeframes(wav.readframes(n))
                    track.writeframes(bytes((frames * (48000 // FPS) - lead - n) * 2))
    (WORK / "timeline.json").write_text(json.dumps(scenes, indent=2) + "\n")
    return scenes


def music() -> None:
    """One seamless loop. Overlap the last two seconds of each chord with the next."""
    rate = 24000
    chords = [(48, 55, 59, 64), (45, 52, 55, 60), (41, 48, 57, 64), (43, 50, 55, 59)]
    samples = array("h", [0]) * (20 * rate)
    for index, chord in enumerate(chords):
        notes = [tau * 440 * 2 ** ((key - 69) / 12) for key in chord]
        for i in range(7 * rate):
            t = i / rate
            ramp = min(t, 2, 7 - t) / 2
            envelope = (1 - cos(tau / 2 * ramp)) / 2
            sound = sum(sin(f * t) + .09 * sin(2 * f * t) for f in notes)
            samples[(index * 5 * rate + i) % len(samples)] += round(850 * envelope * sound)
    with wave.open(str(WORK / "pad.wav"), "wb") as pad:
        pad.setparams((1, 2, rate, 0, "NONE", ""))
        pad.writeframes(samples.tobytes())


LOUDNESS = "loudnorm=I=-16:TP=-2:LRA=9"


def measure(path: str) -> dict[str, str]:
    log = ffmpeg("-i", path, "-vn", "-af", LOUDNESS + ":print_format=json",
                 "-f", "null", "-", report=True)
    assert log is not None
    return json.loads(log[log.rindex("{"):log.rindex("}") + 1])


def mix_audio(total: float) -> dict[str, str]:
    """Duck the pad under the voice, normalise in two passes and check the AAC."""
    music()
    graph = (
        "[0:a]highpass=f=75,pan=stereo|c0=c0|c1=c0,asplit[voice][key];"
        f"[1:a]atrim=duration={total},lowpass=f=600,pan=stereo|c0=c0|c1=c0,"
        f"adelay=0|17,afade=in:d=2,afade=out:st={total-3}:d=3[pad];"
        "[pad][key]sidechaincompress=threshold=0.045:ratio=3:attack=40:release=650[bed];"
        "[voice][bed]amix=inputs=2:duration=first:normalize=0"
    )
    ffmpeg("-i", "voice.wav", "-stream_loop", -1, "-i", "pad.wav",
           "-filter_complex", graph, "-ar", 48000, "-c:a", "pcm_f32le", "mix.wav")
    levels = measure("mix.wav")
    params = ":".join(f"measured_{key}={levels['input_' + key.lower()]}"
                      for key in ("I", "TP", "LRA", "thresh"))
    ffmpeg("-i", "mix.wav", "-af",
           f"{LOUDNESS}:{params}:offset={levels['target_offset']}:linear=true",
           "-ar", 48000, "-ac", 2, "-c:a", "aac", "-b:a", "160k", "audio.m4a")
    return measure("audio.m4a")


@contextmanager
def serve() -> Iterator[str]:
    """Run Streamlit on loopback with a disposable copy of the sample."""
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    except PermissionError:
        raise SystemExit("Recording needs a local TCP port. This environment blocks loopback sockets.") from None
    url = f"http://127.0.0.1:{port}"
    with TemporaryDirectory(dir=WORK) as tmp, (WORK / "streamlit.log").open("w") as log:
        db = Path(tmp) / "pipeline.sqlite"
        seed_demo(db, date.today())
        process = subprocess.Popen([
            sys.executable, "-m", "streamlit", "run", "app/streamlit_app.py",
            "--server.port", str(port), "--server.address", "127.0.0.1",
            "--server.headless", "true", "--server.fileWatcherType", "none",
        ], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
           env={**os.environ, "DEAL_PIPELINE_DB": str(db)})
        try:
            for _ in range(120):
                if process.poll() is not None:
                    break
                try:
                    with urlopen(url + "/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except (URLError, TimeoutError):
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError(f"Streamlit startup timed out. See {log.name}")
            if process.poll() is not None:
                raise RuntimeError(f"Streamlit failed to start. See {log.name}")
            yield url
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


class Walkthrough(SampleApp):
    """Animate the pointer, clicks and scrolls while using real app controls."""

    def scroll(self, top: float) -> None:
        self.main.evaluate("""(el, top) => new Promise(resolve => {
            const from = el.scrollTop, start = performance.now();
            const to = Math.max(0, Math.min(top, el.scrollHeight - el.clientHeight));
            const ms = Math.min(1150, Math.abs(to - from) * 1.65);
            function tick(now) {
                const t = ms ? Math.min(1, Math.max(0, (now-start)/ms)) : 1;
                el.scrollTop = from + (to-from) * (1-Math.cos(Math.PI*t))/2;
                if (t < 1) requestAnimationFrame(tick);
                else resolve();
            }
            requestAnimationFrame(tick);
        })""", top)

    def __init__(self, page: Page) -> None:
        super().__init__(page)
        self.pointer = (330, 185)
        page.evaluate("""() => {
            const pointer = document.querySelector('#demo-pointer');
            document.addEventListener('mousemove', e => {
                pointer.style.transform = 'translate('+e.clientX+'px,'+e.clientY+'px)';
            }, true);
            document.addEventListener('mousedown', e => {
                const dot = document.createElement('div');
                dot.style.cssText = 'position:fixed;width:32px;height:32px;background:#00786e55;'
                    + 'border:2px solid #00786e;border-radius:50%;pointer-events:none;z-index:2147483644';
                dot.style.left = e.clientX-16+'px';
                dot.style.top = e.clientY-16+'px';
                document.body.append(dot);
                dot.animate([{transform:'scale(.5)'},{transform:'scale(1.5)',opacity:0}],
                            430).finished.then(() => dot.remove());
            }, true);
        }""")
        page.mouse.move(*self.pointer)
        page.wait_for_timeout(500)

    def move(self, x: float, y: float, ms: int = 650) -> None:
        x0, y0 = self.pointer
        start = time.monotonic()
        while True:
            t = min(1, (time.monotonic() - start) * 1000 / ms)
            k = (1 - cos(t * tau / 2)) / 2
            self.page.mouse.move(x0 + (x-x0)*k, y0 + (y-y0)*k)
            if t == 1:
                break
            self.page.wait_for_timeout(24)
        self.pointer = (x, y)

    def point(self, target: Locator, ms: int = 600, fraction: float = .5, dy: int = 0) -> None:
        target.wait_for(state="visible")
        box = target.bounding_box()
        self.move(box["x"] + box["width"] * fraction, box["y"] + box["height"]/2 + dy, ms)

    def click(self, target: Locator, ms: int = 500) -> None:
        self.point(target, ms)
        self.page.wait_for_timeout(160)
        target.click(delay=100)

    def card(self, name: str, html: str = "") -> None:
        self.page.evaluate("""([name, html]) => {
            const card = document.querySelector('#demo-card');
            card.querySelector('section').innerHTML = html;
            card.className = name;
            card.style.opacity = '1';
        }""", [name, html])

    def title(self) -> None:
        self.page.locator("#demo-sync").evaluate("el => el.remove()")

    def dashboard(self) -> None:
        self.page.locator("#demo-card").evaluate("el => el.style.opacity = '0'")
        self.page.wait_for_timeout(650)
        metrics = self.main.get_by_test_id("stMetricValue")
        expect(metrics).to_have_text(["30", "2", "8", "3"])
        charts = self.main.get_by_test_id("stPlotlyChart")
        self.point(charts.last, 1000, .53, -25)
        self.page.wait_for_timeout(800)
        self.point(metrics.first, 1050, .32)
        self.page.wait_for_timeout(1400)
        self.point(metrics.nth(1), 850, .27)

    def flags(self) -> None:
        self.point(self.main.get_by_test_id("stMetricValue").nth(2), 650, .32)
        self.frame(self.heading("Overdue actions"))
        tables = self.main.get_by_test_id("stDataFrame")
        self.point(tables.first, 700, .54, -65)
        self.page.wait_for_timeout(1200)
        self.point(tables.nth(1), 900, .37)
        self.page.wait_for_timeout(1300)
        self.point(self.sidebar.get_by_text("Stale after (days)", exact=True), 800)

    def filter_pipeline(self) -> None:
        super().filter_pipeline()
        self.point(self.main.get_by_test_id("stDataFrame").first, 700, .25, -18)

    def open_target(self) -> None:
        super().open_target()
        previous = self.main.get_by_text("Reviewed plant utilisation", exact=True)
        self.point(previous, 600, .3, 25)
        self.page.wait_for_timeout(950)
        self.tab("Contacts")
        self.point(self.tab_table(), 550, .29)

    def tab_table(self) -> Locator:
        return self.main.get_by_test_id("stTabs").locator('[data-testid="stDataFrame"]:visible')

    def move_target(self) -> None:
        self.tab("Stage history")
        stage = self.main.get_by_role("combobox", name="New stage")
        # The app preselects the next stage. Check it before submitting.
        expect(stage).to_have_value("Responded")
        self.point(stage, 550, .14)
        self.page.wait_for_timeout(1200)
        self.click(self.main.get_by_role("button", name="Move target"))
        self.main.get_by_text("Moved to Responded", exact=True).wait_for()
        self.settle()
        self.frame(self.heading(TARGET))
        self.tab("Stage history")
        self.point(self.tab_table(), 650, .59, -18)

    def log_note(self) -> None:
        self.tab("Activity")
        notes = self.main.get_by_role("textbox", name="Activity notes")
        self.click(notes)
        notes.press_sequentially(NOTE, delay=38)
        self.click(self.main.get_by_role("button", name="Log note"), 450)
        self.main.get_by_text("Note logged", exact=True).wait_for()
        self.settle()
        self.frame(self.heading(TARGET))
        self.tab("Activity")
        self.point(self.main.get_by_test_id("stText").filter(has_text=NOTE), 500, .35, 22)

    def weekly_report(self) -> None:
        self.navigate("Weekly report")
        changes = self.heading("Stage changes")
        self.point(changes, 650, .2, 65)
        self.page.wait_for_timeout(1100)
        self.frame(changes)
        self.point(self.heading("Upcoming actions"), 750, .5, 70)

    def download_excel(self) -> None:
        self.scroll(0)
        button = self.main.get_by_role("button", name="Excel workbook", exact=True)
        expect(button).to_be_in_viewport()
        with self.page.expect_download() as download:
            self.click(button, 700)
        path = WORK / "weekly_pipeline.xlsx"
        download.value.save_as(path)
        self.page.wait_for_timeout(500)
        self.card("workbook", workbook_card(path))
        self.page.wait_for_timeout(3500)

    def credits(self) -> None:
        self.card("credits")


def record(
    url: str, scenes: list[Scene], screenshots: bool = False
) -> tuple[int, list[float]]:
    with sync_playwright() as api:
        browser = api.chromium.launch()
        if screenshots:
            still_page = browser.new_page(viewport=SIZE, device_scale_factor=1)
            try:
                capture(still_page, url)
            finally:
                still_page.close()
        context = browser.new_context(
            viewport=SIZE, device_scale_factor=1, accept_downloads=True,
            record_video_dir=WORK, record_video_size=SIZE, record_video_fps=FPS,
        )
        # Cover the dashboard as soon as the parser creates the body, before
        # Streamlit paints. Keep the card in place throughout the cold start.
        overlay = (ROOT / "scripts/demo_overlay.html").read_text()
        context.add_init_script(script="""
            if (window === window.top) {
                const observer = new MutationObserver(() => {
                    if (!document.body) return;
                    observer.disconnect();
                    document.body.insertAdjacentHTML('beforeend', %s);
                });
                observer.observe(document, {childList: true, subtree: true});
            }
        """ % json.dumps(overlay))
        page = context.new_page()
        video = page.video
        try:
            page.goto(url, wait_until="domcontentloaded")
            tour = Walkthrough(page)
            # Record actual boundaries too. A long rerun can borrow time within
            # its own shot without pushing all subsequent actions out of sync.
            start = time.monotonic()
            boundaries = [0.]
            for scene in scenes:
                print(f"Recording {scene['id']}", flush=True)
                getattr(tour, scene["action"])()
                budget = scene["end"] - scene["start"]
                remaining = start + boundaries[-1] + budget - time.monotonic()
                page.wait_for_timeout(max(250, remaining * 1000))
                boundaries.append(time.monotonic() - start)
            # Keep a still tail past Playwright's minimum final frame hold.
            page.wait_for_timeout(1250)
        finally:
            context.close()
            browser.close()
        path = video.path()
    path = path.replace(WORK / "capture.webm")
    return first_title_frame(path), boundaries


def first_title_frame(path: Path) -> int:
    """Find the first clean frame after the grey corner marker disappears."""
    # Decode the actual recording at its native frame rate. Browser startup,
    # static-frame holds and encoder shutdown don't share the action clock.
    pixels = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-vf",
        "crop=32:32:8:8,scale=1:1,format=gray", "-fps_mode", "passthrough",
        "-f", "rawvideo", "-",
    ])
    marked = 0
    for frame, level in enumerate(pixels):
        if marked >= 3 and level > 200:
            return frame
        marked = marked + 1 if 70 <= level <= 90 else 0
    raise RuntimeError("Opening card timing marker missing from capture")


def ass_time(seconds: float) -> str:
    minutes, ticks = divmod(round(seconds * 100), 6000)
    return f"0:{minutes:02}:{ticks//100:02}.{ticks%100:02}"


def captions(scenes: list[Scene]) -> None:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1600
PlayResY: 1000
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,DejaVu Sans,42,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    # libass scales DejaVu Sans to its line height (42 units ≈ 36 px em).
    font = ImageFont.truetype("DejaVuSans.ttf", 36)
    with (WORK / "captions.ass").open("w", encoding="utf-8") as file:
        file.write(header)
        for scene in scenes:
            text = scene["caption"]
            if not text:
                continue
            start, end = ass_time(scene["start"] + .12), ass_time(scene["end"] - .1)
            event = f"{start},{end},Default,,0,0,0,,"
            # Two layers keep the capsule translucent and the lettering opaque.
            w = round(font.getlength(text)) + 84
            if w > SIZE["width"] - 40:
                raise ValueError(f"Caption exceeds frame width in {scene['id']}")
            shape = (f"m 34 0 l {w-34} 0 b {w+11} 0 {w+11} 68 {w-34} 68 "
                     "l 34 68 b -11 68 -11 0 34 0")
            file.write(rf"Dialogue: 0,{event}{{\an7\pos({800-w//2},891)\fad(160,160)"
                       rf"\1c&H462D10&\1a&H18&\p1}}{shape}" + "\n")
            file.write(rf"Dialogue: 1,{event}{{\pos(800,925)\fad(160,160)}}{text}" + "\n")


def render(scenes: list[Scene], first_frame: int, boundaries: list[float]) -> Path:
    captions(scenes)
    # Compress only overruns, linearly within each affected scene.
    pts = "PTS-STARTPTS"
    for scene, a, b in zip(scenes, boundaries[:-1], boundaries[1:], strict=True):
        extra = b - a - (scene["end"] - scene["start"])
        if abs(extra) > .001:
            pts += f"-({extra:.6f}/TB)*clip((T-STARTT-{a:.6f})/{b-a:.6f},0,1)"
    total = scenes[-1]["end"]
    filters = (f"trim=start_frame={first_frame},setpts='{pts}',fps={FPS},tpad=stop_mode=clone:stop_duration=1,"
               f"ass=captions.ass,fade=out:st={total-.45}:d=0.45")
    path = WORK / "demo.mp4"
    for crf in (23, 26, 29, 32):
        ffmpeg("-i", "capture.webm", "-i", "audio.m4a",
               "-vf", filters, "-t", total, "-c:v", "libx264", "-crf", crf,
               "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", path)
        if path.stat().st_size < 10_000_000:
            return path
    raise RuntimeError("MP4 exceeds 10 MB")


def preview(movie: Path, scenes: list[Scene]) -> Path:
    # Take four seconds apiece, keeping transitions between captions out of the loop.
    timeline = {s["id"]: s for s in scenes}
    inputs = []
    for key in ("dashboard", "note", "export"):
        scene = timeline[key]
        start = scene["end"] - 4.35 if key == "export" else scene["start"] + 1.2
        inputs.extend(["-ss", start, "-t", 4, "-i", movie])
    path = WORK / "demo-preview.gif"
    for width, colours in [(800, 256), (800, 128), (760, 96)]:
        graph = (
            "[0:v][1:v][2:v]concat=n=3:v=1:a=0,fps=10,"
            f"scale={width}:-1:flags=lanczos,split[p][v];"
            f"[p]palettegen=max_colors={colours}:stats_mode=diff[map];"
            "[v][map]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
        )
        ffmpeg(*inputs, "-filter_complex", graph, "-an", "-loop", 0, path)
        if path.stat().st_size < 8_000_000:
            return path
    raise RuntimeError("Preview exceeds 8 MB")


def check_stills(movie: Path, scenes: list[Scene]) -> None:
    """Sample the encoded movie, including frame zero and the downloaded workbook."""
    folder = WORK / "stills"
    folder.mkdir(exist_ok=True)
    times = {s["id"]: s for s in scenes}
    for i, key in enumerate(("intro", "dashboard", "detail", "note", "export", "outro"), 1):
        scene = times[key]
        at = scene["end"] - 1.5
        if key == "intro":
            at = 0
        elif key in ("detail", "note"):
            at = scene["end"] - .65
        ffmpeg("-ss", at, "-i", movie, "-frames:v", 1, folder / f"{i:02}-{key}.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voice", default="en_GB-alba-medium",
                        help="Piper model name in ../_staging/voices or a local .onnx path")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--screenshots", action="store_true",
                        help="Also save the four screenshots from the fresh sample before recording")
    mode.add_argument("--audio-only", action="store_true",
                        help="Preview the narration, captions and mix without starting a browser")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    scenes = narrate(args.voice)
    total = scenes[-1]["end"]
    if not 60 <= total <= 90:
        raise RuntimeError(f"Narration outside the 60–90 second window ({total:.1f}s)")
    for scene in scenes:
        print(f"{scene['start']:5.2f} – {scene['end']:5.2f}s  {scene['id']}  "
              f"{scene['narration']}", flush=True)
    print(f"Expected duration {total:.2f}s", flush=True)
    levels = mix_audio(total)
    print(f"AAC mix {levels['input_i']} LUFS, {levels['input_tp']} dBTP", flush=True)
    if abs(float(levels["input_i"]) + 16) > 1 or float(levels["input_tp"]) > -1.5:
        raise RuntimeError("Encoded audio outside the target loudness range")
    if args.audio_only:
        captions(scenes)
        print(WORK / "audio.m4a")
        return
    with serve() as url:
        first_frame, boundaries = record(url, scenes, args.screenshots)
    movie = render(scenes, first_frame, boundaries)
    check_stills(movie, scenes)
    gif = preview(movie, scenes)
    MEDIA.mkdir(parents=True, exist_ok=True)
    for path in (movie, gif):
        shutil.copyfile(path, MEDIA / path.name)
        print(f"docs/media/{path.name}  {duration(path):.2f}s  {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
