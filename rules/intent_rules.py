import re


INTENT_RULES = [

    {
        "intent": "recharge",
        "pattern": r"(充值|充钱|充\d+)"
    },

    {
        "intent": "withdraw",
        "pattern": r"(提现|提款|提\d+)"
    },

    {
        "intent": "game_rule",
        "pattern": r"(规则|怎么玩|玩法)"
    },

    {
        "intent": "complaint",
        "pattern": r"(投诉|不公平|封号|骗子)"
    },

]


ENTITY_RULES = {

    "money": r"\d+(\.\d+)?元",

    "game": r"(斗地主|麻将|德州|捕鱼)",

}