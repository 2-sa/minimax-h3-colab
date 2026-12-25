import importlib.util
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
TOYBOX_DIR = REPO_ROOT / "toybox"
STATIC_DIR = TOYBOX_DIR / "static"

TELEMETRY_KEYS = {
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "DO_NOT_TRACK": "1",
    "DISABLE_TELEMETRY": "1",
    "SCARF_NO_ANALYTICS": "1",
    "GRADIO_ANALYTICS_ENABLED": "False",
    "ANONYMIZED_TELEMETRY": "False",
    "PYTORCH_NO_TELEMETRY": "1",
    "COMFYUI_DISABLE_TELEMETRY": "1",
}

FORBIDDEN_TERMS = [
    "nude_mode",
    "بدون ملابس",
    "FLux_Klein_9B_NSFW",
    "Flux Klein - NSFW",
    "fonts.googleapis.com",
    "gradio.live",
    "share=True",
    "dseditor/minimax-h3-colab",
]


def load_server(data_dir, token_file, comfy_root):
    os.environ["H3TOYBOX_DATA"] = str(data_dir)
    os.environ["H3TOYBOX_SECRETS"] = str(Path(data_dir) / "secrets.json")
    os.environ["H3TOYBOX_TOKEN_FILE"] = str(token_file)
    os.environ["COMFYUI_DIR"] = str(comfy_root)
    os.environ.pop("H3TOYBOX_ACCESS_TOKEN", None)
    spec = importlib.util.spec_from_file_location("toybox_server_test", TOYBOX_DIR / "server.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["toybox_server_test"] = mod
    spec.loader.exec_module(mod)
    return mod


class ToyboxSecurityAndMergeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls.tmp.name) / "data"
        cls.comfy_root = Path(cls.tmp.name) / "ComfyUI"
        cls.token_file = Path(cls.tmp.name) / "token.txt"
        for sub in ("input", "output/H3Toybox", "models/diffusion_models", "models/text_encoders",
                    "models/vae", "models/loras", "models/upscale_models"):
            (cls.comfy_root / sub).mkdir(parents=True, exist_ok=True)
        cls.data_dir.mkdir(parents=True, exist_ok=True)

        # Create dummy model markers so FLUX KV / Realistic LoRA / Upscaler branches can be verified
        (cls.comfy_root / "models/diffusion_models/flux-2-klein-9b-fp8.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/diffusion_models/flux-2-klein-9b-kv-fp8.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/diffusion_models/flux-2-klein-base-9b-fp8.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/text_encoders/qwen_3_8b_fp8mixed.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/vae/flux2-vae.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/loras/Flux2 Klein 9B Realistic Detail LoRA.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/loras/custom_style.safetensors").write_bytes(b"0")
        (cls.comfy_root / "models/upscale_models/4x-UltraSharp.pth").write_bytes(b"0")

        cls.srv = load_server(cls.data_dir, cls.token_file, cls.comfy_root)
        cls.srv.LIBRARY.mkdir(parents=True, exist_ok=True)
        cls.srv.OUTPUTS.mkdir(parents=True, exist_ok=True)

        cls.ref_img_path = cls.srv.LIBRARY / "ref1.png"
        Image.new("RGB", (640, 960), (200, 150, 120)).save(cls.ref_img_path)

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), cls.srv.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.token_file.unlink(missing_ok=True)
        self.srv._TOKEN_CACHE["mtime"] = None
        self.srv._TOKEN_CACHE["value"] = ""
        with self.srv.AUTH_LOCK:
            self.srv._AUTH_FAILS.clear()

    def req(self, path, method="GET", data=None, headers=None):
        body = json.dumps(data).encode("utf-8") if isinstance(data, (dict, list)) else data
        hdrs = dict(headers or {})
        if isinstance(data, (dict, list)):
            hdrs.setdefault("Content-Type", "application/json")
        r = urllib.request.Request(self.base + path, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_telemetry_env_and_notebooks(self):
        for k, v in TELEMETRY_KEYS.items():
            self.assertEqual(os.environ.get(k), v, f"Missing telemetry opt-out {k}")
        for nb_name in ("H3_Toybox.ipynb", "H3_Basic_ComfyUI.ipynb", "H3_Digital_Human.ipynb"):
            text = (REPO_ROOT / nb_name).read_text(encoding="utf-8")
            for k in TELEMETRY_KEYS:
                self.assertIn(k, text, f"{nb_name} missing {k}")
            self.assertIn("2-sa/minimax-h3-colab", text)

    def test_no_forbidden_terms_or_external_assets(self):
        scan_files = [
            REPO_ROOT / "README.md",
            REPO_ROOT / "tools/build_notebooks.py",
            REPO_ROOT / "tools/userdata_slash_fix.py",
            REPO_ROOT / "H3_Toybox.ipynb",
            REPO_ROOT / "H3_Basic_ComfyUI.ipynb",
            REPO_ROOT / "H3_Digital_Human.ipynb",
            REPO_ROOT / "skills/h3-colab-digital-human/SKILL.md",
            TOYBOX_DIR / "README.md",
            TOYBOX_DIR / "server.py",
            STATIC_DIR / "index.html",
            STATIC_DIR / "auth.html",
            STATIC_DIR / "auth.js",
            STATIC_DIR / "app.js",
            STATIC_DIR / "style.css",
        ]
        for p in scan_files:
            content = p.read_text(encoding="utf-8")
            for term in FORBIDDEN_TERMS:
                self.assertNotIn(term, content, f"Forbidden term {term!r} found in {p}")
        for web_file in (STATIC_DIR / "index.html", STATIC_DIR / "auth.html", STATIC_DIR / "style.css"):
            content = web_file.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r'(?:src|href|@import)\s*(?:=|\()\s*["\']?https?://', content, re.I),
                              f"External resource reference found in {web_file}")

    def test_security_headers_and_arabic_rtl_root(self):
        code, hdrs, body = self.req("/")
        self.assertEqual(code, 200)
        text = body.decode("utf-8")
        self.assertIn('<html lang="ar" dir="rtl">', text)
        self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(hdrs.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(hdrs.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(hdrs.get("Cross-Origin-Resource-Policy"), "same-origin")
        self.assertIn("script-src 'self'", hdrs.get("Content-Security-Policy", ""))
        self.assertIn("camera=()", hdrs.get("Permissions-Policy", ""))

    def test_csrf_cross_site_post_blocked(self):
        code, _, _ = self.req("/api/free", method="POST", data={}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(code, 403)

    def test_config_ssrf_and_path_injection_blocked(self):
        # Attempt to overwrite protected server paths
        code, _, _ = self.req("/api/config", method="POST", data={
            "comfy_input_dir": "/etc",
            "comfy_models_dir": "/etc",
            "skills_dir": "/etc",
            "guides": {"ref": "/etc/passwd"},
            "agent": {"gemini_key_file": "/etc/passwd", "provider": "gemini"},
            "image": {"engine": "flux", "ph3": {"spec": "/etc/passwd"}},
        })
        self.assertEqual(code, 200)
        cfg = self.srv.load_config()
        self.assertEqual(cfg["comfy_input_dir"], str(self.comfy_root / "input"))
        self.assertEqual(cfg["comfy_models_dir"], str(self.comfy_root / "models"))
        self.assertNotIn("gemini_key_file", cfg["agent"])
        self.assertNotEqual(cfg["guides"]["ref"], "/etc/passwd")
        self.assertNotEqual(cfg["image"]["ph3"]["spec"], "/etc/passwd")

        # SSRF / non-loopback / metadata URLs rejected
        for bad_url in ("file:///etc/passwd", "http://169.254.169.254/latest/meta-data", "http://example.com:8188"):
            c, _, _ = self.req("/api/config", method="POST", data={"comfy_url": bad_url})
            self.assertEqual(c, 400, f"Expected 400 for comfy_url={bad_url}")
        for bad_oa in ("file:///etc/passwd", "http://169.254.169.254/v1"):
            c, _, _ = self.req("/api/config", method="POST", data={"rewriter": {"openai": {"base_url": bad_oa}}})
            self.assertEqual(c, 400, f"Expected 400 for openai.base_url={bad_oa}")

    def test_path_traversal_and_view_hardening(self):
        for path in (
            "/static/../server.py",
            "/library/../../etc/passwd",
            "/outputs/../../etc/passwd",
            "/api/view?filename=../x.png&type=output",
            "/api/view?filename=x.png&type=input",
            "/api/view?filename=x.png&subfolder=../../etc&type=output",
        ):
            code, _, _ = self.req(path)
            self.assertIn(code, (400, 403, 404), f"Traversal not blocked for {path}: got {code}")
        with self.assertRaises(ValueError):
            self.srv.skill_text(self.srv.load_config(), "../../etc")

    def test_token_auth_lifecycle(self):
        self.token_file.write_text("secret-test-token-123", encoding="utf-8")
        # Unauthenticated root returns auth.html
        code, _, body = self.req("/")
        self.assertEqual(code, 200)
        self.assertIn("رمز الوصول", body.decode("utf-8"))
        self.assertIn("static/auth.js", body.decode("utf-8"))

        # Unauthenticated API returns 401
        code, _, _ = self.req("/api/config")
        self.assertEqual(code, 401)
        code, _, _ = self.req("/static/app.js")
        self.assertEqual(code, 401)
        # Public login assets remain accessible
        code, _, _ = self.req("/static/auth.js")
        self.assertEqual(code, 200)

        # Wrong token -> 401
        code, _, _ = self.req("/api/auth", method="POST", data={"token": "wrong"})
        self.assertEqual(code, 401)

        # Correct token -> 200 + hardened HttpOnly cookie
        code, hdrs, _ = self.req("/api/auth", method="POST", data={"token": "secret-test-token-123"})
        self.assertEqual(code, 200)
        set_cookie = hdrs.get("Set-Cookie", "")
        self.assertIn("h3toybox_session=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Lax", set_cookie)
        cookie_val = set_cookie.split(";", 1)[0]

        # Authenticated request succeeds
        code, _, body = self.req("/api/config", headers={"Cookie": cookie_val})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["auth_enabled"])

        # Logout clears cookie and sends Clear-Site-Data
        code, hdrs, _ = self.req("/api/logout", method="POST", data={}, headers={"Cookie": cookie_val})
        self.assertEqual(code, 200)
        self.assertIn("Max-Age=0", hdrs.get("Set-Cookie", ""))
        self.assertIn("cookies", hdrs.get("Clear-Site-Data", ""))

    def test_model_download_validation(self):
        cases = [
            {"model_type": "invalid", "url": "https://huggingface.co/a/b/resolve/main/m.safetensors"},
            {"model_type": "loras", "url": "file:///etc/passwd"},
            {"model_type": "loras", "url": "http://example.com/a.safetensors"},
            {"model_type": "loras", "url": "https://127.0.0.1/a.safetensors"},
            {"model_type": "loras", "url": "https://huggingface.co/a/b/resolve/main/evil.py"},
            {"model_type": "loras", "url": "https://huggingface.co/a/b/resolve/main/m.safetensors", "name": "evil.sh"},
        ]
        for payload in cases:
            code, _, _ = self.req("/api/models/download", method="POST", data=payload)
            self.assertEqual(code, 400, f"Expected 400 for {payload}")

    def test_flux_and_enhance_graphs_and_face_lock(self):
        cfg = self.srv.load_config()
        ref_item = {"id": "ref1", "kind": "image", "file": "ref1.png", "comfy_name": "h3fe_ref1.png", "path": str(self.ref_img_path)}

        # Fast KV mode without LoRA
        wf_kv, meta_kv = self.srv.build_flux_klein_graph(cfg, {
            "submode": "new", "quality": "سريع", "realistic_lora": 0.0,
            "flux_size": "نفس أبعاد الصورة", "upscale": "بدون",
        }, ref_item)
        self.assertEqual(wf_kv["1"]["inputs"]["unet_name"], self.srv.FLUX_KV_MODEL)
        self.assertIn(self.srv.N_IMG_SAMPLER, wf_kv)
        self.assertIn(self.srv.N_IMG_SAVE, wf_kv)
        self.assertIn("20", wf_kv)  # delayed ReferenceLatent ConditioningCombine
        self.assertEqual(meta_kv["steps"], 6)

        # HQ edit mode with extra LoRA + 4x-UltraSharp
        wf_hq, meta_hq = self.srv.build_flux_klein_graph(cfg, {
            "submode": "edit", "outfit": "blue linen jacket", "quality": "جودة عالية",
            "realistic_lora": 0.5, "extra_lora": "custom_style.safetensors", "extra_lora_str": 0.6,
            "upscale": "تكبير ذكي مضاعف", "flux_size": "مربع",
        }, ref_item)
        self.assertEqual(wf_hq["1"]["inputs"]["unet_name"], self.srv.FLUX_BASE_MODEL)
        self.assertEqual(wf_hq[self.srv.N_IMG_SAMPLER]["inputs"]["negative"], ["14", 0])
        self.assertIn("21", wf_hq)
        self.assertIn("23", wf_hq)
        self.assertIn("up2", wf_hq)
        self.assertEqual(meta_hq["steps"], 28)

        # Enhance graph with AI refine
        wf_enh, meta_enh = self.srv.build_enhance_graph(cfg, ref_item, {
            "scale_mode": "تحسين ذكي مضاعف", "refine": True, "denoise": 0.25, "face_lock": True,
        })
        self.assertIn(self.srv.N_IMG_SAMPLER, wf_enh)
        self.assertIn(self.srv.N_IMG_SAVE, wf_enh)
        self.assertTrue(meta_enh["face_lock"])

        # Missing cv2 returns False cleanly without raising
        self.assertFalse(self.srv._lock_original_face(str(self.ref_img_path), str(self.ref_img_path)))

    def test_arabic_mentions_and_backward_compat(self):
        idx = [
            {"id": "img1", "kind": "image", "name": "p.png", "comfy_name": "p.png"},
            {"id": "vid1", "kind": "video", "name": "v.mp4", "comfy_name": "v.mp4"},
            {"id": "aud1", "kind": "audio", "name": "a.wav", "comfy_name": "a.wav"},
        ]
        self.srv.save_json(self.srv.LIBRARY / "library.json", idx)
        tray = [{"id": "img1"}, {"id": "vid1"}, {"id": "aud1"}]
        tagged, chosen = self.srv.resolve_mentions("مشهد مع @صورة1 وحركة @فيديو1 وصوت @صوت1 ثم @Image1", tray)
        self.assertEqual(tagged, "مشهد مع <Picture 1> وحركة <Video 1> وصوت <Audio 1> ثم <Picture 1>")
        self.assertEqual(len(chosen["image"]), 1)
        self.assertEqual(len(chosen["video"]), 1)
        self.assertEqual(len(chosen["audio"]), 1)


if __name__ == "__main__":
    unittest.main()
