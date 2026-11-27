"""Comandos administrativos.

    python -m app.cli criar-usuaria email@exemplo.com
    python -m app.cli trocar-senha  email@exemplo.com
    python -m app.cli inicializar   (cria a usuária a partir de INITIAL_USER_EMAIL/INITIAL_USER_PASSWORD,
                                     apenas se ainda não houver nenhuma; usado no deploy)

Não há cadastro pela interface: a plataforma tem uma única usuária, criada por aqui.
"""
import getpass
import os
import sys

from sqlalchemy import func, select

from .db import session_factory
from .models import User, UserSession
from .security import hash_password


def _ask_password() -> str:
    pw = os.environ.get("NOVA_SENHA") or getpass.getpass("Nova senha (mín. 12 caracteres): ")
    if not os.environ.get("NOVA_SENHA") and pw != getpass.getpass("Repita a senha: "):
        sys.exit("As senhas não conferem.")
    return pw


def bootstrap() -> None:
    email = os.environ.get("INITIAL_USER_EMAIL", "").strip().lower()
    pw = os.environ.get("INITIAL_USER_PASSWORD", "")
    with session_factory()() as db:
        if db.scalar(select(func.count()).select_from(User)):
            if pw:
                print("AVISO: já existe usuária; remova INITIAL_USER_PASSWORD das variáveis de ambiente.")
            return
        if not email or not pw:
            print("Nenhuma usuária cadastrada. Defina INITIAL_USER_EMAIL e INITIAL_USER_PASSWORD.")
            return
        try:
            # Senha provisória: a troca é exigida no primeiro acesso
            db.add(User(email=email, password_hash=hash_password(pw), must_change_password=True))
        except ValueError as e:
            sys.exit(str(e))
        db.commit()
        print("Usuária criada. Agora remova INITIAL_USER_PASSWORD das variáveis de ambiente.")


def main(argv: list[str]) -> None:
    if argv == ["inicializar"]:
        return bootstrap()
    if len(argv) != 2 or argv[0] not in ("criar-usuaria", "trocar-senha"):
        sys.exit(__doc__)
    cmd, email = argv[0], argv[1].strip().lower()
    with session_factory()() as db:
        user = db.scalar(select(User).where(func.lower(User.email) == email))
        if cmd == "criar-usuaria":
            if db.scalar(select(func.count()).select_from(User)):
                sys.exit("Já existe uma usuária cadastrada. Use 'trocar-senha'.")
            try:
                db.add(User(email=email, password_hash=hash_password(_ask_password())))
            except ValueError as e:
                sys.exit(str(e))
        else:
            if not user:
                sys.exit("Usuária não encontrada.")
            try:
                user.password_hash = hash_password(_ask_password())
            except ValueError as e:
                sys.exit(str(e))
            # encerra todas as sessões abertas
            db.query(UserSession).filter(UserSession.user_id == user.id).delete()
        db.commit()
    print("Pronto.")


if __name__ == "__main__":
    main(sys.argv[1:])
