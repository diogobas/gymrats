"""Refresh current rankings and automatically close completed months."""

from __future__ import annotations

import argparse
import calendar
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .close_month import validate_complete_preview
from .collection.client import FIRST_COLLECTION_YEAR, CollectorError, save_private
from .collection.service import CollectionService, SessionService
from .core.models import Modality
from .review.assemble import review, to_tables
from .storage.publisher import Publisher
from .storage.repository import Repository
from .storage.schema import draft_from_dict, tables_to_dict
from .storage.tally_service import TallyService

TIMEZONE = "America/Sao_Paulo"


def targets(
    repo: Repository, now: datetime, *, include_today=False
) -> list[tuple[str, date]]:
    """Use complete days by default and open the new month on its first day."""
    today = now.astimezone(ZoneInfo(TIMEZONE)).date()
    cutoff_day = today if include_today or today.day == 1 else today - timedelta(days=1)
    closed = set(repo.months())
    previews = set(repo.provisional_months())
    result = []
    for year in range(FIRST_COLLECTION_YEAR, cutoff_day.year + 1):
        closed.update(repo.history(year))
        last_month = cutoff_day.month if year == cutoff_day.year else 12
        for number in range(1, last_month + 1):
            month = f"{year}-{number:02d}"
            if month in closed:
                continue
            cutoff = min(
                cutoff_day, date(year, number, calendar.monthrange(year, number)[1])
            )
            info = repo.provisional_info(month) if month in previews else {}
            if info and info["data_through"] > cutoff.isoformat():
                # A manual snapshot may already include today's activities.
                continue
            if cutoff == today and not include_today and info.get("partial_day"):
                continue
            result.append((month, cutoff))
    return result


def _write_all(changes: dict[Path, bytes]) -> None:
    before = {p: p.read_bytes() if p.exists() else None for p in changes}
    try:
        for path, content in changes.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
    except Exception:
        for path, content in before.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
        raise


def refresh(repo, site, private, session, *, now=None, include_today=False) -> list[dict]:
    now = now or datetime.now(UTC)
    today = now.astimezone(ZoneInfo(TIMEZONE)).date()
    planned = targets(repo, now, include_today=include_today)
    if not planned:
        return []
    with tempfile.TemporaryDirectory() as temporary:
        stage = Path(temporary)
        shutil.copytree(
            repo.root, stage / "data", ignore=shutil.ignore_patterns("inbox", ".local")
        )
        staged = Repository(stage / "data")
        publisher = Publisher(staged, stage / "site")
        tally = TallyService(staged, publisher)
        service = CollectionService(
            private,
            staged,
            tally,
            session=session,
            timezone=TIMEZONE,
        )
        reports = []
        updated = False
        for month, cutoff in planned:
            closing = month < today.strftime("%Y-%m")
            old_path = staged.provisional_path(month)
            old = json.loads(old_path.read_text()) if old_path.exists() else None
            if old and old.get("provenance", {}).get("revision", 1) > 1:
                raise CollectorError(
                    "Há correções manuais na prévia; revise antes de automatizar."
                )
            if (
                closing
                and old
                and old.get("provenance", {}).get("automated")
                and month in staged.complete_provisional_months()
            ):
                tables = validate_complete_preview(staged, month, old, today=today)
                if tally.missing_months(month):
                    raise CollectorError("Meses anteriores ausentes no acumulado.")
                provenance = {**old["provenance"], "closed_via": "daily_refresh"}
                provenance.pop("pending_review", None)
                result = tally.commit(month, tables, provenance=provenance)
                reports.append(
                    dict(
                        month=month,
                        through=cutoff.isoformat(),
                        closed=True,
                        changed=True,
                        pending_ties=bool(
                            result.month.unresolved_ties or result.season.unresolved_ties
                        ),
                    )
                )
                updated = True
                continue
            state = service.start(
                month,
                not closing,
                through=None if closing else cutoff,
                include_today=cutoff == today,
            )
            while service.active:
                time.sleep(0.1)
            state = service.get(state["id"])
            if state["status"] != "complete":
                raise CollectorError(state["error"] or "Coleta incompleta.")
            draft = service.load_draft(state["id"])
            if draft["issues"]:
                counts = Counter(issue["type"] for issue in draft["issues"])
                details = "; ".join(
                    f"{kind}={count}" for kind, count in sorted(counts.items())
                )
                raise CollectorError(
                    f"A atualização de {month} exige conferência ({details}). "
                    "Confira collection-accounts.json e o cadastro; "
                    "detalhes estão no artefato criptografado. "
                    "A versão publicada foi preservada."
                )
            stored = draft_from_dict(draft)
            tables = to_tables(review(stored.tables, staged.participants(), month=month))
            baseline_months = [
                m for m in staged.published_months() if m[:4] == month[:4] and m <= month
            ]
            if baseline_months:
                baseline = staged.public_tables(baseline_months[-1])
                previous_names = set(baseline.names(Modality.HUSTLE))
                collected_names = set(tables.names(Modality.HUSTLE))
                added_names = collected_names - previous_names
                if previous_names - collected_names or (
                    added_names
                    and added_names - service.bound_participant_names(state["id"])
                ):
                    raise CollectorError(
                        "Participantes mudaram; confira cadastro e coleta no admin."
                    )
            preview = service.preview(state["id"], draft["revision"])
            pending_ties = bool(
                preview["month"]["unresolved_ties"]
                or preview["season"]["unresolved_ties"]
            )
            # Keep shared positions when the existing tiebreaks cannot separate them.
            unchanged = (
                not closing
                and old is not None
                and old.get("provenance", {}).get("automated")
                and old["provenance"]["monthly_end"] == cutoff.isoformat()
                and bool(old["provenance"].get("partial_day"))
                == bool(draft.get("partial_day"))
                and old["tables"] == tables_to_dict(tables)
            )
            if not unchanged:
                service.commit(
                    state["id"],
                    draft["revision"],
                    preview["preview_token"],
                    True,
                    automated=True,
                )
                updated = True
            reports.append(
                dict(
                    month=month,
                    through=cutoff.isoformat(),
                    closed=closing,
                    changed=not unchanged,
                    pending_ties=pending_ties,
                )
            )
        # No official file changes until every planned month has passed validation.
        if updated:
            changes = {}
            for source, destination in (
                (staged.root / "months", repo.root / "months"),
                (staged.root / "previews", repo.root / "previews"),
                (publisher.out_dir, Path(site)),
            ):
                for path in source.rglob("*.json"):
                    target = destination / path.relative_to(source)
                    content = path.read_bytes()
                    if not target.exists() or target.read_bytes() != content:
                        changes[target] = content
            _write_all(changes)
        return reports


def seal_captures(private: Path, output: Path, key: str) -> None:
    """Keep raw captures as an encrypted artifact; never archive the session file."""
    captures = private / "collections"
    if not captures.is_dir():
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        archive = root / "captures.tar.gz"
        with tarfile.open(archive, "w:gz") as stream:
            stream.add(captures, arcname="collections")
        passphrase = root / "passphrase"
        passphrase.write_text(key, encoding="utf-8")
        passphrase.chmod(0o600)
        completed = subprocess.run(
            [
                "gpg",
                "--batch",
                "--yes",
                "--pinentry-mode",
                "loopback",
                "--passphrase-file",
                str(passphrase),
                "--symmetric",
                "--cipher-algo",
                "AES256",
                "--output",
                str(output),
                str(archive),
            ],
            capture_output=True,
            check=False,
        )
        if completed.returncode:
            raise CollectorError("Não foi possível criptografar as respostas privadas.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--site", type=Path, default=Path("frontend/public/data"))
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument(
        "--include-today",
        action="store_true",
        help="include current Sao Paulo day as an explicitly partial snapshot",
    )
    args = parser.parse_args(argv)
    key = os.environ.pop("GYMRATS_ARCHIVE_KEY", "")
    session_json = os.environ.pop("GYMRATS_SESSION_JSON", "")
    exit_code = 0
    try:
        if args.archive and not key:
            raise CollectorError("Configure o secret GYMRATS_ARCHIVE_KEY.")
        if not session_json:
            raise CollectorError(
                "Configure ou renove o secret GYMRATS_SESSION_JSON pelo login local."
            )
        try:
            loaded = json.loads(session_json)
            session = {field: loaded[field] for field in ("token", "signature")}
        except (ValueError, KeyError, TypeError):
            raise CollectorError(
                "Secret de sessão inválido. Renove o login local."
            ) from None
        save_private(args.private / "session.json", session)
        authentication = SessionService(args.private, timezone=TIMEZONE)
        authentication.load()
        reports = refresh(
            Repository(args.data),
            args.site,
            args.private,
            authentication,
            include_today=args.include_today,
        )
        for item in reports:
            label = "fechado" if item["closed"] else "em andamento"
            if item.get("pending_ties"):
                label += ", com posições compartilhadas"
            print(f"{item['month']}: dados até {item['through']} ({label}).")
        if not reports:
            print("Sem período elegível para atualização.")
    except CollectorError as exc:
        print("Atualização não publicada: " + str(exc))
        exit_code = 1
    except (OSError, ValueError, KeyError, TypeError):
        # Credentials and remote payloads are never included in error output.
        print("Atualização não publicada. Verifique sessão e rascunhos no admin local.")
        exit_code = 1
    finally:
        (args.private / "session.json").unlink(missing_ok=True)
        if args.archive and key:
            try:
                seal_captures(args.private, args.archive, key)
            except (CollectorError, OSError):
                print("Falha ao criptografar respostas; publicação cancelada.")
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
