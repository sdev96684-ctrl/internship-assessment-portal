/**
 * Strict client-side registration validation matching server-side Pydantic rules.
 * - Normalizes whitespace & Unicode (NFKC)
 * - Blocks invalid characters while typing where safe
 * - Shows inline messages on blur and input
 * - Keeps Continue button disabled until every field + consent is valid
 */
(function () {
  const form = document.getElementById("register-form");
  if (!form) return;

  const minYear = Number(form.dataset.minYear || 2025);
  const maxYear = Number(form.dataset.maxYear || 2032);
  const phonePrefix = form.dataset.phonePrefix || "+91";
  const phoneDigitsLen = Number(form.dataset.phoneDigitsLen || 10);
  const phoneStartDigits = form.dataset.phoneStarts || "6789";

  const submitBtn = document.getElementById("register-submit-btn");
  const consentEl = document.getElementById("consent_given");

  const LETTER_RE = /\p{L}/u;
  const NAME_ALLOWED_RE = /^[\p{L}\s.'-]+$/u;
  const COLLEGE_ALLOWED_RE = /^[\p{L}\s.,&'()-/]+$/u;
  const DEGREE_ALLOWED_RE = /^[\p{L}\s.\-()/]+$/u;
  const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
  const CGPA_PCT_RE = /^(\d+(?:\.\d+)?)\s*(%|cgpa|percentage)?$/i;

  function normText(val) {
    return (val || "").normalize("NFKC").replace(/\s+/g, " ").trim();
  }

  function countLetters(str) {
    let count = 0;
    for (const ch of str) {
      if (LETTER_RE.test(ch)) count += 1;
    }
    return count;
  }

  const validators = {
    full_name(raw) {
      const val = normText(raw);
      if (val.length < 2 || val.length > 60) {
        return "Full name must be between 2 and 60 characters.";
      }
      if (/\d/.test(val)) {
        return "Full name cannot contain digits.";
      }
      if (!NAME_ALLOWED_RE.test(val)) {
        return "Full name may only contain letters, spaces, hyphens, apostrophes, and dots.";
      }
      if (countLetters(val) < 2) {
        return "Full name must include at least 2 letters.";
      }
      return "";
    },
    email(raw) {
      const val = normText(raw).toLowerCase();
      if (!val || val.length > 254) {
        return "Enter a valid email address (at most 254 characters).";
      }
      if ((val.match(/@/g) || []).length !== 1 || val.includes("..") || !EMAIL_RE.test(val)) {
        return "Enter a valid email address.";
      }
      return "";
    },
    phone(raw) {
      const val = normText(raw);
      let body = val;
      if (phonePrefix && val.startsWith(phonePrefix)) {
        body = val.slice(phonePrefix.length).trim();
      }
      if (!/^\d+$/.test(body) || body.length !== phoneDigitsLen) {
        return "Enter a valid " + phoneDigitsLen + "-digit phone number (optional " + phonePrefix + " prefix, digits only).";
      }
      if (!phoneStartDigits.includes(body[0])) {
        return "Phone number must start with " + phoneStartDigits.split("").join(", ") + ".";
      }
      return "";
    },
    college(raw) {
      const val = normText(raw);
      if (val.length < 2 || val.length > 100) {
        return "College or university must be between 2 and 100 characters.";
      }
      if (/\d/.test(val)) {
        return "College or university cannot contain digits.";
      }
      if (!COLLEGE_ALLOWED_RE.test(val)) {
        return "College contains unsupported characters.";
      }
      if (countLetters(val) < 2) {
        return "College or university must include at least 2 letters.";
      }
      return "";
    },
    degree(raw) {
      const val = normText(raw);
      if (val.length < 2 || val.length > 100) {
        return "Degree must be between 2 and 100 characters.";
      }
      if (/\d/.test(val)) {
        return "Degree cannot contain digits.";
      }
      if (!DEGREE_ALLOWED_RE.test(val)) {
        return "Degree may only contain letters, spaces, dots, hyphens, slashes, and parentheses.";
      }
      if (countLetters(val) < 2) {
        return "Degree must include at least 2 letters.";
      }
      return "";
    },
    graduation_year(raw) {
      const val = normText(raw);
      if (!/^\d{4}$/.test(val)) {
        return "Graduation year must be exactly 4 digits.";
      }
      const yr = Number(val);
      if (yr < minYear || yr > maxYear) {
        return "Graduation year must be between " + minYear + " and " + maxYear + ".";
      }
      return "";
    },
    cgpa_or_percentage(raw) {
      const val = normText(raw);
      const m = val.match(CGPA_PCT_RE);
      if (!m) {
        return "Enter a valid CGPA (0-10) or percentage (0-100).";
      }
      const num = Number(m[1]);
      const unit = (m[2] || "").toLowerCase();
      if (unit === "cgpa") {
        if (num < 0 || num > 10) return "CGPA must be between 0 and 10.";
      } else {
        if (num < 0 || num > 100) return "Percentage must be between 0 and 100.";
      }
      return "";
    },
  };

  const touched = {};
  const fields = Object.keys(validators);

  function showFieldState(name, forceShow) {
    const input = document.getElementById(name);
    const errEl = document.getElementById("err-" + name);
    if (!input || !errEl) return true;
    const msg = validators[name](input.value);
    const shouldShow = forceShow || touched[name] || Boolean(errEl.dataset.serverError);
    if (shouldShow && msg) {
      errEl.textContent = msg;
      errEl.classList.remove("hidden");
      input.classList.add("has-error");
    } else if (!msg) {
      errEl.textContent = "";
      errEl.classList.add("hidden");
      errEl.dataset.serverError = "";
      input.classList.remove("has-error");
    }
    return msg === "";
  }

  function updateSubmitButton() {
    let allValid = true;
    fields.forEach(function (name) {
      const input = document.getElementById(name);
      if (!input || validators[name](input.value) !== "") {
        allValid = false;
      }
    });
    if (!consentEl || !consentEl.checked) {
      allValid = false;
    }
    if (submitBtn) {
      submitBtn.disabled = !allValid;
    }
    return allValid;
  }

  // Block invalid characters while typing where safe
  ["full_name", "college", "degree"].forEach(function (name) {
    const el = document.getElementById(name);
    if (!el) return;
    el.addEventListener("input", function () {
      if (/\d/.test(el.value)) {
        el.value = el.value.replace(/\d+/g, "");
      }
    });
  });

  const yearEl = document.getElementById("graduation_year");
  if (yearEl) {
    yearEl.addEventListener("input", function () {
      if (/[^\d]/.test(yearEl.value)) {
        yearEl.value = yearEl.value.replace(/[^\d]+/g, "");
      }
    });
  }

  const phoneEl = document.getElementById("phone");
  if (phoneEl) {
    phoneEl.addEventListener("input", function () {
      const raw = phoneEl.value;
      const cleaned = raw.replace(/[^0-9+\s]/g, "");
      if (cleaned !== raw) {
        phoneEl.value = cleaned;
      }
    });
  }

  fields.forEach(function (name) {
    const el = document.getElementById(name);
    if (!el) return;
    el.addEventListener("input", function () {
      const errEl = document.getElementById("err-" + name);
      if (errEl) errEl.dataset.serverError = "";
      showFieldState(name, false);
      updateSubmitButton();
    });
    el.addEventListener("blur", function () {
      touched[name] = true;
      showFieldState(name, true);
      updateSubmitButton();
    });
  });

  if (consentEl) {
    consentEl.addEventListener("change", updateSubmitButton);
  }

  form.addEventListener("submit", function (event) {
    let ok = true;
    fields.forEach(function (name) {
      touched[name] = true;
      if (!showFieldState(name, true)) ok = false;
    });
    if (!consentEl || !consentEl.checked) ok = false;
    if (!ok) {
      event.preventDefault();
      updateSubmitButton();
    }
  });

  updateSubmitButton();
})();
