from django.test import TestCase, Client
from django.urls import reverse

from core.evidence import TextIndex, find_evidence, explain_mistake
from core.models import Text, Question, Answer, ReadingResult, ResultAnswer


class ReviewPipelineTests(TestCase):
    def setUp(self):
        self.text = Text.objects.create(
            title="Тестовый текст",
            content=(
                "Первый абзац про внимание и концентрацию.\n\n"
                "Второй абзац объясняет, почему регулярный режим помогает памяти и восстановлению."
            ),
            order=1,
        )
        self.q1 = Question.objects.create(text=self.text, question_text="Зачем нужен регулярный режим?")
        self.a1_ok = Answer.objects.create(
            question=self.q1, answer_text="Помогает памяти и восстановлению", is_correct=True
        )
        self.a1_bad = Answer.objects.create(
            question=self.q1, answer_text="Заменяет весь ночной сон", is_correct=False
        )

        self.q2 = Question.objects.create(text=self.text, question_text="О чём первый абзац?")
        self.a2_ok = Answer.objects.create(
            question=self.q2, answer_text="Про внимание и концентрацию", is_correct=True
        )
        self.a2_bad = Answer.objects.create(
            question=self.q2, answer_text="Про выбор телефона", is_correct=False
        )

    def test_find_evidence_and_explain_mistake(self):
        idx = TextIndex(self.text.content)
        ev = find_evidence(idx, self.q1.question_text, self.a1_ok.answer_text, [self.a1_bad.answer_text])
        self.assertIsNotNone(ev)
        self.assertEqual(ev['paragraph'], 2)

        msg = explain_mistake(idx, self.a1_bad.answer_text, self.a1_ok.answer_text, ev)
        self.assertIn("абзаце 2", msg)

    def test_reading_test_and_result_review_flow(self):
        client = Client()
        client.get(reverse('text_read', args=[self.text.pk]))
        client.post(reverse('text_finish', args=[self.text.pk]))

        session = client.session
        session['question_ids'] = [self.q1.pk, self.q2.pk]
        session.save()

        resp = client.post(
            reverse('text_test', args=[self.text.pk]),
            data={f'q_{self.q1.pk}': self.a1_bad.pk, f'q_{self.q2.pk}': self.a2_ok.pk},
        )
        self.assertEqual(resp.status_code, 302)
        result_obj = ReadingResult.objects.latest('pk')
        self.assertEqual(result_obj.correct_answers, 1)
        self.assertEqual(ResultAnswer.objects.filter(result=result_obj).count(), 2)

        res_page = client.get(reverse('result', args=[result_obj.pk]))
        self.assertEqual(res_page.status_code, 200)
        self.assertContains(res_page, "Посмотреть разбор ответов")