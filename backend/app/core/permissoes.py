"""Matriz de permissões: papel do membro ∩ estado do plano. Calculada SÓ no backend.

Papéis (decisão do Hugo, 01/12/2026):
- dono: todas;
- analista: todas menos gerenciar_espaco;
- leitura: nenhuma.
Plano:
- somente_leitura: todas falsas (fatura vencida: vê tudo, não altera; CONTEXTO §16.1);
- demonstracao: exportar_excel falsa (demonstração sem emissão de Excel; §20.1 item 5);
- ativo: sem corte;
- bloqueado (estorno ou contestação no cartão): todas falsas, e a API só deixa usar /me, /plano,
  /conta, /notificacoes e /suporte (app/api/deps.py).

``editar_fotos`` é proposta do Hugo: quem pode enviar foto é pergunta ABERTA ao Sander. Até a
resposta, dono e analista podem (em plano que permite escrita).
O front só lê o resultado (GET /me → permissoes) e nunca decide sozinho.
"""

from __future__ import annotations

PERMISSOES = (
    "importar",
    "simular",
    "validar",
    "exportar_excel",
    "editar_regras",
    "editar_fotos",
    "gerenciar_espaco",
)
PAPEIS = ("dono", "analista", "leitura")
ESTADOS_PLANO = ("demonstracao", "ativo", "somente_leitura", "bloqueado")

_DO_PAPEL: dict[str, frozenset[str]] = {
    "dono": frozenset(PERMISSOES),
    "analista": frozenset(PERMISSOES) - {"gerenciar_espaco"},
    "leitura": frozenset(),
}
_CORTE_DO_PLANO: dict[str, frozenset[str]] = {
    "ativo": frozenset(),
    "demonstracao": frozenset({"exportar_excel"}),
    "somente_leitura": frozenset(PERMISSOES),
    "bloqueado": frozenset(PERMISSOES),
}


def permissoes(papel: str, estado_plano: str) -> dict[str, bool]:
    """Papel ∩ plano. Papel ou estado desconhecido: tudo falso (nunca libera por engano)."""
    liberadas = _DO_PAPEL.get(papel, frozenset()) - _CORTE_DO_PLANO.get(estado_plano, frozenset(PERMISSOES))
    return {p: p in liberadas for p in PERMISSOES}
