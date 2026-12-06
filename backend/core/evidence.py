import math
import re

WORD_RE = re.compile(r'[а-яёa-z0-9]+', re.IGNORECASE)
SENT_SPLIT = re.compile(r'(?<=[.!?…])\s+')

STOPWORDS = {
    'этот', 'этого', 'этому', 'этом', 'этой', 'эти', 'этих', 'такой', 'такая',
    'такие', 'такое', 'таких', 'самый', 'самое', 'самые',
    'который', 'которая', 'которое', 'которые', 'которых', 'которому',
    'котором', 'которой', 'которую',
    'когда', 'потому', 'почему', 'чтобы', 'если', 'зачем', 'какой', 'какая',
    'какое', 'какие', 'каких', 'какую', 'каким', 'какому', 'какого',
    'автор', 'автора', 'автору', 'согласно', 'мнению', 'словам', 'тексте',
    'после', 'перед', 'между', 'через', 'около', 'также', 'более', 'менее',
    'очень', 'всего', 'только', 'можно', 'нужно', 'может', 'будет', 'быть',
    'было', 'были', 'есть', 'себя', 'свой', 'свои', 'свое', 'свою',
    'всех', 'всем', 'весь', 'тоже', 'даже', 'того', 'тому', 'чего',
    'один', 'одна', 'одно', 'одни', 'нету', 'ничто', 'ничего',
}

QUOTE_MAX_LEN = 380
HEAVY_WEIGHT = 3.0
CONFIDENT_COVERAGE = 0.35


def normalize(s):
    return re.sub(r'\s+', ' ', s.replace('\u00a0', ' ')).strip()


def tokens(s):
    out = []
    for w in WORD_RE.findall(s.lower().replace('ё', 'е')):
        if w in STOPWORDS:
            continue
        if w.isdigit() or len(w) >= 4:
            out.append(w)
    return out


def same_word(a, b):
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    n = min(len(a), len(b))
    lcp = 0
    for x, y in zip(a, b):
        if x != y:
            break
        lcp += 1
    need = 3 if n <= 4 else max(4, n - 2)
    return lcp >= need


def split_paragraphs(text):
    text = text.replace('\r\n', '\n')
    parts = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    if len(parts) == 1 and '\n' in parts[0]:
        parts = [p.strip() for p in parts[0].split('\n') if p.strip()]
    return parts


class TextIndex:
    def __init__(self, text):
        self.cands = []
        for par_no, par in enumerate(split_paragraphs(text), start=1):
            sents = [s.strip() for s in SENT_SPLIT.split(normalize(par)) if s.strip()]
            for i, s in enumerate(sents):
                self.cands.append({'par': par_no, 'text': s, 'n': 1, 'tokens': tokens(s)})
                if i + 1 < len(sents):
                    pair = s + ' ' + sents[i + 1]
                    if len(pair) <= QUOTE_MAX_LEN:
                        self.cands.append({
                            'par': par_no, 'text': pair, 'n': 2, 'tokens': tokens(pair)
                        })
        self.singles = [c for c in self.cands if c['n'] == 1]
        self._idf_cache = {}

    def _idf(self, token):
        if token not in self._idf_cache:
            df = sum(1 for c in self.singles if any(same_word(token, w) for w in c['tokens']))
            self._idf_cache[token] = math.log(1 + len(self.singles) / max(1, df))
        return self._idf_cache[token]

    def locate(self, weights, min_matched=2):
        if not self.cands or not weights:
            return None
        idf = {t: self._idf(t) for t in weights}
        total = sum(weights[t] * idf[t] for t in weights) or 1.0
        best = None
        for c in self.cands:
            matched = [t for t in weights if any(same_word(t, w) for w in c['tokens'])]
            if not matched:
                continue
            raw = sum(weights[t] * idf[t] for t in matched)
            score = raw / (1 + 0.02 * len(c['tokens']))
            if c['n'] == 2:
                score *= 0.9
            if best is None or score > best['score']:
                coverage = raw / total
                best = {
                    'quote': c['text'],
                    'paragraph': c['par'],
                    'score': round(score, 3),
                    'matched': matched,
                    'coverage': round(coverage, 2),
                    'confident': coverage >= CONFIDENT_COVERAGE,
                }
        if best is None:
            return None
        strong = any(weights[t] >= HEAVY_WEIGHT for t in best['matched'])
        if len(best['matched']) >= min_matched or strong:
            return best
        return None


def answer_weights(question, correct, distractors=()):
    other = [t for d in distractors for t in tokens(d)]
    weights = {}
    for t in tokens(correct):
        unique = not any(same_word(t, o) for o in other)
        weights[t] = max(weights.get(t, 0), HEAVY_WEIGHT if unique else 1.5)
    for t in tokens(question):
        weights[t] = max(weights.get(t, 0), 1.0)
    return weights


def find_evidence(text_or_index, question, correct, distractors=()):
    index = text_or_index if isinstance(text_or_index, TextIndex) else TextIndex(text_or_index)
    return index.locate(answer_weights(question, correct, distractors))


def explain_mistake(index, selected_text, correct_text, evidence):
    if evidence:
        tail = (
            f'Верный ответ подтверждается в абзаце {evidence["paragraph"]}: фрагмент показан ниже.'
            if evidence.get('paragraph') else 'Верный ответ подтверждается фрагментом ниже.'
        )
    else:
        tail = 'Фрагмент, подтверждающий верный ответ, определить не удалось: перечитайте текст внимательнее.'

    if not selected_text:
        return 'Вы не выбрали вариант ответа. ' + tail

    correct_tokens = tokens(correct_text)
    own = [
        t for t in tokens(selected_text)
        if not any(same_word(t, c) for c in correct_tokens)
    ]
    found = index.locate({t: 2.0 for t in own}, min_matched=2) if own else None

    if found is None:
        about = 'В тексте нет утверждения, которое подтверждало бы выбранный вариант.'
    elif evidence and found['paragraph'] == evidence.get('paragraph'):
        about = 'Слова из вашего варианта встречаются рядом с верным ответом, но в тексте сказано иначе.'
    else:
        about = (
            f'Слова из вашего варианта встречаются в абзаце {found["paragraph"]}, '
            'но там говорится о другом.'
        )
    return f'{about} {tail}'