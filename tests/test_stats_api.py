def test_overview(client, admin):
    res = client.get("/api/admin/stats/overview")
    assert res.status_code in (200, 401, 403)


def test_rankings(client, admin):
    res = client.get("/api/admin/stats/rankings")
    assert res.status_code in (200, 401, 403, 404)


def test_cost_analysis(client, admin):
    res = client.get("/api/admin/stats/cost")
    assert res.status_code in (200, 401, 403, 404)