# استوديو ريم × MiniMax H3 على Google Colab

واجهة عربية موحّدة (**RTL**) خالية من `Gradio` ومن أي تتبع أو خطوط خارجية، تدمج مزايا **FLUX.2 Klein 9B** الآمنة وتحسين الصور مع قدرات **MiniMax H3** لتوليد الفيديو والفيلم القصير على بطاقة **L4 GPU**.

| الدفتر | الوصف | الفتح |
|---|---|---|
| **H3_Toybox** (الموحّد) | استوديو ريم × H3 العربي: صور `FLUX.2 Klein 9B`، تحسين الصور (`4x-UltraSharp`)، مقارنة «قبل وبعد»، تثبيت الوجه، مدير النماذج الآمن، فيديو `MiniMax H3`، صور `P-H3-Image` (اختيارية)، ووكيل الفيلم القصير — مع نفق Cloudflare محمي برمز وصول | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/2-sa/minimax-h3-colab/blob/main/H3_Toybox.ipynb) |
| **H3_Basic_ComfyUI** | تثبيت نظيف لمحرك ComfyUI ونماذج MiniMax H3 دون سير عمل مسبق لبناء عقدك يدويًا | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/2-sa/minimax-h3-colab/blob/main/H3_Basic_ComfyUI.ipynb) |
| **H3_Digital_Human** | صورة شخصية واحدة ووصف واحد لإنتاج فيديو متحدث رقمي | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/2-sa/minimax-h3-colab/blob/main/H3_Digital_Human.ipynb) |

## المتطلبات
- بيئة **L4 GPU** في Google Colab (أو A100؛ لا تدعم T4 نماذج `int8`).
- توكن **Hugging Face للقراءة فقط** محفوظ في أسرار Colab باسم `HF_TOKEN` (يُقرأ للتنزيل فقط ويُعزل عن عملية ComfyUI وإضافاتها).

## الخصوصية وانعدام التتبع (Zero Telemetry)
- أُزيل `Gradio` والخطوط الخارجية والروابط العامة غير المحمية.
- تُفعَّل متغيرات تعطيل التتبع تلقائيًا في جميع الدفاتر وفي `toybox/server.py`:
  - `HF_HUB_DISABLE_TELEMETRY=1`
  - `DO_NOT_TRACK=1`
  - `DISABLE_TELEMETRY=1`
  - `SCARF_NO_ANALYTICS=1`
  - `GRADIO_ANALYTICS_ENABLED=False`
  - `ANONYMIZED_TELEMETRY=False`
  - `PYTORCH_NO_TELEMETRY=1`
  - `COMFYUI_DISABLE_TELEMETRY=1`

## الأمان ونفق Cloudflare
- **رمز وصول عشوائي لنفق Cloudflare:** تولّد الخلية `③-ب` في `H3_Toybox.ipynb` رمزًا عشوائيًا محفوظًا في `/content/h3toybox_token` بصلاحية `0600`، وتفرض الواجهة شاشة دخول عربية (`HttpOnly` و`SameSite=Lax` و`Secure` خلف HTTPS) مع تقييد معدل المحاولات.
- **حماية الخادم:** ترويسات `CSP` (دون نصوص برمجية مضمّنة) و`X-Content-Type-Options: nosniff` و`X-Frame-Options: SAMEORIGIN` و`Referrer-Policy: no-referrer` و`Cross-Origin-Resource-Policy: same-origin`، وصدّ طلبات `POST` ذات المصدر الخارجي (`Sec-Fetch-Site: cross-site`).
- **حماية من SSRF واختراق المسارات:** منع تعديل مسارات الخادم من `/api/config`، وقصر `comfy_url` على العناوين المحلية (`127.0.0.1` / `localhost`)، وحظر روابط `file://` وعناوين بيانات السحابة والشبكات الخاصة في مدير تنزيل النماذج، مع تمرير مفتاح Civitai في ترويسة `Authorization` فقط.
- **قصر النماذج على المحتوى الآمن:** استُبعدت تمامًا ميزة إزالة الملابس ونماذج NSFW من جميع الدفاتر والشفرات.

## البنية والتشغيل للمطوّرين
تُولَّد الدفاتر الثلاثة من [`tools/build_notebooks.py`](tools/build_notebooks.py)؛ عدّل المصدر ثم أعد البناء:

```bash
python3 tools/build_notebooks.py
python3 -m unittest discover -s tests -v
```
