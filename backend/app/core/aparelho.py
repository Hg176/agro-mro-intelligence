"""Rótulo curto do aparelho a partir do User-Agent: "Chrome no Windows", "Safari no iPhone".

Usado na lista "Aparelhos conectados" da tela Minha conta (Hugo, 17/12/2026). Guarda-se só o
rótulo, nunca o User-Agent inteiro. O modelo exato do aparelho não sai daqui: o iPhone não informa
e o Chrome esconde o modelo no Android. Navegador ou sistema desconhecido fica de fora do rótulo;
os dois desconhecidos → None ("Aparelho não identificado" na tela).
"""

from __future__ import annotations

# A ordem importa: Edge, Opera e Samsung Internet também dizem "Chrome"; Chrome também diz "Safari".
_NAVEGADORES = (
    ("Edg", "Edge"),
    ("OPR/", "Opera"),
    ("SamsungBrowser", "Samsung Internet"),
    ("FxiOS", "Firefox"),
    ("Firefox/", "Firefox"),
    ("CriOS", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
# iPhone/iPad antes de "Mac OS X" (os dois dizem "like Mac OS X"); Android antes de Linux.
_SISTEMAS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("CrOS", "Chromebook"),
    ("Macintosh", "Mac"),
    ("Linux", "Linux"),
)
TAMANHO_MAXIMO_UA = 512


def descrever(user_agent: str | None) -> str | None:
    if not user_agent:
        return None
    ua = user_agent[:TAMANHO_MAXIMO_UA]
    navegador = next((nome for marca, nome in _NAVEGADORES if marca in ua), None)
    sistema = next((nome for marca, nome in _SISTEMAS if marca in ua), None)
    if navegador and sistema:
        return f"{navegador} no {sistema}"
    if navegador:
        return navegador
    if sistema:
        return f"Aparelho {sistema}"
    return None
