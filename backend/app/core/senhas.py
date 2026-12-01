"""Senhas: Argon2id (argon2-cffi, parâmetros padrão da biblioteca).

Não porta o PBKDF2 do protótipo (security.py). Regras (decisão do Hugo, 01/12/2026):
- 8 a 128 caracteres;
- check_needs_rehash no login (parâmetros mudaram → regrava o hash);
- usuário inexistente: confere contra um hash fixo de mentira, para o tempo de resposta ser igual
  ao de uma senha errada (não revela se o e-mail existe).
Nenhuma função daqui registra ou devolve a senha.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MINIMO = 8
MAXIMO = 128

_hasher = PasswordHasher()
# Hash de uma frase sem uso, só para gastar o mesmo tempo quando o usuário não existe.
_HASH_FALSO = _hasher.hash("frase-sem-uso-apenas-para-igualar-o-tempo")


class SenhaInvalida(ValueError):
    """Senha fora do tamanho aceito. A mensagem é para o usuário e não contém a senha."""


def validar(senha: str) -> None:
    if not isinstance(senha, str) or not MINIMO <= len(senha) <= MAXIMO:
        raise SenhaInvalida(f"A senha precisa ter de {MINIMO} a {MAXIMO} caracteres.")


def gerar_hash(senha: str) -> str:
    validar(senha)
    return _hasher.hash(senha)


def conferir(hash_gravado: str, senha: str) -> bool:
    try:
        return _hasher.verify(hash_gravado, senha)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def conferir_sem_usuario(senha: str) -> bool:
    """Gasta o tempo de uma verificação de verdade e devolve sempre False."""
    conferir(_HASH_FALSO, senha)
    return False


def precisa_regravar(hash_gravado: str) -> bool:
    return _hasher.check_needs_rehash(hash_gravado)
