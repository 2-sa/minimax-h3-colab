---
name: h3-colab-digital-human
description: إنتاج فيديو متحدث رقمي عبر MiniMax H3 على خادم ComfyUI (Colab أو محلي) باستخدام صورة شخصية ووصف واحد.
---

# المتحدث الرقمي بـ MiniMax H3

## ما يجهّزه المستخدم
1. افتح `H3_Basic_ComfyUI.ipynb` أو `H3_Digital_Human.ipynb` من المستودع <https://github.com/2-sa/minimax-h3-colab> على بيئة **L4 GPU**.
2. شغّل الخلايا `①` ثم `②` ثم `③-ب` ثم `④`، وزوّد الأداة برابط `https://….trycloudflare.com` (سري، لا يُنشر).
3. وفّر مسار الصورة الشخصية والوصف المطلوب (الحوار، النبرة، والمدة؛ الافتراضي 10 ثوانٍ).

## خطوات التنفيذ
### 1. اختبار الاتصال
```powershell
powershell -ExecutionPolicy Bypass -File "<skill>/scripts/h3_colab.ps1" -Url <URL> -Check
```
أو عبر Python:
```bash
python3 <skill>/scripts/h3_colab.py --url <URL> --check
```

### 2. إعداد الوصف
- افحص الصورة أولًا وصف ملامح الشخصية وملابسها والمشهد بدقة متطابقة معها.
- اتبع صيغة Ref2VA الرسمية من مرجع `ref-en.txt` (المذكور في `references/H3_NOTICE.md`).
- ضع الحوار المنطوق داخل `<d>[Arabic] …</d>` أو اللغة الأصلية التي طلبها المستخدم، واحفظ النص في ملف `prompt.txt` بترميز UTF-8.

### 3. التوليد والتنزيل
```bash
python3 <skill>/scripts/h3_colab.py --url <URL> --image photo.jpg --prompt prompt.txt --seconds 10 --out result.mp4
```

### 4. المراجعة
تحقّق من تطابق الوجه والملابس ومزامنة الشفاه وخلو الفيديو من نصوص غير مطلوبة.
