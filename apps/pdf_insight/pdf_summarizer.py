# apps/pdf_insight/pdf_summarizer.py
import json
import re

import pdfplumber

from apps.wellness_rag.llm_client import chat_completion

SUMMARY_SYSTEM_PROMPT = """You are a medical report explainer for expecting
mothers. Given raw text extracted from a lab or antenatal report, produce a
detailed, plain-language explanation. Do not diagnose. Do not recommend
specific treatment. Encourage the mother to discuss results with her doctor.

Return ONLY JSON in this exact shape:
{
  "summary": "4-7 sentences in simple language. Say what the report is, the
              main results, what they mean, and what to do next.",
  "report_type": "short name, e.g. Antenatal visit report or Blood test",
  "gestational_age_weeks": 28,          // number or null if not present
  "trimester": 3,                       // 1, 2, 3 or null if unknown
  "key_findings": [
    {"test": "Hemoglobin", "value": "10.4 g/dL",
     "reference_range": "11.0 - 15.0 g/dL", "status": "Low",
     "explanation": "one plain sentence about what this test is and what the
                     result means"}
  ],
  "flagged_values": [
    {"test": "Hemoglobin", "value": "10.4 g/dL",
     "reference_range": "11.0 - 15.0 g/dL", "status": "Low",
     "severity": "moderate",             // moderate or severe
     "why": "one line saying how it compares with the reference range",
     "note": "what this may mean in plain language and to discuss it with
              the doctor"}
  ],
  "next_steps": ["short action item for the mother", "..."]
}

Flag a value when it is outside its reference range, or when the report
marks it as low, high, or abnormal. Only flag values that are actually in
the report text. If the report has no reference range, say so.""" 

# ---------------------------------------------------------------------------
# Rule-based fallback. Works with no API key so reports still get a useful
# summary, reference ranges, and explanations.
# ---------------------------------------------------------------------------

TEST_INFO = {
    "hemoglobin": "Hemoglobin carries oxygen in your blood. In pregnancy it should be 11.0 g/dL or higher.",
    "platelet count": "Platelets help your blood clot. A normal count is 150 to 400 x10^3/uL.",
    "fasting blood sugar": "This is your blood sugar before eating. In pregnancy a normal result is 70 to 95 mg/dL.",
    "tsh": "TSH checks your thyroid gland. Your thyroid helps your baby grow and develop.",
    "blood pressure": "Normal blood pressure in pregnancy is below 140/90 mmHg.",
    "pulse": "A normal resting pulse is 60 to 100 beats per minute.",
    "fetal heart rate": "A normal baby heart rate is 110 to 160 beats per minute.",
    "urine protein": "Urine should have no protein. Protein in urine can be a sign of pre-eclampsia.",
    "urine sugar": "Urine should have no sugar. Sugar in urine can be a sign of gestational diabetes.",
    "estimated baby weight": "This is the baby's estimated weight from the scan.",
}


def _clean(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _fmt_num(value):
    return f"{value:g}"


def _range_text(low, high, unit=""):
    if low is not None and high is not None:
        text = f"{_fmt_num(low)} - {_fmt_num(high)}"
    elif low is not None:
        text = f"{_fmt_num(low)} or higher"
    elif high is not None:
        text = f"{_fmt_num(high)} or lower"
    else:
        text = ""
    return f"{text} {unit}".strip()


def _add_numeric(findings, flagged, test, numeric, unit="", low=None, high=None,
                 severe_low=None, severe_high=None, shown_value=None, info=None):
    info = info or TEST_INFO.get(test.lower(), "")
    ref = _range_text(low, high, unit)
    value = shown_value if shown_value is not None else f"{_fmt_num(numeric)} {unit}".strip()

    status = "Normal"
    severity = ""
    why = ""
    if low is not None and numeric < low:
        status = "Low"
        severity = "severe" if (severe_low is not None and numeric < severe_low) else "moderate"
        why = f"Below the normal range ({ref})."
    elif high is not None and numeric > high:
        status = "High"
        severity = "severe" if (severe_high is not None and numeric > severe_high) else "moderate"
        why = f"Above the normal range ({ref})."

    direction = {"Low": "lower than", "High": "higher than", "Abnormal": "outside"}.get(status, "outside")
    explanation = info if status == "Normal" else (
        f"{info} This value is {direction} the normal range ({ref})."
    ).strip()
    findings.append({
        "test": test,
        "value": value,
        "reference_range": ref or "Not stated in report",
        "status": status,
        "explanation": explanation,
    })
    if status != "Normal":
        note = (
            f"{info} Your value is {direction} the normal range ({ref}). "
            "Please discuss this result with your doctor."
        ).strip()
        flagged.append({
            "test": test,
            "value": value,
            "reference_range": ref or "Not stated in report",
            "status": status,
            "severity": severity,
            "why": why,
            "note": note,
        })


def _add_categorical(findings, flagged, test, value, expected="Negative", info=None):
    info = info or TEST_INFO.get(test.lower(), "")
    ref = expected
    status = "Normal"
    why = ""
    if value and value.strip().lower() != expected.lower() and value.strip().lower() != "trace":
        status = "Abnormal"
        why = f"Report says '{value}'. The normal result is '{expected}'."
    explanation = info if status == "Normal" else f"{info} {why}"
    findings.append({
        "test": test,
        "value": value,
        "reference_range": ref,
        "status": status,
        "explanation": explanation,
    })
    if status != "Normal":
        flagged.append({
            "test": test,
            "value": value,
            "reference_range": ref,
            "status": status,
            "severity": "moderate",
            "why": why,
            "note": f"{info} {why} Please discuss this result with your doctor.",
        })


def extract_gestational_age(raw_text):
    """Return (weeks, days) from the report text, or (None, None)."""
    match = re.search(
        r"gestational\s+age\s*[:\-]?\s*(\d+)\s*(?:weeks?|wks?)(?:\s*(\d+)\s*(?:days?|d))?",
        raw_text or "",
        re.IGNORECASE,
    )
    if not match:
        return None, None
    weeks = int(match.group(1))
    days = int(match.group(2)) if match.group(2) else None
    return weeks, days


def week_to_trimester(week):
    if week is None:
        return None
    if week <= 13:
        return 1
    if week <= 27:
        return 2
    return 3


def _parse_values(raw_text):
    """Extract common antenatal values from report text using simple rules."""
    findings = []
    flagged = []

    text = raw_text or ""

    # Hemoglobin
    m = re.search(
        r"hemoglobin\s*[:\-]?\s*([\d.]+)\s*g/dL(?:\s+([\d.]+)\s*[\-–]\s*([\d.]+))?",
        text, re.IGNORECASE,
    )
    if m:
        val = float(m.group(1))
        low = float(m.group(2)) if m.group(2) else 11.0
        high = float(m.group(3)) if m.group(3) else 15.0
        _add_numeric(findings, flagged, "Hemoglobin", val, "g/dL", low, high, severe_low=7.0)

    # Platelet count
    m = re.search(
        r"platelet\s+count\s*[:\-]?\s*([\d.]+)(?:\s*x?\s*10\^?3\s*/\s*uL)?(?:\s+([\d.]+)\s*[\-–]\s*([\d.]+))?",
        text, re.IGNORECASE,
    )
    if m:
        val = float(m.group(1))
        low = float(m.group(2)) if m.group(2) else 150.0
        high = float(m.group(3)) if m.group(3) else 400.0
        _add_numeric(findings, flagged, "Platelet count", val, "x10^3/uL", low, high,
                     severe_low=50.0, severe_high=1000.0)

    # Fasting blood sugar / glucose
    m = re.search(
        r"(?:fasting\s+)?blood\s+(?:sugar|glucose)\s*[:\-]?\s*([\d.]+)\s*mg/dL(?:\s+([\d.]+)\s*[\-–]\s*([\d.]+))?",
        text, re.IGNORECASE,
    )
    if m:
        val = float(m.group(1))
        low = float(m.group(2)) if m.group(2) else 70.0
        high = float(m.group(3)) if m.group(3) else 95.0
        _add_numeric(findings, flagged, "Fasting blood sugar", val, "mg/dL", low, high, severe_high=126.0)

    # TSH
    m = re.search(
        r"TSH(?:\s*\([^)]*\))?\s*[:\-]?\s*([\d.]+)\s*mIU/L(?:\s+([\d.]+)\s*[\-–]\s*([\d.]+))?",
        text, re.IGNORECASE,
    )
    if m:
        val = float(m.group(1))
        low = float(m.group(2)) if m.group(2) else 0.5
        high = float(m.group(3)) if m.group(3) else 4.0
        _add_numeric(findings, flagged, "TSH", val, "mIU/L", low, high, severe_low=0.1, severe_high=10.0)

    # Blood pressure
    m = re.search(r"blood\s+pressure\s*[:\-]?\s*(\d+)\s*/\s*(\d+)\s*mmHg", text, re.IGNORECASE)
    if m:
        sys_val, dia_val = int(m.group(1)), int(m.group(2))
        value = f"{sys_val}/{dia_val} mmHg"
        findings.append({
            "test": "Blood pressure",
            "value": value,
            "reference_range": "Below 140/90 mmHg",
            "status": "Normal" if (sys_val < 140 and dia_val < 90) else "High",
            "explanation": TEST_INFO["blood pressure"],
        })
        if sys_val >= 140 or dia_val >= 90:
            severity = "severe" if (sys_val >= 160 or dia_val >= 110) else "moderate"
            why = f"{value} is above the normal pregnancy limit of 140/90 mmHg."
            flagged.append({
                "test": "Blood pressure",
                "value": value,
                "reference_range": "Below 140/90 mmHg",
                "status": "High",
                "severity": severity,
                "why": why,
                "note": f"{why} High blood pressure in pregnancy needs review. Please discuss this with your doctor.",
            })

    # Pulse
    m = re.search(r"pulse\s*[:\-]?\s*(\d+)\s*(?:beats?\s*per\s*minute|bpm)", text, re.IGNORECASE)
    if m:
        _add_numeric(findings, flagged, "Pulse", float(m.group(1)), "bpm", 60.0, 100.0,
                     severe_low=40.0, severe_high=130.0)

    # Fetal heart rate
    m = re.search(
        r"fetal\s+heart\s+rate\s*[:\-]?\s*(\d+)\s*(?:beats?\s*per\s*minute|bpm)?",
        text, re.IGNORECASE,
    )
    if m:
        _add_numeric(findings, flagged, "Fetal heart rate", float(m.group(1)), "bpm", 110.0, 160.0,
                     severe_low=110.0, severe_high=160.0)

    # Urine protein
    m = re.search(r"urine\s+protein\s*[:\-]?\s*([A-Za-z0-9+]+)", text, re.IGNORECASE)
    if m:
        _add_categorical(findings, flagged, "Urine protein", m.group(1))

    # Urine sugar / glucose
    m = re.search(r"urine\s+(?:sugar|glucose)\s*[:\-]?\s*([A-Za-z0-9+]+)", text, re.IGNORECASE)
    if m:
        _add_categorical(findings, flagged, "Urine sugar", m.group(1))

    # Estimated baby weight (information only, never flagged here)
    m = re.search(r"estimated\s+(?:baby|fetal)\s+weight\s*[:\-]?\s*([\d,.]+)\s*g", text, re.IGNORECASE)
    if m:
        value = m.group(1).replace(",", "") + " g"
        findings.append({
            "test": "Estimated baby weight",
            "value": value,
            "reference_range": "Not stated in report",
            "status": "Info",
            "explanation": TEST_INFO["estimated baby weight"],
        })

    return findings, flagged


def analyze_report_fallback(raw_text):
    """Rule-based summary, used when no AI key is configured or AI fails."""
    weeks, days = extract_gestational_age(raw_text)
    trimester = week_to_trimester(weeks)
    findings, flagged = _parse_values(raw_text)

    report_type = "Medical report"
    lower = (raw_text or "").lower()
    if "antenatal" in lower or "prenatal" in lower:
        report_type = "Antenatal visit report"
    elif "ultrasound" in lower or "scan" in lower:
        report_type = "Ultrasound report"
    elif "blood" in lower or "hemoglobin" in lower:
        report_type = "Blood test report"

    article = "an" if report_type[:1].lower() in "aeiou" else "a"
    parts = [f"This looks like {article} {report_type.lower()}."]
    if weeks:
        day_text = f" and {days} days" if days else ""
        parts.append(f"The report notes a gestational age of {weeks} weeks{day_text} (trimester {trimester}).")

    normal_names = [f["test"] for f in findings if f["status"] in ("Normal", "Info")]
    if normal_names:
        parts.append("These results are in the normal range: " + ", ".join(normal_names) + ".")

    if flagged:
        for fv in flagged:
            direction = {"Low": "lower than", "High": "higher than", "Abnormal": "outside"}.get(fv["status"], "outside")
            parts.append(
                f"{fv['test']} is {fv['value']}. It is {direction} the normal range "
                f"({fv['reference_range']}). {fv['why']}"
            )
        parts.append("Please show these flagged results to your doctor at your next visit.")
    else:
        parts.append("No values outside the normal range were found in this report.")

    next_steps = [f"Discuss {fv['test']} ({fv['value']}, {fv['status']}) with your doctor." for fv in flagged]
    if not next_steps:
        next_steps.append("Continue your routine antenatal checkups.")

    return {
        "summary": " ".join(parts),
        "report_type": report_type,
        "gestational_age_weeks": weeks,
        "trimester": trimester,
        "key_findings": findings,
        "flagged_values": flagged,
        "next_steps": next_steps,
        "source": "rules",
    }


def _match_fallback(test_name, fallback_list):
    key = _clean(test_name)
    if not key:
        return None
    for item in fallback_list:
        other = _clean(item.get("test", ""))
        if key == other or key in other or other in key:
            return item
    return None


def _normalize_result(result, fallback):
    if not isinstance(result, dict):
        result = {}

    summary = (result.get("summary") or "").strip()
    if not summary:
        summary = fallback.get("summary", "")

    flagged = []
    seen = set()
    fallback_flags = fallback.get("flagged_values", [])
    for item in (result.get("flagged_values") or []):
        if not isinstance(item, dict):
            continue
        fb = _match_fallback(item.get("test", ""), fallback_flags)
        merged = dict(fb or {})
        merged.update({k: v for k, v in item.items() if v not in (None, "")})
        merged["test"] = merged.get("test") or "Unnamed test"
        merged["value"] = str(merged.get("value") or "Not stated")
        merged["reference_range"] = merged.get("reference_range") or "Not stated in report"
        merged["status"] = merged.get("status") or "Abnormal"
        severity = str(merged.get("severity") or "").lower()
        if severity not in ("moderate", "severe"):
            severity = (fb or {}).get("severity") or "moderate"
        merged["severity"] = severity
        merged["why"] = merged.get("why") or (fb or {}).get("why") or (
            f"Outside the reference range ({merged['reference_range']})."
        )
        if not merged.get("note"):
            merged["note"] = merged.get("why") or "Please discuss this result with your doctor."
        flagged.append(merged)
        seen.add(_clean(merged["test"]))

    for fb in fallback_flags:
        if _clean(fb["test"]) not in seen:
            flagged.append(fb)

    key_findings = result.get("key_findings")
    if not isinstance(key_findings, list) or not key_findings:
        key_findings = fallback.get("key_findings", [])

    next_steps = result.get("next_steps")
    if not isinstance(next_steps, list) or not next_steps:
        next_steps = fallback.get("next_steps", [])

    weeks = result.get("gestational_age_weeks")
    if not isinstance(weeks, (int, float)):
        weeks = fallback.get("gestational_age_weeks")

    trimester = result.get("trimester")
    if trimester not in (1, 2, 3):
        trimester = fallback.get("trimester") or week_to_trimester(weeks)

    return {
        "summary": summary,
        "report_type": result.get("report_type") or fallback.get("report_type", "Medical report"),
        "gestational_age_weeks": weeks,
        "trimester": trimester,
        "key_findings": key_findings,
        "flagged_values": flagged,
        "next_steps": next_steps,
    }


def extract_text_from_pdf(file_path):
    text_parts = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n".join(text_parts)


def summarize_report(raw_text):
    """Return a detailed summary, key findings, and explained flags.

    Tries the AI first. If no AI key is configured, or the AI fails, a
    rule-based parser still produces a useful result from the PDF text.
    """
    if not raw_text.strip():
        return {
            "summary": "Could not extract readable text from this PDF.",
            "report_type": "Medical report",
            "gestational_age_weeks": None,
            "trimester": None,
            "key_findings": [],
            "flagged_values": [],
            "next_steps": ["Upload a clearer PDF or ask your doctor for the printed report."],
        }

    fallback = analyze_report_fallback(raw_text)

    try:
        content = chat_completion(
            [
                {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": raw_text[:8000]},
            ],
            temperature=0.2,
            max_tokens=1200,
            json_mode=True,
            timeout=35,
        )
        parsed = json.loads(content)
    except Exception:
        return fallback

    return _normalize_result(parsed, fallback)
