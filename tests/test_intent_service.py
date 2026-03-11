from services.intent_service import IntentService


def test_keyword_match():

    result = IntentService.keyword_match("我要充值")

    assert result == "recharge"


def test_rule_match():

    result = IntentService.rule_match("如何提款")

    assert result == "withdraw"


def test_recharge_intent():

    result = IntentService.recognize("怎么充值")

    assert result["intent"] == "recharge"


def test_withdraw_intent():

    result = IntentService.recognize("怎么提现")

    assert result["intent"] == "withdraw"