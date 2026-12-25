"""Toybox العربي — واجهة ويب موحّدة وآمنة فوق ComfyUI لنماذج FLUX.2 Klein 9B وMiniMax H3.

الأوضاع
  image   صور: محرك FLUX.2 Klein 9B (صورة جديدة / تغيير الملابس / بدون ملابس / وصف حر)
          أو محرك P-H3-Image (توليد وتعديل بمرجع متعدد حتى 8 صور)
  enhance تحسين صورة: رفع الدقة عبر 4x-UltraSharp مع خيار صقل التفاصيل وتثبيت الوجه
  video   فيديو MiniMax H3: مرجع (Ref2VA) / إطار أول وأخير / نص فقط / تمديد فيديو
  agent   وكيل الفيلم القصير: تخطيط وتوليد وربط عدة مقاطع آليًا

التشغيل المحلي:
  python3 server.py
ثم افتح http://127.0.0.1:8190
"""
import os

# تعطيل التتبع والقياسات عن بُعد قبل استيراد أي مكتبات فرعية
for _k, _v in {
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "DO_NOT_TRACK": "1",
    "DISABLE_TELEMETRY": "1",
    "SCARF_NO_ANALYTICS": "1",
    "GRADIO_ANALYTICS_ENABLED": "False",
    "ANONYMIZED_TELEMETRY": "False",
    "PYTORCH_NO_TELEMETRY": "1",
    "COMFYUI_DISABLE_TELEMETRY": "1",
}.items():
    os.environ.setdefault(_k, _v)

import base64
import copy
import hashlib
import hmac
import http.cookies
import io
import ipaddress
import json
import logging
import mimetypes
import random
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import av
from PIL import Image, ImageOps

LOG = logging.getLogger("toybox")
logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
TEMPLATE_PATH = ROOT / "WF.json"

DATA = Path(os.environ.get("H3TOYBOX_DATA") or ROOT)
LIBRARY = DATA / "library"
OUTPUTS = DATA / "outputs"
CONFIG_PATH = DATA / "config.json"
JOBS_PATH = DATA / "jobs.json"
FOLDERS_PATH = LIBRARY / "folders.json"
STATS_PATH = DATA / "stats.json"
SECRETS_PATH = Path(os.environ.get("H3TOYBOX_SECRETS") or DATA / "secrets.json")
TOKEN_FILE = Path(os.environ["H3TOYBOX_TOKEN_FILE"]) if os.environ.get("H3TOYBOX_TOKEN_FILE") else None
PORT = int(os.environ.get("H3TOYBOX_PORT", 8190))
FPS = 24

MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_UPLOAD_BYTES = 250 * 1024 * 1024
MAX_MODEL_BYTES = 30 * 1024 * 1024 * 1024  # 30 GiB ceiling for custom model downloads
AUTH_COOKIE_NAME = "h3toybox_session"
AUTH_MAX_FAILS = 10
AUTH_WINDOW_SECONDS = 60

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
AUDIO_EXT = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"}
ALLOWED_MODEL_EXT = {".safetensors", ".pth", ".pt", ".ckpt", ".gguf"}

MODEL_SUBDIRS = {
    "loras": "LoRA",
    "diffusion_models": "نماذج التوليد (Diffusion)",
    "upscale_models": "رفع الدقة (Upscaler)",
    "text_encoders": "مشفّرات النص (Text Encoder)",
    "vae": "VAE",
}

DEFAULT_COMFY_ROOT = Path(os.environ.get("COMFYUI_DIR") or "/content/ComfyUI")

FLUX_SIZES = {
    "نفس أبعاد الصورة": None,
    "عمودي قياسي": [832, 1216],
    "عمودي عالي": [1024, 1536],
    "مربع": [1024, 1024],
    "أفقي": [1536, 1024],
}
FLUX_MODES = ["سريع", "متوازن", "جودة عالية"]
FLUX_UPSCALES = ["بدون", "1.5× (سريع)", "2× (ذكي)", "4× (فائق)"]
ENHANCE_MODES = ["2× (تحسين ذكي)", "4× (تحسين فائق)", "1× (تحسين الحدة)"]

FLUX_DEFAULT_NEGATIVE = (
    "extra legs, three legs, extra arms, three arms, extra hands, extra fingers, missing fingers, "
    "fused fingers, deformed hands, deformed feet, mutated body, bad anatomy, bad proportions, "
    "duplicate limbs, duplicate face, crossed eyes, blurry, low quality, jpeg artifacts, "
    "watermark, text, plastic skin, overexposed, oversaturated, cartoon, 3d render"
)
FLUX_QUALITY_SUFFIX = (
    "single person, natural two arms and two legs, anatomically accurate body, "
    "sharp focus, natural skin texture, realistic lighting, candid photograph, "
    "anatomically correct proportions"
)

FLUX_POSES = [
    {"label": "جالسة على السرير", "value": "sitting on a bed"},
    {"label": "واقفة", "value": "standing"},
    {"label": "مستلقية على جنبها", "value": "lying on her side on a bed, two legs naturally bent together"},
    {"label": "جالسة على كنبة", "value": "sitting on a sofa"},
    {"label": "سيلفي قريبة", "value": "close-up selfie"},
    {"label": "مستلقية على ظهرها", "value": "lying on her back on a bed"},
]
FLUX_OUTFITS = [
    {"label": "ملابس بيت واسعة", "value": "loose home clothes"},
    {"label": "عباية سوداء وجينز وبلوزة", "value": "black abaya over jeans and a simple blouse"},
    {"label": "فستان أنيق", "value": "simple elegant dress"},
    {"label": "بيجامة مريحة", "value": "comfortable pajamas"},
]
FLUX_PLACES = [
    {"label": "شقتها", "value": "in her apartment"},
    {"label": "مقهى مختص", "value": "in a specialty coffee shop"},
    {"label": "الشاطئ", "value": "at the beach"},
    {"label": "البر وقت الغروب", "value": "in the desert at sunset"},
    {"label": "مركز تسوق", "value": "in a shopping mall"},
]

FLUX_KV_MODEL = "flux-2-klein-9b-kv-fp8.safetensors"
FLUX_FAST_MODEL = "flux-2-klein-9b-fp8.safetensors"
FLUX_BASE_MODEL = "flux-2-klein-base-9b-fp8.safetensors"
FLUX_CLIP_MODEL = "qwen_3_8b_fp8mixed.safetensors"
FLUX_VAE_MODEL = "flux2-vae.safetensors"
FLUX_REALISTIC_LORA = "Flux2 Klein 9B Realistic Detail LoRA.safetensors"
FLUX_NSFW_LORA = "Flux Klein - NSFW v2.safetensors"
FLUX_NSFW_LORA_DEFAULT_STR = 0.8
# كلمات تدل على لبس مكشوف/عري: عند وجودها في طلب تغيير الملابس تُفعَّل LoRA تلقائيًا
FLUX_REVEALING_KEYWORDS = (
    "بدون ملابس", "بدون لبس", "عارية", "عاريه", "عري", "مكشوف", "مكشوفة", "قصير", "قصيرة",
    "بستيان", "ستيان", "هاف", "بيكيني", "شفاف", "شفافة", "دانتيل", "ملابس داخلية",
    "ملابس نوم خفيفة", "فستان قصير", "تنورة قصيرة", "شورت قصير", "كروب", "مفتوح الصدر",
    "nude", "naked", "topless", "bare skin", "no clothes", "without clothes", "undress",
    "bikini", "bra", "underwear", "lingerie", "sheer", "transparent", "see-through",
    "revealing", "low-cut", "low cut", "cleavage", "mini dress", "mini skirt", "short dress",
    "short skirt", "short shorts", "crop top",
)
FLUX_NUDE_PHRASES = ("بدون ملابس", "بدون لبس", "عارية", "عاريه", "nude", "naked", "topless",
                     "no clothes", "without clothes", "undress")


def _flux_wants_nsfw_lora(text):
    t = str(text or "").lower()
    return any(k in t for k in FLUX_REVEALING_KEYWORDS)


def _flux_is_nude_request(text):
    t = str(text or "").lower()
    return any(k in t for k in FLUX_NUDE_PHRASES)
UPSCALE_MODEL_NAME = "4x-UltraSharp.pth"

DEFAULT_CONFIG = {
    "comfy_url": "http://127.0.0.1:8188",
    "comfy_input_dir": str(DEFAULT_COMFY_ROOT / "input"),
    "comfy_models_dir": str(DEFAULT_COMFY_ROOT / "models"),
    "comfy_output_dir": str(DEFAULT_COMFY_ROOT / "output"),
    "guides": {
        "ref": str(ROOT / "guides" / "VIDEO_PROMPT_WRITING_GUIDE_ref_en.md"),
        "base": str(ROOT / "guides" / "VIDEO_PROMPT_WRITING_GUIDE_base_en.md"),
    },
    "skills_dir": "/content/t8-enhancer/directional_skills",
    "rewriter": {
        "model": "minimax_h3_rewriter_ref2va_qwen3.5_9b_w4a8.safetensors",
        "thinking": False,
        "mtp": "auto",
        "max_length": 8192,
        "temperature": 0.7,
        "top_p": 0.8,
        "top_k": 20,
        "image_side": 768,
        "video_frames": 8,
        "provider": "local",
        "gemini": {"api_key": "", "model": "gemini-3.8-flash"},
        "openai": {"base_url": "", "api_key": "", "model": ""},
    },
    "steps": {"normal": [12, 6], "fast": [8, 4]},
    "loras": {
        "drama": ["53", "400", "404"],
        "action": ["342", "344", "343"],
    },
    "intensity_multipliers": {"low": 0.6, "mid": 1.0, "high": 1.3},
    "extend": {"context_length": "22", "audio_context_length": 24, "tail_seconds": 3.0},
    "free_after_rewrite": False,
    "agent": {
        "provider": "gemini",
        "base_url": "http://127.0.0.1:8080/v1",
        "model": "qwen36-35b-a3b",
        "gemini_model": "gemini-3.5-flash-lite",
        "temperature": 0.6,
        "max_seconds": 60,
    },
    "image": {
        "engine": "flux",
        "installed": True,
        "ph3_installed": False,
        "flux_installed": False,
        "ph3": {
            "unet": "Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors",
            "lora": "p-h3-image_lora_bf16.safetensors",
            "clip": "p-h3-image_text_encoder_int8_convrot.safetensors",
            "vae": "p-h3-image_vae_int8_convrot.safetensors",
            "sigmas": "1.0, 0.984753, 0.967905, 0.951688, 0.925372, 0.881923, 0.810083, 0.528718, 0.0",
            "spec": str(ROOT / "guides" / "p_h3_image_spec.txt"),
        },
        "unet": "qwen_image_2.1_int8_convrot.safetensors",
        "clip": "qwen3vl_8b_int8_convrot.safetensors",
        "vae": "qwen_image_2.1_vae_bf16.safetensors",
        "steps": 25,
        "cfg": 1.0,
        "spec_t2i": str(ROOT / "guides" / "qwen_image_2.1_t2i_spec.txt"),
        "spec_edit": str(ROOT / "guides" / "qwen_image_2.1_edit_spec.txt"),
    },
}

IMAGE_SIZES = {"1K": 1024, "1.3K": 1344, "1.6K": 1664, "2K": 2048, "2.7K": 2720}

N_COND, N_SAMPLER, N_SCHED, N_SHIFT, N_BRIDGE = "265", "397", "261", "333", "402"
N_VAE, N_AVAE, N_CLIP, N_LEN, N_SECONDS = "36", "37", "38", "250", "259"
N_DECODE, N_ADECODE = "253", "254"
PREVIEW_ONLY = ("401", "329", "364", "51", "252")
N_IMG_ENC, N_IMG_SAMPLER, N_IMG_SAVE = "ienc", "isamp", "isave"

SYSTEM_REF = (
    "You enhance prompts for reference-conditioned video and audio generation (Ref2VA). "
    "Infer reference roles from the user's prompt and supplied media. "
    "Preserve intent and explicit constraints while adding relevant visual and sound details. "
    "Follow the guide below and return only its six sections in order, "
    "with plain-text headers on separate lines and no Markdown fences.\n\n"
)
SYSTEM_BASE = (
    "You enhance prompts for video and audio generation ({task}). "
    "Preserve intent and explicit constraints while adding relevant visual and sound details. "
    "Follow the guide below. Return the alignment instruction line if the task has one, then only the three core "
    "sections integrated_multimodal_description, overall_soundscape and non_diegetic_music, "
    "with plain-text headers and no Markdown fences.\n\n"
)
LABEL = {"image": "Picture", "video": "Video", "audio": "Audio"}
MEDIA_NAME = {"image": "image", "video": "video", "audio": "audio"}

# دعم الإشارات العربية والإنجليزية (مع إبقاء التوافق الخلفي لرموز الإشارات السابقة)
MENTION_RE = re.compile(
    r"@(صورة|صور|فيديو|مقطع|صوت|圖片|图片|Image|影片|视频|Video|音訊|音频|Audio)\s?(\d+)",
    re.IGNORECASE,
)
MENTION_KIND = {
    "صورة": "image", "صور": "image", "image": "image",
    "فيديو": "video", "مقطع": "video", "video": "video",
    "صوت": "audio", "audio": "audio",
    "\u5716\u7247": "image", "\u56fe\u7247": "image",
    "\u5f71\u7247": "video", "\u89c6\u9891": "video",
    "\u97f3\u8a0a": "audio", "\u97f3\u9891": "audio",
}
ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:3": (4, 3), "3:4": (3, 4), "21:9": (21, 9)}
VISION = "<|vision_start|><|image_pad|><|vision_end|>"
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

SKILL_NAMES = {
    "wushu_combat": "قتال فنون قتالية",
    "high_density_combat": "مواجهات سريعة متتابعة",
    "continuous_combat": "لقطة قتال متصلة",
    "cinematic_gunfight": "مطاردة وإطلاق نار سينمائي",
    "ning_wenwu": "مزيج درامي وحركي",
    "drama_scene": "مشهد درامي وحوار",
    "situational_drama": "دراما موقف وبناء أحداث",
    "zhenzhen_pov": "إخراج منظور الشخص الأول",
}

METADATA_HOSTS = {"metadata.google.internal", "metadata.goog", "169.254.169.254", "fd00:ec2::254"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
API_KEYS = (("rewriter", "gemini"), ("rewriter", "openai"))

lock = threading.Lock()
REFRESH_LOCK = threading.Lock()
AGENT_LOCK = threading.Lock()
DOWNLOAD_LOCK = threading.Lock()
AUTH_LOCK = threading.Lock()
ENGINE_LOCK = threading.Lock()

AGENT_CANCEL = set()
_LAST_ENGINE = None
_TOKEN_CACHE = {"mtime": None, "value": ""}
_AUTH_FAILS = {}  # client_ip -> [timestamps]
_DOWNLOAD_STATE = {"running": False, "status": "idle", "message": "جاهز لتنزيل النماذج.", "file": "", "size_mb": 0.0, "error": ""}


# ---------------------------------------------------------------- helpers & security

def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return copy.deepcopy(default)


def save_json(path, data, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if mode is not None and os.name != "nt":
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
    tmp.replace(path)
    if mode is not None and os.name != "nt":
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def deep_merge(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def require_safe_id(val, label="المعرّف"):
    s = str(val or "")
    if not SAFE_ID_RE.match(s):
        raise ValueError(f"{label} غير صالح")
    return s


def safe_child(base, rel):
    rel_text = urllib.parse.unquote(str(rel or ""))
    if not rel_text or "\x00" in rel_text or "\\" in rel_text or rel_text.startswith("/"):
        raise ValueError("مسار غير صالح")
    parts = Path(rel_text).parts
    if any(p in ("..", "") for p in parts):
        raise ValueError("مسار غير صالح")
    base_res = base.resolve()
    target = (base_res / rel_text).resolve()
    if target == base_res or not target.is_relative_to(base_res):
        raise ValueError("مسار غير صالح")
    return target


def _is_forbidden_ip(ip_obj, *, block_private=False):
    if ip_obj.is_link_local or ip_obj == ipaddress.ip_address("169.254.169.254"):
        return True
    try:
        if ip_obj in ipaddress.ip_network("fd00:ec2::/64"):
            return True
    except ValueError:
        pass
    if block_private:
        if (ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local
                or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_unspecified):
            return True
    return False


def validate_http_url(url, *, loopback_only=False, https_only=False, block_private=False):
    raw = str(url or "").strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\x00")):
        raise ValueError("الرابط غير صالح")
    u = urllib.parse.urlparse(raw)
    allowed_schemes = ("https",) if https_only else ("http", "https")
    if u.scheme.lower() not in allowed_schemes:
        scheme_hint = "https://" if https_only else "http:// أو https://"
        raise ValueError(f"يُسمح فقط بروابط {scheme_hint}")
    host = (u.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("الرابط يفتقر إلى اسم المضيف")
    if host in METADATA_HOSTS:
        raise ValueError("رُفض الوصول إلى عنوان بيانات السحابة")
    if loopback_only and os.environ.get("H3TOYBOX_ALLOW_REMOTE_COMFY") != "1":
        if host not in LOOPBACK_HOSTS:
            raise ValueError("يُسمح فقط بعنوان ComfyUI محلي (127.0.0.1 أو localhost)")
        return raw

    # check literal IP first
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_forbidden_ip(ip_obj, block_private=block_private):
            raise ValueError("رُفض الوصول إلى عنوان شبكة محظور")
        return raw

    if block_private:
        if host in LOOPBACK_HOSTS or host.endswith(".local"):
            raise ValueError("رُفض الوصول إلى مضيف محلي أو داخلي")
        try:
            infos = socket.getaddrinfo(host, u.port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except socket.gaierror as e:
            raise ValueError(f"تعذّر تحليل اسم المضيف: {e}")
        for info in infos:
            addr = info[4][0].split("%", 1)[0]
            try:
                resolved_ip = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if _is_forbidden_ip(resolved_ip, block_private=True):
                raise ValueError("رُفض الوصول إلى عنوان IP خاص أو محظور")
    return raw


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """يتحقق من كل إعادة توجيه لمنع التحويل إلى بروتوكولات أو شبكات داخلية محظورة."""

    def __init__(self, *, https_only=True, block_private=True):
        self.https_only = https_only
        self.block_private = block_private

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        abs_url = urllib.parse.urljoin(req.full_url, newurl)
        validate_http_url(abs_url, https_only=self.https_only, block_private=self.block_private)
        new_req = super().redirect_request(req, fp, code, msg, headers, abs_url)
        if new_req is not None:
            old_host = (urllib.parse.urlparse(req.full_url).hostname or "").lower()
            new_host = (urllib.parse.urlparse(abs_url).hostname or "").lower()
            if old_host != new_host:
                new_req.remove_header("Authorization")
        return new_req


def active_access_token():
    env_tok = os.environ.get("H3TOYBOX_ACCESS_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if TOKEN_FILE and TOKEN_FILE.is_file():
        try:
            mtime = TOKEN_FILE.stat().st_mtime
            if _TOKEN_CACHE["mtime"] != mtime:
                _TOKEN_CACHE["value"] = TOKEN_FILE.read_text(encoding="utf-8").strip()
                _TOKEN_CACHE["mtime"] = mtime
            return _TOKEN_CACHE["value"]
        except OSError:
            return ""
    return ""


def _session_digest(token):
    return hmac.new(token.encode("utf-8"), b"h3toybox-session-v1", hashlib.sha256).hexdigest()


def is_authenticated(handler):
    token = active_access_token()
    if not token:
        return True
    expected = _session_digest(token)
    header_tok = (handler.headers.get("X-Access-Token") or "").strip()
    if header_tok and hmac.compare_digest(header_tok, token):
        return True
    cookie_header = handler.headers.get("Cookie") or ""
    if cookie_header:
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(cookie_header)
            morsel = jar.get(AUTH_COOKIE_NAME)
            if morsel and hmac.compare_digest(morsel.value, expected):
                return True
        except http.cookies.CookieError:
            pass
    return False


def _is_https_request(handler):
    if (handler.headers.get("X-Forwarded-Proto") or "").lower().startswith("https"):
        return True
    cf_visitor = handler.headers.get("Cf-Visitor") or ""
    return '"https"' in cf_visitor.lower()


def _auth_rate_limited(client_ip):
    now = time.time()
    with AUTH_LOCK:
        hits = [t for t in _AUTH_FAILS.get(client_ip, []) if now - t < AUTH_WINDOW_SECONDS]
        _AUTH_FAILS[client_ip] = hits
        return len(hits) >= AUTH_MAX_FAILS


def _record_auth_fail(client_ip):
    now = time.time()
    with AUTH_LOCK:
        hits = [t for t in _AUTH_FAILS.get(client_ip, []) if now - t < AUTH_WINDOW_SECONDS]
        hits.append(now)
        _AUTH_FAILS[client_ip] = hits


def _clear_auth_fail(client_ip):
    with AUTH_LOCK:
        _AUTH_FAILS.pop(client_ip, None)


# ---------------------------------------------------------------- config

def load_config():
    saved = load_json(CONFIG_PATH, {})
    saved.pop("guide_path", None)
    cfg = deep_merge(copy.deepcopy(DEFAULT_CONFIG), saved)
    # احذف أي مسار ملف مفاتيح قديم مخزّن في الإعدادات
    cfg.get("agent", {}).pop("gemini_key_file", None)
    secrets = load_json(SECRETS_PATH, {})
    for a, b in API_KEYS:
        if secrets.get(b):
            cfg[a][b]["api_key"] = secrets[b]
    return cfg


def public_config(cfg):
    """إعدادات المتصفح: لا تُرسل المفاتيح السرية ولا مسارات الخادم الحساسة."""
    out = {
        "comfy_url": cfg["comfy_url"],
        "rewriter": copy.deepcopy(cfg["rewriter"]),
        "steps": copy.deepcopy(cfg["steps"]),
        "loras": copy.deepcopy(cfg["loras"]),
        "intensity_multipliers": copy.deepcopy(cfg["intensity_multipliers"]),
        "extend": copy.deepcopy(cfg["extend"]),
        "agent": {
            "provider": cfg["agent"].get("provider", "gemini"),
            "base_url": cfg["agent"].get("base_url", ""),
            "model": cfg["agent"].get("model", ""),
            "gemini_model": cfg["agent"].get("gemini_model", "gemini-3.5-flash-lite"),
            "temperature": cfg["agent"].get("temperature", 0.6),
            "max_seconds": cfg["agent"].get("max_seconds", 60),
        },
        "image": {
            "engine": cfg["image"].get("engine", "flux"),
            "installed": cfg["image"].get("installed", True),
            "flux_installed": cfg["image"].get("flux_installed", False),
            "ph3_installed": cfg["image"].get("ph3_installed", False),
            "steps": cfg["image"].get("steps", 25),
            "cfg": cfg["image"].get("cfg", 1.0),
        },
    }
    for a, b in API_KEYS:
        sect = out[a][b]
        sect["has_key"] = bool(sect.get("api_key"))
        sect["api_key"] = ""
    return out


def _as_str_list(val):
    if not isinstance(val, list):
        return []
    return [str(x).strip() for x in val if isinstance(x, (str, int)) and SAFE_ID_RE.match(str(x).strip())]


def save_config(new):
    """يحفظ الحقول الآمنة المصرّح بها فقط ويحجب تعديل المسارات المحلية."""
    if not isinstance(new, dict):
        raise ValueError("صيغة الإعدادات غير صالحة")
    old = load_config()
    stored = load_json(CONFIG_PATH, {})
    stored.get("agent", {}).pop("gemini_key_file", None)

    if "comfy_url" in new:
        stored["comfy_url"] = validate_http_url(new["comfy_url"], loopback_only=True)

    if isinstance(new.get("rewriter"), dict):
        nr = new["rewriter"]
        sr = stored.setdefault("rewriter", {})
        if nr.get("provider") in ("local", "gemini", "openai"):
            sr["provider"] = nr["provider"]
        for key in ("model", "mtp"):
            if key in nr and isinstance(nr[key], str):
                sr[key] = nr[key].strip()[:180]
        if "thinking" in nr:
            sr["thinking"] = bool(nr["thinking"])
        for key, lo, hi, cast in (
            ("max_length", 256, 32768, int),
            ("temperature", 0.05, 2.0, float),
            ("top_p", 0.05, 1.0, float),
            ("top_k", 1, 200, int),
            ("image_side", 256, 2048, int),
        ):
            if key in nr and nr[key] not in (None, ""):
                sr[key] = cast(max(lo, min(hi, cast(nr[key]))))
        if isinstance(nr.get("gemini"), dict):
            sg = sr.setdefault("gemini", {})
            if isinstance(nr["gemini"].get("model"), str):
                sg["model"] = nr["gemini"]["model"].strip()[:120]
        if isinstance(nr.get("openai"), dict):
            so = sr.setdefault("openai", {})
            base = str(nr["openai"].get("base_url") or "").strip()
            so["base_url"] = validate_http_url(base) if base else ""
            if isinstance(nr["openai"].get("model"), str):
                so["model"] = nr["openai"]["model"].strip()[:180]

    if isinstance(new.get("loras"), dict):
        nl = new["loras"]
        sl = stored.setdefault("loras", {})
        if "drama" in nl:
            sl["drama"] = _as_str_list(nl["drama"])
        if "action" in nl:
            sl["action"] = _as_str_list(nl["action"])

    if isinstance(new.get("agent"), dict):
        na = new["agent"]
        sa = stored.setdefault("agent", {})
        if na.get("provider") in ("openai", "gemini"):
            sa["provider"] = na["provider"]
        if "base_url" in na:
            base = str(na.get("base_url") or "").strip()
            sa["base_url"] = validate_http_url(base) if base else ""
        for key in ("model", "gemini_model"):
            if key in na and isinstance(na[key], str):
                sa[key] = na[key].strip()[:180]
        if "temperature" in na and na["temperature"] not in (None, ""):
            sa["temperature"] = float(max(0.05, min(2.0, float(na["temperature"]))))

    if isinstance(new.get("image"), dict):
        eng = new["image"].get("engine")
        if eng in ("flux", "ph3", "qwen"):
            stored.setdefault("image", {})["engine"] = eng

    secrets = {}
    for a, b in API_KEYS:
        sect = new.get(a, {}).get(b) if isinstance(new.get(a), dict) else None
        if isinstance(sect, dict) and "api_key" in sect:
            raw_key = str(sect.get("api_key") or "")
            key = "" if raw_key == "__CLEAR__" else (raw_key.strip() or old[a][b].get("api_key", ""))
        else:
            key = old[a][b].get("api_key", "")
        if key:
            secrets[b] = key
        stored.get(a, {}).get(b, {}).pop("api_key", None)

    save_json(CONFIG_PATH, stored)
    if secrets or SECRETS_PATH.exists():
        save_json(SECRETS_PATH, secrets, mode=0o600)


def restore_inputs(cfg):
    inp = Path(cfg["comfy_input_dir"])
    if not inp.is_dir():
        return 0
    restored = 0
    for item in library_index():
        dest, src = inp / item["comfy_name"], LIBRARY / item["file"]
        if not dest.exists() and src.exists():
            shutil.copyfile(src, dest)
            restored += 1
    return restored


def models_dir(cfg, subdir=None):
    base = Path(cfg.get("comfy_models_dir") or DEFAULT_COMFY_ROOT / "models")
    return base / subdir if subdir else base


def list_lora_files(cfg):
    d = models_dir(cfg, "loras")
    if not d.is_dir():
        return []
    return sorted(
        f.name for f in d.iterdir()
        if f.is_file() and f.suffix.lower() in ALLOWED_MODEL_EXT
    )


def installed_models_info(cfg):
    groups = []
    for sub, title in MODEL_SUBDIRS.items():
        d = models_dir(cfg, sub)
        files = []
        if d.is_dir():
            files = sorted(
                [{"name": f.name, "size_mb": round(f.stat().st_size / (1024 * 1024), 1)}
                 for f in d.iterdir()
                 if f.is_file() and f.suffix.lower() in ALLOWED_MODEL_EXT],
                key=lambda x: x["name"].lower(),
            )
        groups.append({"type": sub, "title": title, "files": files})
    diff = models_dir(cfg, "diffusion_models")
    te = models_dir(cfg, "text_encoders")
    vae = models_dir(cfg, "vae")
    loras = models_dir(cfg, "loras")
    up = models_dir(cfg, "upscale_models")
    ph3_files = cfg["image"]["ph3"]
    capabilities = {
        "flux_klein": (
            (diff / FLUX_FAST_MODEL).is_file()
            and (te / FLUX_CLIP_MODEL).is_file()
            and (vae / FLUX_VAE_MODEL).is_file()
        ),
        "flux_base": (diff / FLUX_BASE_MODEL).is_file(),
        "flux_kv": (diff / FLUX_KV_MODEL).is_file(),
        "realistic_lora": (loras / FLUX_REALISTIC_LORA).is_file(),
        "nsfw_lora": (loras / FLUX_NSFW_LORA).is_file(),
        "upscaler": (up / UPSCALE_MODEL_NAME).is_file(),
        "ph3": (
            (loras / ph3_files["lora"]).is_file()
            and (te / ph3_files["clip"]).is_file()
            and (vae / ph3_files["vae"]).is_file()
        ),
        "h3_video": (
            (diff / ph3_files["unet"]).is_file()
            and (te / "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors").is_file()
        ),
        "rewriter": (te / cfg["rewriter"]["model"]).is_file(),
    }
    return {
        "groups": groups,
        "loras": list_lora_files(cfg),
        "capabilities": capabilities,
        "download": dict(_DOWNLOAD_STATE),
    }


def start_model_download(cfg, body):
    model_type = str(body.get("model_type") or "").strip()
    if model_type not in MODEL_SUBDIRS:
        raise ValueError("نوع النموذج غير صالح")
    raw = str(body.get("url") or "").strip()
    if not raw:
        raise ValueError("أدخل رابط النموذج أو صيغة مستودع Hugging Face")
    custom_name = str(body.get("name") or "").strip()
    if custom_name:
        custom_name = Path(custom_name).name
        if ".." in custom_name or "/" in custom_name or "\\" in custom_name:
            raise ValueError("اسم الملف غير صالح")
        if Path(custom_name).suffix.lower() not in ALLOWED_MODEL_EXT:
            raise ValueError("امتداد الملف غير مسموح به")
    civitai_key = str(body.get("civitai_key") or "").strip()

    if "::" in raw and not raw.startswith(("http://", "https://")):
        repo_id, filename = [p.strip() for p in raw.split("::", 1)]
        if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo_id):
            raise ValueError("صيغة المستودع غير صالحة (المتوقع: owner/repo :: file.safetensors)")
        if ".." in filename or filename.startswith("/") or "\\" in filename:
            raise ValueError("مسار الملف داخل المستودع غير صالح")
        check_name = custom_name or Path(filename).name
        if Path(check_name).suffix.lower() not in ALLOWED_MODEL_EXT:
            raise ValueError("امتداد الملف غير مسموح به")
    else:
        validated = validate_http_url(raw, https_only=True, block_private=True)
        if not custom_name:
            url_name = Path(urllib.parse.unquote(urllib.parse.urlparse(validated).path)).name
            if url_name and "." in url_name and Path(url_name).suffix.lower() not in ALLOWED_MODEL_EXT:
                raise ValueError("امتداد الملف غير مسموح به")

    with DOWNLOAD_LOCK:
        if _DOWNLOAD_STATE["running"]:
            raise ValueError("جارٍ تنزيل نموذج آخر حاليًا، انتظر حتى ينتهي")
        _DOWNLOAD_STATE.update(running=True, status="running", message="جارٍ التحقق من الرابط وبدء التنزيل…",
                               file=custom_name or raw[:60], size_mb=0.0, error="")

    dest_dir = models_dir(cfg, model_type)
    threading.Thread(
        target=_model_download_worker,
        args=(dest_dir, raw, custom_name, civitai_key),
        daemon=True,
    ).start()
    return dict(_DOWNLOAD_STATE)


def _model_download_worker(dest_dir, raw, custom_name, civitai_key):
    part_path = None
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        hf_tok = os.environ.get("HF_TOKEN", "").strip() or None

        # صيغة Hugging Face المختصرة: owner/repo :: path/file.safetensors
        if "::" in raw and not raw.startswith(("http://", "https://")):
            repo_id, filename = [p.strip() for p in raw.split("::", 1)]
            if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo_id):
                raise ValueError("صيغة المستودع غير صالحة (المتوقع: owner/repo :: file.safetensors)")
            if ".." in filename or filename.startswith("/") or "\\" in filename:
                raise ValueError("مسار الملف داخل المستودع غير صالح")
            final_name = custom_name or Path(filename).name
            if Path(final_name).suffix.lower() not in ALLOWED_MODEL_EXT:
                raise ValueError("امتداد الملف غير مسموح به")
            from huggingface_hub import hf_hub_download
            dl_path = Path(hf_hub_download(repo_id=repo_id, filename=filename, local_dir=str(dest_dir), token=hf_tok))
            dest_path = safe_child(dest_dir, final_name)
            if dl_path.resolve() != dest_path.resolve():
                dl_path.replace(dest_path)
            size_mb = round(dest_path.stat().st_size / (1024 * 1024), 1)
            with DOWNLOAD_LOCK:
                _DOWNLOAD_STATE.update(running=False, status="done", file=final_name, size_mb=size_mb,
                                       message=f"اكتمل تنزيل {final_name} ({size_mb} MB)", error="")
            return

        # رابط HTTPS مباشر فقط مع منع الشبكات الخاصة والداخلية
        url = validate_http_url(raw, https_only=True, block_private=True)
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        headers = {"User-Agent": "Toybox-Arabic/1.0"}
        if host == "huggingface.co" or host.endswith(".huggingface.co"):
            if "/blob/" in url:
                url = url.replace("/blob/", "/resolve/", 1)
            if hf_tok:
                headers["Authorization"] = f"Bearer {hf_tok}"
        elif (host == "civitai.com" or host.endswith(".civitai.com")) and civitai_key:
            headers["Authorization"] = f"Bearer {civitai_key}"

        opener = urllib.request.build_opener(SafeRedirectHandler(https_only=True, block_private=True))
        req = urllib.request.Request(url, headers=headers)
        with opener.open(req, timeout=120) as resp:
            final_name = custom_name
            if not final_name:
                cd = resp.headers.get("Content-Disposition", "")
                m = re.search(r"""filename\*?=(?:UTF-8'')?"?([^";\r\n]+)"?""", cd, flags=re.IGNORECASE)
                if m:
                    final_name = Path(urllib.parse.unquote(m.group(1).strip())).name
            if not final_name:
                final_name = Path(urllib.parse.unquote(urllib.parse.urlparse(resp.geturl()).path)).name
            if not final_name or Path(final_name).suffix.lower() not in ALLOWED_MODEL_EXT:
                raise ValueError("امتداد الملف غير مسموح به أو غير معروف؛ استخدم امتداد نموذج مدعوم (.safetensors / .pth / .pt / .ckpt / .gguf)")
            dest_path = safe_child(dest_dir, final_name)
            part_path = dest_path.with_name(dest_path.name + ".part")
            written = 0
            with open(part_path, "wb") as out_f:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_MODEL_BYTES:
                        raise ValueError("تجاوز الملف الحد الأقصى المسموح به (30 GiB)")
                    out_f.write(chunk)
                    if written % (16 * 1024 * 1024) < 1024 * 1024:
                        with DOWNLOAD_LOCK:
                            _DOWNLOAD_STATE.update(file=final_name, size_mb=round(written / (1024 * 1024), 1),
                                                   message=f"جارٍ تنزيل {final_name} ({written / (1024 * 1024):.1f} MB)…")
            part_path.replace(dest_path)
            part_path = None
        size_mb = round(dest_path.stat().st_size / (1024 * 1024), 1)
        with DOWNLOAD_LOCK:
            _DOWNLOAD_STATE.update(running=False, status="done", file=final_name, size_mb=size_mb,
                                   message=f"اكتمل تنزيل {final_name} ({size_mb} MB)", error="")
    except Exception as e:
        if part_path and part_path.exists():
            part_path.unlink(missing_ok=True)
        LOG.warning("Model download failed: %s", e)
        with DOWNLOAD_LOCK:
            _DOWNLOAD_STATE.update(running=False, status="error", message=f"تعذّر التنزيل: {e}", error=str(e))


# ---------------------------------------------------------------- ComfyUI client

def comfy(cfg, path, payload=None, timeout=60):
    base = validate_http_url(cfg["comfy_url"], loopback_only=True).rstrip("/")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def free_vram(cfg):
    try:
        comfy(cfg, "/free", {"unload_models": True, "free_memory": True}, timeout=15)
        return True
    except Exception as e:
        LOG.warning("Failed to free VRAM: %s", e)
        return False


def ensure_engine_vram(cfg, engine_group):
    """يُفرغ الذاكرة تلقائيًا عند التبديل بين محرك H3 ومحرك FLUX.2 Klein."""
    global _LAST_ENGINE
    with ENGINE_LOCK:
        if _LAST_ENGINE is not None and _LAST_ENGINE != engine_group:
            free_vram(cfg)
        _LAST_ENGINE = engine_group


def queue_prompt(cfg, wf):
    try:
        return comfy(cfg, "/prompt", {"prompt": wf, "client_id": MONITOR.client_id})["prompt_id"]
    except urllib.error.HTTPError as e:
        raise RuntimeError("رفض ComfyUI الطلب: " + e.read().decode("utf-8", "replace")[:2000])


def history_entry(cfg, prompt_id):
    return comfy(cfg, f"/history/{urllib.parse.quote(prompt_id)}").get(prompt_id)


def wait_prompt(cfg, prompt_id, timeout=1800):
    t0 = time.time()
    while time.time() - t0 < timeout:
        entry = history_entry(cfg, prompt_id)
        if entry:
            if entry["status"].get("status_str") == "error":
                raise RuntimeError(execution_error(entry))
            return entry
        time.sleep(1.0)
    raise RuntimeError("انتهت مهلة انتظار ComfyUI")


def execution_error(entry):
    for name, msg in entry["status"].get("messages", []):
        if name == "execution_error":
            return f"{msg.get('node_type')}: {msg.get('exception_message', '').strip()}"
    return "تعذّر التنفيذ في ComfyUI"


def comfy_download(cfg, fileinfo, dest):
    base = validate_http_url(cfg["comfy_url"], loopback_only=True).rstrip("/")
    q = urllib.parse.urlencode({
        "filename": fileinfo["filename"],
        "subfolder": fileinfo.get("subfolder", ""),
        "type": fileinfo.get("type", "output"),
    })
    with urllib.request.urlopen(base + "/view?" + q, timeout=600) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


# ---------------------------------------------------------------- progress monitor (stdlib websocket)

class Monitor(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.client_id = "h3toybox-" + uuid.uuid4().hex[:8]
        self.state = {}
        self.connected = False
        self.mutex = threading.Lock()

    def run(self):
        while True:
            try:
                self.listen(load_config()["comfy_url"])
            except Exception:
                pass
            self.connected = False
            time.sleep(3)

    def listen(self, comfy_url):
        validated = validate_http_url(comfy_url, loopback_only=True)
        u = urllib.parse.urlparse(validated)
        host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
        sock = socket.create_connection((host, port), timeout=30)
        if u.scheme == "https":
            import ssl
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((
            f"GET {u.path.rstrip('/')}/ws?clientId={self.client_id} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(1024)
            if not chunk:
                raise ConnectionError("websocket handshake failed")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("websocket refused")
        buf = head.split(b"\r\n\r\n", 1)[1]
        sock.settimeout(None)
        self.connected = True

        def read(n):
            nonlocal buf
            while len(buf) < n:
                chunk = sock.recv(65536)
                if not chunk:
                    raise ConnectionError("websocket closed")
                buf += chunk
            out, buf = buf[:n], buf[n:]
            return out

        while True:
            b1, b2 = read(2)
            opcode, length = b1 & 0x0F, b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", read(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", read(8))[0]
            mask = read(4) if b2 & 0x80 else None
            payload = read(length)
            if mask:
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            if opcode == 8:
                raise ConnectionError("websocket closed")
            if opcode == 9:
                m = os.urandom(4)
                sock.sendall(bytes([0x8A, 0x80 | len(payload)]) + m + bytes(c ^ m[i % 4] for i, c in enumerate(payload)))
            elif opcode == 1:
                try:
                    self.handle(json.loads(payload))
                except Exception:
                    pass

    def handle(self, msg):
        kind, data = msg.get("type"), msg.get("data") or {}
        pid = data.get("prompt_id")
        if not pid:
            return
        now = time.time()
        with self.mutex:
            st = self.state.setdefault(pid, {"started": None, "node": None, "node_since": None, "steps": [],
                                             "max": 0, "nodes_seen": {}, "done": False})
            if kind == "execution_start":
                st["started"] = now
            elif kind == "executing":
                node = data.get("node")
                if st["node"] is not None and st["node_since"]:
                    st["nodes_seen"][st["node"]] = now - st["node_since"]
                st["node"], st["node_since"] = node, now
                if node is None:
                    st["done"] = True
            elif kind == "progress":
                if data.get("node") in (N_SAMPLER, N_IMG_SAMPLER):
                    st["max"] = data.get("max", 0)
                    if not st["steps"] or st["steps"][-1][1] != data.get("value"):
                        st["steps"].append((now, data.get("value")))
            elif kind in ("execution_success", "execution_error", "execution_interrupted"):
                st["done"] = True
                st["finished"] = now

    def snapshot(self, pid):
        with self.mutex:
            st = self.state.get(pid)
            return copy.deepcopy(st) if st else None


MONITOR = Monitor()

REF_WORK = 1664 * 928 * 124
DEFAULT_STATS = {"pre": 12.0, "low_step": 3.4, "high_step": 8.9, "transition": 1.6, "post": 16.0,
                 "rewrite": 25.0, "runs": 0}


def work_of(job):
    return max(1.0, job.get("width", 1280) * job.get("height", 720) * (float(job.get("seconds", 5)) * FPS + 1))


def scales(job):
    r = work_of(job) / REF_WORK
    return r ** 1.0, r ** 1.25


def sampler_steps(job):
    total = int(job.get("steps", 12))
    low = int(job.get("transition_step", 6))
    return low, total - low


def estimate(job, st, stats):
    lin, att = scales(job)
    n_low, n_high = sampler_steps(job)
    pre = stats["pre"] * lin
    low_step, high_step = stats["low_step"] * att, stats["high_step"] * att
    post = stats["post"] * lin + (12 if job.get("extend") else 0)
    full = pre + n_low * low_step + stats["transition"] + n_high * high_step + post
    now = time.time()
    if not st or not st.get("started"):
        return "queued", 0, full
    elapsed = now - st["started"]
    steps = st["steps"]
    node = st.get("node")
    if not steps:
        if node in (N_DECODE, N_ADECODE) or (node and st["nodes_seen"].get(N_SAMPLER)):
            remain = max(2.0, post - (now - (st["node_since"] or now)))
            stage = "decode"
        else:
            remain = max(3.0, pre - elapsed) + n_low * low_step + stats["transition"] + n_high * high_step + post
            stage = "prepare"
    else:
        v = steps[-1][1]
        durs = [steps[i][0] - steps[i - 1][0] for i in range(1, len(steps))]
        low_durs = [d for (t, s), d in zip(steps[1:], durs) if s <= n_low]
        high_durs = [d for (t, s), d in zip(steps[1:], durs) if s > n_low + 1]
        if low_durs:
            low_step = sorted(low_durs)[len(low_durs) // 2]
            high_step = low_step * stats["high_step"] / stats["low_step"]
        if high_durs:
            high_step = sorted(high_durs)[len(high_durs) // 2]
        since = now - steps[-1][0]
        if node == N_SAMPLER and v < n_low + n_high:
            stage = "low" if v < n_low else "high"
            if v < n_low:
                remain = max(0.0, (n_low - v) * low_step - since) + stats["transition"] + n_high * high_step + post
            else:
                remain = max(0.0, (n_low + n_high - v) * high_step - since) + post
        else:
            stage = "decode"
            remain = max(2.0, post - (now - (st["node_since"] or now)))
    percent = max(1, min(99, int(100 * elapsed / (elapsed + remain))))
    return stage, percent, remain


def learn(job, st):
    steps = st.get("steps") or []
    if not st.get("started") or len(steps) < 3:
        return
    lin, att = scales(job)
    n_low, n_high = sampler_steps(job)
    first_step = steps[0][0]
    durs = [(steps[i][1], steps[i][0] - steps[i - 1][0]) for i in range(1, len(steps))]
    low = [d for s, d in durs if s <= n_low]
    high = [d for s, d in durs if s > n_low + 1]
    end = st.get("finished") or time.time()
    sample = {"pre": max(0.0, first_step - st["started"]) / lin, "post": max(0.0, end - steps[-1][0]) / lin}
    if low:
        sample["low_step"] = sorted(low)[len(low) // 2] / att
    if high:
        sample["high_step"] = sorted(high)[len(high) // 2] / att
    if job.get("extend"):
        sample["post"] = max(0.0, sample["post"] - 12 / lin)
    with lock:
        stats = load_json(STATS_PATH, DEFAULT_STATS)
        for k, v in sample.items():
            stats[k] = round(stats[k] * 0.6 + v * 0.4, 3) if stats.get("runs") else round(v, 3)
        stats["runs"] = stats.get("runs", 0) + 1
        save_json(STATS_PATH, stats)


# ---------------------------------------------------------------- asset library

def library_index():
    return load_json(LIBRARY / "library.json", [])


def probe_video(path):
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        duration = float(stream.duration * stream.time_base) if stream.duration else float(c.duration or 0) / av.time_base
        fps = float(stream.average_rate or 0)
        return duration, fps, len(c.streams.audio) > 0, stream.codec_context.width, stream.codec_context.height


def video_frames(path, count):
    duration, fps, *_ = probe_video(path)
    last = max(0.0, duration - max(0.1, 1 / fps if fps > 0 else 0.1))
    if fps > 0:
        count = max(1, min(count, round(duration * fps)))
    stamps = [round(last * i / (count - 1), 6) for i in range(count)] if count > 1 else [0.0]
    out = []
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        for ts in stamps:
            c.seek(int(ts / stream.time_base), stream=stream, backward=True)
            frame = None
            for f in c.decode(stream):
                frame = f
                if f.time is not None and f.time >= ts:
                    break
            if frame is not None:
                out.append((ts, frame.to_image()))
    return duration, out


def last_frame(path):
    frame = None
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        duration = probe_video(path)[0]
        c.seek(int(max(0.0, duration - 1.5) / stream.time_base), stream=stream, backward=True)
        for f in c.decode(stream):
            frame = f
    if frame is None:
        raise ValueError("تعذّرت قراءة آخر إطار من الفيديو")
    return frame.to_image()


def add_asset(cfg, filename, body, folder=None):
    clean_name = Path(filename).name
    ext = Path(clean_name).suffix.lower()
    kind = "image" if ext in IMAGE_EXT else "video" if ext in VIDEO_EXT else "audio" if ext in AUDIO_EXT else None
    if kind is None:
        raise ValueError(f"صيغة الملف غير مدعومة: {ext}")
    if folder:
        require_safe_id(folder, "معرّف المجلد")
    asset_id = uuid.uuid4().hex[:10]
    LIBRARY.mkdir(parents=True, exist_ok=True)
    stored = LIBRARY / f"{asset_id}{ext}"
    stored.write_bytes(body)
    item = {
        "id": asset_id, "name": clean_name, "kind": kind, "file": stored.name,
        "comfy_name": f"h3fe_{asset_id}{ext}", "created": time.time(), "folder": folder or None,
    }
    thumb = LIBRARY / f"{asset_id}_thumb.jpg"
    if kind == "image":
        with Image.open(stored) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            item["width"], item["height"] = im.size
            im.thumbnail((360, 360))
            im.save(thumb, quality=85)
        item["thumb"] = thumb.name
    elif kind == "video":
        duration, fps, has_audio, w, h = probe_video(stored)
        item.update(duration=round(duration, 2), fps=round(fps, 2), has_audio=has_audio, width=w, height=h)
        frames = video_frames(stored, 1)[1]
        if frames:
            im = frames[0][1].convert("RGB")
            im.thumbnail((360, 360))
            im.save(thumb, quality=85)
            item["thumb"] = thumb.name
    inp = Path(cfg["comfy_input_dir"])
    inp.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stored, inp / item["comfy_name"])
    with lock:
        index = library_index()
        index.insert(0, item)
        save_json(LIBRARY / "library.json", index)
    return item


def add_output_to_library(cfg, job_id, folder=None):
    job = next((j for j in load_json(JOBS_PATH, []) if j["id"] == job_id), None)
    if not job or job.get("status") != "done":
        raise ValueError("لم يكتمل هذا العمل بعد")
    if job.get("image") or job.get("local_image"):
        known = next((i for i in library_index() if i.get("from_job") == job_id), None)
        if known:
            return known
        if job.get("local_image"):
            src = safe_child(OUTPUTS, job["local_image"])
            body, name = src.read_bytes(), src.name
        else:
            tmp = OUTPUTS / f"_lib_{require_safe_id(job_id)}.png"
            comfy_download(cfg, job["image"], tmp)
            body, name = tmp.read_bytes(), job["image"]["filename"]
            tmp.unlink(missing_ok=True)
        item = add_asset(cfg, name, body, folder)
        with lock:
            index = library_index()
            for i in index:
                if i["id"] == item["id"]:
                    i["from_job"] = job_id
            save_json(LIBRARY / "library.json", index)
        return dict(item, from_job=job_id)
    if job.get("full_video"):
        body, name = safe_child(OUTPUTS, job["full_video"]).read_bytes(), job["full_video"]
    else:
        v = job["video"]
        tmp = OUTPUTS / f"_lib_{require_safe_id(job_id)}.mp4"
        comfy_download(cfg, v, tmp)
        body, name = tmp.read_bytes(), v["filename"]
        tmp.unlink(missing_ok=True)
    return add_asset(cfg, name, body, folder)


def delete_asset(cfg, asset_id):
    require_safe_id(asset_id, "معرّف العنصر")
    with lock:
        index = library_index()
        item = next((i for i in index if i["id"] == asset_id), None)
        if item is None:
            return
        index.remove(item)
        save_json(LIBRARY / "library.json", index)
    for name in (item["file"], item.get("thumb")):
        if name:
            (LIBRARY / name).unlink(missing_ok=True)
    (Path(cfg["comfy_input_dir"]) / item["comfy_name"]).unlink(missing_ok=True)


def folder_action(b):
    with lock:
        folders = load_json(FOLDERS_PATH, [])
        act = b.get("action")
        if act == "create":
            name = (b.get("name") or "").strip() or "مجلد جديد"
            folders.append({"id": uuid.uuid4().hex[:8], "name": name[:40], "created": time.time()})
        elif act == "rename":
            fid = require_safe_id(b.get("id"), "معرّف المجلد")
            for f in folders:
                if f["id"] == fid:
                    f["name"] = ((b.get("name") or "").strip() or f["name"])[:40]
        elif act == "delete":
            fid = require_safe_id(b.get("id"), "معرّف المجلد")
            folders = [f for f in folders if f["id"] != fid]
            index = library_index()
            for item in index:
                if item.get("folder") == fid:
                    item["folder"] = None
            save_json(LIBRARY / "library.json", index)
        else:
            raise ValueError("إجراء مجلد غير معروف")
        save_json(FOLDERS_PATH, folders)
        return folders


def move_assets(ids, folder):
    if folder:
        require_safe_id(folder, "معرّف المجلد")
    id_set = set(ids or [])
    with lock:
        if folder and folder not in {f["id"] for f in load_json(FOLDERS_PATH, [])}:
            raise ValueError("المجلد غير موجود")
        index = library_index()
        for item in index:
            if item["id"] in id_set:
                item["folder"] = folder or None
        save_json(LIBRARY / "library.json", index)
        return index


# ---------------------------------------------------------------- references

def asset(asset_id):
    item = next((i for i in library_index() if i["id"] == asset_id), None)
    if item is None:
        raise ValueError("العنصر غير موجود في المكتبة")
    return item


def resolve_mentions(text, tray):
    index = {i["id"]: i for i in library_index()}
    by_kind = {"image": [], "video": [], "audio": []}
    for entry in tray:
        item = index.get(entry["id"])
        if item and not entry.get("extend"):
            by_kind[item["kind"]].append(dict(item, use_audio=entry.get("use_audio", True)))
    chosen = {"image": [], "video": [], "audio": []}
    assigned = {}

    def repl(m):
        raw_k = m.group(1)
        kind = MENTION_KIND[raw_k.lower() if raw_k.isascii() else raw_k]
        n = int(m.group(2))
        pool = by_kind[kind]
        if not 1 <= n <= len(pool):
            raise ValueError(f"لا يوجد عنصر مرجعي مطابق للإشارة {m.group(0)}")
        key = (kind, n)
        if key not in assigned:
            chosen[kind].append(pool[n - 1])
            assigned[key] = len(chosen[kind])
        return f"<{LABEL[kind]} {assigned[key]}>"

    return MENTION_RE.sub(repl, text), chosen


def extend_source(req):
    if req.get("mode", "ref") != "ref":
        return None
    marked = [t for t in req.get("tray", []) if t.get("extend")]
    if len(marked) > 1:
        raise ValueError("يُسمح بتمديد فيديو واحد في المرة الواحدة")
    if not marked:
        return None
    item = asset(marked[0]["id"])
    if item["kind"] != "video":
        raise ValueError("يُمدّد الفيديو فقط")
    return item


def extend_last_frame(cfg, src):
    name = f"h3t_last_{src['id']}.jpg"
    path = Path(cfg["comfy_input_dir"]) / name
    if not path.exists():
        last_frame(LIBRARY / src["file"]).convert("RGB").save(path, quality=95)
    return {"id": f"last_{src['id']}", "name": "آخر إطار من الفيديو الممدّد", "kind": "image",
            "comfy_name": name, "path": str(path), "extend_frame": True}


def collect(cfg, req, text):
    mode = req.get("mode", "ref")
    if mode == "ref":
        tagged, chosen = resolve_mentions(text, req.get("tray", []))
        src = extend_source(req)
        if src:
            chosen["image"].append(extend_last_frame(cfg, src))
        return tagged, chosen, "Ref2VA", src
    chosen = {"image": [], "video": [], "audio": []}
    if mode == "frames":
        first, last = req.get("first_id"), req.get("last_id")
        if not first and not last:
            raise ValueError("أضف إطار البداية أو النهاية على الأقل")
        for asset_id in (first, last):
            if asset_id:
                item = asset(asset_id)
                if item["kind"] != "image":
                    raise ValueError("إطارا البداية والنهاية يجب أن يكونا صورتين")
                chosen["image"].append(item)
        task = "FL2VA" if first and last else "I2VA" if first else "L2VA"
        return text, chosen, task, None
    return text, chosen, "T2VA", None


def media_path(item):
    return Path(item["path"]) if item.get("path") else LIBRARY / item["file"]


# ---------------------------------------------------------------- face lock (lazy OpenCV)

def _lock_original_face(gen_path, ref_path):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return False
    if not (gen_path and ref_path and os.path.isfile(gen_path) and os.path.isfile(ref_path)):
        return False
    try:
        with Image.open(gen_path) as g_im:
            gen_pil = ImageOps.exif_transpose(g_im).convert("RGB")
        with Image.open(ref_path) as r_im:
            ref_pil = ImageOps.exif_transpose(r_im).convert("RGB")
        gw, gh = gen_pil.size
        ref_pil = ref_pil.resize((gw, gh), Image.Resampling.LANCZOS)
        gen_rgb = np.array(gen_pil)
        ref_rgb = np.array(ref_pil)
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        detector = cv2.CascadeClassifier(cascade_path)
        if detector.empty():
            return False
        gen_gray = cv2.cvtColor(gen_rgb, cv2.COLOR_RGB2GRAY)
        faces = detector.detectMultiScale(gen_gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
        if len(faces) == 0:
            ref_gray = cv2.cvtColor(ref_rgb, cv2.COLOR_RGB2GRAY)
            faces = detector.detectMultiScale(ref_gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
        if len(faces) == 0:
            return False
        x, y, fw, fh = max(faces, key=lambda b: b[2] * b[3])
        cx, cy = int(x + fw * 0.5), int(y + fh * 0.5)
        rx, ry = max(8, int(fw * 0.44)), max(8, int(fh * 0.50))
        x0, y0 = max(0, cx - rx), max(0, cy - ry)
        x1, y1 = min(gw, cx + rx), min(gh, cy + ry)
        gen_lab = cv2.cvtColor(gen_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        ref_lab = cv2.cvtColor(ref_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        for ch in range(3):
            g_roi, r_roi = gen_lab[y0:y1, x0:x1, ch], ref_lab[y0:y1, x0:x1, ch]
            g_mean, g_std = float(g_roi.mean()), float(g_roi.std()) + 1e-5
            r_mean, r_std = float(r_roi.mean()), float(r_roi.std()) + 1e-5
            scale = np.clip(g_std / r_std, 0.75, 1.35)
            ref_lab[y0:y1, x0:x1, ch] = np.clip((r_roi - r_mean) * scale + g_mean, 0, 255)
        ref_matched = cv2.cvtColor(ref_lab.astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)
        mask = np.zeros((gh, gw), dtype=np.float32)
        cv2.ellipse(mask, (cx, cy), (rx, ry), 0, 0, 360, 1.0, -1)
        k = max(15, (min(fw, fh) // 3) | 1)
        mask = cv2.GaussianBlur(mask, (k, k), 0)[:, :, None]
        blended = ref_matched * mask + gen_rgb.astype(np.float32) * (1.0 - mask)
        Image.fromarray(np.clip(blended, 0, 255).astype(np.uint8), mode="RGB").save(gen_path)
        return True
    except Exception as e:
        LOG.warning("Face lock skipped: %s", e)
        return False


# ---------------------------------------------------------------- prompt rewriting

def load_skills(cfg):
    skills = []
    base = Path(cfg["skills_dir"])
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if SAFE_ID_RE.match(d.name) and (d / "SKILL.md").is_file():
                skills.append({"id": d.name, "title": SKILL_NAMES.get(d.name, d.name)})
    return skills


def skill_text(cfg, skill_id):
    if not skill_id:
        return ""
    sid = require_safe_id(skill_id, "معرّف أسلوب الإخراج")
    path = safe_child(Path(cfg["skills_dir"]), f"{sid}/SKILL.md")
    if not path.is_file():
        raise ValueError(f"تعذّر العثور على أسلوب الإخراج: {sid}")
    return re.sub(r"^---\n.*?\n---\n", "", path.read_text(encoding="utf-8"), flags=re.S).strip()


def pad_square(im, side):
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((side, side))
    canvas = Image.new("RGB", (side, side), "white")
    canvas.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    return canvas


def alignment_line(task, duration, last_shot=1):
    end = f"{duration:.2f}"
    if task == "I2VA":
        return "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced."
    if task == "FL2VA":
        return ("How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the "
                f"0.00-second mark of the target video; Picture 2 (from Shot {last_shot}) aligns with the "
                f"{end}-second mark of the target video.")
    if task == "L2VA":
        return ("How the reference pictures align with the target video — <Picture 1> (from "
                f"[Shot {last_shot}]) aligns with the {end}-second mark of the target video.")
    return ""


BASE_SECTIONS = ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music")
REF_SECTIONS = ("subject_definitions", "summary", "retention_analysis", "detailed_description") + BASE_SECTIONS[1:]


def normalize_base(text, task, duration):
    text = re.sub(r"^```\w*\n|\n```$", "", text.strip())
    keys = "|".join(REF_SECTIONS + BASE_SECTIONS[:1])
    parts = {}
    for m in re.finditer(rf"^\s*({keys})\s*:\s*(.*?)(?=^\s*(?:{keys})\s*:|\Z)", text, flags=re.S | re.M):
        parts[m.group(1)] = m.group(2).strip()
    body = parts.get("integrated_multimodal_description") or parts.get("detailed_description")
    if not body:
        body = text
        for line in text.splitlines():
            if line.startswith(("How the reference pictures", "For the target video")):
                body = text.replace(line, "", 1).strip()
    subjects = {}
    for m in re.finditer(r"<Subject (\d+)>\s+is\s+(.+)", parts.get("subject_definitions", "")):
        subjects[m.group(1)] = m.group(2).split(",")[0].strip().rstrip(".")
    body = re.sub(r"<Subject (\d+)>", lambda m: subjects.get(m.group(1), "the character"), body)
    shots = [int(n) for n in re.findall(r"\[Shot (\d+)\]", body)]
    out = []
    head = alignment_line(task, duration, max(shots) if shots else 1)
    if head:
        out += [head, ""]
    out.append("integrated_multimodal_description: " + body)
    out.append("\noverall_soundscape: " + (parts.get("overall_soundscape") or "N/A"))
    out.append("\nnon_diegetic_music: " + (parts.get("non_diegetic_music") or "N/A"))
    return "\n".join(out)


def raw_prompt(text, task, duration, chosen, src):
    if task == "Ref2VA":
        if src:
            k = len(chosen["image"])
            text += f"\n<Picture {k}> is the last frame of the previous clip; the video continues directly from it."
        return text
    head = alignment_line(task, duration)
    return (head + "\n\n" if head else "") + text


def rewrite_message(cfg, tagged_text, chosen, task, duration, skill_id, src):
    rw = cfg["rewriter"]
    side = int(rw["image_side"])
    names = {"Subject": "subject ", "Picture": "image ", "Video": "video ", "Audio": "audio "}
    original = re.sub(r"<(Subject|Picture|Video|Audio)\s+(\d+)>", lambda m: names[m[1]] + m[2], tagged_text.strip())

    text = f"Target video duration: {duration:.6f} seconds.\n"
    if task == "Ref2VA":
        if chosen["image"]:
            text += "Inspect the reference images labeled <Picture N> and use them according to the user's instructions.\n"
        if src:
            k = len(chosen["image"])
            text += (f"<Picture {k}> is the last frame of the previous clip. The target video is its direct continuation: "
                     f"it starts exactly from <Picture {k}> and carries the same scene, characters and motion forward.\n")
        if chosen["video"]:
            text += "Video frames are sparse samples of their labeled <Video N>; timestamps refer to source time, not target cuts.\n"
        if chosen["audio"]:
            text += ("The user has also provided reference audio, but you do not know its actual content and should not guess. "
                     "Enhance the prompt according to the user's instructions.\n")
    else:
        text += f"Task: {task}.\n"
        if task == "I2VA":
            text += "<Picture 1> is the actual first frame of the video at 0.00 seconds.\n"
        elif task == "FL2VA":
            text += f"<Picture 1> is the first frame at 0.00 seconds and <Picture 2> is the last frame at {duration:.2f} seconds.\n"
        elif task == "L2VA":
            text += f"<Picture 1> is the final frame of the video at {duration:.2f} seconds.\n"
    text += ("Choose shots that best express the original intent. "
             "Allocate shot durations and cut timing within the target duration according to content and pacing. "
             "Respect explicit shot requests, reference constraints and the guide's transition rules.\n")
    skill = skill_text(cfg, skill_id)
    if skill:
        text += ("Directing method for choreography and shot planning only; it never changes the guide's "
                 f"output format, reference labels, dialogue or duration:\n{skill}\n")
    text += f"Original prompt:\n{original}\n"

    parts = []
    for kind in ("image", "video", "audio"):
        for i, item in enumerate(chosen[kind], start=1):
            label = f"<{LABEL[kind]} {i}>"
            text += f"reference {MEDIA_NAME[kind]} {i}: {label}."
            if kind == "image":
                with Image.open(media_path(item)) as im:
                    parts += [("text", text), ("image", pad_square(im, side))]
                text = ""
            elif kind == "video":
                src_duration, frames = video_frames(media_path(item), int(rw["video_frames"]))
                text += f"{label} duration: {src_duration:.6f}s. Frames follow in source order."
                for ts, im in frames:
                    text += f"{label} frame near source time {ts:.6f}s."
                    parts += [("text", text), ("image", pad_square(im, side))]
                    text = ""
    if text:
        parts.append(("text", text))

    if task == "Ref2VA":
        system = SYSTEM_REF + Path(cfg["guides"]["ref"]).read_text(encoding="utf-8")
    else:
        system = SYSTEM_BASE.format(task=task) + Path(cfg["guides"]["base"]).read_text(encoding="utf-8")
    return system.strip(), parts


def jpeg_b64(im):
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def rewrite_local(cfg, system, parts, job_id):
    ensure_engine_vram(cfg, "h3")
    rw = cfg["rewriter"]
    body = "".join(p if kind == "text" else VISION for kind, p in parts)
    raw = (f"<|im_start|>system\n{system}<|im_end|>\n"
           f"<|im_start|>user\n{body.strip()}<|im_end|>\n<|im_start|>assistant\n")
    raw += "<think>\n" if rw["thinking"] else "<think>\n\n</think>\n\n"
    inp = Path(cfg["comfy_input_dir"])
    wf = {"1": {"class_type": "CLIPLoader", "inputs": {"clip_name": rw["model"], "type": "stable_diffusion", "device": "default"}}}
    batch, names = None, []
    for n, im in enumerate(p for kind, p in parts if kind == "image"):
        name = f"h3fe_rw_{job_id}_{n}.jpg"
        im.save(inp / name, quality=92)
        names.append(name)
        wf[f"i{n}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        if batch is None:
            batch = [f"i{n}", 0]
        else:
            wf[f"b{n}"] = {"class_type": "ImageBatch", "inputs": {"image1": batch, "image2": [f"i{n}", 0]}}
            batch = [f"b{n}", 0]
    gen = {
        "clip": ["1", 0], "prompt": raw, "max_length": int(rw["max_length"]),
        "sampling_mode": "on", "sampling_mode.temperature": float(rw["temperature"]),
        "sampling_mode.top_k": int(rw["top_k"]), "sampling_mode.top_p": float(rw["top_p"]),
        "sampling_mode.min_p": 0.0, "sampling_mode.repetition_penalty": 1.0,
        "sampling_mode.seed": random.randint(0, 2**31 - 1), "sampling_mode.presence_penalty": 0.0,
        "thinking": bool(rw["thinking"]), "use_default_template": True, "mtp": rw["mtp"],
    }
    if batch:
        gen["image"] = batch
    wf["2"] = {"class_type": "TextGenerate", "inputs": gen}
    wf["3"] = {"class_type": "PreviewAny", "inputs": {"source": ["2", 0]}}
    try:
        entry = wait_prompt(cfg, queue_prompt(cfg, wf))
    finally:
        for name in names:
            (inp / name).unlink(missing_ok=True)
    if cfg.get("free_after_rewrite"):
        free_vram(cfg)
    return "".join(entry["outputs"].get("3", {}).get("text", [])).strip()


def http_json(url, payload=None, headers=None, timeout=600, retries=2):
    validate_http_url(url)
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST" if data else "GET",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (500, 502, 503) and retries > 0:
            time.sleep(3)
            return http_json(url, payload, headers, timeout, retries - 1)
        detail = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(detail)
            if isinstance(parsed, list) and parsed:
                parsed = parsed[0]
            err = parsed.get("error", detail)
            detail = err.get("message", err) if isinstance(err, dict) else err
        except (ValueError, AttributeError):
            pass
        raise RuntimeError(f"HTTP {e.code}: {str(detail)[:600]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"تعذّر الاتصال بالنقطة الطرفية: {e.reason}")


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


def rewrite_gemini(gm, rw, system, parts, max_tokens=None):
    if not gm.get("api_key"):
        raise ValueError("أدخل مفتاح Gemini API أولًا")
    model = (gm.get("model") or "gemini-3.8-flash").strip()
    contents = [
        {"text": p} if kind == "text" else {"inline_data": {"mime_type": "image/jpeg", "data": jpeg_b64(p)}}
        for kind, p in parts
    ]
    payload = {
        "contents": [{"role": "user", "parts": contents}],
        "generationConfig": {
            "temperature": float(rw["temperature"]),
            "topP": float(rw["top_p"]),
            "maxOutputTokens": int(max_tokens or rw["max_length"]),
        },
    }
    if system:
        payload["system_instruction"] = {"parts": [{"text": system}]}
    out = http_json(
        f"{GEMINI_BASE}/models/{urllib.parse.quote(model)}:generateContent",
        payload,
        {"x-goog-api-key": gm["api_key"]},
    )
    try:
        return "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"] if not p.get("thought")).strip()
    except (KeyError, IndexError):
        raise RuntimeError("لم يُرجع Gemini أي محتوى")


def openai_url(base):
    base = (base or "").strip().rstrip("/")
    if not base:
        raise ValueError("أدخل رابط نقطة OpenAI المتوافقة أولًا")
    validate_http_url(base)
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


def rewrite_openai(oa, rw, system, parts, max_tokens=None):
    content = [
        {"type": "text", "text": p} if kind == "text" else
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + jpeg_b64(p)}}
        for kind, p in parts
    ]
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    payload = {
        "model": (oa.get("model") or "").strip() or "default",
        "messages": messages,
        "temperature": float(rw["temperature"]),
        "top_p": float(rw["top_p"]),
        "max_tokens": int(max_tokens or rw["max_length"]),
    }
    headers = {"Authorization": "Bearer " + oa["api_key"]} if oa.get("api_key") else {}
    out = http_json(openai_url(oa.get("base_url")), payload, headers)
    try:
        text = out["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("لم تُرجع النقطة الطرفية أي محتوى")
    if isinstance(text, list):
        text = "".join(c.get("text", "") for c in text)
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def rewrite(cfg, req):
    tagged, chosen, task, src = collect(cfg, req, req["prompt"])
    duration = float(req["seconds"])
    system, parts = rewrite_message(cfg, tagged, chosen, task, duration, req.get("skill"), src)
    rw = cfg["rewriter"]
    provider = rw.get("provider", "local")
    t0 = time.time()
    if provider == "gemini":
        text = rewrite_gemini(rw["gemini"], rw, system, parts)
    elif provider == "openai":
        text = rewrite_openai(rw["openai"], rw, system, parts)
    else:
        text = rewrite_local(cfg, system, parts, uuid.uuid4().hex[:8])
    text = re.sub(r"^```\w*\n|\n```$", "", text.strip())
    if task != "Ref2VA":
        text = normalize_base(text, task, duration)
    used = round(time.time() - t0, 1)
    with lock:
        stats = load_json(STATS_PATH, DEFAULT_STATS)
        stats["rewrite"] = round(stats["rewrite"] * 0.6 + used * 0.4, 1)
        save_json(STATS_PATH, stats)
    return {"prompt": text, "seconds_used": used, "task": task, "provider": provider}


def test_rewriter(cfg, body):
    provider = body.get("provider")
    if provider not in ("gemini", "openai"):
        raise ValueError("النموذج المحلي لا يحتاج إلى تحقق")
    conf = dict(cfg["rewriter"].get(provider, {}))
    conf.update({k: v for k, v in (body.get("conf") or {}).items() if v not in ("", None)})
    rw = dict(cfg["rewriter"], temperature=0.2, top_p=0.9)
    ping = [("text", "Reply with the single word OK.")]
    t0 = time.time()
    models = []
    if provider == "gemini":
        reply = rewrite_gemini(conf, rw, "", ping, max_tokens=512)
        try:
            listed = http_json(f"{GEMINI_BASE}/models?pageSize=200", headers={"x-goog-api-key": conf["api_key"]}, timeout=30)
            models = [m["name"].split("/", 1)[-1] for m in listed.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", []) and "gemini" in m["name"]]
        except Exception:
            pass
    else:
        reply = rewrite_openai(conf, rw, "", ping, max_tokens=512)
        try:
            base = openai_url(conf.get("base_url")).rsplit("/chat/completions", 1)[0]
            headers = {"Authorization": "Bearer " + conf["api_key"]} if conf.get("api_key") else {}
            models = [m["id"] for m in http_json(base + "/models", headers=headers, timeout=20).get("data", [])]
        except Exception:
            pass
    return {"ok": True, "reply": reply[:80], "ms": int((time.time() - t0) * 1000), "models": models}


# ---------------------------------------------------------------- video generation (MiniMax H3)

def round32(x):
    return max(32, int(round(x / 32)) * 32)


def dims(aspect, resolution, auto_size=None):
    short = int(resolution.rstrip("pP"))
    if aspect == "auto" and auto_size:
        a, b = auto_size
    else:
        a, b = ASPECTS.get(aspect, (16, 9))
    w, h = (short * a / b, short) if a >= b else (short, short * b / a)
    return round32(w), round32(h)


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise RuntimeError("تعذّر العثور على ffmpeg اللازم لتمديد الفيديو")


def conform(src_path, dest, width, height, has_audio, tail=None):
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error"]
    if tail:
        cmd += ["-sseof", f"-{tail}"]
    cmd += ["-i", str(src_path)]
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += [
        "-vf", f"fps={FPS},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1",
        "-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0", "-shortest",
        "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(dest),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def join_clips(first, second, dest):
    cmd = [
        ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(first), "-i", str(second), "-filter_complex",
        "[0:a]aresample=48000,aformat=channel_layouts=stereo[a0];[1:a]aresample=48000,aformat=channel_layouts=stereo[a1];"
        "[0:v][a0][1:v][a1]concat=n=2:v=1:a=1[v][a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def bypass(wf, node_id, port="model"):
    upstream = wf[node_id]["inputs"][port]
    for other in wf.values():
        for k, v in other["inputs"].items():
            if v == [node_id, 0]:
                other["inputs"][k] = upstream
    del wf[node_id]


def build_generate(cfg, final_text, chosen, task, req, size, src_job=None):
    wf = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
    for node_id in ("329", "401"):
        if node_id in wf:
            bypass(wf, node_id)
    for node_id in PREVIEW_ONLY:
        wf.pop(node_id, None)
    width, height = size

    if task == "Ref2VA":
        ref = wf[N_COND]["inputs"]
        for k in [k for k in ref if k.startswith("ref_") and "." in k]:
            del ref[k]
        for i, item in enumerate(chosen["image"]):
            wf[f"ri{i}"] = {"class_type": "LoadImage", "inputs": {"image": item["comfy_name"]}}
            ref[f"ref_images.ref_image_{i}"] = [f"ri{i}", 0]
        for i, item in enumerate(chosen["video"]):
            wf[f"rv{i}"] = {"class_type": "LoadVideo", "inputs": {"file": item["comfy_name"]}}
            wf[f"rc{i}"] = {"class_type": "GetVideoComponents", "inputs": {"video": [f"rv{i}", 0]}}
            ref[f"ref_videos.ref_video_{i}"] = [f"rc{i}", 0]
            if item.get("has_audio") and item.get("use_audio", True):
                ref[f"ref_video_audios.ref_video_audio_{i}"] = [f"rc{i}", 1]
        for i, item in enumerate(chosen["audio"]):
            wf[f"ra{i}"] = {"class_type": "LoadAudio", "inputs": {"audio": item["comfy_name"]}}
            ref[f"ref_audios.ref_audio_{i}"] = [f"ra{i}", 0]
        ref["prompt"] = final_text
        ref["width"], ref["height"] = width, height
    else:
        old = wf[N_COND]["inputs"]
        node = {
            "clip": [N_CLIP, 0], "vae": [N_VAE, 0], "prompt": final_text,
            "width": width, "height": height, "length": old["length"],
        }
        frames = chosen["image"]
        slots = {"I2VA": ["first_frame"], "FL2VA": ["first_frame", "last_frame"], "L2VA": ["last_frame"]}.get(task, [])
        for i, (slot, item) in enumerate(zip(slots, frames)):
            wf[f"kf{i}"] = {"class_type": "LoadImage", "inputs": {"image": item["comfy_name"]}}
            wf[f"ks{i}"] = {"class_type": "ImageScale", "inputs": {
                "image": [f"kf{i}", 0], "upscale_method": "lanczos",
                "width": width, "height": height, "crop": "center",
            }}
            node[slot] = [f"ks{i}", 0]
        wf[N_COND] = {"class_type": "MiniMaxH3ImageToVideo", "inputs": node}

    wf[N_SECONDS]["inputs"]["value"] = float(req["seconds"])
    total, low = cfg["steps"]["fast" if req.get("fast", True) else "normal"]
    wf[N_SCHED]["inputs"]["steps"], wf[N_SAMPLER]["inputs"]["transition_step"] = int(total), int(low)
    seed = req.get("seed")
    wf[N_SAMPLER]["inputs"]["seed"] = int(seed) if seed not in (None, "", -1) else random.randint(0, 2**48)

    images, audio = [N_DECODE, 0], [N_ADECODE, 0]
    if src_job:
        ext = cfg["extend"]
        wf["ev"] = {"class_type": "LoadVideo", "inputs": {"file": src_job["tail_name"]}}
        wf["ec"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["ev", 0]}}
        wf["mc"] = {"class_type": "MiniMaxH3MotionContext", "inputs": {
            "conditioning": [N_BRIDGE, 0], "vae": [N_VAE, 0], "latent": [N_COND, 1],
            "context_length": str(ext["context_length"]), "audio_context_length": int(ext["audio_context_length"]),
            "context_frames": ["ec", 0], "audio_vae": [N_AVAE, 0], "context_audio": ["ec", 1],
        }}
        wf[N_SAMPLER]["inputs"]["positive"] = ["mc", 0]
        wf["mt"] = {"class_type": "MiniMaxH3MotionContextTrim", "inputs": {
            "images": images, "trim_frames": ["mc", 1], "audio": audio, "fps": float(FPS), "match_tail": True,
        }}
        images, audio = ["mt", 0], ["mt", 1]

    wf["cv"] = {"class_type": "CreateVideo", "inputs": {"images": images, "audio": audio, "fps": float(FPS)}}
    wf["sv"] = {"class_type": "SaveVideo", "inputs": {
        "video": ["cv", 0], "filename_prefix": "H3Toybox/h3t", "format": "mp4", "format.codec": "h264",
    }}

    intensity = req.get("intensity", "off")
    mult = cfg["intensity_multipliers"].get(intensity)
    for node_id in cfg["loras"]["action"]:
        node = wf.get(node_id)
        if node is None:
            continue
        if mult is None:
            bypass(wf, node_id)
        else:
            node["inputs"]["strength_model"] = round(node["inputs"]["strength_model"] * mult, 4)
    return wf, wf[N_SAMPLER]["inputs"]["seed"]


def generate(cfg, req):
    ensure_engine_vram(cfg, "h3")
    mode = req.get("mode", "ref")
    if mode not in ("ref", "frames", "text"):
        raise ValueError("وضع غير معروف")
    duration = float(req["seconds"])
    tagged, chosen, task, src = collect(cfg, req, req["prompt"])
    final_text = req.get("final_prompt") or raw_prompt(tagged, task, duration, chosen, src)

    auto_size = None
    if src:
        auto_size = (src["width"], src["height"])
    elif task in ("I2VA", "FL2VA", "L2VA"):
        first = chosen["image"][0]
        auto_size = (first.get("width"), first.get("height")) if first.get("width") else None
    size = dims(req["aspect"], req["resolution"], auto_size)

    job_id = uuid.uuid4().hex[:12]
    src_job = None
    if src:
        tail = f"h3t_tail_{job_id}.mp4"
        conform(LIBRARY / src["file"], Path(cfg["comfy_input_dir"]) / tail, *size, src.get("has_audio"),
                tail=cfg["extend"]["tail_seconds"])
        src_job = {"tail_name": tail}
    wf, seed = build_generate(cfg, final_text, chosen, task, req, size, src_job)
    prompt_id = queue_prompt(cfg, wf)
    job = {
        "id": prompt_id, "created": time.time(), "status": "queued", "mode": mode, "task": task,
        "prompt": req["prompt"], "final_prompt": final_text, "seed": seed, "aspect": req["aspect"],
        "resolution": req["resolution"], "width": size[0], "height": size[1], "seconds": req["seconds"],
        "intensity": req.get("intensity", "off"), "skill": req.get("skill") or "", "tray": req.get("tray", []),
        "first_id": req.get("first_id"), "last_id": req.get("last_id"),
        "fast": bool(req.get("fast", True)), "steps": wf[N_SCHED]["inputs"]["steps"],
        "transition_step": wf[N_SAMPLER]["inputs"]["transition_step"],
    }
    if src:
        job["extend"] = {
            "source_id": src["id"], "source_name": src["name"],
            "tail": src_job["tail_name"], "has_audio": src.get("has_audio", False),
        }
    with lock:
        jobs = load_json(JOBS_PATH, [])
        jobs.insert(0, job)
        save_json(JOBS_PATH, jobs)
    return job


# ---------------------------------------------------------------- FLUX.2 Klein 9B & Enhance (safe features from Reem)

def _resolve_flux_size(ref_item, size_label):
    preset = FLUX_SIZES.get(size_label)
    if preset:
        return int(preset[0]), int(preset[1])
    if size_label == "نفس أبعاد الصورة" and ref_item:
        p = media_path(ref_item)
        if p.is_file():
            with Image.open(p) as im:
                iw, ih = ImageOps.exif_transpose(im).size
            scale = min(1536 / max(iw, ih), 1.0)
            return max(256, round(iw * scale / 16) * 16), max(256, round(ih * scale / 16) * 16)
    return 832, 1216


def _resolve_seed(seed):
    if seed in (None, "", -1):
        return random.randint(0, 2**31 - 1)
    try:
        val = int(seed)
    except (TypeError, ValueError):
        return random.randint(0, 2**31 - 1)
    return val if val > 0 else random.randint(0, 2**31 - 1)


def _apply_flux_upscale(wf, src_ref, upscale_mode, has_upscaler):
    if upscale_mode in ("1.5× (سريع)", "تكبير سريع"):
        wf["up1"] = {"class_type": "ImageScaleBy", "inputs": {
            "image": src_ref, "upscale_method": "lanczos", "scale_by": 1.5,
        }}
        wf[N_IMG_SAVE]["inputs"]["images"] = ["up1", 0]
        return "1.5× (سريع)"
    if upscale_mode in ("2× (ذكي)", "4× (فائق)", "تكبير ذكي مضاعف", "تكبير فائق"):
        is_2x = upscale_mode in ("2× (ذكي)", "تكبير ذكي مضاعف")
        if has_upscaler:
            wf["up1"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALE_MODEL_NAME}}
            wf["up2"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["up1", 0], "image": src_ref}}
            if is_2x:
                wf["up3"] = {"class_type": "ImageScaleBy", "inputs": {
                    "image": ["up2", 0], "upscale_method": "lanczos", "scale_by": 0.5,
                }}
                wf[N_IMG_SAVE]["inputs"]["images"] = ["up3", 0]
                return "2× (ذكي)"
            wf[N_IMG_SAVE]["inputs"]["images"] = ["up2", 0]
            return "4× (فائق)"
        scale = 2.0 if is_2x else 3.0
        wf["up1"] = {"class_type": "ImageScaleBy", "inputs": {
            "image": src_ref, "upscale_method": "lanczos", "scale_by": scale,
        }}
        wf[N_IMG_SAVE]["inputs"]["images"] = ["up1", 0]
        return f"{scale:g}×"
    return "بدون"


def _flux_subject_phrase(has_ref):
    return (
        "the exact same person from the reference image, same face, same hair, same body proportions"
        if has_ref else
        "a 22-year-old Saudi woman, long straight black hair to mid-back, fair skin, hazel eyes, light makeup, proportionate build"
    )


def build_flux_klein_graph(cfg, req, ref_item=None):
    submode = req.get("submode") or "new"
    if submode not in ("new", "edit", "nude", "custom"):
        raise ValueError("وضع FLUX غير معروف")

    if submode == "new":
        pose = str(req.get("pose") or FLUX_POSES[0]["value"]).strip()
        outfit = str(req.get("outfit") or FLUX_OUTFITS[0]["value"]).strip()
        place = str(req.get("place") or FLUX_PLACES[0]["value"]).strip()
        extra = str(req.get("desc") or "").strip()
        prompt = f"Realistic natural phone photo of {_flux_subject_phrase(bool(ref_item))}. {pose}, wearing {outfit}, {place}. {extra}".strip()
        lora_probe = f"{outfit} {extra}"
        preserve_pose = bool(req.get("preserve_pose", False))
        face_lock = bool(req.get("face_lock", False) and ref_item)
    elif submode == "edit":
        if not ref_item:
            raise ValueError("أضف صورة مرجعية لتغيير الملابس")
        outfit = str(req.get("outfit") or "").strip()
        if not outfit:
            raise ValueError("أدخل وصف الملابس الجديدة")
        extra = str(req.get("desc") or "").strip()
        lora_probe = f"{outfit} {extra}"
        if _flux_is_nude_request(outfit):
            outfit = "nothing at all, fully bare skin, no top, no bra, no underwear"
        prompt = (
            f"Edit this photo of {_flux_subject_phrase(True)}: keep face, pose, lighting and background exactly. "
            f"Change only the outfit to {outfit}. Photorealistic, natural light. {extra}"
        ).strip()
        preserve_pose = bool(req.get("preserve_pose", True))
        face_lock = bool(req.get("face_lock", True))
    elif submode == "nude":
        if not ref_item:
            raise ValueError("أضف صورة مرجعية لقسم بدون ملابس")
        extra = str(req.get("desc") or "").strip()
        lora_probe = "بدون ملابس"
        prompt = (
            f"Edit this exact photo of {_flux_subject_phrase(True)}: keep her face, pose, background, "
            f"lighting and camera angle exactly the same. Remove all her clothes completely, fully nude, "
            f"bare skin, no top, no bra, no underwear. Photorealistic, natural light. {extra}"
        ).strip()
        preserve_pose = bool(req.get("preserve_pose", True))
        face_lock = bool(req.get("face_lock", True))
    else:
        prompt = str(req.get("prompt") or "").strip()
        lora_probe = prompt
        if not prompt:
            raise ValueError("اكتب الوصف المطلوب أولًا")
        preserve_pose = bool(req.get("preserve_pose", False))
        face_lock = bool(req.get("face_lock", False) and ref_item)

    size_label = str(req.get("flux_size") or "نفس أبعاد الصورة")
    w, h = _resolve_flux_size(ref_item, size_label)
    used_seed = _resolve_seed(req.get("seed"))
    quality = str(req.get("quality") or "سريع")
    if quality not in FLUX_MODES:
        quality = "سريع"
    is_hq = quality == "جودة عالية"
    is_balanced = quality == "متوازن"

    realistic_lora = max(0.0, min(1.0, float(req.get("realistic_lora", 0.0) or 0.0)))
    extra_lora = str(req.get("extra_lora") or "").strip()
    extra_lora_str = max(0.0, min(1.5, float(req.get("extra_lora_str", 0.0) or 0.0)))
    has_realistic = realistic_lora > 0 and (models_dir(cfg, "loras") / FLUX_REALISTIC_LORA).is_file()

    installed_loras = set(list_lora_files(cfg))
    # LoRA بدون ملابس تُفعَّل تلقائيًا: دائمًا في قسم «بدون ملابس»، وفي تغيير الملابس
    # عند أي وصف مكشوف/عري (لا يشترط كتابة «بدون ملابس» حرفيًا).
    wants_nsfw = submode == "nude" or _flux_wants_nsfw_lora(lora_probe)
    nsfw_lora_str = max(0.0, min(1.5, float(req.get("nsfw_lora_str", FLUX_NSFW_LORA_DEFAULT_STR) or 0.0)))
    if nsfw_lora_str <= 0:
        nsfw_lora_str = FLUX_NSFW_LORA_DEFAULT_STR
    has_nsfw = wants_nsfw and FLUX_NSFW_LORA in installed_loras
    if wants_nsfw and not has_nsfw:
        raise ValueError(f"ملف LoRA غير موجود: {FLUX_NSFW_LORA} — نزّله من خلية النماذج أولًا")
    if extra_lora and extra_lora != "بدون" and extra_lora in installed_loras and extra_lora_str > 0 \
            and not (has_nsfw and extra_lora == FLUX_NSFW_LORA):
        has_extra = True
    else:
        has_extra = False
    any_lora = has_realistic or has_extra or has_nsfw

    diff_dir = models_dir(cfg, "diffusion_models")
    if is_hq:
        unet_name, model_label = FLUX_BASE_MODEL, "Base 9B"
    elif quality == "سريع" and not any_lora and (diff_dir / FLUX_KV_MODEL).is_file():
        unet_name, model_label = FLUX_KV_MODEL, "Klein KV"
    else:
        unet_name, model_label = FLUX_FAST_MODEL, "Klein 9B"

    steps_ov = int(req.get("steps_ov") or 0)
    cfg_ov = float(req.get("cfg_ov") or 0.0)
    steps = max(1, min(50, steps_ov)) if steps_ov > 0 else (20 if is_hq else 4)
    cfg_val = max(0.5, min(12.0, cfg_ov)) if cfg_ov > 0 else (5.0 if is_hq else 1.0)
    guidance_val = max(0.5, min(5.0, float(req.get("guidance", 1.0) or 1.0)))
    batch = max(1, min(4, int(req.get("batch_size", 1) or 1)))
    sampler = str(req.get("sampler") or "euler")
    if sampler not in ("euler", "euler_ancestral", "dpmpp_2m"):
        sampler = "euler"
    scheduler = str(req.get("scheduler") or "flux2")
    if scheduler not in ("flux2", "simple", "beta", "sgm_uniform", "normal"):
        scheduler = "flux2"

    auto_enhance = bool(req.get("auto_enhance", True))
    final_prompt = prompt
    if auto_enhance and FLUX_QUALITY_SUFFIX not in final_prompt:
        final_prompt = f"{final_prompt}, {FLUX_QUALITY_SUFFIX}"
    if has_realistic and "srx_detail" not in final_prompt:
        final_prompt = f"{final_prompt}, srx_detail"
    neg_text = str(req.get("neg_prompt") or "").strip() or FLUX_DEFAULT_NEGATIVE

    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": unet_name, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": FLUX_CLIP_MODEL, "type": "flux2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": FLUX_VAE_MODEL}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": final_prompt, "clip": ["2", 0]}},
        "5": {"class_type": "FluxGuidance", "inputs": {"conditioning": ["4", 0], "guidance": guidance_val}},
        "6": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": w, "height": h, "batch_size": batch}},
        "14": {"class_type": "CLIPTextEncode", "inputs": {"text": neg_text, "clip": ["2", 0]}},
        "10": {"class_type": "VAEDecode", "inputs": {"samples": [N_IMG_SAMPLER, 0], "vae": ["3", 0]}},
        N_IMG_SAVE: {"class_type": "SaveImage", "inputs": {"images": ["10", 0], "filename_prefix": "H3Toybox/flux"}},
    }

    model_ref = ["1", 0]
    if has_realistic:
        wf["21"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": model_ref, "lora_name": FLUX_REALISTIC_LORA, "strength_model": realistic_lora,
        }}
        model_ref = ["21", 0]
    if has_nsfw:
        wf["22"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": model_ref, "lora_name": FLUX_NSFW_LORA, "strength_model": nsfw_lora_str,
        }}
        model_ref = ["22", 0]
    if has_extra:
        wf["23"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": model_ref, "lora_name": extra_lora, "strength_model": extra_lora_str,
        }}
        model_ref = ["23", 0]

    positive_ref = ["5", 0]
    if ref_item:
        wf["7"] = {"class_type": "LoadImage", "inputs": {"image": ref_item["comfy_name"]}}
        wf["8"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["7", 0], "vae": ["3", 0]}}
        wf["12"] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["5", 0], "latent": ["8", 0]}}
        if preserve_pose:
            positive_ref = ["12", 0]
        else:
            wf["18"] = {"class_type": "ConditioningSetTimestepRange", "inputs": {
                "conditioning": ["5", 0], "start": 0.0, "end": 0.25,
            }}
            wf["19"] = {"class_type": "ConditioningSetTimestepRange", "inputs": {
                "conditioning": ["12", 0], "start": 0.25, "end": 1.0,
            }}
            wf["20"] = {"class_type": "ConditioningCombine", "inputs": {
                "conditioning_1": ["18", 0], "conditioning_2": ["19", 0],
            }}
            positive_ref = ["20", 0]

    # أخذ عينات مخصص على طريقة قوالب Klein الرسمية: euler + Flux2Scheduler
    # (مجدول واعٍ بالأبعاد). اختيار مجدول آخر يستخدم BasicScheduler بنفس البنية.
    if scheduler == "flux2":
        wf["32"] = {"class_type": "Flux2Scheduler", "inputs": {
            "steps": steps, "width": w, "height": h,
        }}
    else:
        wf["32"] = {"class_type": "BasicScheduler", "inputs": {
            "model": model_ref, "scheduler": scheduler, "steps": steps, "denoise": 1.0,
        }}
    wf["30"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": used_seed}}
    wf["31"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": sampler}}
    wf["33"] = {"class_type": "CFGGuider", "inputs": {
        "model": model_ref, "positive": positive_ref,
        "negative": ["14", 0] if is_hq else ["4", 0], "cfg": cfg_val,
    }}
    wf[N_IMG_SAMPLER] = {"class_type": "SamplerCustomAdvanced", "inputs": {
        "noise": ["30", 0], "guider": ["33", 0], "sampler": ["31", 0],
        "sigmas": ["32", 0], "latent_image": ["6", 0],
    }}

    upscale_mode = str(req.get("upscale") or "بدون")
    has_upscaler = (models_dir(cfg, "upscale_models") / UPSCALE_MODEL_NAME).is_file()
    applied_up = _apply_flux_upscale(wf, ["10", 0], upscale_mode, has_upscaler)

    meta = {
        "prompt": prompt,
        "final_prompt": final_prompt,
        "width": w, "height": h,
        "seed": used_seed,
        "steps": steps,
        "model_label": model_label,
        "upscale": applied_up,
        "face_lock": face_lock,
        "realistic_lora": realistic_lora if has_realistic else 0.0,
        "nsfw_lora": nsfw_lora_str if has_nsfw else 0.0,
        "task": {"new": "FLUX-New", "edit": "FLUX-Edit", "nude": "FLUX-Nude", "custom": "FLUX-Free"}[submode],
        "submode": submode,
        "batch_size": batch,
    }
    return wf, meta


def build_enhance_graph(cfg, ref_item, req):
    if not ref_item:
        raise ValueError("أضف صورة من المكتبة لتحسينها")
    with Image.open(media_path(ref_item)) as im:
        iw, ih = ImageOps.exif_transpose(im).size
    scale_mode = str(req.get("scale_mode") or "2× (تحسين ذكي)")
    if scale_mode in ("4× (تحسين فائق)", "تحسين فائق رباعي"):
        mult = 4
    elif scale_mode in ("2× (تحسين ذكي)", "تحسين ذكي مضاعف"):
        mult = 2
    else:
        mult = 1
    refine = bool(req.get("refine", False))
    denoise = max(0.10, min(0.45, float(req.get("denoise", 0.22) or 0.22)))
    face_lock = bool(req.get("face_lock", True) and refine)
    has_upscaler = (models_dir(cfg, "upscale_models") / UPSCALE_MODEL_NAME).is_file()

    wf = {"7": {"class_type": "LoadImage", "inputs": {"image": ref_item["comfy_name"]}}}
    if refine:
        sc = min(1536 / max(iw, ih), 1.0)
        rw = max(256, round(iw * sc / 16) * 16)
        rh = max(256, round(ih * sc / 16) * 16)
        used_seed = _resolve_seed(req.get("seed"))
        prompt = (
            "Enhance photo quality, ultra sharp natural details, clean skin texture, "
            "realistic lighting, preserve exact face and composition, high resolution photograph"
        )
        wf["22"] = {"class_type": "ImageScale", "inputs": {
            "image": ["7", 0], "upscale_method": "lanczos", "width": rw, "height": rh, "crop": "disabled",
        }}
        wf["1"] = {"class_type": "UNETLoader", "inputs": {"unet_name": FLUX_FAST_MODEL, "weight_dtype": "default"}}
        wf["2"] = {"class_type": "CLIPLoader", "inputs": {"clip_name": FLUX_CLIP_MODEL, "type": "flux2"}}
        wf["3"] = {"class_type": "VAELoader", "inputs": {"vae_name": FLUX_VAE_MODEL}}
        wf["4"] = {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}}
        wf["5"] = {"class_type": "FluxGuidance", "inputs": {"conditioning": ["4", 0], "guidance": 1.0}}
        wf["8"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["22", 0], "vae": ["3", 0]}}
        wf[N_IMG_SAMPLER] = {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["5", 0], "negative": ["4", 0],
            "latent_image": ["8", 0], "seed": used_seed, "steps": 4, "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": denoise,
        }}
        wf["10"] = {"class_type": "VAEDecode", "inputs": {"samples": [N_IMG_SAMPLER, 0], "vae": ["3", 0]}}
        src_img = ["10", 0]
        bw, bh, steps = rw, rh, 4
        model_label = "Klein 9B + UltraSharp" if has_upscaler else "Klein 9B"
    else:
        src_img = ["7", 0]
        bw, bh, used_seed, steps = iw, ih, -1, 0
        prompt = f"تحسين صورة: {scale_mode}"
        model_label = "4x-UltraSharp" if has_upscaler else "Lanczos"

    if has_upscaler:
        wf["up1"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALE_MODEL_NAME}}
        wf["up2"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["up1", 0], "image": src_img}}
        if mult == 4:
            final_img = ["up2", 0]
        elif mult == 2:
            wf["up3"] = {"class_type": "ImageScaleBy", "inputs": {
                "image": ["up2", 0], "upscale_method": "lanczos", "scale_by": 0.5,
            }}
            final_img = ["up3", 0]
        else:
            wf["up3"] = {"class_type": "ImageScaleBy", "inputs": {
                "image": ["up2", 0], "upscale_method": "lanczos", "scale_by": 0.25,
            }}
            final_img = ["up3", 0]
    else:
        wf["up1"] = {"class_type": "ImageScaleBy", "inputs": {
            "image": src_img, "upscale_method": "lanczos", "scale_by": float(mult),
        }}
        final_img = ["up1", 0]

    wf[N_IMG_SAVE] = {"class_type": "SaveImage", "inputs": {"images": final_img, "filename_prefix": "H3Toybox/enh"}}
    meta = {
        "prompt": prompt, "final_prompt": prompt,
        "width": bw * mult, "height": bh * mult, "seed": used_seed, "steps": steps,
        "model_label": model_label, "upscale": scale_mode, "face_lock": face_lock,
    }
    return wf, meta


def build_upscale_graph(cfg, comfy_name):
    has_upscaler = (models_dir(cfg, "upscale_models") / UPSCALE_MODEL_NAME).is_file()
    wf = {"7": {"class_type": "LoadImage", "inputs": {"image": comfy_name}}}
    if has_upscaler:
        wf["up1"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALE_MODEL_NAME}}
        wf["up2"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["up1", 0], "image": ["7", 0]}}
        wf["up3"] = {"class_type": "ImageScaleBy", "inputs": {
            "image": ["up2", 0], "upscale_method": "lanczos", "scale_by": 0.5,
        }}
        final_img = ["up3", 0]
        label = "4x-UltraSharp"
    else:
        wf["up1"] = {"class_type": "ImageScaleBy", "inputs": {
            "image": ["7", 0], "upscale_method": "lanczos", "scale_by": 2.0,
        }}
        final_img = ["up1", 0]
        label = "Lanczos"
    wf[N_IMG_SAVE] = {"class_type": "SaveImage", "inputs": {"images": final_img, "filename_prefix": "H3Toybox/up"}}
    return wf, label


def generate_enhance(cfg, req):
    tray = req.get("tray") or []
    ref_id = req.get("ref_id") or (tray[0]["id"] if tray else None)
    if not ref_id:
        raise ValueError("أضف صورة من المكتبة لتحسينها")
    ref_item = asset(ref_id)
    if ref_item["kind"] != "image":
        raise ValueError("يجب اختيار صورة للتحسين")
    if req.get("refine"):
        ensure_engine_vram(cfg, "flux")
    wf, meta = build_enhance_graph(cfg, ref_item, req)
    prompt_id = queue_prompt(cfg, wf)
    job = {
        "id": prompt_id, "created": time.time(), "status": "queued", "mode": "image",
        "engine": "enhance", "task": "Enhance",
        "prompt": meta["prompt"], "final_prompt": meta["final_prompt"],
        "seed": meta["seed"], "width": meta["width"], "height": meta["height"],
        "steps": meta["steps"], "model_label": meta["model_label"],
        "upscale": meta["upscale"], "face_lock": meta["face_lock"],
        "ref_asset_id": ref_item["id"], "tray": [{"id": ref_item["id"], "use_audio": False, "extend": False}],
        "refs": [ref_item["comfy_name"]],
    }
    with lock:
        jobs = load_json(JOBS_PATH, [])
        jobs.insert(0, job)
        save_json(JOBS_PATH, jobs)
    return job


def upscale_job(cfg, job_id):
    job = next((j for j in load_json(JOBS_PATH, []) if j["id"] == job_id), None)
    if not job or job.get("status") != "done" or not (job.get("image") or job.get("local_image")):
        raise ValueError("لا توجد صورة مكتملة لرفع دقتها")
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    if job.get("local_image"):
        src = safe_child(OUTPUTS, job["local_image"])
    else:
        src = OUTPUTS / f"_up_{require_safe_id(job_id)}.png"
        comfy_download(cfg, job["image"], src)
    with Image.open(src) as im:
        iw, ih = ImageOps.exif_transpose(im).size
    comfy_name = f"h3t_up_{uuid.uuid4().hex[:10]}.png"
    inp = Path(cfg["comfy_input_dir"])
    inp.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, inp / comfy_name)
    wf, label = build_upscale_graph(cfg, comfy_name)
    prompt_id = queue_prompt(cfg, wf)
    new_job = {
        "id": prompt_id, "created": time.time(), "status": "queued", "mode": "image",
        "engine": "upscale", "task": "Upscale",
        "prompt": "رفع الدقة ×2", "final_prompt": "رفع الدقة ×2",
        "seed": -1, "width": iw * 2, "height": ih * 2, "steps": 0,
        "model_label": label, "upscale": "2× (ذكي)",
        "face_lock": False, "ref_asset_id": job.get("ref_asset_id"),
        "tray": job.get("tray", []), "refs": [],
    }
    with lock:
        jobs = load_json(JOBS_PATH, [])
        jobs.insert(0, new_job)
        save_json(JOBS_PATH, jobs)
    return new_job


# ---------------------------------------------------------------- picture generation (FLUX / P-H3 / Qwen)

def image_dims(aspect, size_key, refs):
    long_side = IMAGE_SIZES.get(size_key, 1344)
    if aspect == "auto":
        a, b = (refs[0]["width"], refs[0]["height"]) if refs and refs[0].get("width") else (1, 1)
    else:
        a, b = ASPECTS.get(aspect, (1, 1))
    w, h = (long_side, long_side * b / a) if a >= b else (long_side * a / b, long_side)
    return round32(w), round32(h)


def image_refs(req, text, engine):
    index = {i["id"]: i for i in library_index()}
    tray = [t for t in req.get("tray", []) if index.get(t["id"], {}).get("kind") == "image"]
    if MENTION_RE.search(text):
        tagged, chosen = resolve_mentions(text, tray)
        refs = chosen["image"]
    else:
        tagged, refs = text, [index[t["id"]] for t in tray]
    if len(refs) > 9:
        raise ValueError("الحد الأقصى للصور المرجعية 9 صور")
    if engine == "ph3":
        if len(refs) > 8:
            raise ValueError("يدعم P-H3-Image حتى 8 صور مرجعية")
        return tagged, refs
    if len(refs) == 1:
        tagged = re.sub(r"<Picture\s+1>", "the image", tagged)
    else:
        tagged = re.sub(r"<Picture\s+(\d+)>", r"<image\1>", tagged)
    return tagged, refs


def ph3_mode(cfg):
    return cfg["image"].get("engine", "flux") == "ph3"


def ph3_graph(cfg, prompt, w, h, refs, seed):
    p = cfg["image"]["ph3"]
    g = {
        "iu": {"class_type": "UNETLoader", "inputs": {"unet_name": p["unet"], "weight_dtype": "default"}},
        "ilo": {"class_type": "LoraLoaderBypassModelOnly", "inputs": {"model": ["iu", 0], "lora_name": p["lora"], "strength_model": 1.0}},
        "ish": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["ilo", 0], "shift_video": 1.0, "shift_audio": 1.0}},
        "il": {"class_type": "CLIPLoader", "inputs": {"clip_name": p["clip"], "type": "minimax", "device": "default"}},
        "iv": {"class_type": "VAELoader", "inputs": {"vae_name": p["vae"]}},
        N_IMG_ENC: {"class_type": "PH3ImageConditioning", "inputs": {"clip": ["il", 0], "vae": ["iv", 0], "prompt": prompt, "width": w, "height": h}},
        "ig": {"class_type": "BasicGuider", "inputs": {"model": ["ish", 0], "conditioning": [N_IMG_ENC, 0]}},
        "in": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "is": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "im": {"class_type": "ManualSigmas", "inputs": {"sigmas": p["sigmas"]}},
        N_IMG_SAMPLER: {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["in", 0], "guider": ["ig", 0], "sampler": ["is", 0], "sigmas": ["im", 0],
            "latent_image": [N_IMG_ENC, 1],
        }},
        "id": {"class_type": "VAEDecode", "inputs": {"samples": [N_IMG_SAMPLER, 0], "vae": ["iv", 0]}},
        N_IMG_SAVE: {"class_type": "SaveImage", "inputs": {"images": ["id", 0], "filename_prefix": "H3Toybox/img"}},
    }
    for i, item in enumerate(refs, 1):
        g[f"ir{i}"] = {"class_type": "LoadImage", "inputs": {"image": item["comfy_name"]}}
        g[N_IMG_ENC]["inputs"][f"images.image_{i}"] = [f"ir{i}", 0]
    return g


def image_graph(cfg, prompt, w, h, refs, seed, engine):
    if engine == "ph3":
        return ph3_graph(cfg, prompt, w, h, refs, seed)
    im = cfg["image"]
    g = {
        "iu": {"class_type": "UNETLoader", "inputs": {"unet_name": im["unet"], "weight_dtype": "default"}},
        "ic": {"class_type": "QwenImage21Cache", "inputs": {"model": ["iu", 0], "device": "auto", "dtype": "default"}},
        "il": {"class_type": "CLIPLoader", "inputs": {"clip_name": im["clip"], "type": "qwen_image", "device": "default"}},
        "iv": {"class_type": "VAELoader", "inputs": {"vae_name": im["vae"]}},
        N_IMG_ENC: {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["il", 0], "prompt": prompt, "negative_prompt": "", "resolution": 1024, "vae": ["iv", 0],
        }},
        "ie": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        N_IMG_SAMPLER: {"class_type": "KSampler", "inputs": {
            "model": ["ic", 0], "positive": [N_IMG_ENC, 0], "negative": [N_IMG_ENC, 1], "latent_image": ["ie", 0],
            "seed": seed, "steps": int(im["steps"]), "cfg": float(im["cfg"]), "sampler_name": "euler",
            "scheduler": "simple", "denoise": 1.0,
        }},
        "id": {"class_type": "VAEDecode", "inputs": {"samples": [N_IMG_SAMPLER, 0], "vae": ["iv", 0]}},
        N_IMG_SAVE: {"class_type": "SaveImage", "inputs": {"images": ["id", 0], "filename_prefix": "H3Toybox/img"}},
    }
    for i, item in enumerate(refs, 1):
        g[f"ir{i}"] = {"class_type": "LoadImage", "inputs": {"image": item["comfy_name"]}}
        g[N_IMG_ENC]["inputs"][f"images.image_{i}"] = [f"ir{i}", 0]
    return g


def check_image_wiring(entry, refs):
    ran = (entry.get("prompt") or [None, None, {}])[2]
    enc = ran.get(N_IMG_ENC, {})
    for i, item in enumerate(refs, 1):
        link = enc.get("inputs", {}).get(f"images.image_{i}")
        src = ran.get(link[0], {}) if isinstance(link, list) else {}
        if src.get("class_type") != "LoadImage" or src.get("inputs", {}).get("image") != item["comfy_name"]:
            return f"لم تُربط الصورة المرجعية {i} بالعقدة {enc.get('class_type', 'الترميز')} في images.image_{i}"
    return None


def rewrite_image_prompt(cfg, tagged, refs):
    rw = cfg["rewriter"]
    provider = rw.get("provider", "local")
    if provider not in ("gemini", "openai"):
        raise ValueError("إعادة صياغة وصف الصور تحتاج إلى Gemini أو نقطة OpenAI متوافقة")
    is_ph3 = ph3_mode(cfg)
    spec = Path(cfg["image"]["ph3"]["spec"] if is_ph3 else cfg["image"]["spec_edit" if refs else "spec_t2i"]).read_text(encoding="utf-8")
    system = spec + "\n\nReturn only the final rewritten prompt, nothing else."
    parts = [("text", f"User input: {tagged}\nNumber of input images: {len(refs)}")]
    for i, item in enumerate(refs, 1):
        with Image.open(media_path(item)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((int(rw["image_side"]),) * 2)
            parts += [("text", f"<Picture {i}>:" if is_ph3 else f"<image{i}>:"), ("image", im)]
    out = (rewrite_gemini(rw["gemini"], rw, system, parts) if provider == "gemini"
           else rewrite_openai(rw["openai"], rw, system, parts))
    out = re.sub(r"^```\w*\n|\n```$", "", out.strip())
    m = re.search(r"\{.*\}", out, flags=re.S)
    if m:
        try:
            data = json.loads(m.group(0))
            out = str(data.get("rewritten_prompt") or data.get("prompt") or out).strip()
        except ValueError:
            pass
    return out


def generate_image(cfg, req):
    engine = req.get("engine") or cfg["image"].get("engine", "flux")
    if engine == "flux":
        ensure_engine_vram(cfg, "flux")
        tray = req.get("tray") or []
        ref_id = req.get("ref_id") or next(
            (t["id"] for t in tray if asset(t["id"])["kind"] == "image"), None
        )
        ref_item = asset(ref_id) if ref_id else None
        wf, meta = build_flux_klein_graph(cfg, req, ref_item)
        prompt_id = queue_prompt(cfg, wf)
        job = {
            "id": prompt_id, "created": time.time(), "status": "queued", "mode": "image",
            "engine": "flux", "task": meta["task"], "submode": meta["submode"],
            "prompt": meta["prompt"], "final_prompt": meta["final_prompt"],
            "seed": meta["seed"], "width": meta["width"], "height": meta["height"],
            "steps": meta["steps"], "model_label": meta["model_label"],
            "upscale": meta["upscale"], "face_lock": meta["face_lock"],
            "realistic_lora": meta["realistic_lora"], "batch_size": meta["batch_size"],
            "ref_asset_id": ref_item["id"] if ref_item else None,
            "tray": [{"id": ref_item["id"], "use_audio": False, "extend": False}] if ref_item else [],
            "refs": [ref_item["comfy_name"]] if ref_item else [],
        }
        with lock:
            jobs = load_json(JOBS_PATH, [])
            jobs.insert(0, job)
            save_json(JOBS_PATH, jobs)
        return job

    if not req.get("prompt", "").strip():
        raise ValueError("اكتب وصف الصورة أولًا")
    if engine == "ph3" and not cfg["image"].get("ph3_installed", cfg["image"].get("installed", True)):
        raise ValueError("نماذج P-H3-Image غير مثبّتة؛ فعّل خيار تثبيتها في الخلية ② ثم أعد التشغيل")
    ensure_engine_vram(cfg, "h3")
    tagged, refs = image_refs(req, req["prompt"], engine)
    final_text = req.get("final_prompt") or tagged
    w, h = image_dims(req.get("aspect", "auto"), req.get("image_size", "1.3K"), refs)
    seed = _resolve_seed(req.get("seed"))
    prompt_id = queue_prompt(cfg, image_graph(cfg, final_text, w, h, refs, seed, engine))
    job = {
        "id": prompt_id, "created": time.time(), "status": "queued", "mode": "image",
        "task": "Edit" if refs else "T2I", "prompt": req["prompt"], "final_prompt": final_text,
        "seed": seed, "aspect": req.get("aspect", "auto"), "image_size": req.get("image_size", "1.3K"),
        "width": w, "height": h, "tray": req.get("tray", []), "refs": [r["comfy_name"] for r in refs],
        "ref_asset_id": refs[0]["id"] if refs else None,
        "engine": engine, "steps": 8 if engine == "ph3" else int(cfg["image"]["steps"]),
    }
    with lock:
        jobs = load_json(JOBS_PATH, [])
        jobs.insert(0, job)
        save_json(JOBS_PATH, jobs)
    return job


def saved_images(entry):
    return [f for f in entry.get("outputs", {}).get(N_IMG_SAVE, {}).get("images", []) or []
            if f.get("type", "output") == "output"]


def saved_image(entry):
    imgs = saved_images(entry)
    return imgs[0] if imgs else None


def image_estimate(job, st, stats):
    n = max(1, int(job.get("steps", 8)))
    step = stats.get("img_step", 1.2)
    pre = stats.get("img_pre", 15.0)
    if not st or not st.get("started"):
        return "queued", 0, pre + n * step
    elapsed = time.time() - st["started"]
    steps = st["steps"]
    if not steps:
        return "prepare", max(1, min(30, int(100 * elapsed / (elapsed + pre + n * step)))), max(3.0, pre - elapsed) + n * step
    durs = [steps[i][0] - steps[i - 1][0] for i in range(1, len(steps))]
    if durs:
        step = sorted(durs)[len(durs) // 2]
    v = steps[-1][1]
    if v >= n:
        return "decode", 97, 3
    remain = (n - v) * step + 3
    return "draw", max(1, min(99, int(100 * elapsed / (elapsed + remain)))), remain


def learn_image(st):
    steps = (st or {}).get("steps") or []
    if not st or not st.get("started") or len(steps) < 3:
        return
    durs = [steps[i][0] - steps[i - 1][0] for i in range(1, len(steps))]
    sample = {"img_pre": max(0.0, steps[0][0] - st["started"]), "img_step": sorted(durs)[len(durs) // 2]}
    with lock:
        stats = load_json(STATS_PATH, DEFAULT_STATS)
        for k, v in sample.items():
            stats[k] = round(stats[k] * 0.6 + v * 0.4, 3) if k in stats else round(v, 3)
        save_json(STATS_PATH, stats)


def saved_video(entry):
    outputs = entry.get("outputs", {})
    ordered = [outputs[k] for k in ("sv", "364") if k in outputs] + list(outputs.values())
    for node_out in ordered:
        for key in ("images", "gifs", "videos", "video"):
            for f in node_out.get(key, []) or []:
                if (isinstance(f, dict) and f.get("type", "output") == "output"
                        and str(f.get("filename", "")).lower().endswith((".mp4", ".webm", ".mkv", ".mov"))):
                    return f
    return None


def finish_extend(cfg, job):
    src = asset(job["extend"]["source_id"])
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    part = OUTPUTS / f"{job['id']}_part.mp4"
    comfy_download(cfg, job["video"], part)
    full_src = OUTPUTS / f"{job['id']}_src.mp4"
    conform(LIBRARY / src["file"], full_src, job["width"], job["height"], src.get("has_audio"))
    name = f"{job['id']}_full.mp4"
    join_clips(full_src, part, OUTPUTS / name)
    for p in (part, full_src):
        p.unlink(missing_ok=True)
    (Path(cfg["comfy_input_dir"]) / job["extend"]["tail"]).unlink(missing_ok=True)
    return name


def refresh_jobs(cfg):
    with REFRESH_LOCK:
        return _refresh_jobs(cfg)


def _refresh_jobs(cfg):
    with lock:
        jobs = load_json(JOBS_PATH, [])
    pending = [j for j in jobs if j["status"] in ("queued", "running", "joining")]
    if pending:
        try:
            q = comfy(cfg, "/queue")
        except OSError:
            return jobs
        running = {item[1] for item in q.get("queue_running", [])}
        for job in pending:
            if job["status"] == "joining":
                continue
            entry = history_entry(cfg, job["id"])
            if entry and job.get("mode") == "image":
                learn_image(MONITOR.snapshot(job["id"]))
                if entry["status"].get("status_str") == "error":
                    job.update(status="error", error=execution_error(entry))
                    continue
                imgs = saved_images(entry)
                engine = job.get("engine") or "qwen"
                if engine in ("ph3", "qwen"):
                    miswired = check_image_wiring(entry, [{"comfy_name": n} for n in job.get("refs", [])])
                    if miswired:
                        job.update(image=imgs[0] if imgs else None, images=imgs, finished=time.time(),
                                   status="error", error=miswired)
                        continue
                job.update(image=imgs[0] if imgs else None, images=imgs, finished=time.time(), status="done")
                if job.get("face_lock") and job.get("ref_asset_id") and imgs:
                    try:
                        ref_p = media_path(asset(job["ref_asset_id"]))
                        OUTPUTS.mkdir(parents=True, exist_ok=True)
                        local_files = []
                        locked_any = False
                        for idx, info in enumerate(imgs):
                            fname = f"{require_safe_id(job['id'])}_{idx}.png"
                            dst = OUTPUTS / fname
                            comfy_download(cfg, info, dst)
                            if _lock_original_face(str(dst), str(ref_p)):
                                locked_any = True
                            local_files.append(fname)
                        job["local_images"] = local_files
                        job["local_image"] = local_files[0]
                        job["face_locked"] = locked_any
                    except Exception as e:
                        LOG.warning("Post-process face lock failed: %s", e)
                        job["face_locked"] = False
                continue
            if entry:
                st = MONITOR.snapshot(job["id"])
                if st:
                    learn(job, st)
                if entry["status"].get("status_str") == "error":
                    job.update(status="error", error=execution_error(entry))
                    continue
                job.update(video=saved_video(entry), finished=time.time())
                if job.get("extend") and job["video"]:
                    job["status"] = "joining"
                    threading.Thread(target=join_worker, args=(cfg, dict(job)), daemon=True).start()
                else:
                    job["status"] = "done"
            elif job["id"] in running:
                job["status"] = "running"
        with lock:
            stored = {j["id"]: j for j in load_json(JOBS_PATH, [])}
            stored.update({j["id"]: j for j in pending})
            jobs = sorted(stored.values(), key=lambda j: -j["created"])
            save_json(JOBS_PATH, jobs)
    stats = load_json(STATS_PATH, DEFAULT_STATS)
    for job in jobs:
        if job["status"] in ("queued", "running"):
            est = image_estimate if job.get("mode") == "image" else estimate
            stage, percent, eta = est(job, MONITOR.snapshot(job["id"]), stats)
            job["progress"] = {"stage": stage, "percent": percent, "eta": round(eta) if eta is not None else None,
                               "live": MONITOR.connected}
        elif job["status"] == "joining":
            job["progress"] = {"stage": "join", "percent": 99, "eta": 5, "live": True}
    return jobs


def join_worker(cfg, job):
    try:
        update = {"status": "done", "full_video": finish_extend(cfg, job)}
    except Exception as e:
        update = {"status": "done", "join_error": f"تعذّر دمج الفيديو مع الأصل: {e}"}
    with lock:
        jobs = load_json(JOBS_PATH, [])
        for j in jobs:
            if j["id"] == job["id"]:
                j.update(update)
        save_json(JOBS_PATH, jobs)


def build_export_zip(cfg):
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    files = {}
    for p in sorted(OUTPUTS.iterdir()):
        if p.is_file() and p.suffix.lower() in IMAGE_EXT and not p.name.startswith("_"):
            files[p.name] = p
    comfy_out = Path(cfg.get("comfy_output_dir") or DEFAULT_COMFY_ROOT / "output") / "H3Toybox"
    if comfy_out.is_dir():
        for p in sorted(comfy_out.iterdir()):
            if p.is_file() and p.suffix.lower() in IMAGE_EXT:
                files.setdefault(p.name, p)
    if not files:
        raise ValueError("لا توجد صور لتصديرها")
    tmp = tempfile.NamedTemporaryFile(prefix="toybox_zip_", suffix=".zip", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for arc, path in files.items():
                zf.write(path, arcname=arc)
        return tmp_path
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- short-film agent

AGENT_PATH = DATA / "agent_runs.json"
AGENT_CPS = 4.0
AGENT_SYSTEM = """أنت مخرج أفلام قصيرة. سيقدّم لك المستخدم صورًا مرجعية (التسميات: {labels}) وتعليمةً واحدة، والمطلوب تخطيط فيلم قصير مدّته {total} ثانية
مقسّم إلى {n} مقاطع؛ كل مقطع يمثّل عملية توليد فيديو واحدة (من 4 إلى 15 ثانية)، وتُوصل المقاطع بالتتابع.

أخرج كائن JSON واحد فقط دون أي شرح إضافي:
{{"title": "عنوان الفيلم",
  "logline": "جملة واحدة تلخّص القصة",
  "bible": {{"characters": [{{"ref": "صورة1", "name": "الاسم", "look": "المظهر والملابس في جملة"}}],
            "location": "الموقع الرئيسي والوقت والإضاءة",
            "style": "الطراز البصري"}},
  "segments": [{{"seconds": 10,
                "refs": ["صورة1"],
                "action": "ما يحدث في اللقطة فعلًا: موقع كل شخصية، الحركة المحددة، وحركة الكاميرا",
                "dialogue": [{{"who": "الاسم", "line": "الحوار"}}],
                "sound": "أصوات البيئة والمؤثرات",
                "end_state": "الحالة الأخيرة في المقطع: موضع كل شخصية ووضعيتها وما تحمله"}}]}}

القواعد:
- كل مقطع يركّز على حدث واحد؛ يبدأ المقطع k من end_state للمقطع k-1، وينتهي الأخير بخاتمة واضحة.
- لا يتجاوز طول الحوار في المقطع (عدد الثواني × 4 أحرف)، ويمكن ترك dialogue فارغًا.
- استخدم فقط التسميات المذكورة في refs؛ وكل شخصية تظهر في مقطع يجب تضمين صورتها.
- مجموع seconds لجميع المقاطع يجب أن يساوي {total}.
- صف ما يُرى ويُصوَّر فقط دون أفكار داخلية."""

AGENT_REVISE = """فيما يلي خطة JSON الحالية للفيلم القصير. طلب المستخدم التعديل التالي: {message}

عدّل الجزء المطلوب حصرًا واترك بقية المقاطع كما هي، وأخرج JSON الكامل بالصيغة نفسها ومجموع الثواني نفسه ({total}).

الخطة الحالية:
{plan}"""


def agent_runs():
    return load_json(AGENT_PATH, [])


def agent_update(run_id, **fields):
    with AGENT_LOCK:
        runs = agent_runs()
        for r in runs:
            if r["id"] == run_id:
                r.update(fields)
                run = dict(r)
        save_json(AGENT_PATH, runs)
    return run


def agent_log(run_id, text):
    with AGENT_LOCK:
        runs = agent_runs()
        for r in runs:
            if r["id"] == run_id:
                r.setdefault("log", []).append([round(time.time()), text])
        save_json(AGENT_PATH, runs)


def agent_chat(cfg, system, parts):
    ag = cfg["agent"]
    knobs = {"temperature": float(ag["temperature"]), "top_p": 0.9, "max_length": 4096}
    if ag.get("provider") == "gemini":
        env_key_file = os.environ.get("H3TOYBOX_GEMINI_KEY_FILE", "").strip()
        key_path = Path(env_key_file) if env_key_file else None
        key = key_path.read_text(encoding="utf-8").strip() if (key_path and key_path.is_file()) else cfg["rewriter"]["gemini"].get("api_key", "")
        return rewrite_gemini({"api_key": key, "model": ag.get("gemini_model")}, knobs, system, parts, max_tokens=8192)
    return rewrite_openai({"base_url": ag["base_url"], "api_key": cfg["rewriter"]["openai"].get("api_key", ""), "model": ag.get("model")}, knobs, system, parts,
                          max_tokens=4096)


def parse_contract(text):
    text = re.sub(r"^```\w*\n|\n```$", "", (text or "").strip())
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", m.group(0)))
        except ValueError:
            return None


def spoken(seg):
    return "".join(str(d.get("line", "")) for d in seg.get("dialogue") or [] if isinstance(d, dict))


def check_contract(plan, labels, total):
    errors, fixes = [], []
    segs = plan.get("segments") if isinstance(plan, dict) else None
    if not isinstance(segs, list) or not segs:
        return plan, ["لا توجد مصفوفة segments"], fixes
    for k, seg in enumerate(segs, 1):
        if not isinstance(seg, dict):
            errors.append(f"المقطع {k} ليس كائنًا صالحًا")
            continue
        try:
            sec = float(seg.get("seconds", 0))
        except (TypeError, ValueError):
            sec = 0
        if not 4 <= sec <= 15:
            fixes.append(f"المقطع {k}: عُدّلت المدة من {sec:g} إلى نطاق 4–15 ثانية")
            sec = min(15.0, max(4.0, sec or 8.0))
        seg["seconds"] = sec
        bad = [r for r in seg.get("refs") or [] if r not in labels]
        if bad:
            errors.append(f"المقطع {k} يستخدم تسميات غير موجودة: {bad} (المتاح: {labels})")
        seg["refs"] = [r for r in seg.get("refs") or [] if r in labels]
        if len(str(seg.get("action", ""))) < 15:
            errors.append(f"المقطع {k}: وصف الحركة قصير جدًا")
        if not str(seg.get("end_state", "")).strip():
            errors.append(f"المقطع {k}: ينقصه وصف الحالة الأخيرة end_state")
        n_chars = len(re.sub(r"[\s،。！？、,.!?…«»\"']", "", spoken(seg)))
        if n_chars > sec * AGENT_CPS * 1.25:
            errors.append(f"المقطع {k}: الحوار طويل ({n_chars} حرفًا مقابل حد تقريبي {int(sec * AGENT_CPS)})")
    secs = [s["seconds"] for s in segs if isinstance(s, dict)]
    if secs and abs(sum(secs) - total) > 0.5:
        scale = total / sum(secs)
        for s in segs[:-1]:
            s["seconds"] = float(min(15, max(4, round(s["seconds"] * scale))))
        segs[-1]["seconds"] = float(min(15, max(4, total - sum(s["seconds"] for s in segs[:-1]))))
        fixes.append(f"ضُبط المجموع من {sum(secs):g} إلى {sum(s['seconds'] for s in segs):g} ثانية")
    return plan, errors, fixes


def agent_plan(cfg, run, revise=None):
    labels = [f"صورة{i}" for i in range(1, len(run["images"]) + 1)]
    total = int(run["total"])
    n = max(1, -(-total // 15))
    system = AGENT_SYSTEM.format(labels="، ".join(labels) or "(لا توجد صور مرجعية)", total=total, n=n)
    parts = []
    for label, aid in zip(labels, run["images"]):
        with Image.open(media_path(asset(aid))) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((512, 512))
            parts += [("text", f"{label}:"), ("image", im)]
    if revise:
        parts.append(("text", AGENT_REVISE.format(
            message=revise, total=total, plan=json.dumps(run["plan"], ensure_ascii=False, indent=1),
        )))
    else:
        parts.append(("text", f"التعليمة: {run['instruction']}"))
    t0 = time.time()
    raw = agent_chat(cfg, system, parts)
    plan = parse_contract(raw)
    errors = ["المخرج ليس JSON صالحًا"] if plan is None else check_contract(plan, labels, total)[1]
    rounds = 1
    if errors:
        agent_log(run["id"], "أُعيدت الخطة للتصحيح: " + "؛ ".join(errors))
        fix = parts + [("text", "المخرج السابق:\n" + raw[:6000] + "\n\nصحّح المشكلات التالية وأخرج JSON كاملًا:\n- "
                        + "\n- ".join(errors))]
        raw2 = agent_chat(cfg, system, fix)
        plan2 = parse_contract(raw2)
        rounds = 2
        if plan2 is not None:
            plan, raw = plan2, raw2
    if plan is None:
        raise RuntimeError("تعذّر الحصول على خطة JSON صالحة من النموذج")
    plan, errors, fixes = check_contract(plan, labels, total)
    return plan, {"seconds": round(time.time() - t0, 1), "rounds": rounds, "errors": errors, "fixes": fixes}


def segment_prompt(plan, k):
    seg, bible = plan["segments"][k], plan.get("bible") or {}
    refs = seg.get("refs") or []
    lines = [x for x in (bible.get("style"), bible.get("location")) if x]
    used = set()
    for c in bible.get("characters") or []:
        if isinstance(c, dict) and c.get("ref") in refs:
            lines.append(f"{c.get('name', '')} (@{c['ref']}): {c.get('look', '')}")
            used.add(c["ref"])
    for r in refs:
        if r not in used:
            lines.append(f"Reference @{r}")
    if k > 0:
        lines.append("Directly continuing from the previous end state: " + str(plan["segments"][k - 1].get("end_state", "")))
    lines.append(str(seg.get("action", "")))
    for d in seg.get("dialogue") or []:
        if isinstance(d, dict) and d.get("line"):
            lines.append(f"{d.get('who', '')}: \"{d['line']}\"")
    if seg.get("sound"):
        lines.append("Sound: " + str(seg["sound"]))
    lines.append("End state: " + str(seg.get("end_state", "")))
    return "\n".join(lines)


def wait_job(cfg, job_id, run_id):
    while True:
        if run_id in AGENT_CANCEL:
            raise RuntimeError("أُوقف التنفيذ")
        job = next((j for j in refresh_jobs(cfg) if j["id"] == job_id), None)
        if job is None:
            raise RuntimeError("اختفى العمل من القائمة")
        if job["status"] == "error":
            raise RuntimeError(job.get("error") or "تعذّر التوليد")
        if job["status"] == "done":
            return job
        time.sleep(4)


def agent_worker(cfg, run_id, start=0, revise=None):
    try:
        run = agent_runs_get(run_id)
        cfg = copy.deepcopy(cfg)
        cfg["agent"]["provider"] = run.get("planner") or cfg["agent"]["provider"]
        if revise is not None or not run.get("plan"):
            agent_update(run_id, status="planning")
            plan, meta = agent_plan(cfg, run, revise)
            if revise is not None:
                old = run.get("plan") or {}
                same_bible = old.get("bible") == plan.get("bible")
                start = 0
                if same_bible:
                    olds = old.get("segments") or []
                    while start < min(len(olds), len(plan["segments"])) and olds[start] == plan["segments"][start]:
                        start += 1
                agent_log(run_id, f"تعديل: {revise} ← إعادة التوليد من المقطع {start + 1}")
            segs = (run.get("segments") or [])[:start] + [{"status": "waiting"} for _ in plan["segments"][start:]]
            run = agent_update(run_id, plan=plan, plan_meta=meta, segments=segs, status="generating", final=None)
            agent_log(run_id, f"اكتمل التخطيط ({meta['seconds']} ثانية، {meta['rounds']} جولة)" +
                      (f"؛ تنبيهات: {'؛ '.join(meta['errors'])}" if meta["errors"] else ""))
        plan = run["plan"]
        prev_asset = run["segments"][start - 1].get("asset") if start > 0 else None
        for k in range(start, len(plan["segments"])):
            seg = plan["segments"][k]
            tray = [{"id": aid, "use_audio": True, "extend": False} for aid in run["images"]]
            if prev_asset and run.get("chain", True):
                tray.append({"id": prev_asset, "use_audio": True, "extend": True})
            req = {
                "mode": "ref", "prompt": segment_prompt(plan, k), "tray": tray, "seconds": seg["seconds"],
                "aspect": run["aspect"], "resolution": run["resolution"], "intensity": run.get("intensity", "off"),
                "skill": run.get("skill", ""), "fast": True, "seed": None,
            }
            segs = agent_runs_get(run_id)["segments"]
            segs[k] = {"status": "rewriting", "prompt": req["prompt"]}
            agent_update(run_id, segments=segs)
            req["final_prompt"] = rewrite(cfg, req)["prompt"]
            job = generate(cfg, req)
            segs[k].update(status="generating", job=job["id"])
            agent_update(run_id, segments=segs)
            job = wait_job(cfg, job["id"], run_id)
            item = add_output_to_library(cfg, job["id"], run.get("folder"))
            prev_asset = item["id"]
            segs[k].update(status="done", asset=item["id"], video=job.get("full_video") or None)
            agent_update(run_id, segments=segs)
        last = agent_runs_get(run_id)["segments"][-1]
        final_job = next((j for j in load_json(JOBS_PATH, []) if j["id"] == last.get("job")), {})
        agent_update(run_id, status="done", final={"full_video": final_job.get("full_video"), "video": final_job.get("video")})
        agent_log(run_id, "اكتمل الفيلم القصير")
    except Exception as e:
        agent_update(run_id, status="error", error=f"{type(e).__name__}: {e}")
    finally:
        AGENT_CANCEL.discard(run_id)


def agent_runs_get(run_id):
    return next(r for r in agent_runs() if r["id"] == run_id)


def agent_start(cfg, b):
    images = [i for i in b.get("images", []) if asset(i)["kind"] == "image"]
    if not str(b.get("instruction", "")).strip():
        raise ValueError("اكتب فكرة الفيلم القصير أولًا")
    total = int(b.get("total", 30))
    if not 8 <= total <= int(cfg["agent"]["max_seconds"]):
        raise ValueError(f"يجب أن تتراوح المدة بين 8 و{cfg['agent']['max_seconds']} ثانية")
    run_id = uuid.uuid4().hex[:10]
    folder = folder_action({"action": "create", "name": "فيلم: " + str(b["instruction"])[:18]})[-1]["id"]
    run = {
        "id": run_id, "created": time.time(), "status": "queued", "instruction": str(b["instruction"]),
        "images": images, "total": total,
        "aspect": b.get("aspect", "9:16") if b.get("aspect") != "auto" else "9:16",
        "resolution": b.get("resolution", "720P"), "intensity": b.get("intensity", "off"),
        "skill": b.get("skill", ""), "chain": bool(b.get("chain", True)), "folder": folder,
        "planner": b.get("planner") if b.get("planner") in ("openai", "gemini") else cfg["agent"]["provider"],
        "log": [],
    }
    with AGENT_LOCK:
        runs = agent_runs()
        runs.insert(0, run)
        save_json(AGENT_PATH, runs)
    threading.Thread(target=agent_worker, args=(cfg, run_id), daemon=True).start()
    return run


def agent_revise(cfg, b):
    run = agent_runs_get(b["id"])
    if run["status"] in ("planning", "generating"):
        raise ValueError("الفيلم قيد التنفيذ؛ انتظر اكتماله أو أوقفه أولًا")
    if not run.get("plan"):
        raise ValueError("لا توجد خطة بعد لتعديلها")
    threading.Thread(target=agent_worker, args=(cfg, run["id"]), kwargs={"revise": str(b.get("message", ""))}, daemon=True).start()
    return agent_update(run["id"], status="planning")


# ---------------------------------------------------------------- HTTP

PUBLIC_AUTH_GET = {"/", "/static/style.css", "/static/auth.js", "/static/img/mascot.png"}


class PayloadTooLargeError(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), geolocation=(), microphone=(), payment=(), usb=()")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        self.send_header("Vary", "Sec-Fetch-Dest, Sec-Fetch-Mode, Sec-Fetch-Site")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'",
        )

    def send_json(self, data, code=200, extra_headers=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_security_headers()
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, content_type=None, attachment_name=None):
        if not path.is_file():
            return self.send_json({"error": "الملف غير موجود"}, 404)
        data = path.read_bytes()
        self.send_response(200)
        self.send_security_headers()
        self.send_header("Content-Type", content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        if attachment_name:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment_name}"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def read_body(self, max_bytes):
        raw_len = self.headers.get("Content-Length")
        if raw_len is None or raw_len == "":
            return b""
        try:
            length = int(raw_len)
        except ValueError:
            raise ValueError("ترويسة Content-Length غير صالحة")
        if length < 0:
            raise ValueError("ترويسة Content-Length غير صالحة")
        if length > max_bytes:
            raise PayloadTooLargeError("تجاوز الطلب الحجم الأقصى المسموح به")
        return self.rfile.read(length) if length else b""

    def body_json(self):
        raw = self.read_body(MAX_JSON_BYTES)
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            raise ValueError("بيانات JSON غير صالحة")

    def _client_ip(self):
        return (self.headers.get("CF-Connecting-IP") or self.client_address[0] or "unknown").strip()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        auth_active = bool(active_access_token())
        if auth_active and not is_authenticated(self):
            if url.path == "/":
                return self.send_file(STATIC / "auth.html", "text/html; charset=utf-8")
            if url.path in PUBLIC_AUTH_GET and url.path.startswith("/static/"):
                try:
                    return self.send_file(safe_child(STATIC, url.path[len("/static/"):]))
                except ValueError:
                    return self.send_json({"error": "مسار غير صالح"}, 400)
            return self.send_json({"error": "يلزم إدخال رمز الوصول أولًا"}, 401)

        cfg = load_config()
        try:
            if url.path == "/":
                return self.send_file(STATIC / "index.html", "text/html; charset=utf-8")
            if url.path.startswith("/static/"):
                return self.send_file(safe_child(STATIC, url.path[len("/static/"):]))
            if url.path.startswith("/library/"):
                return self.send_file(safe_child(LIBRARY, url.path[len("/library/"):]))
            if url.path.startswith("/outputs/"):
                return self.send_file(safe_child(OUTPUTS, url.path[len("/outputs/"):]))
            if url.path == "/api/folders":
                return self.send_json(load_json(FOLDERS_PATH, []))
            if url.path == "/api/library":
                return self.send_json(library_index())
            if url.path == "/api/jobs":
                return self.send_json(refresh_jobs(cfg))
            if url.path == "/api/agent/runs":
                return self.send_json(agent_runs())
            if url.path == "/api/models/installed":
                return self.send_json(installed_models_info(cfg))
            if url.path == "/api/models/download/status":
                with DOWNLOAD_LOCK:
                    return self.send_json(dict(_DOWNLOAD_STATE))
            if url.path == "/api/export/zip":
                zip_path = build_export_zip(cfg)
                try:
                    return self.send_file(zip_path, "application/zip", attachment_name="toybox_results.zip")
                finally:
                    zip_path.unlink(missing_ok=True)
            if url.path == "/api/config":
                loras = []
                if TEMPLATE_PATH.is_file():
                    wf = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
                    loras = [
                        {"id": k, "name": v["inputs"]["lora_name"], "strength": v["inputs"]["strength_model"]}
                        for k, v in wf.items() if v["class_type"] == "LoraLoaderModelOnly"
                    ]
                stats = load_json(STATS_PATH, DEFAULT_STATS)
                info = installed_models_info(cfg)
                return self.send_json({
                    "config": public_config(cfg),
                    "auth_enabled": auth_active,
                    "skills": load_skills(cfg),
                    "aspects": list(ASPECTS),
                    "image_sizes": list(IMAGE_SIZES),
                    "lora_nodes": loras,
                    "installed_loras": info["loras"],
                    "capabilities": info["capabilities"],
                    "rewrite_seconds": stats["rewrite"],
                    "flux": {
                        "sizes": list(FLUX_SIZES),
                        "modes": FLUX_MODES,
                        "upscales": FLUX_UPSCALES,
                        "enhance_modes": ENHANCE_MODES,
                        "poses": FLUX_POSES,
                        "outfits": FLUX_OUTFITS,
                        "places": FLUX_PLACES,
                        "default_negative": FLUX_DEFAULT_NEGATIVE,
                    },
                    "model_types": [{"id": k, "title": v} for k, v in MODEL_SUBDIRS.items()],
                })
            if url.path == "/api/models":
                info = comfy(cfg, "/object_info/CLIPLoader")
                names = info["CLIPLoader"]["input"]["required"]["clip_name"][0]
                return self.send_json([n for n in names if "qwen3.5" in n.lower() or "rewriter" in n.lower()])
            if url.path == "/api/view":
                params = dict(urllib.parse.parse_qsl(url.query, keep_blank_values=False))
                if not set(params).issubset({"filename", "subfolder", "type"}):
                    raise ValueError("معاملات العرض غير صالحة")
                fname = params.get("filename", "")
                sub = params.get("subfolder", "")
                ftype = params.get("type", "output")
                if ftype not in ("output", "temp"):
                    raise ValueError("نوع الملف غير مسموح به")
                if not fname or "/" in fname or "\\" in fname or ".." in fname or "\x00" in fname:
                    raise ValueError("اسم الملف غير صالح")
                if sub and ("\\" in sub or ".." in Path(sub).parts or sub.startswith("/") or "\x00" in sub):
                    raise ValueError("مسار المجلد الفرعي غير صالح")
                q = urllib.parse.urlencode({"filename": fname, "subfolder": sub, "type": ftype})
                base = validate_http_url(cfg["comfy_url"], loopback_only=True).rstrip("/")
                with urllib.request.urlopen(base + "/view?" + q, timeout=120) as r:
                    data = r.read()
                    ctype = r.headers.get("Content-Type", "application/octet-stream")
                self.send_response(200)
                self.send_security_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            return self.send_json({"error": "المسار غير موجود"}, 404)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        except Exception as e:
            LOG.exception("GET %s failed", url.path)
            return self.send_json({"error": "تعذّر تنفيذ الطلب"}, 500)

    def do_POST(self):
        # فحص مصدر الطلب قبل المصادقة لمنع هجمات CSRF
        if (self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
            return self.send_json({"error": "رُفض الطلب من مصدر خارجي"}, 403)

        url = urllib.parse.urlparse(self.path)
        try:
            if url.path == "/api/auth":
                ip = self._client_ip()
                if _auth_rate_limited(ip):
                    return self.send_json({"error": "محاولات كثيرة؛ انتظر دقيقةً ثم أعد المحاولة"}, 429)
                token = active_access_token()
                if not token:
                    return self.send_json({"ok": True})
                submitted = str(self.body_json().get("token") or "").strip()
                if not submitted or not hmac.compare_digest(submitted, token):
                    _record_auth_fail(ip)
                    return self.send_json({"error": "رمز الوصول غير صحيح"}, 401)
                _clear_auth_fail(ip)
                cookie = f"{AUTH_COOKIE_NAME}={_session_digest(token)}; HttpOnly; SameSite=Lax; Path=/"
                if _is_https_request(self):
                    cookie += "; Secure"
                return self.send_json({"ok": True}, extra_headers=[("Set-Cookie", cookie)])

            if active_access_token() and not is_authenticated(self):
                return self.send_json({"error": "يلزم إدخال رمز الوصول أولًا"}, 401)

            if url.path == "/api/logout":
                cookie = f"{AUTH_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                return self.send_json(
                    {"ok": True},
                    extra_headers=[("Set-Cookie", cookie), ("Clear-Site-Data", '"cookies"')],
                )

            cfg = load_config()
            if url.path == "/api/upload":
                name = urllib.parse.unquote(self.headers.get("X-Filename", "upload"))
                body = self.read_body(MAX_UPLOAD_BYTES)
                folder = urllib.parse.unquote(self.headers.get("X-Folder", "")) or None
                return self.send_json(add_asset(cfg, name, body, folder))
            if url.path == "/api/library/delete":
                delete_asset(cfg, self.body_json().get("id"))
                return self.send_json({"ok": True})
            if url.path == "/api/library/from_job":
                b = self.body_json()
                return self.send_json(add_output_to_library(cfg, b["id"], b.get("folder")))
            if url.path == "/api/folders":
                return self.send_json(folder_action(self.body_json()))
            if url.path == "/api/library/move":
                b = self.body_json()
                return self.send_json(move_assets(b.get("ids"), b.get("folder")))
            if url.path == "/api/interrupt":
                try:
                    comfy(cfg, "/interrupt", {}, timeout=10)
                except Exception as e:
                    raise RuntimeError(f"تعذّر إرسال أمر الإيقاف: {e}")
                return self.send_json({"ok": True})
            if url.path == "/api/free":
                if not free_vram(cfg):
                    raise RuntimeError("تعذّر إفراغ ذاكرة البطاقة")
                return self.send_json({"ok": True})
            if url.path == "/api/models/download":
                return self.send_json(start_model_download(cfg, self.body_json()))
            if url.path == "/api/rewriter/test":
                return self.send_json(test_rewriter(cfg, self.body_json()))
            if url.path == "/api/rewrite":
                b = self.body_json()
                if b.get("mode") == "image":
                    t0 = time.time()
                    eng = b.get("engine") or cfg["image"].get("engine", "ph3")
                    tagged, refs = image_refs(b, b.get("prompt", ""), eng)
                    return self.send_json({
                        "prompt": rewrite_image_prompt(cfg, tagged, refs),
                        "task": "Edit" if refs else "T2I",
                        "seconds_used": round(time.time() - t0, 1),
                    })
                return self.send_json(rewrite(cfg, b))
            if url.path == "/api/generate":
                b = self.body_json()
                mode = b.get("mode")
                if mode == "enhance":
                    return self.send_json(generate_enhance(cfg, b))
                if mode == "image":
                    return self.send_json(generate_image(cfg, b))
                return self.send_json(generate(cfg, b))
            if url.path == "/api/jobs/upscale":
                return self.send_json(upscale_job(cfg, self.body_json().get("id")))
            if url.path == "/api/agent/start":
                return self.send_json(agent_start(cfg, self.body_json()))
            if url.path == "/api/agent/revise":
                return self.send_json(agent_revise(cfg, self.body_json()))
            if url.path == "/api/agent/stop":
                AGENT_CANCEL.add(self.body_json().get("id"))
                return self.send_json({"ok": True})
            if url.path == "/api/jobs/delete":
                job_id = self.body_json().get("id")
                with lock:
                    save_json(JOBS_PATH, [j for j in load_json(JOBS_PATH, []) if j["id"] != job_id])
                return self.send_json({"ok": True})
            if url.path == "/api/config":
                save_config(self.body_json())
                return self.send_json({"ok": True})
            return self.send_json({"error": "المسار غير موجود"}, 404)
        except PayloadTooLargeError as e:
            return self.send_json({"error": str(e)}, 413)
        except subprocess.CalledProcessError as e:
            LOG.warning("ffmpeg error: %s", (e.stderr or b"").decode("utf-8", "replace")[-400:])
            return self.send_json({"error": "تعذّرت معالجة الفيديو بأداة ffmpeg"}, 400)
        except (ValueError, RuntimeError, KeyError) as e:
            return self.send_json({"error": str(e)}, 400)
        except Exception:
            LOG.exception("POST %s failed", url.path)
            return self.send_json({"error": "حدث خطأ غير متوقع في الخادم"}, 500)


if __name__ == "__main__":
    LIBRARY.mkdir(parents=True, exist_ok=True)
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    n = restore_inputs(load_config())
    if n:
        print(f"استُعيد {n} ملفًا من المكتبة إلى مجلد الإدخال")
    ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    MONITOR.start()
    print(f"Toybox العربي يعمل على http://127.0.0.1:{PORT}  (البيانات: {DATA})")
    httpd.serve_forever()
