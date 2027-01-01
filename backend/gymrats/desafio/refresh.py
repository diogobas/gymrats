"""Collect, validate and publish the standalone challenge from the CLI or CI."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from ..collection.client import CollectorError, save_private
from .config import Challenge, windows
from .publish import documents, write_documents
from .rankings import collect


def read_state(path: Path, challenge: Challenge) -> dict:
    scope = {
        "challenge_id": challenge.id,
        "start": challenge.start.isoformat(),
        "timezone": challenge.timezone,
    }
    if not path.exists():
        return {"scope": scope, "updated_at": "", "months": {}}
    state = json.loads(path.read_text(encoding="utf-8"))
    if state["scope"] != scope:
        raise CollectorError("O estado local pertence a outro desafio, início ou fuso.")
    return state


def load_session():
    try:
        raw = os.environ.get("GYMRATS_DESAFIO_SESSION_JSON")
        if not raw:
            raw = Path(".local/desafio/session.json").read_text(encoding="utf-8")
        session = json.loads(raw)
        if any(
            not isinstance(session[key], str)
            or not session[key]
            or not session[key].isascii()
            or any(character.isspace() for character in session[key])
            for key in ("token", "signature")
        ):
            raise ValueError
    except (KeyError, OSError, TypeError, ValueError):
        raise CollectorError(
            "Configure uma sessão autorizada para este desafio."
        ) from None
    return {key: session[key] for key in ("token", "signature")}


def refresh(challenge, state, now, *, include_today=False, capture=collect):
    today = now.astimezone(ZoneInfo(challenge.timezone)).date()
    snapshots = dict(state["months"])
    planned = tuple(windows(challenge, today, include_today))
    if snapshots.keys() - {window.month for window in planned}:
        raise CollectorError("O período configurado excluiria recortes já publicados.")
    for window in planned:
        previous = snapshots.get(window.month)
        if previous and previous["closed"]:
            if previous["end"] != window.end.isoformat():
                raise CollectorError("O novo encerramento alteraria um mês já fechado.")
            continue
        if previous and previous["end"] > window.end.isoformat():
            if window.closed:
                raise CollectorError("O novo encerramento excluiria dados já publicados.")
            continue
        candidate = capture(challenge, window)
        if previous and previous["names"].keys() - candidate["names"].keys():
            raise CollectorError(
                f"{window.month}. Participantes sumiram de um recorte já coletado."
            )
        snapshots[window.month] = candidate
    if snapshots == state["months"]:
        return state
    return {
        **state,
        "months": snapshots,
        "updated_at": now.astimezone(UTC).isoformat(timespec="seconds"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=Path(".local/desafio/challenge.json")
    )
    parser.add_argument(
        "--state", type=Path, default=Path(".local/desafio/snapshots.json")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("frontend/desafio/public/data")
    )
    parser.add_argument("--include-today", action="store_true")
    parser.add_argument("--publish-only", action="store_true")
    parser.add_argument("--require-results", action="store_true")
    args = parser.parse_args()
    session = None

    def capture(challenge, window):
        nonlocal session
        if session is None:
            session = load_session()
        return collect(challenge, window, session)

    try:
        challenge = Challenge.read(args.config)
        state = read_state(args.state, challenge)
        updated = (
            state
            if args.publish_only
            else refresh(
                challenge,
                state,
                datetime.now(UTC),
                include_today=args.include_today,
                capture=capture,
            )
        )
        if args.require_results and not updated["months"]:
            raise CollectorError("Ainda não há recortes validados para publicar.")
        write_documents(args.output, documents(challenge, updated))
        if updated != state:
            save_private(args.state, updated)
        print(f"Recortes validados: {len(updated['months'])}.")
        return 0
    except CollectorError as exc:
        print(str(exc), file=sys.stderr)
    except (KeyError, OSError, TypeError, ValueError):
        print("Configuração, estado ou arquivos da apuração inválidos.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
