"""Prepare a local session and inspect only groups visible to that account."""

from __future__ import annotations

import argparse
import getpass
import sys
import uuid
from pathlib import Path

from ..collection.client import (
    APP_VERSION,
    CollectorError,
    redact,
    request_json,
    save_private,
)
from .refresh import load_session


def login(options, session):
    email = input("E-mail da conta GymRats autorizada: ").strip()
    if "@" not in email or any(character.isspace() for character in email):
        raise CollectorError("Informe o e-mail da conta existente.")
    data = request_json(
        "/accounts/email_confirmation",
        session=session,
        **options,
        credentials={"email": email, "locale": "pt"},
    )
    nonce = data["data"]["nonce"]
    if not isinstance(nonce, str) or not nonce:
        raise CollectorError("O GymRats não retornou uma confirmação válida.")
    code = getpass.getpass("Código recebido por e-mail: ").strip()
    if not code or len(code) > 128 or any(character.isspace() for character in code):
        raise CollectorError("Código vazio ou inválido.")
    data = request_json(
        "/accounts/sign_in",
        session=session,
        **options,
        credentials={
            "token": code,
            "nonce": nonce,
            "region_code": "BR",
            "language_locale": "pt",
        },
    )
    token = data["data"]["token"]
    if (
        not isinstance(token, str)
        or not token
        or any(character.isspace() for character in token)
    ):
        raise CollectorError("O GymRats não retornou uma sessão válida.")
    save_private(Path(".local/desafio/session.json"), {**session, "token": token})
    print("Sessão salva em .local/desafio/session.json.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timezone", default="America/Sao_Paulo")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login")
    commands.add_parser("groups")
    members = commands.add_parser("members")
    members.add_argument("challenge_id", type=int)
    args = parser.parse_args()
    options = {"version": APP_VERSION, "timezone": args.timezone}
    try:
        if args.command == "login":
            login(options, {"signature": str(uuid.uuid4())})
        else:
            session = load_session()
            if args.command == "groups":
                response = request_json("/challenges", session=session, **options)
            else:
                if args.challenge_id <= 0:
                    raise CollectorError("Informe o ID numérico do grupo já confirmado.")
                response = request_json(
                    f"/challenges/{args.challenge_id}/members",
                    session=session,
                    api_version="2",
                    **options,
                )
            output = Path(f".local/desafio/{args.command}.json")
            save_private(output, redact(response, (session["token"],)))
            print(f"Resposta privada salva em {output}.")
        return 0
    except CollectorError as exc:
        print(str(exc), file=sys.stderr)
    except (EOFError, KeyError, OSError, TypeError):
        print(
            "Não foi possível concluir a consulta. A resposta não foi exibida.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
