# Sistema Multi-Agente de Seleção de Imóveis para Alugar

Este projeto é um time de agentes que encontra, filtra e valida imóveis para aluguel. A sessão principal do Claude atua como **Orquestrador**; os demais papéis são subagentes definidos em `.claude/agents/`.

A diretiva mestre e as regras de limites/segurança abaixo são carregadas automaticamente para todos os agentes (preservação de contexto). Em caso de conflito, **`LIMITES_E_SEGURANCA.md` prevalece**.

@INSTRUÇÃO.MD
@LIMITES_E_SEGURANCA.md

---

## Como o time está montado

| # | Papel | Onde vive | Ferramentas principais |
|---|-------|-----------|------------------------|
| 1 | Triagem e Entrevistas | subagente `triagem` | Read, Write (log) |
| 1b | Mapeador de Imobiliárias (antes do Caçador) | subagente `mapeador-imobiliarias` | Google Maps (Browser Act), WebSearch, WebFetch |
| 2 | Caçador (Web Explorer) | subagente `cacador` | Browser Act, WebSearch, WebFetch |
| 3 | Logístico (Google Maps) | subagente `logistico` | Browser Act |
| 4 | Analista de Risco | subagente `analista-risco` | Browser Act, WebSearch, WebFetch |
| 5 | Orquestrador / Consolidador | sessão principal (comando `/buscar-imovel`) | Agent, AskUserQuestion |
| 6a | Relator PDF | subagente `relator-pdf` | Bash (`scripts/gerar_pdf.py`) |
| 6b | Secretário (Postmark) | subagente `secretario` | Bash (`scripts/enviar_email.py`, API do Postmark; envia o PDF anexo; token no cofre, lido só pelo script) |
| 7 | Curadoria (3 agentes, em segundo plano) | `curador-analista`, `curador-aplicador`, `curador-revisor` | Read/Edit restritos |
| 8 | Testador (offline, valida mudanças e comportamento) | subagente `testador` + `testes/` | Read, Bash (scripts de teste), sem web e sem e-mail |

Para iniciar: `/buscar-imovel <descrição livre do que o usuário procura>`.

## Pastas

- `logs/<run_id>/` - um log por agente por execução (sem dados pessoais).
- `relatorios/<run_id>/` - `dados.json` e o PDF final.
- `curadoria/` - relatórios de curadoria, backups, `CHANGELOG.md`, `pendentes.md`, `integridade.sha256`.
- `scripts/gerar_pdf.py` - gerador do PDF.
- `scripts/enviar_email.py` - envio pela API do Postmark (único que lê o cofre `~/Cofre Postmark API/Cofre.txt`; `--dry-run` para testes).
- `memoria/` - memória de imóveis já vistos (`imoveis_vistos.json`), mantida só por `scripts/memoria_imoveis.py`, para não repetir resultados entre buscas.

## Regras do Orquestrador (sessão principal)

- Subagentes não conversam com o usuário nem acionam outros subagentes. Quem pergunta, apresenta a tabela e coleta aprovação é **sempre o Orquestrador**.
- Contrato entre agentes: JSON (formatos em cada arquivo de agente). Repasse a saída de um agente como entrada do próximo sem reinterpretar os dados, respeitando a minimização de dados pessoais de `LIMITES_E_SEGURANCA.md`.
- Todo agente recebe `run_id` e o caminho exato do seu arquivo de log.
- **Nunca** dispare o Secretário antes de o usuário aprovar, na conversa, os imóveis do relatório e o e-mail de destino, exceto sob a autorização permanente de envio automático registrada em `LIMITES_E_SEGURANCA.md` (seção E-mail), que dispensa a pergunta.
- Honestidade nos dados: o que não foi possível confirmar aparece como "não confirmado", nunca inventado.
- Ao final da execução (com ou sem e-mail enviado), rode a suíte offline e dispare a curadoria completa em segundo plano **só se houver gatilho** (agente com falha, limite atingido ou bloqueio novo, incidente de segurança, falha na suíte ou pedido do usuário); execução limpa dispensa a curadoria.
- **Antes de uma execução real, valide as mudanças:** depois de qualquer alteração (pedida pelo usuário ou da curadoria) em agentes, comando, scripts ou limites, rode `python testes/rodar_testes.py` (offline, segundos); para mudanças maiores, acione o `testador` (modo `mudanca` ou `proposta`) e encaminhe os ajustes sugeridos ao `curador-analista` e ao `curador-aplicador`. O testador nunca altera arquivos reais e nunca envia e-mail.
- **Integridade:** a cada alteração aprovada nos arquivos monitorados (decisão do usuário, 2026-11-05), regenere `curadoria/integridade.sha256` (mesma lista e formato), com backup do anterior em `curadoria/backups/`, rode a suíte e registre no `curadoria/CHANGELOG.md`.
