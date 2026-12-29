"""Offline automation checks, including Sao Paulo midnight and month rollover."""

from __future__ import annotations

import json
import secrets
import subprocess
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from gymrats.collection.accounts import account_key
from gymrats.collection.client import CollectorError, save_private
from gymrats.collection.service import SessionService
from gymrats.core.models import Entry, Modality, Participant, Period, Tables
from gymrats.refresh_daily import TIMEZONE, main, refresh, seal_captures, targets
from gymrats.storage.publisher import Publisher
from gymrats.storage.repository import Repository


@pytest.fixture
def synthetic(legacy_data, tmp_path, monkeypatch):
    repo = Repository(legacy_data)
    repo.write_participants([Participant("Arthur"), Participant("Diogo")])
    (repo.root / "history/2026.json").write_text(json.dumps({"ranked": {}}))
    tables = Tables.build(
        {
            (modality, period): [Entry("Arthur", 10, 1), Entry("Diogo", 5, 2)]
            for modality in Modality
            for period in Period
            if period == Period.MONTH
            or modality in (Modality.DISTANCE, Modality.DURATION)
        }
    )
    for number in range(1, 10):
        repo.write_tables(f"2026-{number:02d}", tables)
    site, private = tmp_path / "site", tmp_path / "private"
    Publisher(repo, site).publish()
    save_private(
        private / "session.json", {"token": "test-token", "signature": "test-sig"}
    )
    monkeypatch.setattr("gymrats.collection.service.sleep", lambda _: None)
    return repo, site, private


def fake_session(private, monkeypatch, now, *, fail_at=None, changed_members=False):
    monkeypatch.setattr(
        "gymrats.collection.service.date_in_timezone",
        lambda _: now.astimezone(ZoneInfo(TIMEZONE)).date(),
    )
    calls = []

    def transport(path, **kwargs):
        assert kwargs["timezone"] == TIMEZONE
        if path == "/account":
            return {"status": "success", "data": {"id": 1}}
        if path == "/challenges":
            return {
                "status": "success",
                "data": [{"id": 2504035, "joined_at": "2026-01-01"}],
            }
        assert path == "/challenges/2504035/rankings"
        calls.append(dict(kwargs["params"]))
        if len(calls) == fail_at:
            raise CollectorError("HTTP 429. Limite atingido.")
        names = ["Arthur"] if changed_members else ["Arthur", "Diogo"]
        return {
            "status": "success",
            "data": [
                {
                    "account": {"id": i, "full_name": name},
                    "score": str(15 - i * 5),
                    "rank": i,
                }
                for i, name in enumerate(names, 1)
            ],
        }

    return SessionService(private, transport, timezone=TIMEZONE), calls


def before_files(repo, site):
    return {p: p.read_bytes() for root in (repo.root, site) for p in root.rglob("*.json")}


def test_midnight_sao_paulo_is_a_different_day_than_toronto(synthetic, monkeypatch):
    repo, site, private = synthetic
    now = datetime(2026, 10, 28, 3, 0, tzinfo=UTC)
    assert now.astimezone(ZoneInfo("America/Toronto")).day == 27
    session, calls = fake_session(private, monkeypatch, now)
    closed = {p: p.read_bytes() for p in (repo.root / "months").glob("*.json")}
    report = refresh(repo, site, private, session, now=now)
    assert report == [
        {
            "month": "2026-10",
            "through": "2026-10-27",
            "closed": False,
            "changed": True,
            "pending_ties": False,
        }
    ]
    assert len(calls) == 7
    assert {p["end_date"] for p in calls} == {"2026-10-27"}
    assert all(p.read_bytes() == content for p, content in closed.items())
    snapshot = json.loads(repo.provisional_path("2026-10").read_text())
    assert snapshot["provenance"]["timezone"] == TIMEZONE
    assert snapshot["provenance"]["automated"] is True
    again = before_files(repo, site)
    assert refresh(repo, site, private, session, now=now)[0]["changed"] is False
    assert before_files(repo, site) == again


def test_rollover_closes_previous_month_and_opens_next(synthetic, monkeypatch):
    repo, site, private = synthetic
    now = datetime(2026, 11, 1, 3, 0, tzinfo=UTC)
    session, calls = fake_session(private, monkeypatch, now)
    report = refresh(repo, site, private, session, now=now)
    assert [(item["month"], item["closed"]) for item in report] == [
        ("2026-10", True),
        ("2026-11", False),
    ]
    assert report[0]["through"] == "2026-10-31"
    assert repo.month_path("2026-10").is_file()
    assert not repo.provisional_info("2026-10")
    assert [p["end_date"] for p in calls] == ["2026-10-31"] * 7 + ["2026-11-01"] * 7
    index = json.loads((site / "index.json").read_text())
    assert index["latest_completed_month"] == "2026-10"
    assert index["latest_month"] == "2026-11"
    assert index["months"][-1]["partial_day"] is True
    season = json.loads((site / "season/2026.json").read_text())
    assert season["months"] == [f"2026-{number:02d}" for number in range(1, 11)]
    assert season["data_through"] == "2026-10-31"
    assert season["closed_only"] is True
    assert not season.get("provisional")
    before = before_files(repo, site)
    assert refresh(repo, site, private, session, now=now) == []
    assert before_files(repo, site) == before

    tomorrow = datetime(2026, 11, 2, 3, 0, tzinfo=UTC)
    session, calls = fake_session(private, monkeypatch, tomorrow)
    report = refresh(repo, site, private, session, now=tomorrow)
    assert [r["month"] for r in report] == ["2026-11"]
    assert len(calls) == 7
    assert not repo.provisional_info("2026-11").get("partial_day")


def test_rollover_reuses_the_complete_preview(synthetic, monkeypatch):
    repo, site, private = synthetic
    last_day = datetime(2026, 10, 31, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, last_day)
    refresh(repo, site, private, session, now=last_day, include_today=True)
    path = repo.provisional_path("2026-10")
    preview = json.loads(path.read_text())
    preview["provenance"].pop("partial_day")
    preview["provenance"]["pending_review"] = True
    path.write_text(json.dumps(preview))

    now = datetime(2026, 11, 1, 3, 0, tzinfo=UTC)
    session, calls = fake_session(private, monkeypatch, now)
    report = refresh(repo, site, private, session, now=now)
    assert report[0]["closed"] is True
    assert [p["end_date"] for p in calls] == ["2026-11-01"] * 7
    official = json.loads(repo.month_path("2026-10").read_text())
    assert official["tables"] == preview["tables"]
    assert official["provenance"]["closed_via"] == "daily_refresh"
    assert "pending_review" not in official["provenance"]
    assert json.loads(path.read_text()) == preview


def test_missed_rollover_catches_up_atomically(synthetic, monkeypatch):
    repo, site, private = synthetic
    now = datetime(2026, 11, 2, 3, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now, fail_at=8)
    before = before_files(repo, site)
    with pytest.raises(CollectorError, match="429"):
        refresh(repo, site, private, session, now=now)
    assert before_files(repo, site) == before
    assert list((private / "collections").glob("*/month-points.json"))


def test_manual_refresh_opens_november_on_first_day(synthetic, monkeypatch):
    repo, site, private = synthetic
    repo.write_tables("2026-10", repo.tables("2026-09"))
    Publisher(repo, site).publish()
    now = datetime(2026, 11, 1, 15, 0, tzinfo=UTC)
    assert targets(repo, now) == targets(repo, now, include_today=True)
    assert [
        (month, end.isoformat()) for month, end in targets(repo, now, include_today=True)
    ] == [("2026-11", "2026-11-01")]
    session, calls = fake_session(private, monkeypatch, now)
    closed = {p: p.read_bytes() for p in (repo.root / "months").glob("*.json")}
    report = refresh(repo, site, private, session, now=now, include_today=True)
    assert report == [
        {
            "month": "2026-11",
            "through": "2026-11-01",
            "closed": False,
            "changed": True,
            "pending_ties": False,
        }
    ]
    assert len(calls) == 7
    assert {call["end_date"] for call in calls} == {"2026-11-01"}
    index = json.loads((site / "index.json").read_text())
    assert index["latest_month"] == "2026-11"
    assert index["latest_completed_month"] == "2026-10"
    assert index["months"][-1]["partial_day"] is True
    document = json.loads((site / "months/2026-11.json").read_text())
    assert document["partial_day"] is True
    assert document["provisional"] is True
    assert document["data_through"] == "2026-11-01"
    assert not document.get("pending_review")
    season = json.loads((site / "season/2026.json").read_text())
    assert season["closed_only"] is True
    assert season["months"][-1] == "2026-10"
    assert season["data_through"] == "2026-10-31"
    assert not season.get("partial_day")
    assert not season.get("provisional")
    assert all(path.read_bytes() == content for path, content in closed.items())


def test_partial_last_day_cannot_be_closed_and_daily_refresh_completes_it(
    synthetic, monkeypatch
):
    repo, site, private = synthetic
    now = datetime(2026, 10, 31, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    refresh(repo, site, private, session, now=now, include_today=True)
    assert repo.provisional_info("2026-10")["partial_day"] is True
    assert not repo.provisional_info("2026-10").get("pending_review")
    assert "2026-10" not in repo.complete_provisional_months()
    now = datetime(2026, 11, 1, 3, 7, tzinfo=UTC)
    session, calls = fake_session(private, monkeypatch, now)
    report = refresh(repo, site, private, session, now=now)
    # Same tables and same cutoff; the partial/complete metadata still changes.
    assert report[0]["changed"] is True
    assert report[0]["closed"] is True
    assert len(calls) == 14
    official = json.loads(repo.month_path("2026-10").read_text())
    assert official["provenance"]["monthly_end"] == "2026-10-31"
    assert "partial_day" not in official["provenance"]
    assert not repo.provisional_info("2026-10")


def test_daily_refresh_never_rolls_back_a_more_recent_manual_snapshot(
    synthetic, monkeypatch
):
    repo, site, private = synthetic
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    refresh(repo, site, private, session, now=now, include_today=True)
    before = before_files(repo, site)
    assert targets(repo, now) == []
    assert refresh(repo, site, private, session, now=now) == []
    assert before_files(repo, site) == before


@pytest.mark.parametrize("valid_positions", [True, False])
@pytest.mark.parametrize("daily_date", [(10, 29), (11, 1)])
def test_manual_and_daily_ties_are_visible_but_invalid_data_blocks_publication(
    synthetic, monkeypatch, valid_positions, daily_date
):
    repo, site, private = synthetic
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    transport = session.transport

    def tied(path, **kwargs):
        response = transport(path, **kwargs)
        if path.endswith("/rankings"):
            for row in response["data"]:
                row.update(score="10", rank=1 if valid_positions else 2)
        return response

    session.transport = tied
    before = before_files(repo, site)
    if not valid_positions:
        with pytest.raises(CollectorError, match="conferência"):
            refresh(repo, site, private, session, now=now, include_today=True)
        assert before_files(repo, site) == before
        return
    report = refresh(repo, site, private, session, now=now, include_today=True)
    assert report[0]["pending_ties"] is True
    document = json.loads((site / "months/2026-10.json").read_text())
    assert document["partial_day"] is True
    assert document["unresolved_ties"] == [["Arthur", "Diogo"]]
    assert {row["position"] for row in document["standings"]} == {1}
    assert not repo.month_path("2026-10").exists()
    # Shared positions survive the daily update and an automatic close.
    tomorrow = datetime(2026, *daily_date, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(
        "gymrats.collection.service.date_in_timezone", lambda _: tomorrow.date()
    )
    report = refresh(repo, site, private, session, now=tomorrow)
    assert report[0]["pending_ties"] is True
    document = json.loads((site / "months/2026-10.json").read_text())
    closing = daily_date == (11, 1)
    assert report[0]["closed"] is closing
    assert bool(document.get("provisional")) is not closing
    assert not document.get("pending_review")
    assert not document.get("partial_day")
    assert document["unresolved_ties"] == [["Arthur", "Diogo"]]
    assert {row["position"] for row in document["standings"]} == {1}
    assert repo.month_path("2026-10").exists() is closing


def test_intraday_mode_rejects_future_cutoffs_and_closed_collection(
    synthetic, monkeypatch
):
    from datetime import date

    from gymrats.collection.service import CollectionService
    from gymrats.storage.tally_service import TallyService

    repo, site, private = synthetic
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    service = CollectionService(
        private,
        repo,
        TallyService(repo, Publisher(repo, site)),
        session=session,
        timezone=TIMEZONE,
    )
    with pytest.raises(CollectorError, match="Corte inválido"):
        service.start("2026-10", True, through=date(2026, 10, 29), include_today=True)
    with pytest.raises(CollectorError, match="Corte inválido"):
        service.start("2026-10", True, through=date(2026, 10, 28))
    with pytest.raises(CollectorError, match="só pode ser incluído"):
        service.start("2026-09", False, include_today=True)


def test_intraday_targets_use_sao_paulo_date(synthetic):
    repo, _, _ = synthetic
    before_midnight = datetime(2026, 11, 1, 2, 59, tzinfo=UTC)
    after_midnight = datetime(2026, 11, 1, 3, 0, tzinfo=UTC)
    assert targets(repo, before_midnight, include_today=True)[-1][0] == "2026-10"
    assert targets(repo, after_midnight, include_today=True)[-1][0] == "2026-11"


def test_changed_participants_do_not_replace_the_site(synthetic, monkeypatch):
    repo, site, private = synthetic
    now = datetime(2026, 10, 28, 3, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now, changed_members=True)
    before = before_files(repo, site)
    with pytest.raises(CollectorError, match="Participantes mudaram"):
        refresh(repo, site, private, session, now=now)
    assert before_files(repo, site) == before


@pytest.mark.parametrize("identity", [3, 4])
def test_new_participant_requires_a_binding_for_the_collected_account(
    synthetic, monkeypatch, identity
):
    repo, site, private = synthetic
    repo.write_participants([*repo.participants(), Participant("Ludimilla")])
    (repo.root / "collection-accounts.json").write_text(
        json.dumps({"participants": {account_key(3): "Ludimilla"}})
    )
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    transport = session.transport

    def with_new_participant(path, **kwargs):
        response = transport(path, **kwargs)
        if path.endswith("/rankings"):
            response["data"].append(
                {
                    "account": {"id": identity, "full_name": "Ludimilla"},
                    "score": "0",
                    "rank": 3,
                }
            )
        return response

    session.transport = with_new_participant
    if identity == 4:
        before = before_files(repo, site)
        with pytest.raises(CollectorError, match="Participantes mudaram"):
            refresh(repo, site, private, session, now=now)
        assert before_files(repo, site) == before
    else:
        assert refresh(repo, site, private, session, now=now)[0]["changed"]
        month = json.loads((site / "months/2026-10.json").read_text())
        assert [row["name"] for row in month["standings"]] == ["Arthur", "Diogo"]
        assert [row["name"] for row in month["excluded"]] == ["Ludimilla"]


@pytest.mark.parametrize("duplicate_present", [True, False])
def test_account_bindings_survive_profile_rename_and_duplicate_removal(
    synthetic, monkeypatch, duplicate_present
):
    repo, site, private = synthetic
    (repo.root / "collection-accounts.json").write_text(
        json.dumps(
            {"participants": {account_key(1): "Arthur"}, "ignored": [account_key(99)]}
        )
    )
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    transport = session.transport

    def renamed_with_duplicate(path, **kwargs):
        response = transport(path, **kwargs)
        if path.endswith("/rankings"):
            response["data"][0]["account"]["full_name"] = "New profile name"
            if duplicate_present:
                for row in response["data"]:
                    row["rank"] += 1
                # Even an active ignored account must not change eligible ranks.
                response["data"].append(
                    {
                        "account": {"id": 99, "full_name": "Arthur"},
                        "score": "20",
                        "rank": 1,
                    }
                )
        return response

    session.transport = renamed_with_duplicate
    assert refresh(repo, site, private, session, now=now)[0]["changed"]
    rows = json.loads(repo.provisional_path("2026-10").read_text())["tables"]["hustle"][
        "month"
    ]
    assert rows == [
        {"name": "Arthur", "value": 10.0, "reported_position": 1},
        {"name": "Diogo", "value": 5.0, "reported_position": 2},
    ]
    captures = list((private / "collections").glob("*/month-points.json"))
    raw = json.loads(captures[0].read_text())["response"]["data"]
    assert len(raw) == (3 if duplicate_present else 2)
    assert raw[0]["account"]["full_name"] == "New profile name"
    # Joining/leaving the source challenge must not change eligible results.
    duplicate_present = not duplicate_present
    before = before_files(repo, site)
    assert not refresh(repo, site, private, session, now=now)[0]["changed"]
    assert before_files(repo, site) == before


@pytest.mark.parametrize("failure", ["unknown", "conflict", "invalid_ignored", "rank"])
def test_account_filtering_preserves_validation_and_reports_safe_issue_counts(
    synthetic, monkeypatch, failure
):
    repo, site, private = synthetic
    (repo.root / "collection-accounts.json").write_text(
        json.dumps(
            {"participants": {account_key(1): "Arthur"}, "ignored": [account_key(99)]}
        )
    )
    now = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    transport = session.transport

    def invalid(path, **kwargs):
        response = transport(path, **kwargs)
        if path.endswith("/rankings"):
            response["data"].append(
                {"account": {"id": 99, "full_name": "Duplicate"}, "score": "0", "rank": 3}
            )
            if failure == "unknown":
                response["data"][1]["account"]["full_name"] = "Private unknown name"
            elif failure == "conflict":
                response["data"][0]["account"]["full_name"] = "Diogo"
            elif failure == "invalid_ignored":
                response["data"][-1]["score"] = "NaN"
            else:
                response["data"][-1]["rank"] = 1
        return response

    session.transport = invalid
    before = before_files(repo, site)
    with pytest.raises(CollectorError) as exc:
        refresh(repo, site, private, session, now=now)
    if failure == "unknown":
        assert "unknown_name=7" in str(exc.value)
        assert "2026-10" in str(exc.value)
        assert "Private unknown name" not in str(exc.value)
    assert before_files(repo, site) == before


@pytest.mark.parametrize(
    ("month", "last_month", "expected_month", "expected_year"),
    [
        ("2026-10", "2026-10", 13, 13),
        ("2026-11", "2026-10", 3, 13),
        ("2027-01", "2026-12", 3, 3),
    ],
)
def test_replacement_keeps_history_but_only_new_account_scores_after_switch(
    synthetic, monkeypatch, month, last_month, expected_month, expected_year
):
    repo, site, private = synthetic
    for number in range(10, 13):
        previous = f"2026-{number:02d}"
        if previous < month:
            repo.write_tables(previous, repo.tables("2026-09"))
    (repo.root / "collection-accounts.json").write_text(
        json.dumps(
            {
                "participants": {account_key(99): "Arthur"},
                "retired": {
                    account_key(1): {
                        "replacement": account_key(99),
                        "last_month": last_month,
                        "opening_values": {"distance": 0, "duration": 0},
                    }
                },
            }
        )
    )
    now = datetime.fromisoformat(f"{month}-04T15:00:00+00:00")
    session, _ = fake_session(private, monkeypatch, now)
    transport = session.transport

    def two_accounts(path, **kwargs):
        response = transport(path, **kwargs)
        if path.endswith("/rankings"):
            # The retired account keeps logging activity after the switch.
            response["data"][0]["score"] = "200" if month > last_month else "10"
            response["data"].append(
                {"account": {"id": 99, "full_name": "New name"}, "score": "3", "rank": 3}
            )
        return response

    session.transport = two_accounts
    before = {p: p.read_bytes() for p in (repo.root / "months").glob("*.json")}
    assert refresh(repo, site, private, session, now=now)[0]["changed"]
    tables = repo.public_tables(month)
    assert set(tables.names(Modality.HUSTLE)) == {"Arthur", "Diogo"}
    assert tables.value_for("Arthur", Modality.HUSTLE) == expected_month
    for modality in (Modality.DISTANCE, Modality.DURATION):
        assert tables.value_for("Arthur", modality, Period.YEAR) == expected_year
    assert all(p.read_bytes() == value for p, value in before.items())


def test_manual_corrections_are_preserved(synthetic, monkeypatch):
    repo, site, private = synthetic
    now = datetime(2026, 10, 28, 3, 0, tzinfo=UTC)
    session, _ = fake_session(private, monkeypatch, now)
    refresh(repo, site, private, session, now=now)
    path = repo.provisional_path("2026-10")
    doc = json.loads(path.read_text())
    doc["provenance"]["revision"] = 2
    path.write_text(json.dumps(doc))
    before = before_files(repo, site)
    with pytest.raises(CollectorError, match="correções manuais"):
        refresh(repo, site, private, session, now=now)
    assert before_files(repo, site) == before


def test_sao_paulo_date_and_year_boundaries(synthetic):
    repo, _, _ = synthetic
    before_midnight = datetime(2026, 10, 28, 2, 59, tzinfo=UTC)
    assert targets(repo, before_midnight)[0][1].isoformat() == "2026-10-26"
    assert targets(repo, datetime(2026, 1, 1, 3, tzinfo=UTC)) == []
    before_new_year = datetime(2027, 1, 1, 2, 59, tzinfo=UTC)
    new_year = datetime(2027, 1, 1, 3, tzinfo=UTC)
    assert targets(repo, before_new_year, include_today=True)[-1][0] == "2026-12"
    assert [month for month, _ in targets(repo, new_year)[-2:]] == [
        "2026-12",
        "2027-01",
    ]


def test_new_year_reuses_challenge_and_starts_a_separate_season(synthetic, monkeypatch):
    repo, site, private = synthetic
    for month in ("2026-10", "2026-11"):
        repo.write_tables(month, repo.tables("2026-09"))
    now = datetime(2027, 1, 1, 3, tzinfo=UTC)
    session, calls = fake_session(private, monkeypatch, now)
    transport = session.transport

    def january_roster_change(path, **kwargs):
        response = transport(path, **kwargs)
        if (
            path.endswith("/rankings")
            and dict(kwargs["params"])["end_date"] == "2027-01-01"
        ):
            response["data"] = response["data"][:1]
        return response

    session.transport = january_roster_change
    report = refresh(repo, site, private, session, now=now)
    assert [(item["month"], item["closed"]) for item in report] == [
        ("2026-12", True),
        ("2027-01", False),
    ]
    assert {params["start_date"] for params in calls[:7]} == {"2026-12-01", "2026-01-01"}
    assert {params["start_date"] for params in calls[7:]} == {"2027-01-01"}
    december = json.loads(repo.month_path("2026-12").read_text())
    january = json.loads(repo.provisional_path("2027-01").read_text())
    assert december["provenance"]["challenge_id"] == january["provenance"]["challenge_id"]
    assert january["provenance"]["annual_start"] == "2027-01-01"
    assert january["provenance"]["partial_day"] is True
    assert repo.public_tables("2027-01").names(Modality.HUSTLE) == ("Arthur",)
    index = json.loads((site / "index.json").read_text())
    assert index["latest_month"] == "2027-01"
    assert index["latest_completed_month"] == "2026-12"
    old_season = json.loads((site / "season/2026.json").read_text())
    assert len(old_season["months"]) == 12
    assert old_season["data_through"] == "2026-12-31"
    new_season = json.loads((site / "season/2027.json").read_text())
    assert new_season["months"] == []
    assert new_season["standings"] == []


def test_raw_archive_excludes_session_and_does_not_put_key_in_command(
    tmp_path, monkeypatch
):
    private, output = tmp_path / "private", tmp_path / "captures.gpg"
    save_private(private / "session.json", {"token": "secret-session"})
    save_private(private / "collections/run/manifest.json", {"status": "partial"})
    key = secrets.token_urlsafe(32)

    def encrypt(command, **kwargs):
        assert key not in " ".join(command)
        assert "secret-session" not in " ".join(command)
        passphrase = Path(command[command.index("--passphrase-file") + 1])
        assert passphrase.read_text(encoding="utf-8") == key
        assert passphrase.stat().st_mode & 0o777 == 0o600
        with tarfile.open(command[-1]) as archive:
            assert all(name.startswith("collections") for name in archive.getnames())
            assert not any("session.json" in name for name in archive.getnames())
        output.write_bytes(b"encrypted-fixture")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("gymrats.refresh_daily.subprocess.run", encrypt)
    seal_captures(private, output, key)
    assert output.read_bytes() == b"encrypted-fixture"


def test_missing_secret_fails_without_exposing_values(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GYMRATS_SESSION_JSON", raising=False)
    monkeypatch.delenv("GYMRATS_ARCHIVE_KEY", raising=False)
    assert main(["--private", str(tmp_path)]) == 1
    assert not (tmp_path / "session.json").exists()
    assert "Atualização não publicada" in capsys.readouterr().out


def test_expired_session_cleanup_and_safe_error(tmp_path, monkeypatch, capsys):
    secret = "never-print-this-token"
    monkeypatch.setenv(
        "GYMRATS_SESSION_JSON", json.dumps({"token": secret, "signature": "sig"})
    )

    def expired(*args, **kwargs):
        raise CollectorError("HTTP 401. Sessão expirada.")

    monkeypatch.setattr("gymrats.refresh_daily.refresh", expired)
    assert main(["--private", str(tmp_path)]) == 1
    assert not (tmp_path / "session.json").exists()
    assert secret not in capsys.readouterr().out


@pytest.mark.parametrize("unexpected_failure", [False, True])
def test_archive_failure_fails_workflow_without_suppressing_unexpected_error(
    tmp_path, monkeypatch, capsys, unexpected_failure
):
    monkeypatch.setenv(
        "GYMRATS_SESSION_JSON", json.dumps({"token": "token", "signature": "sig"})
    )
    monkeypatch.setenv("GYMRATS_ARCHIVE_KEY", "test-key")

    def run_refresh(*args, **kwargs):
        if unexpected_failure:
            raise RuntimeError("unexpected refresh failure")
        return []

    def fail_to_archive(private, output, key):
        assert not (private / "session.json").exists()
        raise OSError("archive write failed")

    monkeypatch.setattr("gymrats.refresh_daily.refresh", run_refresh)
    monkeypatch.setattr("gymrats.refresh_daily.seal_captures", fail_to_archive)
    argv = ["--private", str(tmp_path), "--archive", str(tmp_path / "captures.gpg")]
    if unexpected_failure:
        with pytest.raises(RuntimeError, match="unexpected refresh failure"):
            main(argv)
    else:
        assert main(argv) == 1
    assert "Falha ao criptografar respostas" in capsys.readouterr().out


def test_final_copy_failure_restores_all_files(synthetic, monkeypatch):
    from gymrats.refresh_daily import _write_all

    repo, site, _ = synthetic
    existing = repo.provisional_path("2026-10")
    existing.parent.mkdir(exist_ok=True)
    existing.write_bytes(b"original")
    new = repo.provisional_path("2026-11")
    index = site / "index.json"
    original = index.read_bytes()
    write, failed = Path.write_bytes, []

    def fail_once(path, content):
        if path == index and not failed:
            failed.append(True)
            raise OSError("disk full")
        return write(path, content)

    monkeypatch.setattr(Path, "write_bytes", fail_once)
    with pytest.raises(OSError, match="disk full"):
        _write_all({existing: b"updated", new: b"new", index: b"updated"})
    assert existing.read_bytes() == b"original"
    assert not new.exists()
    assert index.read_bytes() == original
