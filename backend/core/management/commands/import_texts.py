import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import evidence
from core.models import Text, Question, Answer

CORRECT_MARK = '✅'
ANSWERS_PER_QUESTION = 4


def parse_file(raw):
    title_m = re.search(r'Название текста:\s*(.+)', raw)
    body_m = re.search(r'Текст для чтения:\s*(.*?)\n\s*Вопросы\b[^\n]*\n(.*)', raw, re.S)
    if not title_m or not body_m:
        raise ValueError('не найдены разделы «Название текста», «Текст для чтения» или «Вопросы»')

    title = title_m.group(1).strip()
    content = body_m.group(1).strip()
    lines = [l.strip() for l in body_m.group(2).splitlines() if l.strip()]

    block = 1 + ANSWERS_PER_QUESTION
    if not lines or len(lines) % block != 0:
        raise ValueError(
            f'после слова «Вопросы» {len(lines)} непустых строк, '
            f'а должно быть кратно {block} (вопрос + {ANSWERS_PER_QUESTION} варианта)'
        )

    questions = []
    for i in range(0, len(lines), block):
        q_text = re.sub(r'^\d+[.)]\s*', '', lines[i])
        answers = []
        for line in lines[i + 1:i + block]:
            is_correct = CORRECT_MARK in line
            answers.append((line.replace(CORRECT_MARK, '').strip(), is_correct))
        if sum(1 for _, ok in answers if ok) != 1:
            raise ValueError(f'у вопроса «{q_text}» должен быть ровно один верный вариант (✅)')
        questions.append((q_text, answers))
    return title, content, questions


def collect_paths(args):
    paths = []
    for raw in args:
        p = Path(raw)
        paths.extend(sorted(p.glob('*.txt')) if p.is_dir() else [p])
    return paths


def order_from_name(path):
    m = re.match(r'(\d+)', Path(path).name)
    return int(m.group(1)) if m else None


class Command(BaseCommand):
    help = (
        'Импорт текстов и вопросов из .txt файлов или из папки '
        '(формат: название, текст, вопросы с ✅). Подсказки подбираются автоматически, офлайн.'
    )

    def add_arguments(self, parser):
        parser.add_argument('files', nargs='+', help='пути к .txt файлам или к папке с ними')

    def handle(self, *args, **options):
        paths = collect_paths(options['files'])
        if not paths:
            raise CommandError('не найдено ни одного .txt файла')

        for path in paths:
            try:
                with open(path, encoding='utf-8-sig') as f:
                    title, content, questions = parse_file(f.read())
            except (OSError, ValueError) as e:
                raise CommandError(f'{path}: {e}')

            order = order_from_name(path)
            stats = {'auto': 0, 'approx': 0, 'none': 0, 'manual': 0}

            with transaction.atomic():
                defaults = {'content': content}
                if order is not None:
                    defaults['order'] = order
                text, created = Text.objects.get_or_create(title=title, defaults=defaults)

                manual = {}
                if not created:
                    text.content = content
                    if order is not None:
                        text.order = order
                    text.save()
                    manual = {
                        q.question_text: (q.evidence_quote, q.evidence_paragraph)
                        for q in text.questions.filter(evidence_source='manual')
                    }
                    text.questions.all().delete()

                index = evidence.TextIndex(text.content)
                for q_text, answers in questions:
                    correct = next(t for t, ok in answers if ok)
                    distractors = [t for t, ok in answers if not ok]

                    if q_text in manual:
                        quote, paragraph = manual[q_text]
                        source = 'manual'
                    else:
                        found = evidence.find_evidence(index, q_text, correct, distractors)
                        if found:
                            quote, paragraph = found['quote'], found['paragraph']
                            source = 'auto' if found['confident'] else 'approx'
                        else:
                            quote, paragraph, source = '', None, ''
                    stats[source or 'none'] += 1

                    q = Question.objects.create(
                        text=text, question_text=q_text, evidence_quote=quote,
                        evidence_paragraph=paragraph, evidence_source=source,
                    )
                    Answer.objects.bulk_create([
                        Answer(question=q, answer_text=a_text, is_correct=ok)
                        for a_text, ok in answers
                    ])

            self.stdout.write(self.style.SUCCESS(
                f'{title}: слов {text.word_count}, сложность {text.get_difficulty_display() or "—"}, '
                f'вопросов {len(questions)}; подсказки: точные {stats["auto"]}, '
                f'приблизительные {stats["approx"]}, вручную {stats["manual"]}, '
                f'не найдены {stats["none"]}'
            ))