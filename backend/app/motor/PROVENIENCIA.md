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
| `backend/app/motor/classifications.py` | `backend/app/classifications.py` | `18a253bcc47dd145204cd9470226f518e9ca02d0b4994be9002fe1d7b3c36dd8` | `67ad73123d094125a0af8ac95577484d1ce812e53df5182f8fbc3b067d98e5d3` | `18a253bcc47dd145204cd9470226f518e9ca02d0b4994be9002fe1d7b3c36dd8` | nenhuma |
| `backend/app/motor/approved_classifications.py` | `backend/app/approved_classifications.py` | `c2e0bf128fba6832045519c870c65ad01c82b2d72ec77ffba39ca43c388ff5be` | `92737a0590053225ef763bc04c7479575d6546861896e988fabef287b865cf31` | `c2e0bf128fba6832045519c870c65ad01c82b2d72ec77ffba39ca43c388ff5be` | nenhuma |
| `backend/app/motor/approved_service.py` | `backend/app/approved_service.py` | `6591835f29eff6b8e753e8943ca56545fb58a2db21325fb0749526d24076753e` | `bfdb5d7dd90af30ded37981e512d4b7c17a12357b6e9788f5aab1a67e9c2a288` | `6591835f29eff6b8e753e8943ca56545fb58a2db21325fb0749526d24076753e` | nenhuma |
| `backend/app/motor/approved_inventory.py` | `backend/app/approved_inventory.py` | `fcc0472c8937c80def36749551d197044fda435642f1f2d89932dbb921f8509a` | `6e96adc20a9e1ef8554242c1fe9e294fda0cbd04e2e990fdff4dd0a1f4cfa0c3` | `cff8d30cb9ce31dc5e6d1517dc4766b55bba979399dc6a43f38f52194fc2e21d` | linha 45: `lead_time_days=15` → `lead_time_days` (assinatura, decisão 5) |

Detalhe da única linha alterada (`approved_inventory.py:45`, dentro da assinatura de `calculate_approved`):

```diff
-                       declared_average_price=None, lead_time_days=15, service_level=None,
+                       declared_average_price=None, lead_time_days, service_level=None,
```

`lead_time_days` já era keyword-only (vem depois do `*`); agora não tem padrão e chamar sem ele dá
`TypeError`. Com `physical_only=True` continua aceitando `lead_time_days=None` (linha 53, intacta).
`review_period_days=None` e `selected_scenario="engine"` não mudaram. Nos demais módulos os imports
já eram relativos (`from .approved_quantity import ...`), então nenhuma linha de import mudou.

## Dados do motor

| Arquivo portado | Origem (6b83059) | sha256 original (commit) | sha256 original (PC) | sha256 portado | Linhas alteradas |
|---|---|---|---|---|---|
| `backend/app/motor/data/approved_service_levels_v3.json` | `backend/app/data/approved_service_levels_v3.json` | `dc660be387c94c6e26d8425ccf38c21afc9f77c0d553840034a497ca61816310` | `288c54514b50fd0b58cfb0d88e8a898f7365a70d38245e05f6f98e6869727828` | `288c54514b50fd0b58cfb0d88e8a898f7365a70d38245e05f6f98e6869727828` | nenhuma (cópia `cp` dos bytes do PC) |

O caminho do JSON em `approved_service.py` (`Path(__file__).parent / "data/approved_service_levels_v3.json"`)
não precisou mudar: `app/motor/data/` repete a posição relativa de `app/data/` no protótipo.

## Oráculos (backend/tests/fixtures)

| Arquivo portado | Origem (6b83059) | sha256 original (commit) | sha256 original (PC) | sha256 portado | Linhas alteradas |
|---|---|---|---|---|---|
| `backend/tests/fixtures/p3_controlled_e41.json` | `backend/tests/fixtures/p3_controlled_e41.json` | `95383c4ef77d53466f6bcc93b6a5bade79a15db97e146f250e7348816a6c6bd7` | `b6bbc00fa16222c6e5e9f522a489177919fc7c5e9f2589dee94d4fb007b88fb8` | `b6bbc00fa16222c6e5e9f522a489177919fc7c5e9f2589dee94d4fb007b88fb8` | nenhuma (cópia `cp` dos bytes do PC) |
| `backend/tests/fixtures/p3_controlled_e41.sha256` | `backend/tests/fixtures/p3_controlled_e41.sha256` | `7ce6b007626fd1794672dff1dcc5c26f65abab5184996819e06e6616dc5f545b` | `3f97899d99fc0ca2bf86c88333781f1929c630dce768a50c39ff37bb97880aa4` | `3f97899d99fc0ca2bf86c88333781f1929c630dce768a50c39ff37bb97880aa4` | nenhuma (cópia `cp` dos bytes do PC) |

O hash dentro de `p3_controlled_e41.sha256` (`b6bbc00f...`) confere com os bytes CRLF do PC, não
com o blob LF do git do protótipo (`95383c4e...`).

## Oráculo gerado (Golden Master V3)

| Arquivo | Origem | sha256 |
|---|---|---|
| `backend/tests/fixtures/golden_master_v3.json` | gerado por `tools/golden_v3/gerar.py` | `16b52b412781986827851b37be11d0e8e3861ceb0ccc0b26ab3d066ab8f4d539` |

Gerado uma vez, rodando `tools/golden_v3/casos.py` no código ORIGINAL do protótipo (6b83059), num
processo isolado. O próprio JSON registra o commit e o sha256 de cada módulo executado. Só pode ser
regerado a partir do protótipo, nunca do código portado (veja `tools/golden_v3/README.md`).
