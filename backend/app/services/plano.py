"""O que a tela Seu plano mostra sobre os planos (CONTEXTO §16, landing, Planos*.dc.html).

Preço e limite do Intelligence moram aqui, no backend: o front só exibe. A cobrança (gateway,
assinatura, faturas) é outro passo e ainda não existe; até lá ASSINATURA_DISPONIVEL é falso e o
estado do plano só muda pela equipe (workspaces.plan_state).
"""

from __future__ import annotations

from decimal import Decimal

from app.services.importacao_carga import LIMITE_DEMONSTRACAO

# Plano pago (landing e referência das telas): R$ 100/mês, até 1.000 posições (material + local).
# O limite ainda não trava a importação: é o que o plano declara.
PRECO_INTELLIGENCE = Decimal("100.00")
LIMITE_INTELLIGENCE = 1000

# Vira verdadeiro quando o gateway de pagamento entrar (decisão do Hugo, 22/12/2026: tela agora,
# cobrança depois).
ASSINATURA_DISPONIVEL = False


def _fracao(usados: int, limite: int) -> str:
    """Fração pronta para a barra ("0" a "1"): o front não divide usado por limite."""
    return str(Decimal(usados) / Decimal(limite))


def resumo_do_plano(estado: str, posicoes: int, com_md: int) -> dict:
    """Resposta de GET /api/v1/plano. posicoes = materiais do espaço; com_md = linhas do MD.

    Na demonstração conta o MD (item + local), como no GET /me: é o que a demonstração analisa.
    """
    demonstracao = estado == "demonstracao"
    em_uso = com_md if demonstracao else posicoes
    analisados = min(com_md, LIMITE_DEMONSTRACAO)
    return {
        "estado": estado,
        "itens_em_uso": em_uso,
        "demonstracao": {"itens_limite": LIMITE_DEMONSTRACAO, "itens_analisados": analisados,
                         "fracao_uso": _fracao(analisados, LIMITE_DEMONSTRACAO)},
        "intelligence": {
            "preco_mensal": str(PRECO_INTELLIGENCE),
            "itens_limite": LIMITE_INTELLIGENCE,
            # Cabe = as posições de hoje entram no limite do plano pago.
            "cabe": posicoes <= LIMITE_INTELLIGENCE,
            "itens_livres": max(0, LIMITE_INTELLIGENCE - posicoes),
            "fracao_uso": _fracao(min(posicoes, LIMITE_INTELLIGENCE), LIMITE_INTELLIGENCE),
        },
        "posicoes_importadas": posicoes,
        "assinatura_disponivel": ASSINATURA_DISPONIVEL,
        "conclusao": _conclusao(estado, em_uso, analisados, posicoes),
    }


def _conclusao(estado: str, em_uso: int, analisados: int, posicoes: int) -> dict | None:
    """Código + valores da frase do topo; o front só escolhe o texto. Somente leitura: sem frase
    (a tela mostra o aviso vermelho no lugar)."""
    if estado == "demonstracao":
        return {"tipo": "demonstracao", "valores": {
            "itens_analisados": analisados, "limite_demonstracao": LIMITE_DEMONSTRACAO,
            "preco_mensal": str(PRECO_INTELLIGENCE), "limite_intelligence": LIMITE_INTELLIGENCE}}
    if estado == "ativo":
        return {"tipo": "intelligence_ativo" if posicoes <= LIMITE_INTELLIGENCE else "intelligence_acima_do_limite",
                "valores": {"itens_em_uso": em_uso, "itens_limite": LIMITE_INTELLIGENCE}}
    return None
