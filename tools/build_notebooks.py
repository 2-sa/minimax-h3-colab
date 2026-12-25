# -*- coding: utf-8 -*-
"""توليد دفاتر Colab الثلاثة باللغة العربية، مع تعطيل التتبع وتعزيز الأمان.
شغّل من جذر المستودع:
  python3 tools/build_notebooks.py
"""
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
api = json.load(io.open('workflows/H3_digital_human_api.json', encoding='utf-8'))
fix_src = io.open('tools/userdata_slash_fix.py', encoding='utf-8').read()
ui_wf = io.open('workflows/H3_digital_human.json', encoding='utf-8').read()
sample_prompt = api['7']['inputs']['prompt']
api['7']['inputs']['prompt'] = ''

REPO_SLUG = '2-sa/minimax-h3-colab'
REPO_URL = f'https://github.com/{REPO_SLUG}.git'
REPO_PAGE = f'https://github.com/{REPO_SLUG}'

TELEMETRY_ENV_BLOCK = """import os

# تعطيل التتبع والقياسات عن بُعد لجميع المكتبات
for _k, _v in {
    'HF_HUB_DISABLE_TELEMETRY': '1',
    'DO_NOT_TRACK': '1',
    'DISABLE_TELEMETRY': '1',
    'SCARF_NO_ANALYTICS': '1',
    'GRADIO_ANALYTICS_ENABLED': 'False',
    'ANONYMIZED_TELEMETRY': 'False',
    'PYTORCH_NO_TELEMETRY': '1',
    'COMFYUI_DISABLE_TELEMETRY': '1',
}.items():
    os.environ[_k] = _v

def _clean_child_env(extra=None):
    \"\"\"يزيل رموز Hugging Face من بيئة العمليات الفرعية كي لا تصل إلى الإضافات الخارجية.\"\"\"
    env = dict(os.environ)
    for secret_key in ('HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN', 'HF_HUB_TOKEN'):
        env.pop(secret_key, None)
    if extra:
        env.update(extra)
    return env
"""

HF_TOKEN_HELPER = """def _resolve_hf_token():
    \"\"\"يقرأ توكن Hugging Face من أسرار Colab فقط، أو يطلبه إدخالًا مخفيًا عند الحاجة.\"\"\"
    tok = ''
    try:
        from google.colab import userdata
        tok = (userdata.get('HF_TOKEN') or '').strip()
    except Exception:
        pass
    if tok:
        print('قُرئ HF_TOKEN من أسرار Colab.')
    return tok
"""


def md(s):
    return {'cell_type': 'markdown', 'metadata': {}, 'source': s}


def code(s):
    return {'cell_type': 'code', 'metadata': {'cellView': 'form'}, 'execution_count': None, 'outputs': [], 'source': s}


# ---------------------------------------------------------------- 1) H3_Digital_Human.ipynb
digital_human_cells = [
    md(f"""# استوديو MiniMax H3 — المتحدث الرقمي (Colab)

حوّل صورة شخصية ووصفًا واحدًا إلى فيديو ناطق على بطاقة **L4 GPU** (لا تعمل بطاقة T4 مع نماذج int8).

| الخطوة | الوظيفة |
|---|---|
| ① فحص البيئة والتثبيت | التحقق من البطاقة الرسومية والتعريف وتثبيت ComfyUI مع تعطيل التتبع |
| ② تشغيل المحرك | تشغيل ComfyUI في الخلفية وإضافة سير العمل |
| ③ فتح الواجهة | فتح الواجهة عبر وكيل Colab المدمج (الأنسب والأكثر أمانًا) |
| ③-ب نفق Cloudflare | بديل عند استخدام حساب متصفح مختلف (رابط عام بلا كلمة مرور — لا تنشره) |
| ④ تنزيل النماذج | نحو 37 GiB من Hugging Face |
| ⑤ رفع الصورة | رفع صورة شخصية واحدة |
| ⑥ كتابة الوصف | لصق الوصف وضبط المدة والدقة والبذرة |
| ⑦ توليد الفيديو | تنفيذ التوليد وعرض النتيجة وتنزيلها |

**توصية أمنية:** أضف توكن Hugging Face للقراءة فقط داخل أسرار Colab باسم `HF_TOKEN`. تُعزَل قيمة التوكن تلقائيًا عن عملية ComfyUI وإضافاتها.

المستودع الرسمي: <{REPO_PAGE}>"""),
    code("#@title ① فحص البيئة وتثبيت ComfyUI (تعطيل التتبع + عزل التوكن)\nFIX_SRC = " + repr(fix_src) + "\n" + TELEMETRY_ENV_BLOCK + HF_TOKEN_HELPER + """
import shutil, subprocess, sys, torch
from pathlib import Path

if not torch.cuda.is_available():
    raise RuntimeError('لا توجد بطاقة GPU؛ بدّل بيئة التشغيل إلى L4 ثم أعد المحاولة.')
cap = torch.cuda.get_device_capability(0)
drv = subprocess.run(['nvidia-smi', '--query-gpu=driver_version', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip()
print('البطاقة:', torch.cuda.get_device_name(0), '| capability', cap, '| VRAM', round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1), 'GiB')
print('التعريف:', drv, '| CUDA:', torch.version.cuda, '| المساحة الحرة:', round(shutil.disk_usage('/content').free / 2**30, 1), 'GiB')
if cap < (8, 0):
    raise RuntimeError(f'البطاقة الحالية (capability {cap}) لا تدعم نماذج int8؛ اختر L4 أو A100.')
if int(drv.split('.')[0]) < 580:
    raise RuntimeError(f'إصدار التعريف {drv} قديم ولا يدعم CUDA 13 (يتطلب 580 فأحدث).')

HF_TOKEN_LOCAL = _resolve_hf_token()
if not HF_TOKEN_LOCAL:
    print('لم يُعثر على HF_TOKEN في أسرار Colab؛ سيُستخدم التنزيل المجهول عند توفره.')

COMFY = Path('/content/ComfyUI')
if not COMFY.exists():
    subprocess.run(['git', 'clone', '--depth', '1', 'https://github.com/Comfy-Org/ComfyUI.git', str(COMFY)], check=True)
if not (torch.version.cuda or '').startswith('13'):
    print('جارٍ تثبيت PyTorch بإصدار CUDA 13…')
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'torch', 'torchvision', 'torchaudio',
                    '--index-url', 'https://download.pytorch.org/whl/cu130'], check=True)
subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-r', str(COMFY / 'requirements.txt'), 'huggingface_hub', 'hf_xet'], check=True)

LH = COMFY / 'custom_nodes' / 'ComfyUI-ListHelper'
if not LH.exists():
    subprocess.run(['git', 'clone', '--depth', '1', 'https://github.com/dseditor/ComfyUI-ListHelper.git', str(LH)], check=True)
subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-r', str(LH / 'requirements.txt')], check=True)

FIX = COMFY / 'custom_nodes' / 'colab_userdata_slash_fix'
FIX.mkdir(parents=True, exist_ok=True)
(FIX / '__init__.py').write_text(FIX_SRC, encoding='utf-8')

if (COMFY / 'manager_requirements.txt').exists():
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '-r', str(COMFY / 'manager_requirements.txt')], check=True)

print('اكتمل التثبيت وعُطِّل التتبع.')
"""),
    code("#@title ② تشغيل ComfyUI في الخلفية وإضافة سير عمل المتحدث الرقمي\nUI_WORKFLOW = " + repr(ui_wf) + "\n" + """
import subprocess, time, urllib.request, sys
from pathlib import Path

COMFY = Path('/content/ComfyUI')
if 'server' in globals() and server.poll() is None:
    server.terminate(); server.wait(); print('أُغلق المحرك السابق وأُعيد تشغيله.')

cfg = COMFY / 'user' / '__manager' / 'config.ini'
cfg.parent.mkdir(parents=True, exist_ok=True)
if not cfg.exists():
    cfg.write_text('[default]\\nsecurity_level = normal\\n', encoding='utf-8')

wf_dir = COMFY / 'user' / 'default' / 'workflows'
wf_dir.mkdir(parents=True, exist_ok=True)
(wf_dir / 'H3_digital_human.json').write_text(UI_WORKFLOW, encoding='utf-8')
Path('/content/H3_digital_human.json').write_text(UI_WORKFLOW, encoding='utf-8')

log = open('/content/comfyui.log', 'w')
server = subprocess.Popen(
    [sys.executable, 'main.py', '--listen', '127.0.0.1', '--port', '8188', '--enable-manager', '--enable-compress-response-body'],
    cwd=str(COMFY), env=_clean_child_env(), stdout=log, stderr=subprocess.STDOUT,
)
for _ in range(180):
    try:
        urllib.request.urlopen('http://127.0.0.1:8188/system_stats', timeout=2)
        print('اشتغل محرك ComfyUI محليًا بنجاح.'); break
    except Exception:
        time.sleep(2)
else:
    print(open('/content/comfyui.log', errors='ignore').read()[-3000:])
    raise RuntimeError('تعذّر تشغيل ComfyUI؛ راجع السجل أعلاه.')
"""),
    code("""#@title ③ فتح واجهة ComfyUI (موصى به: وكيل Colab المرتبط بحسابك)
from google.colab import output, files
output.serve_kernel_port_as_window(8188)
files.download('/content/H3_digital_human.json')
"""),
    code("""#@title ③-ب بديل: فتح ComfyUI عبر نفق Cloudflare
# تنبيه أمني: واجهة ComfyUI لا تطلب كلمة مرور افتراضيًا؛ لا تشارك رابط trycloudflare.com مع أي شخص.
# يقتصر النفق على المخرجات الضرورية ويعمل مع --no-autoupdate.
import re, subprocess, time
from pathlib import Path

if not Path('/content/cloudflared').exists():
    subprocess.run(['wget', '-q', '-O', '/content/cloudflared',
                    'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64'], check=True)
    subprocess.run(['chmod', '+x', '/content/cloudflared'], check=True)
if 'tun' in globals() and tun.poll() is None:
    tun.terminate(); tun.wait()
open('/content/cloudflared.log', 'w').close()
tun = subprocess.Popen(
    ['/content/cloudflared', 'tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:8188'],
    stdout=open('/content/cloudflared.log', 'a'), stderr=subprocess.STDOUT,
)
url = None
for _ in range(60):
    time.sleep(1)
    m = re.search(r'https://[a-z0-9-]+\\.trycloudflare\\.com', open('/content/cloudflared.log').read())
    if m:
        url = m.group(0); break
print('رابط ComfyUI (سري — لا تنشره):', url or 'تعذّر استخراج الرابط؛ راجع /content/cloudflared.log')
"""),
    code("""#@title ④ تنزيل نماذج MiniMax H3 (نحو 37 GiB)
USE_DRIVE_CACHE = False  #@param {type:"boolean"}
from huggingface_hub import hf_hub_download
from pathlib import Path
import shutil

_tok = (globals().get('HF_TOKEN_LOCAL') or globals().get('HF_TOKEN') or _resolve_hf_token() or '').strip() or None
if not _tok:
    print('لم يُعثر على HF_TOKEN؛ سيُستخدم التنزيل العام (يمكنك إضافته في الخلية ① أو أسرار Colab إن لزم).')

CACHE = None
if USE_DRIVE_CACHE:
    from google.colab import drive
    drive.mount('/content/drive')
    CACHE = Path('/content/drive/MyDrive/H3_models'); CACHE.mkdir(parents=True, exist_ok=True)

COMFY = Path('/content/ComfyUI')
files = [
    ('OliviaRossi/Minimax-h3_Singularity-x-10Eros-Max_PRISM', 'Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors', 'diffusion_models'),
    ('Comfy-Org/MiniMax-H3', 'text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors', 'text_encoders'),
    ('Comfy-Org/MiniMax-H3', 'vae/minimax_h3_video_vae_int8_convrot.safetensors', 'vae'),
    ('Comfy-Org/MiniMax-H3', 'vae/minimax_h3_audio_vae_fp32.safetensors', 'vae'),
]
for repo, name, folder in files:
    target = COMFY / 'models' / folder / Path(name).name
    target.parent.mkdir(parents=True, exist_ok=True)
    cached = CACHE / Path(name).name if CACHE else None
    if not target.is_file():
        if cached and cached.is_file():
            print('نسخ من Google Drive:', cached.name); shutil.copy(str(cached), str(target))
        else:
            got = Path(hf_hub_download(repo_id=repo, filename=name, local_dir='/content/hf', token=_tok))
            shutil.move(str(got), str(target))
    if cached and not cached.is_file():
        print('حفظ نسخة في Google Drive:', cached.name); shutil.copy(str(target), str(cached))
    print(folder, target.name, f'{target.stat().st_size / 2**30:.1f} GiB')
"""),
    code("""#@title ⑤ رفع صورة شخصية واحدة
from google.colab import files
from IPython.display import Image as _Img, display
from pathlib import Path

COMFY = Path('/content/ComfyUI')
up = files.upload()
IMAGE_NAME = Path(list(up)[0]).name
(COMFY / 'input').mkdir(exist_ok=True)
(COMFY / 'input' / IMAGE_NAME).write_bytes(up[list(up)[0]])
display(_Img(data=up[list(up)[0]], width=320))
"""),
    code("#@title ⑥ إدخال الوصف وضبط الإعدادات\nimport ipywidgets as W\nfrom IPython.display import display\nSAMPLE_PROMPT = " + repr(sample_prompt) + "\n" + """
_keep = prompt_box.value if 'prompt_box' in globals() else SAMPLE_PROMPT
prompt_box = W.Textarea(value=_keep, placeholder='ألصق الوصف هنا', layout=W.Layout(width='100%', height='300px'))
dur_box = W.IntSlider(value=10, min=5, max=15, step=1, description='الثواني')
mp_box = W.FloatText(value=0.4, description='ميجابكسل')
seed_box = W.IntText(value=-1, description='البذرة (-1)')
clear_btn = W.Button(description='مسح النص')
clear_btn.on_click(lambda _: setattr(prompt_box, 'value', ''))
count = W.HTML()
def _count(change=None):
    n = len(prompt_box.value.split())
    count.value = f'<b>{n}</b> كلمة (يُفضّل بين 350 و500 كلمة إنجليزية)'
prompt_box.observe(_count, names='value'); _count()
display(W.VBox([W.HBox([clear_btn, count]), prompt_box, dur_box, mp_box, seed_box]))
"""),
    code("#@title ⑦ توليد الفيديو وتنزيله\nimport json, random, time, urllib.request\nfrom pathlib import Path\nfrom IPython.display import Video, display\nWORKFLOW = json.loads(" + repr(json.dumps(api, ensure_ascii=False)) + ")\n" + """
COMFY = Path('/content/ComfyUI')
p = json.loads(json.dumps(WORKFLOW))
PROMPT = prompt_box.value.strip()
assert PROMPT, 'حقل الوصف في الخلية ⑥ فارغ'
DURATION_SECONDS, MEGAPIXELS, SEED = dur_box.value, mp_box.value, seed_box.value
p['7']['inputs']['prompt'] = PROMPT
p['5']['inputs']['image'] = IMAGE_NAME
p['56']['inputs']['value'] = int(DURATION_SECONDS)
p['61']['inputs']['megapixels'] = float(MEGAPIXELS)
p['54']['inputs']['seed'] = SEED if SEED >= 0 else random.randint(0, 2**50)
req = urllib.request.Request('http://127.0.0.1:8188/prompt', data=json.dumps({'prompt': p}).encode(),
                             headers={'Content-Type': 'application/json'})
pid = json.loads(urllib.request.urlopen(req).read())['prompt_id']
t0 = time.time(); print('أُرسل الطلب (البذرة:', p['54']['inputs']['seed'], ')…')
while True:
    time.sleep(10)
    h = json.loads(urllib.request.urlopen('http://127.0.0.1:8188/history/' + pid).read())
    if pid in h:
        st = h[pid]['status']
        if st.get('status_str') == 'error':
            print(json.dumps(st, ensure_ascii=False)[:3000]); raise RuntimeError('تعذّر التوليد')
        break
    print(f'  {int(time.time() - t0)} ث', end='\\r')
vids = [v for o in h[pid]['outputs'].values() for v in o.get('images', []) + o.get('videos', []) if v['filename'].endswith('.mp4')]
out = COMFY / 'output' / vids[0]['subfolder'] / vids[0]['filename']
print(f'اكتمل في {(time.time() - t0) / 60:.1f} دقيقة:', out)
display(Video(str(out), embed=True, width=640))
from google.colab import files; files.download(str(out))
"""),
    code("""#@title فحص السجل والبطاقة عند حدوث مشكلة
import subprocess
print(subprocess.run(['nvidia-smi'], capture_output=True, text=True).stdout)
log = open('/content/comfyui.log', encoding='utf-8', errors='ignore').read()
keys = ('error', 'Error', 'int8', 'quant', 'fallback', 'out of memory', 'loaded', 'Prompt executed')
print('\\n'.join(l for l in log.splitlines() if any(k in l for k in keys))[-4000:])
"""),
]


def without(cell, *snippets):
    src = cell['source']
    for s in snippets:
        assert s in src, 'لم يُعثر على المقطع المطلوب حذفه: ' + s[:60]
        src = src.replace(s, '')
    return dict(cell, source=src)


# ---------------------------------------------------------------- 2) H3_Basic_ComfyUI.ipynb
head_basic = md(f"""# استوديو MiniMax H3 — نسخة ComfyUI الأساسية (Colab)

يثبّت هذا الدفتر محرك ComfyUI ونماذج MiniMax H3 **دون سير عمل مسبق** لتبني عقدك بنفسك على بطاقة **L4 GPU**.

- عطّلت هذه النسخة جميع متغيرات التتبع (`HF_HUB_DISABLE_TELEMETRY` و`DO_NOT_TRACK` وغيرها).
- تُعزَل قيمة `HF_TOKEN` عن عملية ComfyUI وإضافاتها.
- للواجهة العربية الموحّدة (صور FLUX.2 Klein 9B + تحسين الصور + فيديو H3)، استخدم دفتر `H3_Toybox.ipynb`.

المستودع الرسمي: <{REPO_PAGE}>""")

c2_basic = without(
    digital_human_cells[2],
    ' وإضافة سير عمل المتحدث الرقمي\nUI_WORKFLOW = ' + repr(ui_wf),
    """wf_dir = COMFY / 'user' / 'default' / 'workflows'
wf_dir.mkdir(parents=True, exist_ok=True)
(wf_dir / 'H3_digital_human.json').write_text(UI_WORKFLOW, encoding='utf-8')
Path('/content/H3_digital_human.json').write_text(UI_WORKFLOW, encoding='utf-8')
""",
)
c3_basic = without(digital_human_cells[3], "files.download('/content/H3_digital_human.json')\n")

basic_cells = [head_basic, digital_human_cells[1], c2_basic, c3_basic, digital_human_cells[4], digital_human_cells[5], digital_human_cells[9]]


# ---------------------------------------------------------------- 3) H3_Toybox.ipynb (Merged Flagship)
toybox_cells = [
    md(f"""# استوديو ريم × H3 — Toybox العربي (Colab)

واجهة عربية موحّدة (**RTL**) خالية من Gradio ومن أي تتبع أو خطوط خارجية، تجمع بين:

- **صور `FLUX.2 Klein 9B` (نسخة آمنة بالكامل):** توليد صور جديدة بالوضعيات والملابس والأماكن، تغيير الملابس، وصف حر، إعدادات الجودة والتشريح المتقدمة، مقارنة تفاعلية «قبل وبعد»، وتثبيت الوجه الأصلي.
- **تحسين الصور:** رفع الدقة عبر `4x-UltraSharp` مع خيار إعادة الصقل وتثبيت الوجه.
- **فيديو `MiniMax H3`:** توليد بالمرجع (`@صورة1` / `@فيديو1` / `@صوت1`)، الإطار الأول والأخير، نص فقط، تمديد الفيديو، تحسين الوصف، ووكيل الفيلم القصير.
- **صور `P-H3-Image` (اختيارية):** توليد وتعديل باستخدام حتى 8 صور مرجعية.
- **مدير النماذج الآمن:** تنزيل عبر HTTPS أو صيغة Hugging Face مع فحص الامتدادات وحظر الشبكات الخاصة.
- **نفق Cloudflare المحمي برمز جلسة:** تولّد الخلية `③-ب` رمز وصول عشوائيًا يُلزم إدخاله قبل فتح الواجهة.

اختر بيئة **L4 GPU** ثم شغّل الخلايا بالترتيب. المستودع الرسمي: <{REPO_PAGE}>"""),
    code("#@title ① فحص البيئة وتثبيت ComfyUI والإضافات واستوديو Toybox العربي\n#@markdown توكن Hugging Face للقراءة فقط (اختياري هنا إن كان محفوظًا في أسرار Colab باسم HF_TOKEN)\nHF_TOKEN = \"\"  #@param {type:\"string\"}\n" + TELEMETRY_ENV_BLOCK + HF_TOKEN_HELPER + """
import shutil, subprocess, sys, torch
from pathlib import Path

if not torch.cuda.is_available():
    raise RuntimeError('لا توجد بطاقة GPU؛ بدّل بيئة التشغيل إلى L4 ثم أعد المحاولة.')
cap = torch.cuda.get_device_capability(0)
drv = subprocess.run(['nvidia-smi', '--query-gpu=driver_version', '--format=csv,noheader'], capture_output=True, text=True).stdout.strip()
free_gib = shutil.disk_usage('/content').free / 2**30
print('البطاقة:', torch.cuda.get_device_name(0), '| capability', cap, '| VRAM', round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1), 'GiB')
print('التعريف:', drv, '| المساحة الحرة:', round(free_gib, 1), 'GiB')
if cap < (8, 0):
    raise RuntimeError(f'البطاقة الحالية (capability {cap}) لا تدعم نماذج int8؛ اختر L4 أو A100.')
if int(drv.split('.')[0]) < 580:
    raise RuntimeError(f'إصدار التعريف {drv} قديم ولا يدعم CUDA 13 (يتطلب 580 فأحدث).')

HF_TOKEN_LOCAL = HF_TOKEN.strip()
if HF_TOKEN_LOCAL:
    print('قُرئ HF_TOKEN من الحقل أعلاه.')
else:
    HF_TOKEN_LOCAL = _resolve_hf_token()
if not HF_TOKEN_LOCAL:
    print('لم يُعثر على HF_TOKEN في الحقل أو في أسرار Colab؛ يمكنك إدخاله مخفيًا في الخلية ② إن احتجت نماذج محمية.')

def clone(url, dest):
    p = Path(dest)
    if not p.exists():
        subprocess.run(['git', 'clone', '--depth', '1', url, str(p)], check=True)
    else:
        subprocess.run(['git', '-C', str(p), 'pull', '--ff-only'], check=False)

COMFY = Path('/content/ComfyUI')
clone('https://github.com/Comfy-Org/ComfyUI.git', COMFY)
if not (torch.version.cuda or '').startswith('13'):
    print('جارٍ تثبيت PyTorch بإصدار CUDA 13…')
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'torch', 'torchvision', 'torchaudio',
                    '--index-url', 'https://download.pytorch.org/whl/cu130'], check=True)

# تثبيت الاعتماديات الضرورية فقط (دون gradio)
subprocess.run([
    sys.executable, '-m', 'pip', 'install', '-q',
    '-r', str(COMFY / 'requirements.txt'),
    'huggingface_hub', 'hf_xet', 'pillow', 'opencv-python-headless', 'numpy',
], check=True)

NODES = {
    'minimax-h3-audio-t8': 'https://github.com/T8mars/comfyui-minimax-h3-audio-T8',
    'comfyui-SelfLift': 'https://github.com/facok/comfyui-SelfLift',
    'ComfyUI-H3-Motion-Context': 'https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context',
}
for name, url in NODES.items():
    clone(url, COMFY / 'custom_nodes' / name)

clone('https://github.com/T8mars/comfyui-minimax-h3-prompt-enhancer-T8', '/content/t8-enhancer')
clone('""" + REPO_URL + """', '/content/minimax-h3-colab')
APP = Path('/content/minimax-h3-colab/toybox')
for sub in ('diffusion_models', 'text_encoders', 'vae', 'loras', 'upscale_models'):
    (COMFY / 'models' / sub).mkdir(parents=True, exist_ok=True)
(COMFY / 'input').mkdir(parents=True, exist_ok=True)
(COMFY / 'output').mkdir(parents=True, exist_ok=True)

print('ffmpeg:', shutil.which('ffmpeg') or 'غير موجود (يتطلبه تمديد الفيديو)')
print('اكتمل التثبيت بنجاح وعُطِّل التتبع.')
"""),
    code("""#@title ② اختيار حزم النماذج وتنزيلها (مُحسّنة لسعة قرص L4)
USE_DRIVE_CACHE = False  #@param {type:"boolean"}
#@markdown حزمة صور **FLUX.2 Klein 9B** (نحو 28 GiB — دون أي مؤثرات إزالة ملابس)
INSTALL_FLUX_KLEIN = True  #@param {type:"boolean"}
#@markdown حزمة فيديو **MiniMax H3** (نحو 43 GiB دون معيد الصياغة)
INSTALL_H3_VIDEO = True  #@param {type:"boolean"}
#@markdown معيد الصياغة المحلي 9B لفيديو H3 (+7 GiB)
INCLUDE_REWRITER = True  #@param {type:"boolean"}
#@markdown حزمة صور **P-H3-Image** الإضافية (+10 GiB فوق H3)
INSTALL_PH3_IMAGE = False  #@param {type:"boolean"}

from huggingface_hub import hf_hub_download
from pathlib import Path
import shutil, time

need_gib = 0
if INSTALL_FLUX_KLEIN:
    need_gib += 32
if INSTALL_H3_VIDEO:
    need_gib += 46
if INSTALL_H3_VIDEO and INCLUDE_REWRITER:
    need_gib += 8
if INSTALL_PH3_IMAGE:
    need_gib += 12

free_gib = shutil.disk_usage('/content').free / 2**30
print(f'المساحة الحرة: {free_gib:.1f} GiB | المتوقع للحزم المختارة: ~{need_gib} GiB')
if free_gib < max(10, need_gib - 6):
    raise RuntimeError('المساحة الحرة لا تكفي للحزم المختارة؛ ألغِ تفعيل إحدى الحزم أو وسّع القرص.')

_tok = (globals().get('HF_TOKEN_LOCAL') or globals().get('HF_TOKEN') or _resolve_hf_token() or '').strip() or None
if INSTALL_FLUX_KLEIN and not _tok:
    raise ValueError('لم يُعثر على توكن Hugging Face. أدخله في حقل HF_TOKEN بالخلية ① (أو في أسرار Colab) ثم أعد تشغيل الخلية ① ثم ②.')

CACHE = None
if USE_DRIVE_CACHE:
    from google.colab import drive
    drive.mount('/content/drive')
    CACHE = Path('/content/drive/MyDrive/H3_models'); CACHE.mkdir(parents=True, exist_ok=True)

COMFY = Path('/content/ComfyUI')
APP = Path('/content/minimax-h3-colab/toybox')
ASSETS = 'dseditor/minimax-h3-studio-assets'

files = []
if INSTALL_FLUX_KLEIN:
    files += [
        ('black-forest-labs/FLUX.2-klein-9b-fp8', 'flux-2-klein-9b-fp8.safetensors', 'diffusion_models', True),
        ('black-forest-labs/FLUX.2-klein-9b-kv-fp8', 'flux-2-klein-9b-kv-fp8.safetensors', 'diffusion_models', False),
        ('Comfy-Org/flux2-klein-9B', 'split_files/text_encoders/qwen_3_8b_fp8mixed.safetensors', 'text_encoders', True),
        ('Comfy-Org/flux2-dev', 'split_files/vae/flux2-vae.safetensors', 'vae', True),
        ('black-forest-labs/FLUX.2-klein-base-9b-fp8', 'flux-2-klein-base-9b-fp8.safetensors', 'diffusion_models', True),
        ('SOLRICKS/Flux2-Klein-9B-Realistic-Detail', 'Flux2 Klein 9B Realistic Detail LoRA.safetensors', 'loras', False),
        ('lokCX/4x-Ultrasharp', '4x-UltraSharp.pth', 'upscale_models', False),
    ]

if INSTALL_H3_VIDEO:
    files += [
        ('OliviaRossi/Minimax-h3_Singularity-x-10Eros-Max_PRISM', 'Minimax-h3_Singularity_x_10Eros-Max_PRISM_int8.safetensors', 'diffusion_models', True),
        ('Comfy-Org/MiniMax-H3', 'text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors', 'text_encoders', True),
        ('Comfy-Org/MiniMax-H3', 'vae/minimax_h3_video_vae_int8_convrot.safetensors', 'vae', True),
        ('Comfy-Org/MiniMax-H3', 'vae/minimax_h3_audio_vae_fp32.safetensors', 'vae', True),
        ('Comfy-Org/MiniMax-H3', 'loras/pika_h3_flex_ref2va_v1_bf16.safetensors', 'loras', True),
        (ASSETS, 'loras/minimax_h3_turbo_v4_step600_ema_DasiwaREF2VAHybridV1_0_curveproj1025_compat_v001.safetensors', 'loras', True),
        (ASSETS, 'loras/MysticXXX_MMH3-V2.safetensors', 'loras', True),
        (ASSETS, 'loras/H3_Combat_V2.safetensors', 'loras', True),
        (ASSETS, 'loras/Motion_Repair.safetensors', 'loras', True),
        (ASSETS, 'loras/H3_SPEED_slider.safetensors', 'loras', True),
        (ASSETS, 'semantic_bridge/t8_compat/BUNNY_H3_ActionLogic_Bridge_V1_T8_Compat.safetensors', 'semantic_bridge/t8_compat', True),
        (ASSETS, 'latent_upscale_models/minimax_h3_latent_upscaler_3d_fp16_V2.safetensors', 'latent_upscale_models', True),
    ]
    if INCLUDE_REWRITER:
        files.append((ASSETS, 'text_encoders/minimax_h3_rewriter_ref2va_qwen3.5_9b_w4a8.safetensors', 'text_encoders', True))

if INSTALL_PH3_IMAGE:
    files += [
        ('PrunaAI/P-H3-Image-Comfy', 'loras/p-h3-image_lora_bf16.safetensors', 'loras', True),
        ('PrunaAI/P-H3-Image-Comfy', 'text_encoders/p-h3-image_text_encoder_int8_convrot.safetensors', 'text_encoders', True),
        ('PrunaAI/P-H3-Image-Comfy', 'vae/p-h3-image_vae_int8_convrot.safetensors', 'vae', True),
    ]

t0 = time.time()
for repo, name, folder, required in files:
    target = COMFY / 'models' / folder / Path(name).name
    target.parent.mkdir(parents=True, exist_ok=True)
    cached = CACHE / Path(name).name if CACHE else None
    if not target.is_file():
        try:
            if cached and cached.is_file():
                print('نسخ من Google Drive:', cached.name); shutil.copy(str(cached), str(target))
            else:
                got = Path(hf_hub_download(repo_id=repo, filename=name, local_dir='/content/hf', token=_tok))
                shutil.move(str(got), str(target))
        except Exception as e:
            if required:
                raise
            print(f'تخطّي الملف الاختياري {target.name}: {e}')
            continue
    if cached and not cached.is_file() and target.is_file():
        print('حفظ نسخة في Google Drive:', cached.name); shutil.copy(str(target), str(cached))
    print(f'{folder:<28} {target.name[:55]:<55} {target.stat().st_size / 2**30:5.1f} GiB')

if INSTALL_H3_VIDEO:
    GUIDES = APP / 'guides'; GUIDES.mkdir(exist_ok=True)
    for g in ('VIDEO_PROMPT_WRITING_GUIDE_ref_en.md', 'VIDEO_PROMPT_WRITING_GUIDE_base_en.md'):
        got = Path(hf_hub_download(repo_id='MiniMaxAI/MiniMax-H3', filename='docs/' + g, local_dir='/content/hf', token=_tok))
        shutil.copy(str(got), str(GUIDES / g))

print(f'اكتمل تنزيل النماذج في {(time.time() - t0) / 60:.1f} دقيقة.')
"""),
    code("""#@title ③ تشغيل ComfyUI وToybox العربي وفتح الواجهة (وكيل Colab)
SAVE_TO_DRIVE = True  #@param {type:"boolean"}
#@markdown حفظ مفاتيح API داخل Google Drive (معطّل افتراضيًا للأمان)
SAVE_API_KEYS = False  #@param {type:"boolean"}

import json, os, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

COMFY = Path('/content/ComfyUI')
APP = Path('/content/minimax-h3-colab/toybox')
TOKEN_FILE = Path('/content/h3toybox_token')

def wait_http(url, name, log, tries=180):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2); print('اشتغل', name); return
        except Exception:
            time.sleep(2)
    print(open(log, encoding='utf-8', errors='ignore').read()[-3000:])
    raise RuntimeError('تعذّر تشغيل ' + name)

for proc in ('server', 'toybox'):
    if proc in globals() and globals()[proc].poll() is None:
        globals()[proc].terminate(); globals()[proc].wait()

# إزالة أي رمز Cloudflare قديم عند إعادة التشغيل المحلي
TOKEN_FILE.unlink(missing_ok=True)

DATA = Path('/content/h3toybox_data')
if SAVE_TO_DRIVE:
    try:
        from google.colab import drive
        drive.mount('/content/drive')
        DATA = Path('/content/drive/MyDrive/H3Toybox')
    except Exception as e:
        print('تعذّر ربط Google Drive؛ ستُحفظ الملفات مؤقتًا داخل الجلسة:', e)
DATA.mkdir(parents=True, exist_ok=True)
output_root = DATA / 'output'
(output_root / 'H3Toybox').mkdir(parents=True, exist_ok=True)

server = subprocess.Popen(
    [sys.executable, 'main.py', '--listen', '127.0.0.1', '--port', '8188', '--output-directory', str(output_root)],
    cwd=str(COMFY), env=_clean_child_env(),
    stdout=open('/content/comfyui.log', 'w'), stderr=subprocess.STDOUT,
)
wait_http('http://127.0.0.1:8188/system_stats', 'ComfyUI', '/content/comfyui.log')

cfg_path = DATA / 'config.json'
cfg = json.loads(cfg_path.read_text(encoding='utf-8')) if cfg_path.exists() else {}
cfg.update({
    'comfy_url': 'http://127.0.0.1:8188',
    'comfy_input_dir': str(COMFY / 'input'),
    'comfy_models_dir': str(COMFY / 'models'),
    'comfy_output_dir': str(output_root),
    'skills_dir': '/content/t8-enhancer/directional_skills',
    'free_after_rewrite': True,
})
cfg.pop('guides', None)
PH3 = ('loras/p-h3-image_lora_bf16.safetensors', 'text_encoders/p-h3-image_text_encoder_int8_convrot.safetensors', 'vae/p-h3-image_vae_int8_convrot.safetensors')
FLUX_REQ = ('diffusion_models/flux-2-klein-9b-fp8.safetensors', 'text_encoders/qwen_3_8b_fp8mixed.safetensors', 'vae/flux2-vae.safetensors')
ph3_ok = all((COMFY / 'models' / f).is_file() for f in PH3)
flux_ok = all((COMFY / 'models' / f).is_file() for f in FLUX_REQ)
cfg['agent'] = dict(cfg.get('agent') or {}, provider=(cfg.get('agent') or {}).get('provider', 'gemini'))
cfg['image'] = dict(
    cfg.get('image') or {},
    engine='flux' if flux_ok else 'ph3',
    installed=flux_ok or ph3_ok,
    flux_installed=flux_ok,
    ph3_installed=ph3_ok,
)
cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding='utf-8')
print('FLUX.2 Klein 9B:', 'جاهز' if flux_ok else 'غير مثبّت', '| P-H3-Image:', 'جاهز' if ph3_ok else 'غير مثبّت')

secrets_path = DATA / 'secrets.json' if SAVE_API_KEYS else Path('/content/h3toybox_secrets.json')
toybox_env = _clean_child_env({
    'H3TOYBOX_PORT': '8190',
    'H3TOYBOX_DATA': str(DATA),
    'H3TOYBOX_SECRETS': str(secrets_path),
    'H3TOYBOX_TOKEN_FILE': str(TOKEN_FILE),
    'COMFYUI_DIR': str(COMFY),
})
toybox = subprocess.Popen(
    [sys.executable, 'server.py'],
    cwd=str(APP), env=toybox_env,
    stdout=open('/content/toybox.log', 'w'), stderr=subprocess.STDOUT,
)
wait_http('http://127.0.0.1:8190/api/config', 'Toybox العربي', '/content/toybox.log', tries=30)
print('مجلد الأعمال:', DATA)
from google.colab import output
output.serve_kernel_port_as_window(8190, anchor_text='فتح استوديو ريم × H3')
"""),
    code("""#@title ③-ب نفق Cloudflare المحمي برمز جلسة عشوائي
# ينشئ رمز وصول عشوائيًا ويحفظه في /content/h3toybox_token ليُفعِّل شاشة الدخول داخل Toybox فورًا.
import os, re, secrets, subprocess, time
from pathlib import Path

TOKEN_FILE = Path('/content/h3toybox_token')
ACCESS_TOKEN = secrets.token_urlsafe(24)
TOKEN_FILE.write_text(ACCESS_TOKEN, encoding='utf-8')
os.chmod(TOKEN_FILE, 0o600)

if not Path('/content/cloudflared').exists():
    subprocess.run(['wget', '-q', '-O', '/content/cloudflared',
                    'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64'], check=True)
    subprocess.run(['chmod', '+x', '/content/cloudflared'], check=True)

if 'tun' in globals() and tun.poll() is None:
    tun.terminate(); tun.wait()
open('/content/cloudflared.log', 'w').close()
tun = subprocess.Popen(
    ['/content/cloudflared', 'tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:8190'],
    stdout=open('/content/cloudflared.log', 'a'), stderr=subprocess.STDOUT,
)
url = None
for _ in range(60):
    time.sleep(1)
    m = re.search(r'https://[a-z0-9-]+\\.trycloudflare\\.com', open('/content/cloudflared.log').read())
    if m:
        url = m.group(0); break

print('رابط Cloudflare:', url or 'تعذّر استخراج الرابط؛ راجع /content/cloudflared.log')
print('رمز الوصول (أدخله عند فتح الرابط — لا تشاركه):', ACCESS_TOKEN)
"""),
    code("""#@title ④ فحص الحالة والسجلات عند حدوث مشكلة
import subprocess
print(subprocess.run(['nvidia-smi'], capture_output=True, text=True).stdout)
print(subprocess.run(['free', '-g'], capture_output=True, text=True).stdout)
log = open('/content/comfyui.log', encoding='utf-8', errors='ignore').read()
keys = ('error', 'Error', 'Traceback', 'out of memory', 'SelfLift timing', 'Prompt executed', 'IMPORT FAILED')
print('\\n'.join(l for l in log.splitlines() if any(k in l for k in keys))[-4000:])
print('---- Toybox ----')
print(open('/content/toybox.log', encoding='utf-8', errors='ignore').read()[-2000:])
"""),
    code("""#@title ⑤ الإنهاء الآمن وإلغاء رمز Cloudflare
CONFIRM_SHUTDOWN = False  #@param {type:"boolean"}
from pathlib import Path

if CONFIRM_SHUTDOWN:
    for name in ('tun', 'toybox', 'server'):
        proc = globals().get(name)
        if proc is not None and proc.poll() is None:
            proc.terminate(); proc.wait(timeout=10)
    Path('/content/h3toybox_token').unlink(missing_ok=True)
    Path('/content/h3toybox_secrets.json').unlink(missing_ok=True)
    print('أُوقفت الخدمات وحُذفت الرموز المؤقتة. يمكنك الآن فصل بيئة التشغيل.')
else:
    print('تُركت الخدمات قيد التشغيل. فعّل CONFIRM_SHUTDOWN عند الانتهاء.')
"""),
]


NOTEBOOKS = {
    'H3_Digital_Human.ipynb': digital_human_cells,
    'H3_Basic_ComfyUI.ipynb': basic_cells,
    'H3_Toybox.ipynb': toybox_cells,
}

for fname, cs in NOTEBOOKS.items():
    nb = {
        'cells': cs,
        'metadata': {
            'accelerator': 'GPU',
            'colab': {'provenance': [], 'gpuType': 'L4'},
            'kernelspec': {'name': 'python3', 'display_name': 'Python 3'},
        },
        'nbformat': 4,
        'nbformat_minor': 0,
    }
    io.open(fname, 'w', encoding='utf-8', newline='\n').write(json.dumps(nb, ensure_ascii=False, indent=1) + '\n')
    for i, c in enumerate(cs):
        if c['cell_type'] == 'code':
            compile(c['source'], f'{fname}:cell{i}', 'exec')
    print('ok', fname, 'cells =', len(cs))
