import random
import time

from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .badges import get_badges
from .evidence import TextIndex, find_evidence, explain_mistake
from .models import Text, Question, Answer, ReadingResult, ResultAnswer
from .services import calculate_metrics


def _user_results_condition(request):
    session_ids = request.session.get('result_ids', [])
    condition = Q(pk__in=session_ids)
    if request.user.is_authenticated:
        condition = condition | Q(user=request.user)
    return condition


def text_list(request):
    texts = Text.objects.order_by('order', 'pk')
    first_text = texts.first()
    return render(request, 'text_list.html', {
        'texts': texts,
        'first_text': first_text,
    })


@ensure_csrf_cookie
def text_read(request, pk):
    text = get_object_or_404(Text, pk=pk)
    for key in ('read_end', 'question_ids'):
        request.session.pop(key, None)
    request.session['read_start'] = time.time()
    request.session['read_text_id'] = text.pk
    return render(request, 'text_read.html', {'text': text})


def text_finish(request, pk):
    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'method not allowed'}, status=405)
    start = request.session.get('read_start')
    if start is None or request.session.get('read_text_id') != pk:
        return JsonResponse({'error': 'reading not started'}, status=400)
    if 'read_end' not in request.session:
        request.session['read_end'] = time.time()
    seconds = max(0.1, request.session['read_end'] - start)
    return JsonResponse({'seconds': round(seconds, 1)})


def text_test(request, pk):
    text = get_object_or_404(Text, pk=pk)

    if request.session.get('read_text_id') != text.pk or 'read_end' not in request.session:
        return redirect('text_read', pk=text.pk)

    if request.method == 'GET':
        if 'question_ids' not in request.session:
            all_ids = list(text.questions.values_list('pk', flat=True))
            n = getattr(settings, 'QUESTIONS_PER_TEST', len(all_ids))
            request.session['question_ids'] = random.sample(all_ids, min(n, len(all_ids)))

        ids = request.session['question_ids']
        by_id = {
            q.pk: q for q in Question.objects.filter(pk__in=ids).prefetch_related('answers')
        }
        questions = [by_id[i] for i in ids if i in by_id]

        for q in questions:
            answers = list(q.answers.all())
            random.shuffle(answers)
            q.shuffled_answers = answers

        return render(request, 'test.html', {'text': text, 'questions': questions})

    question_ids = request.session.get('question_ids', [])
    by_id = {q.pk: q for q in Question.objects.filter(pk__in=question_ids, text=text)}
    answer_map = {
        a.pk: a for a in Answer.objects.filter(question_id__in=by_id.keys())
    }

    rows, correct = [], 0
    for order, qid in enumerate(question_ids):
        q = by_id.get(qid)
        if q is None:
            continue
        selected = None
        raw = request.POST.get(f'q_{q.pk}')
        if raw and raw.isdigit():
            cand = answer_map.get(int(raw))
            if cand and cand.question_id == q.pk:
                selected = cand
        is_ok = bool(selected and selected.is_correct)
        if is_ok:
            correct += 1
        rows.append(ResultAnswer(
            question=q, selected_answer=selected, is_correct=is_ok, order=order
        ))

    total = len(rows)
    read_start = request.session.get('read_start', request.session['read_end'])
    reading_time = max(0.1, request.session['read_end'] - read_start)

    metrics = calculate_metrics(
        word_count=text.word_count,
        time_seconds=reading_time,
        correct=correct,
        total=total,
    )

    with transaction.atomic():
        result = ReadingResult.objects.create(
            text=text,
            user=request.user if request.user.is_authenticated else None,
            reading_time_seconds=reading_time,
            words_per_minute=metrics['wpm'],
            questions_total=total,
            correct_answers=correct,
            comprehension=metrics['quality_percent'],
            norm_time_seconds=metrics['norm_time'],
            efficiency=metrics['efficiency'],
        )
        for row in rows:
            row.result = result
        ResultAnswer.objects.bulk_create(rows)

    saved_ids = request.session.get('result_ids', [])
    if result.pk not in saved_ids:
        saved_ids.insert(0, result.pk)
    request.session['result_ids'] = saved_ids[:50]

    for key in ('read_start', 'read_end', 'read_text_id', 'question_ids'):
        request.session.pop(key, None)

    return redirect('result', pk=result.pk)


def build_review(result):
    index = TextIndex(result.text.content)
    items = (
        result.review_items
        .select_related('question', 'selected_answer')
        .prefetch_related('question__answers')
    )

    review = []
    for item in items:
        q = item.question
        answers = list(q.answers.all())
        correct = next((a for a in answers if a.is_correct), None)

        evidence = None
        if q.evidence_quote:
            evidence = {
                'quote': q.evidence_quote,
                'paragraph': q.evidence_paragraph,
                'approx': q.evidence_source == 'approx',
            }
        elif correct:
            found = find_evidence(
                index, q.question_text, correct.answer_text,
                [a.answer_text for a in answers if not a.is_correct],
            )
            if found:
                evidence = {
                    'quote': found['quote'],
                    'paragraph': found['paragraph'],
                    'approx': not found['confident'],
                }

        explanation = ''
        if not item.is_correct and correct:
            selected_text = item.selected_answer.answer_text if item.selected_answer else ''
            explanation = explain_mistake(index, selected_text, correct.answer_text, evidence)

        review.append({
            'item': item,
            'question': q,
            'selected': item.selected_answer,
            'correct': correct,
            'evidence': evidence,
            'explanation': explanation,
        })
    return review


def result(request, pk):
    result = get_object_or_404(ReadingResult.objects.select_related('text'), pk=pk)
    badge, extra_badges = get_badges(result.words_per_minute, result.comprehension)

    others = (
        ReadingResult.objects
        .filter(text=result.text, words_per_minute__lte=600)
        .exclude(pk=result.pk)
    )
    stats = others.aggregate(
        attempts=Count('pk'),
        avg_wpm=Avg('words_per_minute'),
        avg_q=Avg('comprehension'),
        avg_e=Avg('efficiency'),
    )

    compare = []
    if stats['attempts']:
        pairs = [
            ('Скорость V', result.words_per_minute, stats['avg_wpm'], 'слов/мин', 'слов/мин'),
            ('Понимание Q', result.comprehension, stats['avg_q'], '%', 'п.п.'),
            ('Эффективность E', result.efficiency, stats['avg_e'], 'усв. слов/мин', 'усв. слов/мин'),
        ]
        for label, value, avg, unit, diff_unit in pairs:
            diff = value - avg
            compare.append({
                'label': label,
                'value': value,
                'avg': avg,
                'unit': unit,
                'diff_unit': diff_unit,
                'up': diff >= 0,
                'same': abs(diff) < 0.5,
                'abs_diff': abs(diff),
            })

    time_diff = abs(result.reading_time_seconds - result.norm_time_seconds)
    faster = result.reading_time_seconds <= result.norm_time_seconds

    review = build_review(result)
    mistakes = sum(1 for r in review if not r['item'].is_correct)

    return render(request, 'result.html', {
        'result': result,
        'badge': badge,
        'extra_badges': extra_badges,
        'stats': stats,
        'compare': compare,
        'time_diff': time_diff,
        'faster': faster,
        'review': review,
        'mistakes': mistakes,
    })


def results_list(request):
    attempts_qs = (
        ReadingResult.objects
        .filter(_user_results_condition(request))
        .select_related('text')
        .order_by('-completed_at', '-pk')
    )
    attempts = list(attempts_qs)

    summary = attempts_qs.aggregate(
        total_attempts=Count('pk'),
        avg_wpm=Avg('words_per_minute'),
        avg_q=Avg('comprehension'),
        avg_e=Avg('efficiency'),
    )

    first_text = Text.objects.order_by('order', 'pk').first()

    return render(request, 'results_list.html', {
        'attempts': attempts,
        'summary': summary,
        'first_text': first_text,
    })


@require_POST
def result_delete(request, pk):
    obj = get_object_or_404(ReadingResult.objects.filter(_user_results_condition(request)), pk=pk)
    obj.delete()

    saved_ids = request.session.get('result_ids', [])
    if pk in saved_ids:
        request.session['result_ids'] = [i for i in saved_ids if i != pk]

    return redirect('results_list')