from services.intent_service import IntentService


def test_keyword_match(app):
    with app.app_context():
        svc = IntentService()
        intent, _ = svc.recognize("我要充值")
        assert intent == "recharge"


def test_rule_match(app):
    with app.app_context():
        svc = IntentService()
        intent, _ = svc.recognize("如何提款")
        assert intent == "withdraw"


def test_recharge_intent(app):
    with app.app_context():
        svc = IntentService()
        intent, confidence = svc.recognize("怎么充值")
        assert intent == "recharge"


def test_withdraw_intent(app):
    with app.app_context():
        svc = IntentService()
        intent, confidence = svc.recognize("怎么提现")
        assert intent == "withdraw"