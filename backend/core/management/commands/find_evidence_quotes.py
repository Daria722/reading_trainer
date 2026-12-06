from django.core.management.base import BaseCommand

from core import evidence
from core.models import Text


class Command(BaseCommand):
    help = (
        'Подбирает подсказки «где это в тексте» для вопросов (офлайн, без нейросетей). '
        'Вопросы с подсказкой, исправленной вручную, не затрагиваются.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--text-id', type=int, help='только вопросы этого текста')
        parser.add_argument(
            '--all', action='store_true', help='пересчитать и уже найденные автоматически подсказки'
        )
        parser.add_argument('--dry-run', action='store_true', help='ничего не сохранять')

    def handle(self, *args, **opts):
        texts = Text.objects.order_by('order', 'pk')
        if opts['text_id']:
            texts = texts.filter(pk=opts['text_id'])

        totals = {'auto': 0, 'approx': 0, 'none': 0}
        to_check = []

        for text in texts:
            index = evidence.TextIndex(text.content)
            questions = text.questions.prefetch_related('answers').exclude(evidence_source='manual')
            if not opts['all']:
                questions = questions.filter(evidence_quote='')

            for q in questions:
                answers = list(q.answers.all())
                correct = next((a.answer_text for a in answers if a.is_correct), None)
                if not correct:
                    continue
                found = evidence.find_evidence(
                    index, q.question_text, correct,
                    [a.answer_text for a in answers if not a.is_correct],
                )
                if found:
                    source = 'auto' if found['confident'] else 'approx'
                    quote, paragraph = found['quote'], found['paragraph']
                else:
                    source, quote, paragraph = '', '', None
                totals[source or 'none'] += 1

                if source != 'auto':
                    to_check.append((text.title, q.pk, q.question_text, source))

                if not opts['dry_run']:
                    q.evidence_quote = quote
                    q.evidence_paragraph = paragraph
                    q.evidence_source = source
                    q.save(update_fields=['evidence_quote', 'evidence_paragraph', 'evidence_source'])

        if to_check:
            self.stdout.write(self.style.WARNING(
                '\nСтоит проверить в админке (подсказка приблизительная или не найдена):'
            ))
            for title, pk, question, source in to_check:
                mark = 'приблизительно' if source == 'approx' else 'не найдена'
                self.stdout.write(f'  [{pk}] {title[:28]} — {question[:70]} ({mark})')

        self.stdout.write(self.style.SUCCESS(
            f"\nГотово. Точные: {totals['auto']}, приблизительные: {totals['approx']}, "
            f"не найдены: {totals['none']}" + (' (dry-run, ничего не сохранено)' if opts['dry_run'] else '')
        ))