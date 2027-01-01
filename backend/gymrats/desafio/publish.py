"""Project private ranking snapshots into the frontend's public JSON schema."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..collection.client import CollectorError, save_private
from ..core.models import Entry, Modality, Participant, Period, Tables
from ..core.scoring import tally_month
from ..core.season import build_season
from ..storage.schema import SCHEMA_VERSION, month_result_to_dict, season_result_to_dict
from .config import Challenge


def as_tables(snapshot: dict) -> Tables:
    return Tables.build(
        {
            (Modality(metric), Period(period)): tuple(
                Entry(identity, value) for identity, value in rows.items()
            )
            for metric, periods in snapshot["tables"].items()
            for period, rows in periods.items()
        }
    )


def display_tiebreak(info, names):
    if info is None:
        return None
    return replace(
        info,
        tied_with=tuple(names[key] for key in info.tied_with),
        comparison={names[key]: value for key, value in info.comparison.items()},
    )


def display_row(row, names):
    return replace(
        row, name=names[row.name], tiebreak=display_tiebreak(row.tiebreak, names)
    )


def display_ties(ties, names):
    return tuple(tuple(names[key] for key in group) for group in ties)


def documents(challenge: Challenge, state: dict) -> dict[str, dict]:
    snapshots = state["months"]
    names = {
        key: name
        for _, snapshot in sorted(snapshots.items())
        for key, name in snapshot["names"].items()
    }
    if not names.keys() <= challenge.participants.keys():
        raise CollectorError("Há participantes históricos fora do cadastro aprovado.")
    if len({name.casefold() for name in names.values()}) != len(names):
        raise CollectorError(
            "Há nomes de perfil iguais. Confira os perfis antes de publicar."
        )
    roster = [
        Participant(key, calorie_bonus=bonus)
        for key, bonus in challenge.participants.items()
    ]
    generated_at = state["updated_at"]
    results = {}
    index_months = []
    docs = {}
    for month, snapshot in sorted(snapshots.items()):
        result = tally_month(month, as_tables(snapshot), roster)
        results[month] = result
        flags = {
            "provisional": not snapshot["closed"],
            "partial_day": snapshot["partial_day"],
            "data_through": snapshot["end"],
        }
        index_months.append(
            {"month": month, "year": int(month[:4]), "detail": True, **flags}
        )
        public_result = replace(
            result,
            standings=tuple(display_row(row, names) for row in result.standings),
            excluded=tuple(replace(row, name=names[row.name]) for row in result.excluded),
            unresolved_ties=display_ties(result.unresolved_ties, names),
        )
        docs[f"months/{month}.json"] = {
            **month_result_to_dict(public_result, generated_at),
            **flags,
        }

    years = sorted({entry["year"] for entry in index_months})
    for year in years:
        closed = [
            key for key in results if int(key[:4]) == year and snapshots[key]["closed"]
        ]
        latest = closed[-1] if closed else None
        season = build_season(
            year,
            [results[key] for key in closed],
            as_tables(snapshots[latest]) if latest else None,
        )
        public_season = replace(
            season,
            rows=tuple(display_row(row, names) for row in season.rows),
            unresolved_ties=display_ties(season.unresolved_ties, names),
        )
        docs[f"season/{year}.json"] = {
            **season_result_to_dict(public_season, generated_at),
            "closed_only": True,
            "data_through": snapshots[latest]["end"] if latest else None,
        }
    docs["index.json"] = {
        "schema_version": SCHEMA_VERSION,
        "challenge_name": challenge.name,
        "generated_at": generated_at,
        "latest_month": max(results, default=None),
        "latest_completed_month": max(
            (key for key in results if snapshots[key]["closed"]), default=None
        ),
        "latest_year": years[-1] if years else None,
        "years": years,
        "months": index_months,
    }
    return docs


def write_documents(output: Path, docs: dict[str, dict]) -> None:
    for name, document in docs.items():
        path = output / name
        save_private(path, document)
    for directory in ("months", "season"):
        for path in (output / directory).glob("*.json"):
            if path.relative_to(output).as_posix() not in docs:
                path.unlink()
