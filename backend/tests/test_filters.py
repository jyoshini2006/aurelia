import pytest

CSV = "Country,Quantity\n" + "".join(
    f"{c},{q}\n" for c, q in [("United Kingdom", 10), ("France", 3), ("Germany", 4), ("Namibia", 2)] for _ in range(20)
)


@pytest.fixture(scope="module")
def ds(client):
    r = client.post("/api/v1/datasets/upload", files={"file": ("f.csv", CSV.encode(), "text/csv")})
    assert r.status_code in (200, 201), r.text
    return r.json()["data"]["dataset_id"]


def ask(client, ds, q):
    a = client.post("/api/v1/analyses", json={"dataset_id": ds, "question": q}).json()["data"]
    if a["status"] != "awaiting_approval":
        return a, None
    aid, pid = a["analysis_id"], a["plan"]["plan_id"]
    client.post(f"/api/v1/analyses/{aid}/approve", json={"plan_id": pid, "approved": True})
    client.post(f"/api/v1/analyses/{aid}/execute", json={"plan_id": pid})
    a = client.get(f"/api/v1/analyses/{aid}").json()["data"]
    res = client.get(f"/api/v1/analyses/{aid}/result").json()
    return a, res.get("data")


@pytest.mark.parametrize("question,total", [
    ("Show total Quantity excluding United Kingdom", 180),
    ("Show total Quantity for France", 60),
    ("Show total Quantity for France only", 60),
    ("Show total Quantity in France and Germany", 140),
    ("Show total Quantity except France, Germany and Namibia", 200),
    ("Show total Quantity", 380),
])
def test_filtered_totals(client, ds, question, total):
    a, res = ask(client, ds, question)
    assert a["status"].startswith("completed"), a.get("error")
    import json
    assert f'"{total}' in json.dumps(res) or f" {total}" in json.dumps(res) or f": {total}" in json.dumps(res), json.dumps(res)[:600]


def test_group_with_exclusion(client, ds):
    a, res = ask(client, ds, "Show total Quantity by Country excluding United Kingdom")
    assert a["status"].startswith("completed"), a.get("error")
    assert "Country is not United Kingdom" in a["plan"]["summary"]


@pytest.mark.parametrize("question", [
    "Show total Quantity for Narnia",
    "Show total Quantity excluding UK",
    "Show total Quantity where Quantity is above 5",
    "Show total Quantity in December",
    "France total Quantity",
    "Show total Quantity not from France",
])
def test_unsupported_filters_are_refused(client, ds, question):
    a, _ = ask(client, ds, question)
    assert a["status"] == "failed" and a["trust_label"] == "cannot_answer", a


def test_free_text_values_do_not_block_ordinary_questions(client):
    rows = "".join(f"item number {i},{i}\n" for i in range(300)) + "missing,1\n"
    data = "Description,Quantity\n" + rows
    r = client.post("/api/v1/datasets/upload", files={"file": ("d.csv", data.encode(), "text/csv")})
    a = client.post("/api/v1/analyses", json={"dataset_id": r.json()["data"]["dataset_id"], "question": "Find missing values"}).json()["data"]
    assert a["status"] == "awaiting_approval", a.get("error")
