from django.contrib import admin

from .models import Text, Question, Answer, ReadingResult, ResultAnswer


@admin.register(Text)
class TextAdmin(admin.ModelAdmin):
    list_display = ('title', 'order', 'word_count', 'difficulty', 'readability_score', 'created_at')
    list_editable = ('order',)
    search_fields = ('title', 'content')
    readonly_fields = ('word_count', 'readability_score', 'difficulty')


class AnswerInline(admin.TabularInline):
    model = Answer
    extra = 4


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ('question_text', 'text', 'has_evidence', 'evidence_source')
    list_filter = ('text', 'evidence_source')
    search_fields = ('question_text',)
    inlines = [AnswerInline]

    @admin.display(boolean=True, description='Подсказка')
    def has_evidence(self, obj):
        return bool(obj.evidence_quote)

    def save_model(self, request, obj, form, change):
        if change and (
            'evidence_quote' in form.changed_data or 'evidence_paragraph' in form.changed_data
        ):
            obj.evidence_source = 'manual' if obj.evidence_quote else ''
        super().save_model(request, obj, form, change)


class ResultAnswerInline(admin.TabularInline):
    model = ResultAnswer
    extra = 0
    can_delete = False
    fields = ('order', 'question', 'selected_answer', 'is_correct')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ReadingResult)
class ReadingResultAdmin(admin.ModelAdmin):
    list_display = (
        'text', 'user', 'words_per_minute', 'comprehension', 'efficiency',
        'reading_time_seconds', 'completed_at'
    )
    list_filter = ('text', 'completed_at')
    inlines = [ResultAnswerInline]