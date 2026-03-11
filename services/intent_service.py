import re

from constants.intent import KEYWORDS, INTENT_PRIORITY
from rules.intent_rules import INTENT_RULES, ENTITY_RULES

from core.doubao import DoubaoService


class IntentService:

    def __init__(self):

        self.doubao = DoubaoService()

    # =========================
    # 多级识别
    # =========================

    def recognize(self, question, user_info=None):

        intent = self.keyword_match(question)

        if intent:
            return intent, self.get_confidence(intent, "keyword")

        intent = self.rule_match(question)

        if intent:
            return intent, self.get_confidence(intent, "rule")

        intent = self.doubao_match(question, user_info)

        if intent:
            return intent, self.get_confidence(intent, "doubao")

        return "unknown", 0.2

    # =========================
    # 关键词匹配
    # =========================

    def keyword_match(self, question):

        for intent, words in KEYWORDS.items():

            for word in words:

                if word in question:
                    return intent

        return None

    # =========================
    # 规则匹配
    # =========================

    def rule_match(self, question):

        for rule in INTENT_RULES:

            if re.search(rule["pattern"], question):
                return rule["intent"]

        return None

    # =========================
    # Doubao识别
    # =========================

    def doubao_match(self, question, user_info=None):

        prompt = f"""
识别用户问题的意图。

问题:
{question}

可选意图:
recharge
withdraw
game_rule
complaint
account
promotion
greeting
unknown

只返回意图名称
"""

        result = self.doubao.chat_completion([
            {"role": "user", "content": prompt}
        ])

        try:

            intent = result["choices"][0]["message"]["content"].strip()

            return intent

        except Exception:
            return None

    # =========================
    # 快速识别
    # =========================

    def quick_recognize(self, question):

        intent = self.keyword_match(question)

        if intent:
            return intent

        intent = self.rule_match(question)

        return intent or "unknown"

    # =========================
    # 实体提取
    # =========================

    def extract_entities(self, question):

        entities = {}

        for entity, pattern in ENTITY_RULES.items():

            match = re.search(pattern, question)

            if match:
                entities[entity] = match.group()

        return entities

    # =========================
    # 置信度
    # =========================

    def get_confidence(self, intent, method):

        if method == "keyword":
            return 0.9

        if method == "rule":
            return 0.8

        if method == "doubao":
            return 0.7

        return 0.5