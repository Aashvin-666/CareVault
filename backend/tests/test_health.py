def test_health(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"

def test_capabilities_disclaimer(client):
    j = client.get("/api/v1/capabilities").json()
    assert j["mobile_pairing"] == "not_ready" and "does not diagnose" in j["disclaimer"]
