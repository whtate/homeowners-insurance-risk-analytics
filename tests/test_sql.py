"""SQL layer: constraints are enforced, views reproduce hand-calculated values, and SQL == Pandas."""
from __future__ import annotations

import duckdb
import pytest

from src import build_database as B
from src import calculate_metrics as M
from tests.conftest import requires_full_data


@pytest.fixture
def tiny_db(tiny, tmp_path):
    for name, df in tiny.items():
        df.to_parquet(tmp_path / f"{name}.parquet", index=False)
    db = tmp_path / "tiny.duckdb"
    B.build(db_path=db, clean_dir=tmp_path)
    con = duckdb.connect(str(db))
    yield con
    con.close()


def test_views_match_hand_calculation(tiny_db):
    r = tiny_db.execute("""SELECT SUM(earned_premium), SUM(incurred_loss), SUM(claim_count),
                                  SUM(incurred_loss)/SUM(earned_premium) FROM v_monthly_performance""").fetchone()
    assert r[0] == pytest.approx(600) and r[1] == pytest.approx(450) and r[2] == 3 and r[3] == pytest.approx(0.75)
    fl = tiny_db.execute("SELECT loss_ratio, claim_count FROM v_state_scorecard WHERE state='FL'").fetchone()
    assert fl[0] == pytest.approx(400 / 300) and fl[1] == 2


def test_policy_without_claims_present_in_policy_view(tiny_db):
    r = tiny_db.execute("SELECT earned_premium, claim_count, incurred_loss FROM v_policy_performance WHERE policy_id='P2'").fetchone()
    assert r == (pytest.approx(100.0), 0, 0)


def test_retention_and_conversion_views(tiny_db):
    assert tiny_db.execute("SELECT SUM(is_renewed)/COUNT(*) FROM v_renewal_outcomes").fetchone()[0] == pytest.approx(0.5)
    assert tiny_db.execute("SELECT SUM(is_bound)/COUNT(*) FROM v_quote_conversion").fetchone()[0] == pytest.approx(0.25)


def test_foreign_key_enforced(tiny_db):
    with pytest.raises(duckdb.ConstraintException):
        tiny_db.execute("""INSERT INTO claim_transactions VALUES ('X-01','NOPE', DATE '2024-01-01','PAYMENT', 1, 0)""")


def test_check_constraint_enforced(tiny_db):
    with pytest.raises(duckdb.ConstraintException):
        tiny_db.execute("""INSERT INTO monthly_exposure VALUES ('P2', DATE '2024-03-15','T3', 10, 0.1, 10, 'Active')""")


def test_primary_key_enforced(tiny_db):
    with pytest.raises(duckdb.ConstraintException):
        tiny_db.execute("""INSERT INTO monthly_exposure VALUES ('P1', DATE '2024-01-01','T1', 10, 0.1, 10, 'Active')""")


def test_split_sql_ignores_comments():
    stmts = B.split_sql("-- a; comment\nSELECT 1; -- x;\nSELECT 2;")
    assert stmts == ["SELECT 1", "SELECT 2"]


@requires_full_data
def test_full_sql_matches_pandas_by_state():
    con = B.connect()
    sql = con.execute("""SELECT state, SUM(earned_premium) ep, SUM(incurred_loss) il, SUM(claim_count) n,
                                SUM(earned_exposure) ee FROM v_monthly_performance GROUP BY state ORDER BY state""").df()
    con.close()
    pdf = M.performance_by(M.load_clean(), ["state"]).sort_values("state").reset_index(drop=True)
    assert list(sql.state) == list(pdf.state)
    assert sql.ep.to_numpy() == pytest.approx(pdf.earned_premium.to_numpy(), rel=1e-9)
    assert sql.il.to_numpy() == pytest.approx(pdf.incurred_loss.to_numpy(), rel=1e-9)
    assert sql.n.to_numpy() == pytest.approx(pdf.claim_count.to_numpy())
    assert sql.ee.to_numpy() == pytest.approx(pdf.earned_exposure.to_numpy(), rel=1e-9)


@requires_full_data
def test_full_sql_view_totals_equal_base_tables():
    con = B.connect()
    ep_v, il_v = con.execute("SELECT SUM(earned_premium), SUM(incurred_loss) FROM v_monthly_performance").fetchone()
    ep_t = con.execute("SELECT SUM(earned_premium) FROM monthly_exposure").fetchone()[0]
    il_t = con.execute("SELECT SUM(incurred_loss) FROM claims").fetchone()[0]
    con.close()
    assert float(ep_v) == pytest.approx(float(ep_t)) and float(il_v) == pytest.approx(float(il_t))


def _named_queries(path):
    import re
    text = path.read_text(encoding="utf-8")
    return {b.splitlines()[0].strip(): b.split("\n", 1)[1].strip().rstrip(";")
            for b in re.split(r"^-- name: ", text, flags=re.M)[1:]}


def test_reusable_metric_queries_run_on_tiny_db(tiny_db):
    from src import config as C
    queries = _named_queries(C.SQL_DIR / "insurance_metrics.sql")
    assert len(queries) == 10
    for name, sql in queries.items():
        tiny_db.execute(sql).fetchall()   # every query parses and binds against the schema
    lr = tiny_db.execute(queries["premium_change_scenarios_2025"]).fetchall()
    assert len(lr) == 5
