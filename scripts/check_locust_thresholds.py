"""Evalúa el informe CSV de estadísticas de Locust frente a umbrales de fallos y latencia p95 (#55).

Uso:
    python scripts/check_locust_thresholds.py locust_report_stats.csv \
        --max-failure-rate 1.0 --max-p95-ms 2000

Devuelve código de salida 0 si se cumplen todos los umbrales y 1 si algún umbral
se supera o si no se ha ejecutado ninguna petición.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ThresholdEvaluation:
    """Resultado de comprobar el resumen Aggregated de Locust frente a los umbrales."""

    passed: bool
    request_count: int
    failure_count: int
    failure_rate_pct: float
    p95_ms: float
    violations: list[str]


def evaluate_locust_stats(
    stats_csv_path: str | Path,
    max_failure_rate: float = 1.0,
    max_p95_ms: float = 2000.0,
) -> ThresholdEvaluation:
    """Lee la fila ``Aggregated`` del CSV de Locust y comprueba fallos y p95."""
    path = Path(stats_csv_path)
    if not path.is_file():
        return ThresholdEvaluation(
            passed=False,
            request_count=0,
            failure_count=0,
            failure_rate_pct=100.0,
            p95_ms=0.0,
            violations=[f"No se encontró el archivo de estadísticas de Locust: {path}"],
        )

    aggregated_row: dict[str, str] | None = None
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if (row.get("Name") or "").strip() == "Aggregated":
                aggregated_row = row
                break

    if aggregated_row is None:
        return ThresholdEvaluation(
            passed=False,
            request_count=0,
            failure_count=0,
            failure_rate_pct=100.0,
            p95_ms=0.0,
            violations=["El archivo CSV de Locust no contiene la fila 'Aggregated'."],
        )

    request_count = int(float(aggregated_row.get("Request Count") or 0))
    failure_count = int(float(aggregated_row.get("Failure Count") or 0))
    p95_ms = float(aggregated_row.get("95%") or 0.0)

    violations: list[str] = []
    if request_count <= 0:
        failure_rate_pct = 100.0
        violations.append("No se registró ninguna petición en la prueba de carga (Request Count = 0).")
    else:
        failure_rate_pct = (failure_count / request_count) * 100.0
        if failure_rate_pct > max_failure_rate:
            violations.append(
                f"Tasa de fallos ({failure_rate_pct:.2f}%, {failure_count}/{request_count}) "
                f"supera el umbral máximo ({max_failure_rate:.2f}%)."
            )
        if p95_ms > max_p95_ms:
            violations.append(f"Latencia p95 ({p95_ms:.1f} ms) supera el umbral máximo ({max_p95_ms:.1f} ms).")

    return ThresholdEvaluation(
        passed=len(violations) == 0,
        request_count=request_count,
        failure_count=failure_count,
        failure_rate_pct=failure_rate_pct,
        p95_ms=p95_ms,
        violations=violations,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica umbrales de fallos y latencia p95 en resultados de Locust.")
    parser.add_argument("stats_csv", help="Ruta al archivo *_stats.csv generado por Locust (--csv).")
    parser.add_argument(
        "--max-failure-rate",
        type=float,
        default=1.0,
        help="Porcentaje máximo permitido de peticiones fallidas (por defecto: 1.0).",
    )
    parser.add_argument(
        "--max-p95-ms",
        type=float,
        default=2000.0,
        help="Latencia p95 máxima permitida en milisegundos (por defecto: 2000.0).",
    )
    args = parser.parse_args(argv)

    result = evaluate_locust_stats(
        stats_csv_path=args.stats_csv,
        max_failure_rate=args.max_failure_rate,
        max_p95_ms=args.max_p95_ms,
    )

    summary = (
        f"Locust smoke summary: requests={result.request_count}, "
        f"failures={result.failure_count} ({result.failure_rate_pct:.2f}%), "
        f"p95={result.p95_ms:.1f} ms"
    )
    sys.stdout.write(summary + "\n")

    if not result.passed:
        for violation in result.violations:
            sys.stderr.write(f"ERROR: {violation}\n")
        return 1

    sys.stdout.write("OK: Todos los umbrales de carga se han cumplido.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
