"""
VidyaChitra AI (विद्याचित्र — "Knowledge in Motion")
Educational vector-video generator for rural classrooms.

Prompt -> best free LLM (via freellm.py router) -> Remotion TSX scene -> 720p MP4.

Developed by K M Ramyasri, TGT — Suthukeny High School.
"""

import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import streamlit as st
from freellm import GATEWAYS, AllModelsFailed, FreeLLM, all_gateways, normalize_row

APP_DIR = Path(__file__).parent.resolve()
JOBS_DIR = APP_DIR / "jobs"          # per-request Remotion projects (inside APP_DIR so node_modules resolves)
TEMPLATE_SRC = APP_DIR / "src"
RENDER_TIMEOUT_SEC = 300
MAX_REPAIR_ATTEMPTS = 2
JOB_MAX_AGE_SEC = 60 * 60            # clean job folders older than 1 hour

# --- PAGE CONFIGURATION ---
st.set_page_config(
    page_title="VidyaChitra AI | Educational Video Generator",
    page_icon="🎬",
    layout="wide",
)

st.markdown(
    """
    <style>
    .main-banner {
        background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
        padding: 1.6rem 2rem;
        border-radius: 12px;
        color: white;
        margin-bottom: 1.2rem;
        border-left: 6px solid #38bdf8;
    }
    .main-banner h1 { margin: 0; font-size: 2rem; color: #f8fafc; }
    .main-banner p { margin: 0.4rem 0 0 0; color: #cbd5e1; font-size: 1rem; }
    .credit-badge {
        display: inline-block;
        background: rgba(56, 189, 248, 0.2);
        border: 1px solid #38bdf8;
        color: #e0f2fe;
        padding: 0.25rem 0.75rem;
        border-radius: 20px;
        font-size: 0.85rem;
        margin-top: 0.6rem;
        font-weight: 600;
    }
    </style>
    <div class="main-banner">
        <h1>🎬 VidyaChitra AI — Rural Classroom Video Studio</h1>
        <p>विद्याचित्र · Knowledge in Motion — turn Science, Math &amp; Awareness concepts into lightweight animated lessons using React + Remotion</p>
        <div class="credit-badge">Developed by K M Ramyasri, TGT — Suthukeny High School</div>
    </div>
    """,
    unsafe_allow_html=True,
)


# --- CONFIG HELPERS ---
def get_setting(name: str, default: str) -> str:
    """Read from env vars first, then Streamlit secrets, then default."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        return str(st.secrets[name])
    except Exception:
        return default


def find_browser() -> str | None:
    custom = os.environ.get("REMOTION_BROWSER_EXECUTABLE")
    if custom and Path(custom).exists():
        return custom
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        path = shutil.which(name)
        if path:
            return path
    return None  # Remotion will download its own headless shell


# --- ENSURE NODE / REMOTION DEPENDENCIES ARE INSTALLED ---
@st.cache_resource(show_spinner=False)
def setup_remotion_environment() -> str:
    if shutil.which("npm") is None:
        raise RuntimeError("Node.js / npm not found. Install Node.js 18+ (see packages.txt).")
    if not (APP_DIR / "node_modules" / "@remotion" / "cli").exists():
        subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=APP_DIR, check=True)
    JOBS_DIR.mkdir(exist_ok=True)
    return "ok"


def cleanup_old_jobs() -> None:
    if not JOBS_DIR.exists():
        return
    now = time.time()
    for job in JOBS_DIR.iterdir():
        try:
            if job.is_dir() and now - job.stat().st_mtime > JOB_MAX_AGE_SEC:
                shutil.rmtree(job, ignore_errors=True)
        except OSError:
            pass


with st.spinner("Initializing Remotion rendering engine (first boot can take a few minutes)..."):
    try:
        setup_remotion_environment()
    except Exception as e:
        st.error(f"Could not set up Remotion: {e}")
        st.stop()
cleanup_old_jobs()


# --- FREE LLM ROUTER (freellm.py) ---
# Keys/settings from Streamlit secrets are copied into env vars, which is where freellm.py reads them.
ROUTER_ENV_VARS = [cfg["key_env"] for cfg in GATEWAYS.values()] + [
    "FREELLM_REGISTRY_URL", "FREELLM_REGISTRY_PATH", "FREELLM_STATE",
    "CUSTOM_LLM_BASE_URL", "CUSTOM_LLM_API_KEY", "CUSTOM_LLM_MODELS",
]
for _name in ROUTER_ENV_VARS:
    if not os.environ.get(_name):
        _val = get_setting(_name, "")
        if _val:
            os.environ[_name] = _val


class VidyaLLM(FreeLLM):
    """FreeLLM plus the models of an optional custom gateway (e.g. Free_Dynamic_LLM_Gateway).

    freellm.py's seed registry has no entries for the 'custom' gateway, so the model ids listed in
    CUSTOM_LLM_MODELS (comma-separated, e.g. "auto,qwen3-coder") are added here.
    """

    @property
    def registry(self) -> dict:
        reg = super().registry
        base = os.environ.get("CUSTOM_LLM_BASE_URL")
        model_ids = [m.strip() for m in os.environ.get("CUSTOM_LLM_MODELS", "auto").split(",") if m.strip()]
        if base and model_ids:
            cfg = all_gateways()["custom"]
            have = {m["uid"] for m in reg.get("models", [])}
            for mid in model_ids:
                row = normalize_row("custom", cfg, {"id": mid})
                if row and row["uid"] not in have:
                    row["categories"].append("coding")   # trust the admin's choice for this task
                    reg.setdefault("models", []).append(row)
            # A custom gateway like Free_Dynamic_LLM_Gateway proxies each model to a different provider,
            # so one model's daily limit must not block the others ("model" scope, not "gateway").
            reg.setdefault("gateways", {})["custom"] = {**cfg, "daily_scope": "model"}
        return reg


@st.cache_resource(show_spinner=False)
def get_router() -> VidyaLLM:
    # One shared router per server: its ledger of today's rate limits is shared by all teachers.
    return VidyaLLM(
        state_path=str(APP_DIR / ".freellm_state.json"),
        cache_path=str(APP_DIR / "freellm_registry_cache.json"),
        timeout=180.0,
        verbose=True,
    )


router = get_router()

TASK_MODES = {
    "Best coder (recommended)": dict(task="coding", prefer="quality"),
    "Strongest reasoning": dict(task="reasoning", prefer="quality"),
    "Fastest": dict(task="coding", prefer="speed"),
}

# --- SIDEBAR ---
with st.sidebar:
    st.header("🧠 Free AI Models")
    st.caption("Routed by `freellm.py` — picks the best free model and skips any that hit today's limit.")
    mode_label = st.selectbox("Model choice", list(TASK_MODES.keys()))
    min_size = st.select_slider(
        "Minimum model size",
        options=[0, 14, 30, 70, 100],
        value=0,
        format_func=lambda v: "Any" if v == 0 else f"{v}B+",
        help="Bigger models usually draw better scenes. Models with unknown size are skipped when this is set.",
    )
    route_filters = dict(TASK_MODES[mode_label])
    if min_size:
        route_filters["min_size_b"] = float(min_size)

    with st.expander("Gateway status today", expanded=False):
        try:
            status_rows = router.gateway_status()
            configured = {g: v for g, v in status_rows.items() if v["configured"]}
            if not configured:
                st.warning("No API keys found. Add at least one key (e.g. GROQ_API_KEY) in Secrets.")
            for g, v in configured.items():
                icon = "🔴" if v["rate_limit_exhausted_today"] == "yes" else "🟢"
                st.markdown(
                    f"{icon} **{g}** — {v['usable_now']}/{v['free_models']} models usable, "
                    f"{v['requests_today']} requests today"
                    + (f"  \n<small>{v['reason']}</small>" if v["reason"] else ""),
                    unsafe_allow_html=True,
                )
            top = router.candidates(**route_filters)[:3]
            if top:
                st.caption("Next picks: " + ", ".join(f"`{m['uid']}`" for m in top))
        except Exception as e:
            st.caption(f"Status unavailable: {e}")

    st.divider()
    st.subheader("🏫 Rural Classroom Presets")
    subject = st.selectbox(
        "Subject Category",
        ["General Science", "Mathematics", "Agriculture & Environment", "Health & Hygiene", "Social Awareness"],
    )
    language_note = st.selectbox(
        "Label Language Style",
        ["Simple English", "English + Tamil Terms", "English + Hindi Terms"],
    )
    class_level = st.selectbox("Class Level", ["Class 3–5", "Class 6–8", "Class 9–10"], index=1)
    st.info(
        "**Why Remotion for Rural Schools?**\n"
        "- Renders crisp 720p vector animations on cloud servers\n"
        "- Output MP4s are usually under 2 MB — easy to share via WhatsApp\n"
        "- Clean, diagram-style visuals built from code, not image generation"
    )


# --- PROMPT TEMPLATES ---
SAMPLE_PROMPTS = {
    "Select a sample lesson or type your own below...": "",
    "🌱 Photosynthesis in a Green Leaf": "Show sunlight rays hitting a green leaf, water rising from roots, CO2 entering, and oxygen bubbles rising with clear labels.",
    "☀️ Solar Panel powering a Village Home": "Show sun rays striking a rooftop solar panel, electrons flowing through wires to an inverter, and lighting up a bulb inside a rural house.",
    "💧 Rainwater Harvesting System": "Animate rain falling on a school roof, flowing through a gutter pipe into a sand-gravel filter tank, and recharging an underground well.",
    "📐 Pythagoras Theorem Visual Proof": "Draw a right-angled triangle with sides a=3, b=4, c=5, and animate squares growing on all three sides showing a² + b² = c².",
    "🌧️ The Water Cycle": "Show water evaporating from a pond under the sun, forming clouds, and falling as rain back onto fields, with labels Evaporation, Condensation, Precipitation.",
    "🧼 Handwashing Stops Germs": "Show germs on two hands, soap foam appearing, hands rubbing, germs disappearing under running water, with a 20-second timer.",
    "🤖 Impact of AI on Office Jobs": "Show a worker typing at a computer desk, a red 'AI Automation Active' alert appearing on screen, and the worker sadly walking out the exit door.",
}

SYSTEM_PROMPT = """
You are an expert Remotion (React + TypeScript) and educational SVG animator creating visual lessons for rural school students.
Given a lesson topic, output ONLY valid TypeScript React code for a component named `DynamicScene`.

STRICT RULES:
1. First lines must be:
   import React from 'react';
   import { AbsoluteFill, useCurrentFrame, interpolate, spring, useVideoConfig } from 'remotion';
   Import nothing else.
2. Export `export const DynamicScene: React.FC = () => { ... }`. No default export.
3. Render everything inside `<AbsoluteFill style={{ backgroundColor: '#0f172a', fontFamily: 'sans-serif' }}>` containing a single `<svg width="1280" height="720" viewBox="0 0 1280 720">`.
4. Use clean, colorful, well-proportioned SVG shapes (`<rect>`, `<circle>`, `<ellipse>`, `<path>`, `<line>`, `<polygon>`, `<g>`, `<text>`) with clear educational labels (fontSize >= 22) and a top title banner.
5. Animate movement, opacity, scale, or flow across 180 frames (6 seconds at 30fps) using
   `interpolate(frame, [a, b], [x, y], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })`.
   Input ranges passed to interpolate MUST be strictly increasing. Use `frame % N` for loops.
6. Never use external image URLs, CSS imports, fonts, hooks other than the imported ones, Math.random, or third-party libraries — 100% pure inline SVG.
7. Keep every element inside the 1280x720 canvas. Keep facts scientifically and mathematically accurate.
8. Output ONLY raw TypeScript code. Do NOT wrap in ``` fences or add explanations.
"""


# --- CODE HELPERS ---
def extract_code(text: str) -> str:
    """Pull TSX out of an LLM reply, tolerating fences and stray prose."""
    text = (text or "").strip()
    # Reasoning models (DeepSeek R1, Qwen3, Nemotron...) may prepend their thinking.
    text = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    fenced = re.findall(r"```(?:tsx|typescript|ts|jsx|javascript|js)?\s*\n(.*?)```", text, re.DOTALL)
    if fenced:
        text = max(fenced, key=len).strip()
    else:
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        start = text.find("import ")
        if start > 0:
            text = text[start:]
    return text.strip()


def validate_code(code: str) -> str | None:
    """Cheap static checks before spending time on a render. Returns an error message or None."""
    if not code:
        return "The model returned empty code."
    if "export const DynamicScene" not in code and "export function DynamicScene" not in code:
        return "Code must contain `export const DynamicScene: React.FC = () => { ... }`."
    if re.search(r"https?://", code):
        return "Code must not reference external URLs; use pure inline SVG."
    for mod in re.findall(r"from\s+['\"]([^'\"]+)['\"]", code):
        if mod not in ("react", "remotion"):
            return f"Import from '{mod}' is not allowed; only 'react' and 'remotion' are installed."
    return None


def summarize_render_error(raw: str) -> str:
    """Keep the most useful part of a Remotion/webpack error for the user and the LLM."""
    raw = re.sub(r"\x1b\[[0-9;]*m", "", raw or "")  # strip ANSI colors
    lines = [l for l in raw.splitlines() if l.strip() and not l.startswith(("Rendered ", "Stitched ", "Bundling"))]
    key = [l for l in lines if re.search(r"error|Error|ERROR|Unexpected|expected|not defined|Cannot", l)]
    picked = "\n".join((key[:12] or lines[-25:]))
    return picked[-2000:]


def call_llm_for_tsx(prompt_text: str, previous_code: str = "", error_feedback: str = "",
                     exclude: list | None = None) -> tuple[str, str]:
    """Ask the free-model router for scene code. Returns (code, 'gateway/model' that answered)."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if error_feedback:
        messages.append({"role": "user", "content": f"Topic: {prompt_text}"})
        messages.append({"role": "assistant", "content": previous_code or "(no code)"})
        messages.append(
            {
                "role": "user",
                "content": (
                    "Your previous TSX code failed Remotion compilation/rendering with this error:\n"
                    f"{error_feedback}\n\n"
                    "Fix the problem and return the COMPLETE corrected component as raw TSX code only."
                ),
            }
        )
    else:
        messages.append({"role": "user", "content": prompt_text})

    filters = dict(route_filters)
    if exclude:
        filters["exclude"] = exclude
    # Prompts here are small (< 10K tokens), so freellm's auto context filter is off: with it on, models
    # whose context size the gateway does not report (e.g. Cerebras) would be skipped needlessly.
    res = router.chat(messages, temperature=0.2, max_tokens=5000, auto_context=False, **filters)
    return extract_code(res.text), f"{res.gateway}/{res.model_id}"


# --- RENDERING (isolated per job, so concurrent users never overwrite each other) ---
def make_job_dir() -> Path:
    job = JOBS_DIR / uuid.uuid4().hex[:12]
    job.mkdir(parents=True)
    shutil.copy(TEMPLATE_SRC / "index.ts", job / "index.ts")
    shutil.copy(TEMPLATE_SRC / "Root.tsx", job / "Root.tsx")
    return job


def render_remotion_video(job: Path, tsx_code: str) -> tuple[bool, str, Path]:
    (job / "DynamicScene.tsx").write_text(tsx_code, encoding="utf-8")
    output_mp4 = job / "lesson.mp4"
    cmd = [
        "npx", "--no-install", "remotion", "render",
        str(job / "index.ts"), "EducationalScene", str(output_mp4),
        "--crf", "28", "--log", "error",
    ]
    browser = find_browser()
    if browser:
        cmd += ["--browser-executable", browser]
    try:
        result = subprocess.run(
            cmd, cwd=APP_DIR, capture_output=True, text=True, timeout=RENDER_TIMEOUT_SEC
        )
    except subprocess.TimeoutExpired:
        return False, f"Render timed out after {RENDER_TIMEOUT_SEC} seconds.", output_mp4
    if result.returncode == 0 and output_mp4.exists():
        return True, "", output_mp4
    return False, summarize_render_error((result.stderr or "") + "\n" + (result.stdout or "")), output_mp4


def generate_and_render(full_prompt: str, status, initial_code: str | None = None) -> dict:
    """Generate (or take) code, then render with up to MAX_REPAIR_ATTEMPTS LLM self-repairs.

    Repair 1 lets the router pick again (usually the same model, which sees its own error).
    Repair 2 excludes every model that already failed, so a fresh free model gets a turn.
    """
    use_llm = initial_code is None
    job = make_job_dir()
    models_used: list[str] = []
    if use_llm:
        status.write("🧠 Asking the best available free model for animation code...")
        code, model = call_llm_for_tsx(full_prompt)
        models_used.append(model)
        status.write(f"✓ Code written by `{model}`")
    else:
        code = initial_code

    attempts = 0
    while True:
        err = validate_code(code)
        if err is None:
            status.write("🎞️ Rendering 720p MP4 with Remotion (about 20–60 seconds)...")
            ok, err, out = render_remotion_video(job, code)
            if ok:
                return {"ok": True, "code": code, "video": out.read_bytes(),
                        "attempts": attempts, "models": models_used}
        if not use_llm or attempts >= MAX_REPAIR_ATTEMPTS:
            return {"ok": False, "code": code, "error": err, "attempts": attempts, "models": models_used}
        attempts += 1
        status.write(f"⚠️ Fixing a code problem via AI auto-repair (attempt {attempts}/{MAX_REPAIR_ATTEMPTS})...")
        exclude = models_used if attempts >= 2 else None
        try:
            code, model = call_llm_for_tsx(full_prompt, previous_code=code, error_feedback=err, exclude=exclude)
        except AllModelsFailed as e:
            return {"ok": False, "code": code, "error": f"{err}\n\nAuto-repair unavailable: {e}",
                    "attempts": attempts, "models": models_used}
        models_used.append(model)
        status.write(f"✓ Repair written by `{model}`")


def show_result(result: dict, topic: str) -> None:
    vid_col, code_col = st.columns([1.2, 1])
    with vid_col:
        st.subheader("🎥 Generated Lesson Video")
        st.video(result["video"])
        size_mb = len(result["video"]) / (1024 * 1024)
        made_by = " → ".join(result.get("models") or []) or "edited by hand"
        st.caption(f"File size: {size_mb:.2f} MB · 1280×720 · 6 seconds · Model: {made_by}")
        safe = re.sub(r"[^a-zA-Z0-9]+", "_", topic)[:40].strip("_") or "lesson"
        st.download_button(
            label="⬇️ Download MP4 for Classroom / WhatsApp",
            data=result["video"],
            file_name=f"vidyachitra_{safe}.mp4",
            mime="video/mp4",
            use_container_width=True,
        )
    with code_col:
        st.subheader("💻 Generated React + SVG Code")
        st.code(result["code"], language="typescript")


# --- SESSION STATE ---
st.session_state.setdefault("last_result", None)
st.session_state.setdefault("last_topic", "")
st.session_state.setdefault("history", [])

# --- MAIN WORKSPACE ---
tab_create, tab_edit, tab_history, tab_help = st.tabs(
    ["🚀 Create Lesson", "🛠️ Edit & Re-render Code", "🗂️ This Session's Videos", "❓ Help"]
)

with tab_create:
    selected_sample = st.selectbox("📚 Quick Classroom Examples:", list(SAMPLE_PROMPTS.keys()))
    user_topic = st.text_area(
        "✍️ Describe the Concept or Story to Animate:",
        value=SAMPLE_PROMPTS[selected_sample],
        height=110,
        placeholder="Example: Explain how water evaporates from a pond, forms clouds, and falls as rain...",
    )

    col1, _ = st.columns([1, 4])
    with col1:
        generate_btn = st.button("🚀 Generate Video", type="primary", use_container_width=True)

    if generate_btn:
        if not user_topic.strip():
            st.warning("Please enter a science, math, or story prompt first.")
        else:
            full_prompt = (
                f"Subject: {subject}. Audience: {class_level} students in a rural Indian school. "
                f"Label style: {language_note}. "
                f"Create an engaging 6-second educational animation explaining: {user_topic}"
            )
            status_box = st.status("Generating educational animation...", expanded=True)
            try:
                result = generate_and_render(full_prompt, status_box)
            except AllModelsFailed as e:
                status_box.update(label="❌ No free model available right now", state="error")
                st.error(
                    "Every free model is busy or has used today's limit, or no API keys are set.\n\n"
                    f"Details: {e}\n\n"
                    "Try again in a few minutes, pick 'Any' for minimum model size, or add another free "
                    "gateway key (Groq, Cerebras, Gemini...) in Secrets."
                )
                result = None
            except Exception as e:
                status_box.update(label="❌ Unexpected error", state="error")
                st.error(f"Something went wrong: {e}")
                result = None

            if result and result["ok"]:
                status_box.update(label="✅ Educational Video Ready!", state="complete", expanded=False)
                st.session_state.last_result = result
                st.session_state.last_topic = user_topic
                st.session_state.history.insert(0, {"topic": user_topic, **result})
                st.session_state.history = st.session_state.history[:5]
            elif result:
                status_box.update(label="❌ Render Failed", state="error")
                st.error(f"Remotion render error (after {result['attempts']} repair attempts):\n\n{result['error']}")
                st.info("Open the **Edit & Re-render Code** tab to fix the code by hand, or try again.")
                st.session_state.last_result = {"ok": False, "code": result["code"]}
                st.code(result["code"], language="typescript")

    last = st.session_state.last_result
    if last and last.get("ok"):
        show_result(last, st.session_state.last_topic)

with tab_edit:
    st.markdown("Adjust the generated code (labels, colours, timing) and render again — no LLM call needed.")
    starter = (st.session_state.last_result or {}).get("code") or (TEMPLATE_SRC / "DynamicScene.tsx").read_text()
    edited_code = st.text_area("DynamicScene.tsx", value=starter, height=420, key=f"editor_{hash(starter)}")
    if st.button("🎞️ Re-render Edited Code", type="primary"):
        status_box = st.status("Rendering edited code...", expanded=True)
        result = generate_and_render("", status_box, initial_code=edited_code)
        if result["ok"]:
            status_box.update(label="✅ Re-render complete", state="complete", expanded=False)
            topic = st.session_state.last_topic or "edited_lesson"
            st.session_state.history.insert(0, {"topic": f"{topic} (edited)", **result})
            st.session_state.history = st.session_state.history[:5]
            show_result(result, topic)
        else:
            status_box.update(label="❌ Render Failed", state="error")
            st.error(result["error"])

with tab_history:
    if not st.session_state.history:
        st.caption("Videos you generate in this session will appear here (last 5).")
    for i, item in enumerate(st.session_state.history):
        with st.expander(f"{i + 1}. {item['topic'][:90]}", expanded=(i == 0)):
            st.video(item["video"])
            st.download_button(
                "⬇️ Download MP4", data=item["video"], file_name=f"vidyachitra_lesson_{i + 1}.mp4",
                mime="video/mp4", key=f"dl_hist_{i}",
            )

with tab_help:
    st.markdown(
        """
**How to use**
1. Pick a sample lesson or describe your own topic in simple words.
2. Choose the subject, class level and label language in the sidebar.
3. Click **Generate Video**. The AI writes an SVG animation in code; Remotion renders it into an MP4.
4. Download the MP4 and share it on WhatsApp or play it on the classroom projector.

**Tips for good results**
- Describe 2–4 things that should move or appear, in order ("first…, then…, finally…").
- Give exact numbers for maths ("a=3, b=4, c=5").
- If a label is wrong, fix it in **Edit & Re-render Code** — no need to regenerate.

**Always check the video before class.** The animation is written by an AI model, so a teacher should
verify every label and fact before showing it to students.
"""
    )

# --- FOOTER ---
st.divider()
st.caption(
    "VidyaChitra AI • Open Educational Tool for Rural Schools | "
    "Developed by **K M Ramyasri, TGT, Suthukeny High School** | "
    "Powered by Remotion React & free AI models (freellm)"
)
