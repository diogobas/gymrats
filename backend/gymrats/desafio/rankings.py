"""Read and validate the seven rankings for an explicitly configured group."""

from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation
from time import sleep

from ..collection.client import APP_VERSION, CollectorError, request_json
from ..core.models import Modality, Period
from .config import Challenge, Window

METRICS = {
    "points": Modality.HUSTLE,
    "days": Modality.ACTIVE_DAYS,
    "calories": Modality.CALORIES,
    "distance": Modality.DISTANCE,
    "duration": Modality.DURATION,
}
QUERIES = [(Period.MONTH, metric) for metric in METRICS] + [
    (Period.YEAR, "distance"),
    (Period.YEAR, "duration"),
]


def read_rows(payload, identities: dict[str, str], approved: dict[str, bool]):
    rows = {}
    try:
        if (
            payload["status"] != "success"
            or not isinstance(payload["data"], list)
            or not payload["data"]
        ):
            raise ValueError
        if payload.get("next"):
            raise CollectorError("O ranking recebido tem uma página adicional.")
        for item in payload["data"]:
            account = item["account"]
            account_id = account["id"]
            key = str(account_id)
            name = account["full_name"]
            value = Decimal(str(item["score"]))
            if (
                type(account_id) is not int
                or account_id <= 0
                or key in rows
                or not isinstance(name, str)
                or not name.strip()
                or name != name.strip()
                or not value.is_finite()
                or value < 0
                or not math.isfinite(float(value))
                or (key in identities and identities[key] != name)
            ):
                raise ValueError
            if key not in approved:
                raise CollectorError(
                    "Há uma conta sem cadastro aprovado para publicação."
                )
            identities[key] = name
            rows[key] = float(value)
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError):
        raise CollectorError("Ranking vazio ou com contas e valores inválidos.") from None
    return rows


def collect(challenge: Challenge, window: Window, session: dict, *, request=request_json):
    tables = {}
    identities: dict[str, str] = {}
    expected = None
    for index, (period, metric) in enumerate(QUERIES):
        if index and request is request_json:
            sleep(0.5)
        try:
            payload = request(
                f"/challenges/{challenge.id}/rankings",
                session=session,
                version=APP_VERSION,
                timezone=challenge.timezone,
                params={
                    "disable_format": "true",
                    "score_by": metric,
                    "start_date": (
                        window.annual_start if period == Period.YEAR else window.start
                    ).isoformat(),
                    "end_date": window.end.isoformat(),
                },
            )
            rows = read_rows(payload, identities, challenge.participants)
            if expected is not None and rows.keys() != expected:
                raise CollectorError("Os participantes divergem entre os sete rankings.")
            expected = rows.keys()
            tables.setdefault(METRICS[metric].value, {})[period.value] = rows
        except CollectorError as exc:
            raise CollectorError(
                f"{window.month}, {period.value}/{metric}. {exc}"
            ) from None
    return {
        "start": window.start.isoformat(),
        "end": window.end.isoformat(),
        "annual_start": window.annual_start.isoformat(),
        "closed": window.closed,
        "partial_day": window.partial_day,
        "names": identities,
        "tables": tables,
    }
