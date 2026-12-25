"use strict";

const form = document.getElementById("authForm");
const input = document.getElementById("tokenInput");
const errEl = document.getElementById("authError");
const submitBtn = document.getElementById("authSubmit");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  errEl.hidden = true;
  errEl.textContent = "";
  const token = input.value.trim();
  if (!token) {
    errEl.textContent = "أدخل رمز الوصول أولًا.";
    errEl.hidden = false;
    return;
  }
  submitBtn.disabled = true;
  submitBtn.textContent = "جارٍ التحقق…";
  try {
    const r = await fetch("api/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok || data.error) {
      throw new Error(data.error || "رمز الوصول غير صحيح.");
    }
    location.reload();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.hidden = false;
    submitBtn.disabled = false;
    submitBtn.textContent = "تسجيل الدخول";
    input.select();
  }
});
