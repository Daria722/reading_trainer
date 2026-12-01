import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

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


class Command(BaseCommand):
    help = 'Импорт текста и вопросов из .txt файла (формат: название, текст, вопросы с ✅)'

    def add_arguments(self, parser):
        parser.add_argument('files', nargs='+', help='пути к .txt файлам')

    def handle(self, *args, **options):
        for path in options['files']:
            try:
                with open(path, encoding='utf-8-sig') as f:
                    title, content, questions = parse_file(f.read())
            except (OSError, ValueError) as e:
                raise CommandError(f'{path}: {e}')

            with transaction.atomic():
                text, created = Text.objects.get_or_create(title=title, defaults={'content': content})
                if not created:
                    text.content = content
                    text.save()                      # пересчитает слова и читабельность
                    text.questions.all().delete()    # повторный запуск перезаписывает вопросы
                for q_text, answers in questions:
                    q = Question.objects.create(text=text, question_text=q_text)
                    for a_text, ok in answers:
                        Answer.objects.create(question=q, answer_text=a_text, is_correct=ok)

            self.stdout.write(self.style.SUCCESS(
                f'{title}: слов {text.word_count}, сложность {text.get_difficulty_display() or "—"}, '
                f'вопросов {len(questions)}'
            ))