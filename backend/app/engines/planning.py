"""Engine 2 — Planning Intelligence.

Turns a natural-language question into a validated, editable analysis plan.
The local language model proposes an intent; deterministic rules map the
question to real dataset columns and build the plan.  No SQL or code is
executed here.
"""
from __future__ import annotations

from . import wording

import difflib
import re
from typing import Any

from .local_llm import get_local_model

STOPWORDS = {
    "a", "an", "the", "this", "that", "these", "those", "it", "its", "is", "are", "was", "were", "be", "been",
    "am", "do", "does", "did", "has", "have", "had", "what", "which", "who", "whom", "whose", "where", "when",
    "why", "how", "show", "me", "give", "tell", "list", "find", "calculate", "compute", "check", "please",
    "can", "could", "would", "should", "will", "i", "we", "you", "my", "our", "of", "for", "in", "on", "at",
    "to", "from", "with", "by", "about", "into", "over", "under", "across", "between", "among", "and", "or",
    "but", "not", "no", "any", "all", "each", "every", "per", "there", "here", "as", "if", "then", "than",
    "so", "such", "also", "just", "very", "more", "most", "much", "many", "some", "few", "other", "another",
    "data", "dataset", "table", "records", "record", "rows", "row", "columns", "column",
    "numbers", "number", "summary", "statistics", "stats", "key", "describe", "explain", "analyze", "analysis",
    "look", "insight", "insights", "interesting", "think", "good", "best", "highest", "lowest", "highest",
    "better", "top", "bottom", "first", "last", "using", "use", "used", "based", "there", "one", "two",
}

AGG_TERMS = {
    "average": "mean", "avg": "mean", "mean": "mean", "sum": "sum", "total": "sum", "count": "count",
    "median": "median", "minimum": "min", "min": "min", "maximum": "max", "max": "max",
}

METRIC_ALIASES = {
    "sales": ["revenue", "turnover", "income"], "sale": ["revenue", "turnover", "income"],
    "revenue": ["sales", "turnover", "income"], "income": ["revenue", "sales"],
    "profit": ["margin", "net income"], "price": ["unit price", "rate"],
    "orders": ["order count", "units"], "customers": ["customer count"],
}

METRIC_LEXICON = {
    "sales", "sale", "revenue", "profit", "income", "cost", "costs", "price", "salary", "wage", "wages",
    "age", "score", "scores", "marks", "mark", "quantity", "quantities", "units", "orders", "order",
    "temperature", "temp", "speed", "volume", "spend", "spending", "budget", "rating", "ratings", "churn",
    "expenditure", "advertising", "advertisement", "demand", "retention", "satisfaction", "weight", "height",
    "area", "size", "bedrooms", "hours", "study", "attendance", "balance", "traffic", "customers", "customer",
}

UNIT_WORDS = {
    "month": "month", "months": "month", "week": "week", "weeks": "week", "day": "day", "days": "day",
    "quarter": "quarter", "quarters": "quarter", "year": "year", "years": "year", "period": "period",
    "periods": "period", "step": "period", "steps": "period",
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "fifteen": 15, "twenty": 20,
}


def singular(token: str) -> str:
    token = token.lower()
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith(("ses", "xes", "ches", "shes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", text.lower().replace("_", " ").replace("-", " "))
    return [t for t in raw if t]


def norm_text(text: str) -> str:
    return " ".join(tokens(text))


def _token_match(a: str, b: str) -> float:
    a, b = singular(a), singular(b)
    if a == b:
        return 1.0
    if len(a) >= 3 and len(b) >= 3 and (a.startswith(b) or b.startswith(a)):
        return 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def match_columns(question: str, columns: list[str]) -> list[tuple[str, float]]:
    q_tokens = tokens(question)
    q_sing = [singular(t) for t in q_tokens]
    q_norm = " " + " ".join(q_sing) + " "
    scored: list[tuple[str, float]] = []
    for col in columns:
        c_tokens = [t for t in tokens(col) if t not in STOPWORDS and len(t) > 1]
        if not c_tokens:
            continue
        c_sing = [singular(t) for t in c_tokens]
        phrase = " ".join(c_sing)
        exact_phrase = len(phrase) > 2 and f" {phrase} " in q_norm
        score = 0.0
        if exact_phrase:
            score += 12.0 + 2.0 * len(c_sing)
        matched = 0
        for ct in c_sing:
            best = 0.0
            for qt in q_sing:
                if qt in STOPWORDS:
                    continue
                best = max(best, _token_match(ct, qt))
            if best >= 0.86:
                matched += 1
                weight = 5.0 if best >= 0.999 else (3.4 if best >= 0.9 else 2.2)
                score += best * weight
        # Multi-word columns need all of their content words (or the exact phrase).
        # This prevents "units" from matching "unit_price" or "revenue" from matching "revenue_per_user".
        required = len(c_sing) if len(c_sing) <= 2 else max(2, int(0.6 * len(c_sing) + 0.999))
        if score <= 0 or (not exact_phrase and matched < required):
            continue
        if exact_phrase or matched == len(c_sing):
            score += 1.5 * matched / len(c_sing)
        scored.append((col, round(score, 3)))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored


def _word_in(term: str, q_tokens: list[str]) -> bool:
    return any(_token_match(singular(term), t) >= 0.98 for t in q_tokens)


def _parse_count(question: str, default: int) -> int:
    m = re.search(r"\b(?:top|bottom|highest|lowest|best|worst|first|last)\s+(\d+)\b", question, re.I)
    if m:
        return max(1, min(50, int(m.group(1))))
    m = re.search(r"\b(\d+)\s+(?:best|highest|lowest|top|bottom|most|least|products|customers|regions|stores|categories|countries|departments|rows)\b", question, re.I)
    if m:
        return max(1, min(50, int(m.group(1))))
    for word, num in NUMBER_WORDS.items():
        if re.search(rf"\b(?:top|bottom|first|last)\s+{word}\b", question, re.I):
            return num
    return default


def _find_agg(question: str) -> str | None:
    q_tokens = tokens(question)
    for token in q_tokens:
        if token in AGG_TERMS:
            return AGG_TERMS[token]
    return None


def _refusal_text(column: str) -> str:
    return f"{column} is an identifier, so adding or averaging it has no meaning."


class Planner:
    def __init__(self) -> None:
        self.model = get_local_model()

    # ---------- public API ----------
    def create_plan(self, question: str, profile: dict[str, Any]) -> dict[str, Any]:
        q = " ".join(question.split())
        columns = [c["name"] for c in profile["column_profiles"]]
        planning_text = wording.rephrase(q, columns, list(profile.get("numeric_columns", [])))
        ql = planning_text.lower()
        q_tokens = tokens(planning_text)
        classification = self.model.classify(planning_text)
        intent = self._override_intent(ql, q_tokens, classification["intent"])
        base: dict[str, Any] = {
            "intent": intent,
            "status": "ready",
            "question": q,
            "target": None,
            "group_by": None,
            "aggregation": None,
            "top_n": None,
            "limit": None,
            "sort": "desc",
            "method": None,
            "alpha": 0.05,
            "group_values": None,
            "features": [],
            "n_clusters": None,
            "horizon": None,
            "frequency": None,
            "goal": None,
            "assumptions": [],
            "limitations": [],
            "explanation_plan": "",
        }
        if intent == "unsupported":
            msg = "I cannot answer this from the uploaded dataset. AURELIA only analyses the active dataset and does not use live external data or perform unrelated tasks."
            return self._finish({**base, "status": "unsupported", "clarification_question": msg}, profile, classification, error=msg)
        if intent == "ambiguous":
            return self._finish(
                {
                    **base,
                    "status": "needs_clarification",
                    "clarification_question": self._clarification_text(profile),
                },
                profile,
                classification,
            )

        numeric_cols, categorical_cols, date_cols = self._column_groups(profile)

        if intent != "missing_values":
            problem = None
            identifier = wording.measured_identifier(ql, columns)
            unknown = wording.unknown_group(ql, columns, set(METRIC_LEXICON)) if intent in ("descriptive", "group_aggregate", "top_n") else None
            # Leave missing measures and already-named groups to the normal clarification steps.
            if unknown and (self._best_metric_matches(ql, numeric_cols)[1] or match_columns(ql, categorical_cols)):
                unknown = None
            if identifier:
                problem = _refusal_text(identifier)
            elif unknown:
                problem = f"There is no column called '{unknown}', so I cannot group by it."
            if problem:
                return self._finish({**base, "status": "needs_clarification", "clarification_question": problem}, profile, classification)

        if intent == "missing_values":
            plan = {**base, "target": None}
            return self._finish(plan, profile, classification)
        if intent == "descriptive":
            return self._finish(self._plan_descriptive(base, ql, q_tokens, numeric_cols), profile, classification)
        if intent in ("group_aggregate", "top_n"):
            return self._finish(self._plan_group(base, ql, q_tokens, numeric_cols, categorical_cols, profile), profile, classification)
        if intent == "correlation":
            return self._finish(self._plan_correlation(base, ql, q_tokens, numeric_cols), profile, classification)
        if intent == "hypothesis_test":
            return self._finish(self._plan_hypothesis(base, ql, q_tokens, numeric_cols, categorical_cols, profile), profile, classification)
        if intent == "outliers":
            return self._finish(self._plan_outliers(base, ql, q_tokens, numeric_cols), profile, classification)
        if intent == "regression":
            return self._finish(self._plan_regression(base, ql, q_tokens, numeric_cols), profile, classification)
        if intent == "forecast":
            return self._finish(self._plan_forecast(base, ql, q_tokens, numeric_cols, date_cols), profile, classification)
        if intent == "clustering":
            return self._finish(self._plan_clustering(base, ql, q_tokens, numeric_cols), profile, classification)
        return self._finish({**base, "status": "unsupported"}, profile, classification)

    def rebuild_plan(self, plan: dict[str, Any], overrides: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
        """Revalidate a user-edited plan. Only whitelisted fields can change."""
        new_plan = {k: v for k, v in plan.items() if not k.startswith("_")}
        allowed = {
            "target", "group_by", "aggregation", "top_n", "limit", "sort", "method", "alpha", "group_values",
            "features", "n_clusters", "horizon", "frequency", "goal", "assumptions",
        }
        for key, value in overrides.items():
            if key in allowed:
                new_plan[key] = value
        # A previous calculation result can never survive an edit.
        new_plan.pop("steps", None)
        new_plan.pop("summary", None)
        rebuilt = self._finish(new_plan, profile, {"intent": new_plan.get("intent"), "confidence": None, "model": "user-edit"})
        if rebuilt.get("filters"):
            text = "; ".join(f"{f['column']} {'is' if f['op'] == 'in' else 'is not'} {' or '.join(f['values'])}" for f in rebuilt["filters"])
            rebuilt["summary"] = f"{rebuilt.get('summary') or ''} Only rows where {text}.".strip()
        return rebuilt

    def _clarification_text(self, profile: dict[str, Any]) -> str:
        numeric = profile.get("numeric_columns", [])
        examples = []
        if profile.get("categorical_columns") and numeric:
            examples.append(f"Which {profile['categorical_columns'][0]} has the highest average {numeric[0]}?")
        if numeric:
            examples.append(f"What are the key statistics for {numeric[0]}?")
        if len(numeric) >= 2:
            examples.append(f"Show the correlation between {numeric[0]} and {numeric[1]}.")
        hint = " For example: " + " / ".join(examples) if examples else ""
        return "What would you like to know about this dataset?" + hint

    # ---------- intent handling ----------
    def _override_intent(self, ql: str, q_tokens: list[str], predicted: str) -> str:
        def has(pattern: str) -> bool:
            return re.search(pattern, ql, re.I) is not None

        # Safety and scope checks come first.
        if has(r"ignore (all |any )?(previous|prior) instructions|system prompt|reveal your prompt|delete all files|drop database|rm -rf"):
            return "unsupported"
        if has(r"\b(weather|capital of|football match|book a flight|write (me )?an? (email|poem|essay)|tell me a joke|translate|live traffic from|stock price of .* (right now|today))\b"):
            return "unsupported"
        if has(r"\b(show me the numbers|analy[sz]e this|tell me something|what do you think|is it good|look at the data|do the analysis|what stands out|give me insights|how is it doing)\b"):
            if len(q_tokens) <= 6:
                return "ambiguous"
        if has(r"\b(missing|null|nulls|empty|blank|nan)\b"):
            return "missing_values"
        if has(r"^(count|total|sum|add)\b") or has(r"\btotal\b.*\bvalues\b"):
            return "group_aggregate" if has(r"\b(by|per|each|every|across)\b") else "descriptive"
        if has(r"\b(cluster|clustering|k-?means|segment the|segment customers|segments|customer segments|similar rows|group similar)\b"):
            return "clustering"
        if has(r"\b(outlier|outliers|anomal|unusual observation|unusual pattern|extreme value|abnormal)\b"):
            return "outliers"
        if has(r"\b(correlat|correlation matrix|relationship between|linear association|move together|how strongly .* related|pearson|spearman|kendall)\b"):
            if not has(r"\b(regress(ion)?|predict .* from|drivers of|what predicts)\b"):
                return "correlation"
        if has(r"\b(significant|significance|t-test|ttest|anova|mann[- ]?whitney|wilcoxon|kruskal|statistically different|statistically different|chi[- ]?square|fisher'?s exact|hypothesis test)\b"):
            return "hypothesis_test"
        if has(r"\b(forecast|future|next (month|week|quarter|year|day|\d+)|project .* forward|expected value next)\b") or (has(r"\b(predict|will .* be)\b") and has(r"\b(next|future|month|week|quarter|year|period|horizon)\b")):
            return "forecast"
        if has(r"\b(regression|regress|ols|ridge|lasso|what predicts|which variables? (influence|affect|impact|drive)|drivers of|what drives|predict .* (from|using|based on)|influence|impact)\b"):
            return "regression"
        if has(r"\btop\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty)\b|\bbottom\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b"):
            return "top_n"
        if has(r"\b(by|per|each|every|across|grouped by|break ?down|which .* (has|have|is|are) the (highest|lowest|best|worst)|performs? best|performs? worst)\b"):
            # "highest correlation" was handled above.
            if has(r"\b(average|avg|mean|sum|total|count|median|min|max|minimum|maximum|highest|lowest|best|worst|perform|sales|revenue|profit|salary|orders|units|price|marks|score)\b"):
                return "group_aggregate"
        if has(r"\b(distribution|histogram|span|range)\b"):
            return "descriptive"
        if has(r"\b(average|avg|mean|median|total|sum|standard deviation|std|variance|minimum|maximum|min|max|describe|summary statistics|key statistics|how many .* (are there|rows))\b"):
            return "descriptive"
        if predicted in ("ambiguous",) and len(q_tokens) <= 4:
            return "ambiguous"
        return predicted

    def _column_groups(self, profile: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
        by_name = {c["name"]: c for c in profile["column_profiles"]}
        numeric = [c for c in profile.get("numeric_columns", [])
                   if by_name.get(c, {}).get("role_hint") != "identifier" and not wording.is_identifier(c)]
        categorical = [
            c for c in profile.get("categorical_columns", [])
            if 2 <= by_name[c]["unique_count"] <= 200 and by_name[c]["role_hint"] != "identifier"
        ]
        # Keep low-cardinality text columns usable as groups; identifiers are excluded above.
        dates = profile.get("datetime_columns", [])
        return numeric, categorical, dates

    def _best_metric_matches(self, ql: str, numeric_cols: list[str]) -> tuple[list[tuple[str, float]], list[str]]:
        matches = match_columns(ql, numeric_cols)
        matched_cols = [c for c, s in matches if s >= 3.0]
        absent_terms: list[str] = []
        q_tokens = tokens(ql)
        for term in METRIC_LEXICON:
            if not _word_in(term, q_tokens):
                continue
            covered = False
            for col in matched_cols:
                if any(_token_match(term, ct) >= 0.86 for ct in tokens(col)):
                    covered = True
                    break
            if covered:
                continue
            if term not in absent_terms:
                absent_terms.append(term)
        # Controlled metric aliases: e.g. "sales" may refer to a column named revenue.
        for term in list(absent_terms):
            resolved = None
            for alias in METRIC_ALIASES.get(term, []):
                alias_tokens = [singular(t) for t in tokens(alias)]
                for col in numeric_cols:
                    col_tokens = [singular(t) for t in tokens(col)]
                    if alias_tokens and all(a in col_tokens for a in alias_tokens):
                        resolved = col
                        break
                if resolved:
                    break
            if resolved:
                absent_terms.remove(term)
                if resolved not in matched_cols:
                    matched_cols.append(resolved)
                    matches.append((resolved, 4.0))
        matches.sort(key=lambda item: item[1], reverse=True)
        return matches, absent_terms

    def _missing_metric_plan(self, base: dict[str, Any], metric: str, numeric_cols: list[str]) -> dict[str, Any]:
        available = ", ".join(numeric_cols) if numeric_cols else "none"
        return {
            **base,
            "status": "needs_clarification",
            "clarification_question": (
                f"I could not find a numeric column matching '{metric}'. "
                f"Available numeric columns: {available}. Which column should I use?"
            ),
        }

    # ---------- intent planners ----------
    def _plan_descriptive(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str]) -> dict[str, Any]:
        if not numeric_cols:
            return {**base, "status": "needs_clarification", "clarification_question": "This dataset has no numeric column to summarize."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched = [c for c, s in matches if s >= 3.0]
        if matched:
            target = matched[0]
        elif absent:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        elif len(numeric_cols) == 1:
            target = numeric_cols[0]
        elif re.search(r"\b(key statistics|summary statistics|describe|summari[sz]e|distribution|all numeric|numeric columns)\b", ql):
            target = "__all__"
        else:
            return {
                **base,
                "status": "needs_clarification",
                "clarification_question": (
                    "Which numeric column should I summarize? Available numeric columns: " + ", ".join(numeric_cols) + "."
                ),
            }
        agg = _find_agg(ql) or "summary"
        if re.search(r"\bstandard deviation|std\b", ql):
            agg = "std"
        elif re.search(r"\bvariance\b", ql):
            agg = "var"
        elif re.search(r"\bhow many\b", ql):
            agg = "count"
        distribution = bool(re.search(r"\bdistribution|histogram\b", ql))
        return {**base, "target": target, "aggregation": agg, "goal": "distribution" if distribution else "summary"}

    def _plan_group(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str], categorical_cols: list[str], profile: dict[str, Any]) -> dict[str, Any]:
        if not numeric_cols:
            return {**base, "status": "needs_clarification", "clarification_question": "This dataset has no numeric measure to aggregate."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched_numeric = [c for c, s in matches if s >= 3.0]
        group_matches = [(c, s) for c, s in match_columns(ql, categorical_cols) if s >= 3.0]
        group_by = group_matches[0][0] if group_matches else None
        if group_by is None:
            # Look for an explicit "by <phrase>" and match loosely.
            m = re.search(r"\b(?:by|per|for each|for every|across|within)\s+([a-z0-9_ \-]+)", ql)
            if m:
                phrase = m.group(1)
                near = match_columns(phrase, categorical_cols)
                if near and near[0][1] >= 2.0:
                    group_by = near[0][0]
        if group_by is None:
            group_by = self._group_from_values(ql, q_tokens, categorical_cols, profile)
        if group_by is None and len(categorical_cols) == 1:
            group_by = categorical_cols[0]
        if matched_numeric:
            target = matched_numeric[0]
        elif absent:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        elif len(numeric_cols) == 1:
            target = numeric_cols[0]
        else:
            return {
                **base,
                "status": "needs_clarification",
                "clarification_question": (
                    "Which numeric measure should I aggregate? Available numeric columns: " + ", ".join(numeric_cols) + "."
                ),
            }
        if group_by is None:
            return {
                **base,
                "target": target,
                "status": "needs_clarification",
                "clarification_question": (
                    "Which categorical column should I group by? Available grouping columns: "
                    + (", ".join(categorical_cols) if categorical_cols else "none") + "."
                ),
            }
        agg = _find_agg(ql)
        explicit_count = agg == "count"
        if agg is None:
            # "top 5 products by revenue" and "revenue by region" default to sum.
            agg = "count" if re.search(r"\b(count|how many|number of)\b", ql) else "sum"
        if explicit_count and re.search(r"\b(order|orders|record|records|row|rows)\b", ql) and "order" not in singular(target):
            # Counting rows per group when no count measure is named is still a valid count of the target column.
            agg = "count"
        top_n = _parse_count(ql, 5)
        superlative = re.search(r"\b(highest|best|lowest|worst|most|least|top|bottom|max|maximum|min|minimum)\b", ql) is not None
        is_bottom = re.search(r"\b(lowest|worst|least|bottom|smallest)\b", ql) is not None
        plan = {**base, "target": target, "group_by": group_by, "aggregation": agg, "sort": "asc" if is_bottom else "desc"}
        if base["intent"] == "top_n" or re.search(r"\btop\s+\d+|\bbottom\s+\d+", ql):
            plan["intent"] = "top_n"
            plan["top_n"] = top_n
            plan["limit"] = top_n
        elif superlative:
            plan["limit"] = 1
            plan["goal"] = "best_by_metric"
        else:
            plan["limit"] = None
            plan["goal"] = "group_comparison"
        return plan

    def _plan_correlation(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str]) -> dict[str, Any]:
        if len(numeric_cols) < 2:
            return {**base, "status": "needs_clarification", "clarification_question": "At least two numeric columns are needed for correlation."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched = [c for c, s in matches if s >= 3.0]
        if absent and len(matched) < 2:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        method = "pearson"
        if _word_in("spearman", q_tokens):
            method = "spearman"
        elif _word_in("kendall", q_tokens):
            method = "kendall"
        if len(matched) >= 2:
            target = matched[:2]
        elif len(matched) == 1:
            # Pair the named column with the strongest available companion; mention assumption.
            target = ["__named__", matched[0]]
        else:
            target = ["__all__"]
        return {**base, "target": target, "method": method}

    def _group_from_values(self, ql: str, q_tokens: list[str], categorical_cols: list[str], profile: dict[str, Any]) -> str | None:
        by_name = {c["name"]: c for c in profile["column_profiles"]}
        best = None
        for col in categorical_cols:
            vals = [str(v["value"]) for v in by_name.get(col, {}).get("top_values", [])]
            hits = 0
            for value in vals:
                needle = " ".join(singular(t) for t in tokens(value))
                if len(needle) == 1:
                    if needle in q_tokens:
                        hits += 1
                elif len(needle) >= 2 and (f" {needle} " in f" {' '.join(singular(t) for t in q_tokens)} " or re.search(rf"\b{re.escape(value.lower())}\b", ql)):
                    hits += 1
            if hits >= 2 and (best is None or hits > best[1]):
                best = (col, hits)
        return best[0] if best else None

    def _plan_hypothesis(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str], categorical_cols: list[str], profile: dict[str, Any]) -> dict[str, Any]:
        if not numeric_cols:
            return {**base, "status": "needs_clarification", "clarification_question": "A numeric outcome column is needed for a hypothesis test."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched_numeric = [c for c, s in matches if s >= 3.0]
        if matched_numeric:
            target = matched_numeric[0]
        elif absent:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        elif len(numeric_cols) == 1:
            target = numeric_cols[0]
        else:
            return {
                **base,
                "status": "needs_clarification",
                "clarification_question": "Which numeric outcome should I compare across groups? Available numeric columns: " + ", ".join(numeric_cols) + ".",
            }
        group_matches = [(c, s) for c, s in match_columns(ql, categorical_cols) if s >= 3.0]
        # Prefer the group column mentioned after "between" / "across" / "by".
        group_by = group_matches[0][0] if group_matches else None
        if group_by is None:
            m = re.search(r"\b(?:across|between|by|for)\s+(?:the\s+)?([a-z0-9_ \-]+)", ql)
            if m:
                near = match_columns(m.group(1), categorical_cols)
                if near and near[0][1] >= 2.0:
                    group_by = near[0][0]
        if group_by is None:
            group_by = self._group_from_values(ql, q_tokens, categorical_cols, profile)
        if group_by is None and len(categorical_cols) == 1:
            group_by = categorical_cols[0]
        if group_by is None:
            return {
                **base,
                "status": "needs_clarification",
                "clarification_question": "Which categorical column defines the groups to compare? Available columns: " + (", ".join(categorical_cols) if categorical_cols else "none") + ".",
            }
        by_name = {c["name"]: c for c in profile["column_profiles"]}
        values = [str(v["value"]) for v in by_name[group_by]["top_values"]]
        q_norm = " " + " ".join(singular(t) for t in q_tokens) + " "
        selected: list[str] = []
        for value in values:
            needle = " ".join(singular(t) for t in tokens(value))
            if len(needle) == 1:
                if needle in q_tokens:
                    selected.append(value)
            elif len(needle) >= 2 and (f" {needle} " in q_norm or re.search(rf"\b{re.escape(value.lower())}\b", ql)):
                selected.append(value)
        if len(selected) < 2:
            selected = []
        method = "welch_t"
        if _word_in("anova", q_tokens):
            method = "anova"
        elif _word_in("mann", q_tokens) or _word_in("whitney", q_tokens):
            method = "mann_whitney"
        elif _word_in("kruskal", q_tokens):
            method = "kruskal"
        elif _word_in("wilcoxon", q_tokens):
            method = "wilcoxon"
        elif _word_in("chi", q_tokens) or _word_in("square", q_tokens):
            method = "chi_square"
        elif _word_in("fisher", q_tokens):
            method = "fisher_exact"
        return {**base, "target": target, "group_by": group_by, "group_values": selected or None, "method": method}

    def _plan_outliers(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str]) -> dict[str, Any]:
        if not numeric_cols:
            return {**base, "status": "needs_clarification", "clarification_question": "This dataset has no numeric column for outlier detection."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched = [c for c, s in matches if s >= 3.0]
        if matched:
            target: Any = matched[0]
        elif absent:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        else:
            target = "__all__"
        method = "iqr"
        if _word_in("mad", q_tokens) or _word_in("modified", q_tokens):
            method = "mad"
        elif _word_in("zscore", q_tokens) or _word_in("z-score", q_tokens):
            method = "zscore"
        elif _word_in("isolation", q_tokens):
            method = "isolation"
        return {**base, "target": target, "method": method}

    def _plan_regression(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str]) -> dict[str, Any]:
        if len(numeric_cols) < 2:
            return {**base, "status": "needs_clarification", "clarification_question": "Regression needs at least two numeric columns: one outcome and at least one predictor."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched = [c for c, s in matches if s >= 3.0]
        if absent and not matched:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        if len(matched) >= 2:
            # Decide target from wording, then fall back to the last matched column.
            qn = " " + " ".join(tokens(ql)) + " "
            positions = {}
            for col in matched:
                phrase = " ".join(tokens(col))
                pos = qn.find(" " + phrase + " ")
                if pos < 0:
                    toks = [singular(t) for t in tokens(col) if t not in STOPWORDS]
                    for t in toks:
                        m = re.search(rf"\b{re.escape(t)}\b", qn)
                        if m:
                            pos = m.start()
                            break
                positions[col] = pos if pos >= 0 else 10**6
            target = None
            for phrase in (r"predict\s+([a-z0-9_ ]{2,40})", r"(?:influence|affect|impact|drivers? of|model for|regression of|regress)\s+([a-z0-9_ ]{2,40})"):
                m = re.search(phrase, ql)
                if m:
                    seg = m.group(1).split(" from ")[0].split(" using ")[0].split(" based on ")[0].split(" on ")[0]
                    near = match_columns(seg, [c for c in matched])
                    if near and near[0][1] >= 2.0:
                        target = near[0][0]
                        break
            if target is None:
                target = max(matched, key=lambda c: positions[c])
            features = [c for c in matched if c != target]
            if not features:
                features = [c for c in numeric_cols if c != target][:3]
        elif len(matched) == 1:
            m = re.search(r"predict\s+([a-z0-9_ ]{2,40})", ql)
            if m and re.search(r"\bfrom\b|\busing\b|\bbased on\b|\bon\b", ql):
                # "predict X from Y": the matched column may be target or feature; use wording to resolve.
                near_after = match_columns(m.group(1), numeric_cols)
                target = near_after[0][0] if near_after and near_after[0][1] >= 2.0 else matched[0]
                features = [c for c in numeric_cols if c != target][:3]
            else:
                target = matched[0]
                features = [c for c in numeric_cols if c != target][:3]
        else:
            if re.search(r"\b(relationship|correlation|correlate)\b", ql):
                return self._plan_correlation({**base, "intent": "correlation"}, ql, q_tokens, numeric_cols)
            return {
                **base,
                "status": "needs_clarification",
                "clarification_question": "Which numeric column is the outcome, and which columns are the predictors? Available numeric columns: " + ", ".join(numeric_cols) + ".",
            }
        if not features:
            return {**base, "status": "needs_clarification", "clarification_question": "Regression needs at least one numeric predictor."}
        method = "ols"
        if _word_in("ridge", q_tokens):
            method = "ridge"
        elif _word_in("lasso", q_tokens):
            method = "lasso"
        return {**base, "target": target, "features": features, "method": method}

    def _plan_forecast(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str], date_cols: list[str]) -> dict[str, Any]:
        if not numeric_cols:
            return {**base, "status": "needs_clarification", "clarification_question": "This dataset has no numeric column to forecast."}
        matches, absent = self._best_metric_matches(ql, numeric_cols)
        matched = [c for c, s in matches if s >= 3.0]
        if matched:
            target = matched[0]
        elif absent:
            return self._missing_metric_plan(base, absent[0], numeric_cols)
        elif len(numeric_cols) == 1:
            target = numeric_cols[0]
        else:
            return {
                **base,
                "status": "needs_clarification",
                "clarification_question": "Which numeric column should I forecast? Available numeric columns: " + ", ".join(numeric_cols) + ".",
            }
        horizon = None
        frequency = None
        m = re.search(r"\bnext\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty)\s+(months?|weeks?|days?|quarters?|years?|periods?|steps?)\b", ql)
        if m:
            raw_n = m.group(1)
            horizon = int(raw_n) if raw_n.isdigit() else NUMBER_WORDS.get(raw_n, 3)
            frequency = UNIT_WORDS.get(m.group(2), "period")
        elif re.search(r"\bnext\s+(month|week|quarter|year|period|step)\b", ql):
            num = re.search(r"\bnext\s+(month|week|quarter|year|period|step)\b", ql)
            horizon = 1
            frequency = UNIT_WORDS.get(num.group(1), "period") if num else "period"
        else:
            horizon = 3
            frequency = "period"
        horizon = max(1, min(24, horizon or 3))
        date_matches = match_columns(ql, date_cols)
        time_col = date_matches[0][0] if date_matches and date_matches[0][1] >= 3.0 else (date_cols[0] if date_cols else None)
        if time_col and frequency == "period":
            freq_word = tokens(time_col)
            if any(w in freq_word for w in ("month",)):
                frequency = "month"
            elif any(w in freq_word for w in ("week",)):
                frequency = "week"
            elif any(w in freq_word for w in ("day", "date")):
                frequency = "day"
        return {**base, "target": target, "horizon": horizon, "frequency": frequency, "method": "local_trend_forecast", "group_by": time_col, "goal": "time_series"}

    def _plan_clustering(self, base: dict[str, Any], ql: str, q_tokens: list[str], numeric_cols: list[str]) -> dict[str, Any]:
        if len(numeric_cols) < 2:
            return {**base, "status": "needs_clarification", "clarification_question": "Clustering needs at least two numeric columns."}
        matches, _ = self._best_metric_matches(ql, numeric_cols)
        matched = [c for c, s in matches if s >= 3.0]
        features = matched if len(matched) >= 2 else numeric_cols
        n = 3
        m = re.search(r"\b(?:into|k\s*=\s*|with)\s*(\d+)\s*(?:groups|clusters|segments)?\b", ql)
        if m:
            n = int(m.group(1))
        elif re.search(r"\b(\d+)\s+(?:groups|clusters|segments)\b", ql):
            n = int(re.search(r"\b(\d+)\s+(?:groups|clusters|segments)\b", ql).group(1))
        for word, num in NUMBER_WORDS.items():
            if re.search(rf"\binto\s+{word}\s+(?:groups|clusters|segments)\b", ql):
                n = num
                break
        n = max(2, min(8, n))
        return {**base, "target": None, "features": features[:8], "n_clusters": n, "method": "kmeans"}

    # ---------- validation and finalisation ----------
    def _finish(self, plan: dict[str, Any], profile: dict[str, Any], classification: dict[str, Any], error: str | None = None) -> dict[str, Any]:
        plan = dict(plan)
        by_name = {c["name"]: c for c in profile["column_profiles"]}
        numeric = set(profile.get("numeric_columns", []))
        categorical = {c["name"] for c in profile["column_profiles"] if c["semantic_type"] in ("categorical", "boolean", "text", "datetime")}
        all_cols = set(by_name)
        errors: list[str] = []
        warnings: list[str] = []
        status = plan.get("status", "ready")
        intent = plan.get("intent")

        if status == "needs_clarification":
            plan["aggregation"] = plan.get("aggregation")
        elif status == "unsupported":
            errors.append(error or plan.get("clarification_question") or "Unsupported question.")
        else:
            target = plan.get("target")
            if isinstance(target, list):
                for t in target:
                    if t == "__named__":
                        for numeric_col in profile.get("numeric_columns", []):
                            if numeric_col in all_cols:
                                plan["target"] = [numeric_col, target[1]]
                                break
                        continue
                    if t == "__all__":
                        continue
                    if t not in all_cols:
                        errors.append(f"Column '{t}' does not exist.")
                    elif intent not in ("correlation",) and t not in numeric:
                        errors.append(f"Column '{t}' is not numeric.")
            elif target not in (None, "__all__"):
                if target not in all_cols:
                    errors.append(f"Column '{target}' does not exist.")
                elif intent in ("descriptive", "group_aggregate", "top_n", "hypothesis_test", "regression", "forecast", "outliers") and target not in numeric:
                    errors.append(f"Column '{target}' is not numeric.")
            if intent in ("group_aggregate", "top_n", "hypothesis_test"):
                if not plan.get("group_by"):
                    errors.append("A group-by column is required.")
                elif plan["group_by"] not in all_cols:
                    errors.append(f"Group column '{plan['group_by']}' does not exist.")
                elif intent != "hypothesis_test" and plan["group_by"] not in categorical and plan["group_by"] not in numeric:
                    errors.append(f"Group column '{plan['group_by']}' has an unsuitable type.")
            if intent in ("group_aggregate", "top_n"):
                if plan.get("aggregation") not in ("mean", "sum", "median", "min", "max", "count"):
                    errors.append("Unsupported aggregation method.")
                if plan.get("top_n") is not None and not (1 <= int(plan["top_n"]) <= 50):
                    errors.append("top_n must be between 1 and 50.")
            if intent == "descriptive" and plan.get("aggregation") not in ("summary", "mean", "sum", "median", "min", "max", "count", "std", "var"):
                errors.append("Unsupported descriptive statistic.")
            if intent == "correlation":
                if plan.get("method") not in ("pearson", "spearman", "kendall"):
                    errors.append("Unsupported correlation method.")
                if isinstance(plan.get("target"), list) and plan["target"] and plan["target"][0] not in ("__all__", "__named__"):
                    for t in plan["target"]:
                        if t not in numeric:
                            errors.append(f"Column '{t}' is not numeric.")
            if intent == "hypothesis_test":
                if plan.get("method") not in ("welch_t", "anova", "mann_whitney", "kruskal"):
                    errors.append("This hypothesis test needs a separate contingency-table or paired workflow and is not wired into Ask yet.")
                if plan.get("group_values"):
                    valid_values = {str(v["value"]) for v in by_name.get(plan.get("group_by"), {}).get("top_values", [])}
                    if any(str(v) not in valid_values for v in plan["group_values"]):
                        errors.append("One or more selected groups are not present in the dataset.")
            if intent == "outliers" and plan.get("method") not in ("iqr", "mad", "zscore", "isolation"):
                errors.append("Unsupported outlier method.")
            if intent == "regression":
                feats = plan.get("features") or []
                if not feats:
                    errors.append("At least one numeric predictor is required.")
                for f in feats:
                    if f not in numeric:
                        errors.append(f"Predictor '{f}' is not a numeric column.")
                if plan.get("target") in feats:
                    errors.append("The outcome cannot also be a predictor.")
                if plan.get("method") not in ("ols", "ridge", "lasso"):
                    errors.append("Unsupported regression method.")
            if intent == "forecast":
                if not isinstance(plan.get("horizon"), int) or not (1 <= plan["horizon"] <= 24):
                    errors.append("Forecast horizon must be between 1 and 24 periods.")
            if intent == "clustering":
                feats = plan.get("features") or []
                if len(feats) < 2:
                    errors.append("At least two numeric features are required for clustering.")
                if any(f not in numeric for f in feats):
                    errors.append("All clustering features must be numeric.")
                if not isinstance(plan.get("n_clusters"), int) or not (2 <= plan["n_clusters"] <= 8):
                    errors.append("n_clusters must be between 2 and 8.")
                n_rows = int(profile.get("rows", 0))
                if n_rows <= plan.get("n_clusters", 3):
                    errors.append("There are not enough rows for the requested number of clusters.")
            if not plan.get("alpha"):
                plan["alpha"] = 0.05
            if not (0.001 <= float(plan.get("alpha", 0.05)) <= 0.2):
                errors.append("alpha must be between 0.001 and 0.2.")
            if errors:
                plan["status"] = "needs_clarification"
                plan["clarification_question"] = "I cannot validate that plan: " + " ".join(errors) + " Please adjust the plan or question."

        if plan.get("status") == "ready":
            plan["assumptions"] = self._assumptions(plan, profile, warnings)
            plan["verification_methods"] = self._verification_methods(plan)
            plan["limitations"] = warnings
            plan["steps"] = self._steps(plan)
            plan["summary"] = self._plan_summary(plan)
        plan["validation"] = {
            "valid": plan.get("status") == "ready",
            "errors": errors,
            "warnings": warnings,
            "checked_against": "dataset schema (server-side)",
        }
        plan["model"] = {
            "intent_model": classification.get("model"),
            "model_intent": classification.get("intent"),
            "model_confidence": round(classification["confidence"], 4) if classification.get("confidence") is not None else None,
            "intent_override": classification.get("intent") != intent,
        }
        plan["engine"] = "AURELIA deterministic planner + local intent model"
        return plan

    def _assumptions(self, plan: dict[str, Any], profile: dict[str, Any], warnings: list[str]) -> list[str]:
        intent = plan["intent"]
        target = plan.get("target")
        target_label = target if isinstance(target, str) else (", ".join(target) if target else "the measure")
        out: list[str] = ["Each row is treated as one observation."]
        # Surface data-quality limits that can affect interpretation.
        if profile.get("quality", {}).get("missing_pct", 0) > 0:
            out.append("Missing values are excluded row-by-row for the columns used in this analysis; no imputation is applied silently.")
            if profile["quality"]["missing_pct"] >= 5:
                warnings.append(f"The dataset is {profile['quality']['missing_pct']:.1f}% empty overall; missingness may affect the result.")
        if intent in ("group_aggregate", "top_n", "descriptive", "hypothesis_test", "correlation", "regression", "outliers", "forecast", "clustering") and target_label not in ("__all__",):
            out.append("Only rows with valid values in the required columns are used.")
        if intent in ("correlation", "regression"):
            out.append("An association in observed data does not establish causation.")
        if intent == "regression":
            out.append("The model assumes a linear relationship between the outcome and the selected predictors.")
        if intent == "hypothesis_test":
            out.append("The null hypothesis is no difference between group means (or no association for chi-square/Fisher tests).")
            out.append("The p-value is not the probability that the null hypothesis is true.")
        if intent == "forecast":
            out.append("Forecasts use row order if no date column is available and assume the recent trend continues.")
            if not profile.get("datetime_columns"):
                out.append("No datetime column was found; the row index is treated as the time axis.")
            else:
                time_col = plan.get("group_by")
                if time_col is None:
                    warnings.append("A date column exists but was not named; the model used row order.")
        if intent == "clustering":
            out.append("Clusters are exploratory groups based only on Euclidean distance in standardized feature space.")
        if intent in ("group_aggregate", "top_n") and plan.get("limit") == 1:
            out.append("The reported leader is the first group after sorting by the selected aggregate.")
        return out

    def _verification_methods(self, plan: dict[str, Any]) -> list[str]:
        methods = ["schema_validation", "input_validation", "execution_validation", "numerical_verification", "mathematical_invariants", "claim_validation"]
        if plan.get("intent") in ("group_aggregate", "top_n", "hypothesis_test", "regression", "correlation", "outliers", "descriptive", "forecast"):
            methods.append("statistical_assumptions")
        if plan.get("intent") in ("group_aggregate", "top_n", "correlation", "regression"):
            methods.append("sensitivity_analysis")
        return methods

    def _steps(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        intent = plan["intent"]
        target = plan.get("target")
        steps: list[dict[str, Any]] = []
        n = 0

        def add(operation: str, columns: list[str], parameters: dict[str, Any], description: str) -> None:
            nonlocal n
            n += 1
            steps.append({"step_id": f"step_{n}", "operation": operation, "columns": columns, "parameters": parameters, "description": description})

        if intent == "missing_values":
            add("inspect_missing", [], {}, "Count missing cells for every column.")
            add("compare_missing", [], {}, "Compare with an independent SQL count.")
        elif intent == "descriptive":
            cols = profile_list(target)
            agg = plan.get("aggregation")
            add("validate_columns", cols, {}, f"Validate and load numeric column(s): {', '.join(cols) if cols else 'all numeric columns'}.")
            add("compute_statistics", cols, {"statistic": agg}, f"Compute {agg} statistics with deterministic Python/Pandas.")
            if agg == "summary" or plan.get("goal") == "distribution":
                add("build_histogram", cols[:1], {"bins": 12}, "Build a distribution histogram.")
            add("verify_numerically", cols, {}, "Recompute key values with independent DuckDB SQL.")
        elif intent in ("group_aggregate", "top_n"):
            cols = [plan["group_by"], target]
            agg = plan["aggregation"]
            add("validate_columns", cols, {}, f"Validate '{plan['group_by']}' as the group column and '{target}' as the numeric measure.")
            add("group_by_aggregate", cols, {"group_column": plan["group_by"], "target_column": target, "aggregation": agg}, f"Group by '{plan['group_by']}' and compute {agg}('{target}').")
            add("sort", [target], {"group_column": plan["group_by"], "ascending": plan.get("sort") == "asc"}, f"Sort groups {'ascending' if plan.get('sort') == 'asc' else 'descending'} by the {agg}.")
            if plan.get("limit"):
                add("limit", [target], {"limit": int(plan["limit"])}, f"Return the first {int(plan['limit'])} group(s).")
            add("build_chart", cols, {"chart": "bar"}, "Build a bar chart of the group results.")
            add("verify_numerically", cols, {}, "Recompute group aggregates with independent DuckDB SQL and check group-count and total invariants.")
        elif intent == "correlation":
            cols = [c for c in (target if isinstance(target, list) else [target]) if not str(c).startswith("__")]
            add("validate_columns", cols, {}, "Validate numeric columns and choose the correlation method.")
            add("correlate", cols, {"method": plan.get("method", "pearson")}, f"Compute {plan.get('method', 'pearson')} correlation for {', '.join(cols) if cols else 'all numeric pairs'}.")
            add("build_chart", cols, {"chart": "heatmap_or_bar"}, "Build a correlation matrix / pair chart.")
            add("verify_numerically", cols, {}, "Recompute correlation independently and run a method-sensitivity check.")
        elif intent == "hypothesis_test":
            cols = [plan["group_by"], target]
            add("validate_columns", cols, {}, f"Validate the outcome '{target}' and grouping column '{plan['group_by']}'.")
            add("select_groups", [plan["group_by"]], {"requested_groups": plan.get("group_values")}, "Select the comparison groups and report sample sizes.")
            add("test_hypothesis", cols, {"method": plan.get("method"), "alpha": plan.get("alpha", 0.05)}, f"Run the {plan.get('method')} test and compute effect size and confidence interval.")
            add("check_assumptions", cols, {"method": plan.get("method")}, "Check sample size and distribution assumptions; downgrade to a non-parametric test only when explicitly selected.")
            add("build_chart", cols, {"chart": "group_means"}, "Build a group means chart.")
            add("verify_numerically", cols, {}, "Recompute the test statistic, p-value and group means through an independent code path.")
        elif intent == "outliers":
            cols = [target] if isinstance(target, str) and target != "__all__" else profile_list(target)
            add("validate_columns", cols, {}, "Validate numeric column(s) for outlier detection.")
            add("detect_outliers", cols, {"method": plan.get("method", "iqr")}, f"Apply the {plan.get('method', 'iqr')} outlier rule.")
            add("build_chart", cols, {"chart": "outlier_counts"}, "Summarize outlier counts per column.")
            add("verify_numerically", cols, {}, "Recompute outlier counts independently and check bounds.")
        elif intent == "regression":
            cols = [target] + list(plan.get("features", []))
            add("validate_columns", cols, {}, f"Validate outcome '{target}' and predictors: {', '.join(plan.get('features', []))}.")
            add("prepare_model_data", cols, {"drop_missing": True}, "Select complete rows for outcome and predictors; no leakage-prone features are added.")
            add("fit_model", cols, {"method": plan.get("method", "ols"), "target": target, "features": plan.get("features", [])}, f"Fit {plan.get('method', 'ols')} regression for '{target}'.")
            add("diagnostics", cols, {"target": target}, "Compute R², adjusted R², coefficient tests, residual diagnostics and influence checks.")
            add("build_chart", cols[:2], {"chart": "actual_vs_fitted"}, "Build an actual vs fitted chart.")
            add("verify_numerically", cols, {}, "Recompute coefficients and R² independently with NumPy least squares; run sensitivity checks.")
        elif intent == "forecast":
            cols = [c for c in [target, plan.get("group_by")] if c]
            add("validate_columns", cols, {}, f"Validate numeric target '{target}' and time axis.")
            add("prepare_series", cols, {"frequency": plan.get("frequency")}, "Sort chronologically and construct the series without shuffling.")
            add("split_chronologically", [target], {"holdout_fraction": 0.2}, "Create a chronological train/holdout split; no future values leak into training.")
            add("forecast", cols, {"horizon": plan.get("horizon"), "frequency": plan.get("frequency")}, f"Fit a local trend + seasonal-naive blend and forecast {plan.get('horizon')} {plan.get('frequency')}(s).")
            add("evaluate_forecast", [target], {"holdout_fraction": 0.2}, "Compare against seasonal-naive / naive baseline using MAE, RMSE and MAPE.")
            add("build_chart", cols, {"chart": "forecast"}, "Build an actual vs forecast chart with prediction interval.")
            add("verify_numerically", cols, {}, "Recompute the trend model independently and verify finite values, horizon length and chronological split.")
        elif intent == "clustering":
            cols = list(plan.get("features", []))
            add("validate_columns", cols, {}, f"Validate numeric clustering features: {', '.join(cols)}.")
            add("prepare_model_data", cols, {"standardize": True}, "Impute feature medians, then standardize features for Euclidean distance.")
            add("cluster", cols, {"algorithm": "kmeans", "n_clusters": plan.get("n_clusters"), "random_state": 42}, f"Run K-Means with k={plan.get('n_clusters')} and fixed random seed.")
            add("diagnostics", cols, {"n_clusters": plan.get("n_clusters")}, "Report inertia, silhouette score and cluster sizes.")
            add("build_chart", cols[:2], {"chart": "scatter"}, "Build a two-feature scatter plot colored by cluster.")
            add("verify_numerically", cols, {}, "Check cluster count, total membership, centroids and silhouette independently.")
        return steps

    def _plan_summary(self, plan: dict[str, Any]) -> str:
        intent = plan["intent"]
        t = plan.get("target")
        ts = t if isinstance(t, str) else ", ".join(t) if t else "the dataset"
        if intent == "missing_values":
            return "Count missing cells in every column and identify the most affected columns."
        if intent == "descriptive":
            return f"Compute {plan.get('aggregation')} statistics for {ts}."
        if intent in ("group_aggregate", "top_n"):
            limit = f" and return the top {plan['limit']}" if plan.get("limit") else ""
            return f"Group rows by {plan['group_by']} and compute {plan['aggregation']} of {ts}{limit}."
        if intent == "correlation":
            return f"Compute {plan.get('method')} correlation for {ts}."
        if intent == "hypothesis_test":
            gv = plan.get("group_values")
            groups = f" ({', '.join(gv)})" if gv else ""
            return f"Test whether {ts} differs across {plan['group_by']}{groups} using {plan.get('method')}."
        if intent == "outliers":
            return f"Detect outliers in {ts} using the {plan.get('method')} method."
        if intent == "regression":
            return f"Fit {plan.get('method')} regression with outcome {ts} and predictors {', '.join(plan.get('features', []))}."
        if intent == "forecast":
            return f"Forecast {ts} for the next {plan.get('horizon')} {plan.get('frequency')}(s) with a chronological holdout evaluation."
        if intent == "clustering":
            return f"Run K-Means with k={plan.get('n_clusters')} on {', '.join(plan.get('features', []))}."
        return "No executable plan."


def profile_list(target: Any) -> list[str]:
    if target is None or target == "__all__":
        return []
    return list(target) if isinstance(target, list) else [target]


_planner: Planner | None = None


def get_planner() -> Planner:
    global _planner
    if _planner is None:
        _planner = Planner()
    return _planner
