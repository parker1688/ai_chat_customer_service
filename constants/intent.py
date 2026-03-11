"""
意图常量定义
"""

INTENT_TYPES = [
    "recharge",
    "withdraw",
    "game_rule",
    "complaint",
    "account",
    "promotion",
    "greeting",
    "unknown"
]


KEYWORDS = {

    "recharge": [
        "充值", "充钱", "怎么充", "充值失败", "充值不到账"
    ],

    "withdraw": [
        "提现", "提款", "提现失败", "提现多久"
    ],

    "game_rule": [
        "规则", "怎么玩", "玩法", "怎么打"
    ],

    "complaint": [
        "投诉", "不公平", "骗子", "封号"
    ],

    "account": [
        "账号", "密码", "登录", "封号"
    ],

    "promotion": [
        "优惠", "活动", "奖励", "返利"
    ],

    "greeting": [
        "你好", "在吗", "客服", "hello"
    ]
}


INTENT_PRIORITY = {

    "complaint": 10,
    "withdraw": 9,
    "recharge": 8,
    "account": 7,
    "promotion": 6,
    "game_rule": 5,
    "greeting": 1,
    "unknown": 0
}


INTENT_STYLE_MAP = {

    "recharge": "专业",
    "withdraw": "耐心",
    "complaint": "安抚",
    "game_rule": "可爱",
    "promotion": "活跃",
    "account": "专业"
}