from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404
from .models import PsychometricTest
from .forms import build_test_form, extract_answers, QUESTIONS


@login_required
def select_test_page(request):
    """GET /psychometric/ -- choose which scale to take, plus recent results."""
    history = PsychometricTest.objects.filter(user=request.user).order_by("-taken_at")[:10]
    return render(request, "psychometric/select.html", {
        "test_types": PsychometricTest.TestType.choices,
        "history": history,
        "header_title": "Psychometric Test",
        "header_subtitle": "Assess your emotional and mental wellbeing",
    })


@login_required
def take_test_page(request, test_type):
    """GET/POST /psychometric/take/<test_type>/ -- answer all questions for one scale."""
    if test_type not in QUESTIONS:
        raise Http404("Unknown test type")

    if request.method == "POST":
        form = build_test_form(test_type, data=request.POST)
        if form.is_valid():
            answers = extract_answers(form, test_type)
            test = PsychometricTest.objects.create(user=request.user, test_type=test_type, answers=answers)
            return redirect("psychometric-result", test_id=test.id)
    else:
        form = build_test_form(test_type)

    return render(request, "psychometric/take_test.html", {
        "form": form,
        "test_type": test_type,
        "test_type_label": dict(PsychometricTest.TestType.choices)[test_type],"header_title": "Psychometric Test",
"header_subtitle": "Assess your emotional and mental wellbeing",
    })


@login_required
def test_result_page(request, test_id):
    """GET /psychometric/result/<id>/ -- score + risk level after submitting."""
    test = get_object_or_404(PsychometricTest, id=test_id, user=request.user)
    return render(request, "psychometric/result.html", {"test": test,"header_title": "Psychometric Test",
"header_subtitle": "Assess your emotional and mental wellbeing",})


@login_required
def test_history_page(request):
    """
    GET /psychometric/history/ -- full history + a trend chart per test type.
    Each scale (PSS-10/EPDS/GAD-7) has its own scoring range, so they're
    charted separately rather than combined onto one axis.
    """
    all_tests = PsychometricTest.objects.filter(user=request.user).order_by("taken_at")

    charts = []
    for value, label in PsychometricTest.TestType.choices:
        tests_of_type = [t for t in all_tests if t.test_type == value]
        if not tests_of_type:
            continue

        cutoffs = PsychometricTest.CUTOFFS[value]
        charts.append({
            "test_type": value,
            "label": label,
            "labels": [t.taken_at.strftime("%b %d, %Y") for t in tests_of_type],
            "scores": [t.total_score for t in tests_of_type],
            "moderate_cutoff": cutoffs["moderate"],
            "high_cutoff": cutoffs["high"],
            "latest_risk": tests_of_type[-1].risk_level,
            "attempt_count": len(tests_of_type),
        })

    tests = list(all_tests)
    latest_test = tests[-1] if tests else None

    risk_counts = {"low": 0, "moderate": 0, "high": 0}
    type_counts = {}
    for t in tests:
        risk_counts[t.risk_level] = risk_counts.get(t.risk_level, 0) + 1
        type_counts[t.test_type] = type_counts.get(t.test_type, 0) + 1

    # Last 6 months of activity, including empty months.
    from datetime import date

    today = date.today()
    month_keys = []
    for i in range(5, -1, -1):
        total = today.year * 12 + (today.month - 1) - i
        month_keys.append((total // 12, total % 12 + 1))
    month_labels = [date(y, m, 1).strftime("%b") for y, m in month_keys]
    month_counts = [
        sum(1 for t in tests if t.taken_at and t.taken_at.year == y and t.taken_at.month == m)
        for y, m in month_keys
    ]

    most_type = max(type_counts, key=type_counts.get) if type_counts else None
    most_label = dict(PsychometricTest.TestType.choices).get(most_type) if most_type else None
    most_count = type_counts.get(most_type, 0) if most_type else 0

    trend = None
    if latest_test:
        same_type = [t for t in tests if t.test_type == latest_test.test_type]
        if len(same_type) >= 2:
            diff = latest_test.total_score - same_type[-2].total_score
            if diff < 0:
                trend = {"label": "Improving", "diff": diff, "abs_diff": abs(diff), "color": "green"}
            elif diff > 0:
                trend = {"label": "Worsening", "diff": diff, "abs_diff": abs(diff), "color": "red"}
            else:
                trend = {"label": "Stable", "diff": 0, "abs_diff": 0, "color": "gray"}

    latest_answers = []
    latest_interpretation = ""
    if latest_test:
        config = QUESTIONS.get(latest_test.test_type)
        scale_map = dict(config["scale"]) if config else {}
        for i, score in enumerate(latest_test.answers or []):
            question_text = (
                config["questions"][i]
                if config and i < len(config["questions"])
                else f"Question {i + 1}"
            )
            latest_answers.append({
                "question": question_text,
                "score": score,
                "label": scale_map.get(score, str(score)),
            })
        scale_name = latest_test.get_test_type_display()
        if latest_test.risk_level == "high":
            latest_interpretation = (
                f"Your {scale_name} score is {latest_test.total_score}, which is in the high risk range. "
                "This is not a diagnosis. Please talk to your doctor or a counsellor soon."
            )
        elif latest_test.risk_level == "moderate":
            latest_interpretation = (
                f"Your {scale_name} score is {latest_test.total_score}, which is in the moderate risk range. "
                "Please mention how you feel at your next visit."
            )
        else:
            latest_interpretation = (
                f"Your {scale_name} score is {latest_test.total_score}, which is in the low risk range. "
                "Keep checking in with yourself."
            )

    return render(request, "psychometric/history.html", {
        "charts": charts,
        "all_tests": list(reversed(tests)),  # newest first for the table
        "has_data": bool(tests),
        "latest_test": latest_test,
        "latest_max_score": {"PSS10": 40, "EPDS": 30, "GAD7": 21}.get(latest_test.test_type, "") if latest_test else "",
        "latest_answers": latest_answers,
        "latest_interpretation": latest_interpretation,
        "risk_counts": risk_counts,
        "month_labels": month_labels,
        "month_counts": month_counts,
        "most_label": most_label,
        "most_count": most_count,
        "trend": trend,
        "header_title": "Psychometric Test",
        "header_subtitle": "Assess your emotional and mental wellbeing",
    })