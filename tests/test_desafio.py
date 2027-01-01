from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from gymrats.collection.client import CollectorError
from gymrats.desafio.config import Challenge, windows
from gymrats.desafio.publish import documents, write_documents
from gymrats.desafio.rankings import collect
from gymrats.desafio.refresh import read_state, refresh

FIRST = "598123761"
SECOND = "598123762"
LATE = "598123763"
SCORES = {
    "points": (8, 5, 0),
    "days": (4, 3, 0),
    "calories": (100, 110, 0),
    "distance": (12, 10, 0),
    "duration": (90, 80, 0),
}


def provider(path, **options):
    assert path == "/challenges/192017/rankings"
    metric = options["params"]["score_by"]
    ids = (
        (FIRST, SECOND)
        if options["params"]["end_date"] < "2027-02-01"
        else (FIRST, SECOND, LATE)
    )
    return {
        "status": "success",
        "data": [
            {
                "account": {
                    "id": int(identity),
                    "full_name": name,
                    "email": "private-fixture@example.test",
                },
                "score": score,
            }
            for identity, name, score in zip(
                ids, ("Ana", "Bia", "Clara"), SCORES[metric], strict=False
            )
        ],
    }


class ChallengeTest(unittest.TestCase):
    def setUp(self):
        self.challenge = Challenge(
            192017,
            "Só para teste",
            date(2027, 1, 12),
            date(2027, 2, 10),
            "America/Sao_Paulo",
            {FIRST: False, SECOND: False, LATE: False},
        )
        self.initial = {"months": {}, "updated_at": ""}
        self.windows_seen = []

    def capture(self, challenge, window):
        self.windows_seen.append(window)
        return collect(challenge, window, {}, request=provider)

    def run_on(self, day, state=None, *, include_today=False):
        now = datetime.fromisoformat(f"{day}T14:00:00+00:00")
        return refresh(
            self.challenge,
            state or self.initial,
            now,
            include_today=include_today,
            capture=self.capture,
        )

    def test_month_end_and_first_partial_day(self):
        state = self.run_on("2027-02-01")
        jan, feb = self.windows_seen
        assert (jan.start, jan.end) == (date(2027, 1, 12), date(2027, 1, 31))
        assert jan.closed
        assert feb.partial_day
        assert feb.annual_start == jan.start
        public = documents(self.challenge, state)
        assert public["season/2027.json"]["months"] == ["2027-01"]
        month = public["months/2027-01.json"]
        assert [row["total"] for row in month["standings"]] == [4, 5]
        assert not month["standings"][0]["values"]["calories"]["bonus_applied"]
        assert public["months/2027-02.json"]["excluded"][0]["name"] == "Clara"
        serialized = json.dumps(public, ensure_ascii=False)
        for private in (FIRST, SECOND, LATE, "192017", "private-fixture@example.test"):
            assert private not in serialized

    def test_bonus_is_configurable_and_changes_monthly_positions(self):
        state = self.run_on("2027-02-01")
        configured = replace(
            self.challenge, participants={**self.challenge.participants, FIRST: True}
        )
        row = documents(configured, state)["months/2027-01.json"]["standings"][0]
        assert row["positions"]["calories"] == 1
        assert row["values"]["calories"]["adjusted"] == 120

    def test_final_close_catches_up_and_is_idempotent(self):
        state = self.run_on("2027-02-13")
        season = documents(self.challenge, state)["season/2027.json"]
        assert season["months"] == ["2027-01", "2027-02"]
        assert season["data_through"] == "2027-02-10"
        self.windows_seen.clear()
        assert self.run_on("2027-03-01", state) is state
        assert self.windows_seen == []

    def test_daily_cutoff_does_not_replace_newer_manual_capture(self):
        manual = self.run_on("2027-02-02", include_today=True)
        self.windows_seen.clear()
        assert self.run_on("2027-02-02", manual) is manual
        assert self.windows_seen == []
        automated = self.run_on("2027-02-03", manual)
        assert not automated["months"]["2027-02"]["partial_day"]
        assert automated["months"]["2027-02"]["end"] == "2027-02-02"

    def test_first_day_midmonth_and_year_rollover(self):
        club = replace(self.challenge, start=date(2026, 12, 12), end=None)
        (first,) = windows(club, date(2026, 12, 12), False)
        dec, jan = windows(club, date(2027, 1, 1), False)
        assert first.partial_day
        assert dec.closed
        assert jan.annual_start == date(2027, 1, 1)

    def test_late_join_and_profile_rename_keep_account_identity(self):
        def late_capture(challenge, window):
            snapshot = self.capture(challenge, window)
            if window.month == "2027-02":
                snapshot["names"][FIRST] = "Ana Novo"
                snapshot["tables"]["hustle"]["month"][LATE] = 1
            return snapshot

        state = refresh(
            self.challenge,
            self.initial,
            datetime(2027, 2, 11, 12, tzinfo=UTC),
            capture=late_capture,
        )
        season = documents(self.challenge, state)["season/2027.json"]
        rows = {row["name"]: row for row in season["standings"]}
        assert rows["Ana Novo"]["by_month"] == {"2027-01": 1, "2027-02": 1}
        assert rows["Clara"]["by_month"]["2027-01"] == 3
        assert rows["Clara"]["imputed_months"] == ["2027-01"]

    def test_real_tie_shared_and_public_tiebreak_contains_names_only(self):
        state = self.run_on("2027-02-01")
        tables = state["months"]["2027-01"]["tables"]
        for periods in tables.values():
            for rows in periods.values():
                rows[SECOND] = rows[FIRST]
        month = documents(self.challenge, state)["months/2027-01.json"]
        assert [row["position"] for row in month["standings"]] == [1, 1]
        assert set(month["unresolved_ties"][0]) == {"Ana", "Bia"}

    def test_missing_ranking_rejects_the_batch(self):
        def incomplete(*args, **kwargs):
            payload = provider(*args, **kwargs)
            if kwargs["params"]["score_by"] == "duration":
                payload["data"].pop()
            return payload

        def failing_capture(challenge, window):
            request = incomplete if window.month == "2027-02" else provider
            return collect(challenge, window, {}, request=request)

        with pytest.raises(CollectorError, match="divergem"):
            refresh(
                self.challenge,
                self.initial,
                datetime(2027, 2, 1, 12, tzinfo=UTC),
                capture=failing_capture,
            )
        assert self.initial["months"] == {}

    def test_unknown_account_and_wrong_challenge_are_rejected(self):
        challenge = replace(self.challenge, participants={FIRST: False})
        with pytest.raises(CollectorError, match="cadastro aprovado"):
            self.capture(challenge, next(windows(challenge, date(2027, 1, 15), False)))
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            state_path.write_text('{"scope": {"challenge_id": 6}}')
            with pytest.raises(CollectorError, match="outro desafio"):
                read_state(state_path, challenge)

    def test_output_removes_old_generated_months(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_documents(root, documents(self.challenge, self.run_on("2027-02-02")))
            write_documents(root, documents(self.challenge, self.run_on("2027-01-15")))
            assert not (root / "months/2027-02.json").exists()
            assert (root / "months/2027-01.json").is_file()
