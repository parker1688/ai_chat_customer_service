def test_overview(client):

    res = client.get("/admin/stats/overview")

    assert res.status_code == 200


def test_rankings(client):

    res = client.get("/admin/stats/rankings")

    assert res.status_code == 200


def test_cost_analysis(client):

    res = client.get("/admin/stats/cost")

    assert res.status_code == 200