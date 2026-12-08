"""Pruebas unitarias para el evaluador de umbrales de Locust (Issue #55)."""

from __future__ import annotations

import pytest

from scripts.check_locust_thresholds import evaluate_locust_stats, main

pytestmark = pytest.mark.unit

STATS_HEADER = (
    "Type,Name,Request Count,Failure Count,Median Response Time,Average Response Time,"
    "Min Response Time,Max Response Time,Average Content Size,Requests/s,Failures/s,"
    "50%,66%,75%,80%,90%,95%,98%,99%,99.9%,99.99%,100%\n"
)


def _write_stats(tmp_path, rows: list[str]):
    csv_path = tmp_path / "locust_report_stats.csv"
    csv_path.write_text(STATS_HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    return csv_path


def test_pasa_cuando_fallos_y_p95_estan_dentro_de_los_umbrales(tmp_path):
    csv_path = _write_stats(
        tmp_path,
        [
            "GET,/explore [GET],50,0,40,45,10,120,1024,5.0,0.0,40,50,60,70,90,110,120,120,120,120,120",
            ",Aggregated,100,1,45,50,10,200,1024,10.0,0.1,45,55,65,75,95,2000,2000,2000,2000,2000,2000",
        ],
    )
    result = evaluate_locust_stats(csv_path, max_failure_rate=1.0, max_p95_ms=2000.0)

    assert result.passed is True
    assert result.request_count == 100
    assert result.failure_count == 1
    assert result.failure_rate_pct == pytest.approx(1.0)
    assert result.p95_ms == pytest.approx(2000.0)
    assert result.violations == []
    assert main([str(csv_path), "--max-failure-rate", "1.0", "--max-p95-ms", "2000"]) == 0


def test_falla_cuando_la_tasa_de_fallos_supera_el_umbral(tmp_path):
    csv_path = _write_stats(
        tmp_path,
        [
            ",Aggregated,100,2,45,50,10,200,1024,10.0,0.2,45,55,65,75,95,180,190,200,200,200,200",
        ],
    )
    result = evaluate_locust_stats(csv_path, max_failure_rate=1.0, max_p95_ms=2000.0)

    assert result.passed is False
    assert result.failure_rate_pct == pytest.approx(2.0)
    assert any("Tasa de fallos" in v for v in result.violations)
    assert main([str(csv_path), "--max-failure-rate", "1.0", "--max-p95-ms", "2000"]) == 1


def test_falla_cuando_p95_supera_el_umbral(tmp_path):
    csv_path = _write_stats(
        tmp_path,
        [
            ",Aggregated,50,0,45,50,10,2500,1024,5.0,0.0,45,55,65,75,95,2001,2200,2500,2500,2500,2500",
        ],
    )
    result = evaluate_locust_stats(csv_path, max_failure_rate=1.0, max_p95_ms=2000.0)

    assert result.passed is False
    assert result.p95_ms == pytest.approx(2001.0)
    assert any("Latencia p95" in v for v in result.violations)
    assert main([str(csv_path), "--max-failure-rate", "1.0", "--max-p95-ms", "2000"]) == 1


def test_falla_cuando_no_hay_peticiones_o_falta_el_fichero_o_fila_aggregated(tmp_path):
    missing = tmp_path / "no_existe.csv"
    res_missing = evaluate_locust_stats(missing)
    assert res_missing.passed is False

    no_agg = _write_stats(
        tmp_path,
        ["GET,/explore,10,0,20,20,10,30,512,1.0,0.0,20,20,25,25,30,30,30,30,30,30,30"],
    )
    res_no_agg = evaluate_locust_stats(no_agg)
    assert res_no_agg.passed is False

    zero_reqs = _write_stats(
        tmp_path,
        [",Aggregated,0,0,0,0,0,0,0,0.0,0.0,0,0,0,0,0,0,0,0,0,0,0"],
    )
    res_zero = evaluate_locust_stats(zero_reqs)
    assert res_zero.passed is False
    assert any("Request Count = 0" in v for v in res_zero.violations)
