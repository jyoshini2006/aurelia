import pytest

CSV = "InvoiceNo,CustomerID,Country,Quantity,UnitPrice\n" + "".join(
    f"{500000 + i},{12000 + i % 7},{['France', 'Germany', 'EIRE'][i % 3]},{i % 9 + 1},{(i % 5) + 0.5}\n" for i in range(90))


@pytest.fixture(scope="module")
def ds(client):
    r = client.post("/api/v1/datasets/upload", files={"file": ("w.csv", CSV.encode(), "text/csv")})
    return r.json()["data"]["dataset_id"]


def plan(client, ds, question):
    return client.post("/api/v1/analyses", json={"dataset_id": ds, "question": question}).json()["data"]


@pytest.mark.parametrize("question,target,agg", [
    ("Add up all the Quantity values", "Quantity", "sum"),
    ("How many units were sold in total?", "Quantity", "sum"),
    ("What is the typical price of an item?", "UnitPrice", "median"),
    ("What is the highest UnitPrice?", "UnitPrice", "max"),
    ("Count the Quantity values", "Quantity", "count"),
    ("Which country bought the most units?", "Quantity", "sum"),
])
def test_everyday_wording(client, ds, question, target, agg):
    a = plan(client, ds, question)
    assert a["status"] == "awaiting_approval", a
    assert (a["plan"]["target"], a["plan"]["aggregation"]) == (target, agg)


@pytest.mark.parametrize("question", [
    "Show total Quantity by region", "What is the average customer age?", "Show total InvoiceNo by Country",
    "What is the average CustomerID?",
])
def test_meaningless_requests_are_not_run(client, ds, question):
    assert plan(client, ds, question)["status"] != "awaiting_approval"
