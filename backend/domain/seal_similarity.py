"""封签疑似同件相似度模型。

只使用签收页面可复核的三个字段：封袋描述、总重、贵重石数。
不依赖外部服务或随机数，同一份台账永远得到同一排序，便于班长复核。
"""

DESC_WEIGHT = 0.5
MASS_WEIGHT = 0.3
STONE_WEIGHT = 0.2
# 重量差超过该比例（相对较小者）视为几乎不相似。
MASS_TOLERANCE = 0.08


def _bigrams(text):
    # 只保留汉字、字母与数字，忽略空格和封袋上的分隔标点，避免标点差异拉低相似度。
    text = ''.join(ch for ch in text if ch.isalnum())
    if not text:
        return frozenset()
    if len(text) == 1:
        return frozenset({text})
    return frozenset(text[i:i + 2] for i in range(len(text) - 1))


def description_similarity(left, right):
    a, b = _bigrams(left), _bigrams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def mass_similarity(left, right):
    if left <= 0 or right <= 0:
        return 0.0
    diff = abs(left - right)
    scale = max(left, right)
    closeness = max(0.0, 1.0 - diff / (scale * MASS_TOLERANCE))
    return closeness


def stone_similarity(left, right):
    if left == right:
        return 1.0
    # 石数不同但接近仍给低分；差距越大越低。
    return max(0.0, 1.0 - abs(left - right) / max(left, right, 1))


def score_piece(left, right):
    desc = description_similarity(left['description'], right['description'])
    mass = mass_similarity(float(left['mass_g']), float(right['mass_g']))
    stone = stone_similarity(left['stone_count'], right['stone_count'])
    score = DESC_WEIGHT * desc + MASS_WEIGHT * mass + STONE_WEIGHT * stone
    reasons = [
        f'封袋描述相似度 {desc:.2f}',
        f'重量差 {abs(float(left["mass_g"]) - float(right["mass_g"])):.2f}g（{mass:.2f}）',
        f'石数 {left["stone_count"]} 对 {right["stone_count"]}（{stone:.2f}）',
    ]
    return round(score, 4), reasons
