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
Em 30/11/2026, nas projeções de leitura: retirada do adaptador `temporal_read` e extração das duas
funções puras do `lineage` (nenhuma fórmula; **aceito pelo Hugo em 30/11/2026**, revisão da análise do material).
`tests/motor/test_proveniencia.py` confere esta tabela, o disco e o `ORACLE_MANIFEST.sha256`.

## Módulos

| Arquivo portado | Origem (6b83059) | sha256 original (commit) | sha256 original (PC) | sha256 portado | Linhas alteradas |
|---|---|---|---|---|---|
| `backend/app/motor/approved_quantity.py` | `backend/app/approved_quantity.py` | `2b90a71ee6925f03f6763c6d02d626708846e66a2352b2b591b76a1f525b75cb` | `c6a336c4b1d784746d68152960ce6508b2d237051dd1a4a5f49247b8755e7880` | `2b90a71ee6925f03f6763c6d02d626708846e66a2352b2b591b76a1f525b75cb` | nenhuma |
| `backend/app/motor/analysis_context.py` | `backend/app/analysis_context.py` | `528472ac18f5bfe24494fac8986e8354e4fb7b0d77239323508e5ddfcef72bec` | `b378ea2e89a1c2fc95ac1bedd178c9edd65cd9921e78f0bd310af343d9fe183e` | `528472ac18f5bfe24494fac8986e8354e4fb7b0d77239323508e5ddfcef72bec` | nenhuma |
| `backend/app/motor/classifications.py` | `backend/app/classifications.py` | `18a253bcc47dd145204cd9470226f518e9ca02d0b4994be9002fe1d7b3c36dd8` | `67ad73123d094125a0af8ac95577484d1ce812e53df5182f8fbc3b067d98e5d3` | `18a253bcc47dd145204cd9470226f518e9ca02d0b4994be9002fe1d7b3c36dd8` | nenhuma |
| `backend/app/motor/approved_classifications.py` | `backend/app/approved_classifications.py` | `c2e0bf128fba6832045519c870c65ad01c82b2d72ec77ffba39ca43c388ff5be` | `92737a0590053225ef763bc04c7479575d6546861896e988fabef287b865cf31` | `c2e0bf128fba6832045519c870c65ad01c82b2d72ec77ffba39ca43c388ff5be` | nenhuma |
| `backend/app/motor/approved_service.py` | `backend/app/approved_service.py` | `6591835f29eff6b8e753e8943ca56545fb58a2db21325fb0749526d24076753e` | `bfdb5d7dd90af30ded37981e512d4b7c17a12357b6e9788f5aab1a67e9c2a288` | `14ff9864570b245edfc35c4eb5e88316c51605bbe9fccd2fde0a580f79c54fe8` | linhas 2-15: `standard_matrix()` lê o JSON uma vez (cache) e devolve cópia (desempenho, decisão do Hugo 04/12/2026) |
| `backend/app/motor/approved_inventory.py` | `backend/app/approved_inventory.py` | `fcc0472c8937c80def36749551d197044fda435642f1f2d89932dbb921f8509a` | `6e96adc20a9e1ef8554242c1fe9e294fda0cbd04e2e990fdff4dd0a1f4cfa0c3` | `cff8d30cb9ce31dc5e6d1517dc4766b55bba979399dc6a43f38f52194fc2e21d` | linha 45: `lead_time_days=15` → `lead_time_days` (assinatura, decisão 5) |

Detalhe da única linha alterada (`approved_inventory.py:45`, dentro da assinatura de `calculate_approved`):

```diff
-                       declared_average_price=None, lead_time_days=15, service_level=None,
+                       declared_average_price=None, lead_time_days, service_level=None,
```

Segunda alteração (`approved_service.py`, 04/12/2026, opção b da medição da tarefa I, decisão do
Hugo): `resolve_approved_service` relia o JSON da matriz V3 do disco a cada posição (MAPA §4.10
item 4). Agora o arquivo é lido uma vez por processo (`functools.lru_cache`) e `standard_matrix()`
devolve uma cópia profunda, para nenhum chamador alterar o cache. Mesmo arquivo, mesmos valores:
o Golden Master V3 e o E41 continuam iguais sem mudança.

```diff
-def standard_matrix():
-    return json.loads((Path(__file__).parent / "data/approved_service_levels_v3.json").read_text(encoding="utf-8"))
+@functools.lru_cache(maxsize=1)
+def _standard_matrix_loaded():
+    return json.loads((Path(__file__).parent / "data/approved_service_levels_v3.json").read_text(encoding="utf-8"))
+
+
+def standard_matrix():
+    return copy.deepcopy(_standard_matrix_loaded())
```

`lead_time_days` já era keyword-only (vem depois do `*`); agora não tem padrão e chamar sem ele dá
`TypeError`. Com `physical_only=True` continua aceitando `lead_time_days=None` (linha 53, intacta).
`review_period_days=None` e `selected_scenario="engine"` não mudaram. Nos demais módulos os imports
já eram relativos (`from .approved_quantity import ...`), então nenhuma linha de import mudou.

### Projeções de leitura (análise do material, 30/11/2026)

Mesma origem (`6b83059`). Conferido também contra o Laboratório de Planejamento R01 do Sander
(zip `Agro_MRO_Laboratorio_Planejamento_R01_Desenvolvedor.zip`, sha256 `399ec7e7…cf20a0`): com
CRLF trocado por LF, `approved_temporal.py` e `approved_material_sheet.py` do zip são iguais ao
commit, e o `motor/lineage.py` do zip tem as mesmas `canonical` e `hash_value` (AST igual).

| Arquivo portado | Origem (6b83059) | sha256 original (commit) | sha256 original (PC) | sha256 portado | Linhas alteradas |
|---|---|---|---|---|---|
| `backend/app/motor/approved_material_sheet.py` | `backend/app/approved_material_sheet.py` | `5e901ee1a4e8607bdc3363ace1910c1cc2f9d38b50da39ee342925402677265b` | `61b5f00c75b9bcc3b80582ce9974a4c0d089e1572cc6f7e59735e01764a4e6b3` | `5e901ee1a4e8607bdc3363ace1910c1cc2f9d38b50da39ee342925402677265b` | nenhuma |
| `backend/app/motor/approved_temporal.py` | `backend/app/approved_temporal.py` | `5ff76c025ac49f316eda555636e864c7b35d52c6d6786d64f09a912cb6b47458` | `d666ef11cfc534e7c31ffa7271becef351041697ae5242bf3efa8580ca572cea` | `45e444ebd6dc350c304bf1666cb096f1de38680f51c7157e091a69c6001a7a72` | linhas 124-134 removidas: `temporal_read` (adaptador de banco/HTTP) |
| `backend/app/motor/lineage.py` | `backend/app/lineage.py` | `eca7d286c7c1a28cb3bbb7eadf15b206377b4463c5af083b322c53e2a1cd05b0` | `fd04c634ee0c61788748f2d248649a738ee77f39445764a651b02d7ecc42f317` | `eee5110c3aef204cb63a53d05c49cd217ee051691bc3bfd3729d8ec98367d03a` | só as linhas 25-36 (`canonical`, `hash_value`), sem mudança; imports reduzidos aos que elas usam |

- **`approved_temporal.py`**: as linhas 1-123 são as do commit, byte a byte. As linhas 124-134
  (duas em branco e `temporal_read`) saíram: a função importa `fastapi` e `approved_math_api`
  (camada d, não portada) e chama o banco; o guarda `test_motor_puro.py` reprova isso. Ela só
  envolve `build_temporal`, que ficou intacta. O equivalente vai para a rota da análise do
  material (fora do motor). Conferido no porte com `git show 6b83059:backend/app/approved_temporal.py
  | head -n 123`, que dá os mesmos bytes do arquivo portado; o sha256 portado acima trava o resultado.
- **`lineage.py`**: `approved_temporal` usa só `lineage.hash_value`. O original tem 329 linhas
  de linhagem com banco (P-8); aqui entram só as duas funções puras, com a mesma AST.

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
