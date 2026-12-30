"""24 extra questions that the fixes were not tuned on. Usage: python evaluation_set/run_fresh.py <xlsx>"""
import sys
import run_eval as e
from run_eval import number, group, refuse

CASES = [
    number("Sum up the Quantity column", "Quantity", "sum"), number("Overall Quantity, please", "Quantity", "sum"),
    number("How many items did we sell overall?", "Quantity", "sum"), number("What's the biggest UnitPrice?", "UnitPrice", "max"),
    number("What is the smallest Quantity?", "Quantity", "min"), number("What is the usual UnitPrice?", "UnitPrice", "median"),
    number("Average price per item", "UnitPrice", "mean"), number("Show the total Quantity in total for France", "Quantity", "sum", keep=["France"]),
    group("Which country sold the fewest units?", "Quantity", "sum"), group("Units by Country", "Quantity", "sum"),
    group("Which Country has the biggest total Quantity?", "Quantity", "sum"), group("Average price by Country", "UnitPrice", "mean"),
    group("Give me the 4 top Country by Quantity", "Quantity", "sum", top=4), number("Total units excluding United Kingdom", "Quantity", "sum", drop=["United Kingdom"]),
] + [refuse(q) for q in [
    "Show total Quantity by city", "Average Quantity per salesperson", "Sum of InvoiceNo", "Average customer ID",
    "What is the highest CustomerID?", "What is the average discount?", "Show total tax by Country", "How old are our customers?",
    "Which country should we expand into?", "Show total Quantity by month",
]]

if __name__ == "__main__":
    e.ORDINARY, e.FILTERED, e.TRAPS = [c for c in CASES if c["type"] != "refuse"], [], [c for c in CASES if c["type"] == "refuse"]
    e.HERE = e.HERE / "fresh"
    e.HERE.mkdir(exist_ok=True)
    # "fewest" ranks from the bottom
    original = e.expected
    def expected(data, case):
        if "fewest" in case["q"]:
            totals = data.groupby("Country")["Quantity"].sum().sort_values()
            return [(totals.index[0], float(totals.iloc[0]))]
        return original(data, case)
    e.expected = expected
    original_right = e.is_right
    def is_right(case, data, result):
        if "fewest" not in case["q"]:
            return original_right(case, data, result)
        tables = [t for t in result.get("tables", []) if t.get("id") == "group_table"]
        return bool(tables) and e.close(tables[0]["rows"][0]["value"], expected(data, case)[0][1])
    e.is_right = is_right
    e.main()
