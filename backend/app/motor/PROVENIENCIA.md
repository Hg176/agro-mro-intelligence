# Proveniência do motor V3 portado

Origem: protótipo do Sander, pasta `../Ambiente de Teste/prototipo-sander`, branch
`codex/agro-mro-ate-p7-e64-2026-11-16`, **commit `6b83059`** (conferidos com `git -C` antes da cópia).

- **sha256 original (commit)**: bytes de `git show 6b83059:<origem>`. No git do protótipo os
  arquivos estão com LF.
- **sha256 original (PC)**: bytes do arquivo no disco do PC (checkout com `core.autocrlf=true`,
  portanto CRLF). Conteúdo igual ao do commit, tirando o CR.
- **sha256 portado**: bytes do arquivo neste repositório.
  - `.py`: copiado de `git show 6b83059:...` (LF; o `.gitattributes` exige LF em `*.py`).
  - dados e oráculos: copiados com `cp` do PC, byte a byte (CRLF), sem normalização
    (`.gitattributes`: `-text`). O `p3_controlled_e41.sha256` do Sander só confere com os bytes CRLF.

Mudanças permitidas (decisão do Hugo, 18/11/2026): imports relativos dentro de `app.motor`,
caminho do JSON da matriz e a assinatura de `calculate_approved` (decisão 5). Nenhuma outra.
`tests/motor/test_proveniencia.py` confere esta tabela, o disco e o `ORACLE_MANIFEST.sha256`.

## Módulos

| Arquivo portado | Origem (6b83059) | sha256 original (commit) | sha256 original (PC) | sha256 portado | Linhas alteradas |
|---|---|---|---|---|---|
| `backend/app/motor/approved_quantity.py` | `backend/app/approved_quantity.py` | `2b90a71ee6925f03f6763c6d02d626708846e66a2352b2b591b76a1f525b75cb` | `c6a336c4b1d784746d68152960ce6508b2d237051dd1a4a5f49247b8755e7880` | `2b90a71ee6925f03f6763c6d02d626708846e66a2352b2b591b76a1f525b75cb` | nenhuma |
| `backend/app/motor/analysis_context.py` | `backend/app/analysis_context.py` | `528472ac18f5bfe24494fac8986e8354e4fb7b0d77239323508e5ddfcef72bec` | `b378ea2e89a1c2fc95ac1bedd178c9edd65cd9921e78f0bd310af343d9fe183e` | `528472ac18f5bfe24494fac8986e8354e4fb7b0d77239323508e5ddfcef72bec` | nenhuma |
