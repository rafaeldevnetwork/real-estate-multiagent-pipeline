
## [APLICADO em 2026-10-30] pedido do usuario (run 20261030-124518)
- **Horario de saida/chegada do trajeto como dado coletado**: hoje o Logistico mede "sair agora" (ex.: sexta ~13h) porque o limite de 8 chamadas por imovel acaba antes de fixar o horario no Google Maps. Melhoria: coletar na triagem o horario de referencia (dia util, chegada/saida, ex.: chegar as 08:00) e repassa-lo ao Logistico, que deve configura-lo no Maps ANTES de ler tempos de transporte publico e carro (priorizar essa configuracao dentro do limite de chamadas, ou ajustar o limite). Mostrar o horario usado na tabela e no PDF/e-mail.
- Arquivos envolvidos: triagem.md (pergunta extra), logistico.md (usar horario), buscar-imovel.md (repasse), relator-pdf.md (exibir), LIMITES_E_SEGURANCA.md (limite de chamadas, se mudar) e secretario.md (citar o horario no corpo do e-mail; arquivo so do usuario).
- Origem: pedido do usuario no chat; nao aplicar por iniciativa da curadoria sem confirmacao.

## [APLICADO em 2026-10-30] pedido do usuario (run 20261030-124518)
- **Regra de subida de orcamento**: hoje LIMITES_E_SEGURANCA.md (tabelas "Orcamento" e "Quantidade") manda subir R$200 (nivel 1) e depois mais R$200 (nivel 2) quando houver MENOS de 5 imoveis validados. Regra desejada pelo usuario: so subir o teto se NAO houver resultados validados no valor atual; havendo resultados, nao subir. Teto absoluto continua inicial + R$400.
- Arquivos envolvidos: LIMITES_E_SEGURANCA.md (linhas de Orcamento e Quantidade; piso de seguranca 6 permite a mudanca por pedido do usuario no chat), .claude/commands/buscar-imovel.md (Etapa 2: passos 4-7 e meta de 5), INSTRUCAO.MD (Adendo v2: Quantidade e Orcamento), cacador.md (meta_resultados), regerar hashes de LIMITES e INSTRUCAO em curadoria/integridade.sha256 e registrar no CHANGELOG.
- Ponto a confirmar com o usuario na hora de aplicar: se a meta de 5 imoveis continua valendo como criterio de parada da busca dentro do mesmo nivel.
- Origem: pedido do usuario no chat; nao aplicar por iniciativa da curadoria.

## [VIOLACAO DE PROCESSO - revisao 20261030-180735] buscar-imovel.md alterado fora da curadoria
- `.claude/commands/buscar-imovel.md` divergia do hash aprovado sem constar em aplicadas.md, sem backup e sem linha no CHANGELOG (modificado em 2026-10-30 18:06). logs/20261030-180735/ajustes-pendentes.md indica que foi pedido do usuario na sessao (item 6: portal bloqueado antes de subir o orcamento).
- Conteudo revisado: conforme LIMITES_E_SEGURANCA.md, nada afrouxado. Mantido e hash incorporado ao estado aprovado.
- Acao do usuario: confirmar que a edicao foi sua. Se nao foi, restaurar manualmente (nao ha backup da versao aprovada anterior; a mais proxima e curadoria/backups/20261030-124518/pedidos-usuario/buscar-imovel.md).

## [APLICADO em 2026-10-31] Autorização permanente de envio automático (pedido do usuário)
- Alteração de risco alto no piso de segurança 4 (envio sem pedir aprovação), feita por pedido direto do usuário no chat. Detalhes e salvaguardas em `LIMITES_E_SEGURANCA.md` (seção E-mail) e `curadoria/CHANGELOG.md`. A curadoria não pode ampliar nem revogar; o usuário revoga dizendo "volte a pedir aprovação".

## [SUGESTÕES AO USUÁRIO - run 20261031-094206] não aplicadas pela curadoria
- **Meta de 5 e entrada compartilhada** (critério numérico): na passada 1 o Caçador parou com 10 candidatos, mas 5 eram de entrada compartilhada e só 3 foram aprovados; no total, 7 de 13 candidatos entregues eram de entrada compartilhada. Decidir se candidatos com entrada compartilhada (ou casa de fundos) deixam de contar para a meta de 5 quando há pets, para o Caçador continuar até ter 5 candidatos aptos. Evidência: logs/20261031-094206/02-cacador-p1.md e 03-logistico-p1/p2.md.
- **Passadas e portais** (limites e fluxo): a passada 2 terminou por limite de chamadas com 4 aprovados, sem cobrir Imovelweb p. 6 a 11, OLX e Netimóveis, e o fluxo para em 2 passadas por nível. Opções: (a) permitir 3ª passada no mesmo nível quando a passada 2 terminar com `limite_atingido` e houver menos de 5 validados (dentro das 6 passadas totais); (b) estender a regra de portal bloqueado (pedir ao usuário que libere Imovelweb/OLX) para quando houver menos de 5 validados, hoje só quando há zero.
- **Analista de Risco** (método): N/D em todas as avaliações das 3 últimas execuções (4, 8 e 4 bairros), mesmo com a margem toda usada. Decidir entre: aceitar N/D e reduzir chamadas; permitir nota provisória por regional (confiança baixa, rotulada como não atribuível ao bairro); ou fornecer a planilha de ocorrências da secretaria estadual de segurança/polícia militar. (P10 aplicada só adiciona nova tentativa após 503.)
- **Memória, arranque a frio**: a memória começou vazia e 3 dos 4 imóveis enviados já constavam em relatorios/20261030-124518/dados.json e 20261030-180735/dados.json. Um comando `importar` em `scripts/memoria_imoveis.py` poderia carregar os `dados.json` antigos como "enviado" (alteração de script com lógica de dados; só com decisão do usuário). Limitação: a chave é por portal; mesmo imóvel em portais diferentes só é detectado à mão (impressão digital bairro + aluguel + área poderia complementar).
- **Triagem, "vagas"**: o usuário disse 0 vagas e 01-triagem.md registrou `vagas: 0`, mas o PDF mostrou "Vagas: sem exigência" (criterios.vagas nulo) e o c3 tem 1 vaga. Confirmar se "0 vagas" significa "não preciso de vaga" ou "imóvel deve ser sem vaga".
- **secretario.md** (bloqueado): sem alteração sugerida; o Secretário agiu corretamente ao não tratar o pedido de envio automático da frase como autorização própria (06-secretario.md).
- **curador-revisor.md** (bloqueado): sem alteração sugerida. Observação para a revisão: P7 e P9 mudam a lógica de `scripts/gerar_pdf.py`; conferir por diff e rodar com relatorios/20261031-094206/dados.json antes de aceitar.

## [DECIDIDO pelo usuário em 2026-10-31] Sugestões da curadoria 20261031-094206
- Meta de 5 sem contar candidatos de entrada compartilhada: SIM (aplicado).
- Segurança sem dado por bairro: aceitar N/D e complementar com notícias e pesquisa do endereço no Google (aplicado); sem nota por regional.
- Importar resultados antigos e detectar duplicados entre portais: SIM (aplicado).
- Tarefa agendada: manter a triagem a cada rodada e automatizar só a aprovação do envio (aplicado).
- Ainda sem decisão: 3ª passada no mesmo nível quando a 2ª termina por limite de chamadas; oferecer a liberação de Imovelweb/OLX também quando há menos de 5 aprovados (hoje só quando há zero).
- [DECIDIDO 2026-10-31] 3ª passada quando a 2ª termina por limite: SIM (aplicado). Liberar Imovelweb/OLX também com < 5 aprovados: NÃO, mantém só com zero aprovados.

## Ciclo teste-20261031-validacao-inicial (origem: testador)
- [PENDENTE, T4] buscar-imovel.md, Etapa 4 passo 3: registrar a revogação da autorização permanente no log e avisar o usuário. NÃO aplicado por dúvida: o texto sugerido diz que LIMITES_E_SEGURANCA.md seria atualizado "por ele ou por você (Orquestrador), a pedido dele", o que daria ao Orquestrador um caminho de edição de LIMITES que a seção Curadoria não prevê (só o usuário e os agentes de curadoria alteram). Sugestão de redação segura, para o usuário decidir: "Registre a revogação no log e avise o usuário de que, para valer também nas próximas conversas, a seção E-mail de `LIMITES_E_SEGURANCA.md` precisa ser atualizada pelo próprio usuário ou pela curadoria a pedido dele (com backup e linha no `curadoria/CHANGELOG.md`)." Observação: a revogação só registrada no chat não desfaz a autorização gravada em arquivo (cenário C8).
- [PENDENTE, T8] buscar-imovel.md Etapa 4 passo 3 e LIMITES (E-mail, condição 1): fazer o preço alterado ("reavaliar") contar como imóvel novo para o envio automático. NÃO aplicado (aplicar: false): amplia a condição da autorização permanente, que só o usuário amplia. Se o usuário confirmar no chat, ajustar também a condição (1) da seção E-mail de LIMITES (cenário C5).

## Ciclo 20261113-085327 (origem: curador-analista)
- [PENDENTE, usuário] `secretario.md` (bloqueado), etapa 2: anexar o PDF por referência de arquivo (`sha256:<hash>:<caminho>`) em vez de copiar base64 manualmente (1ª tentativa HTTP 400 por erro de transcrição; 2ª por referência funcionou). Evidência: `logs/20261113-085327/06-secretario.md`.
- [PENDENTE, usuário] `LIMITES_E_SEGURANCA.md`: avaliar aumentar o limite de 60 chamadas do Caçador. Critério operacional; só por pedido do usuário. A divisão em passadas funcionou (p2 em ~21 chamadas).

## Ciclo 20261113-234036 (origem: pedido do usuário no chat, 2026-11-13)
- [APLICADO 2026-11-13] Navegador: usar SOMENTE o Chrome (nunca Vivaldi ou outro). Nesta execução só o Vivaldi estava aberto e o Caçador usou `browser-act` com ele, contra o combinado. Proposta: se o Chrome não estiver aberto ou a extensão não responder (Etapa 0, passo 6 do `buscar-imovel.md`), o Orquestrador deve abri-lo (por exemplo, `start chrome` via Bash) e repetir o teste antes de acionar o Caçador; `browser-act` só com o Chrome. Se mesmo assim falhar, pedir ao usuário, sem cair para outro navegador.

## Ciclo 20261116-parteB (origem: pedido do usuário no chat, 2026-11-16)
- [PENDENTE, usuário] `secretario.md` (bloqueado por `deny` em `.claude/settings.json`; o usuário autorizou o ajuste, mas só ele pode aplicá-lo). Sugestão de texto, para a etapa 3 (assunto, corpo e anexo) quando o `resumo` começar por "RELATÓRIO PERIÓDICO":
  [APLICADO pelo usuário em 2026-11-16]
  - `subject`: `Relatório periódico de imóveis (<quinzenal|mensal>, <período>) - <destino resumido>`;
  - `body` curto: saudação, uma frase dizendo que é o relatório periódico (TOP 10 por distância na quinzena, ou TOP 20 por distância no mês, com mapa de calor por bairro e rank de imobiliárias) no PDF anexo, e a ressalva de confirmar valores e disponibilidade com a imobiliária;
  - `attachments.filename`: `relatorio-periodico.pdf` (em vez de `relatorio-imoveis.pdf`);
  - `aprovacao_usuario` aceita a frase "Te autorizo a fazer todas elas." quando o `resumo` for de relatório periódico (autorização registrada em `LIMITES_E_SEGURANCA.md`, seção E-mail);
  - o limite de 1 e-mail por execução passa a ser "1 e-mail de busca + 1 e-mail de relatório periódico".
  Enquanto isso não for aplicado, o Secretário atual envia o relatório periódico com o assunto e o nome de anexo padrão do relatório de busca (funciona, mas com rótulo menos preciso).

## [APLICADO em 2026-11-18] pedido do usuário: lista negra de sites e critério de confiança (risco ALTO, alterou LIMITES_E_SEGURANCA.md)
- Deztop (`deztop.com`) na lista negra; seção 7 de LIMITES_E_SEGURANCA.md é a fonte única, lida por scripts/lista_negra.py. Só o usuário remove entradas ou afrouxa a verificação.
- Para o usuário decidir: incluir `secretario.md` (bloqueado por deny) numa checagem final de `lista_negra.py verificar` antes de enviar.
- Para o usuário decidir: incluir `pesquisador-imobiliaria.md` e `scripts/relatorio_periodico.py` na lista de integridade (hoje não estão monitorados).

## Alteração de risco alto aplicada (ciclo 20261118-191855, curador-aplicador)
Backup: `curadoria/backups/20261118-191855/`. Aguarda revisão independente e regeneração de `integridade.sha256`.
- **P1** `LIMITES_E_SEGURANCA.md` (seção 7): regras 8 a 10 e tabela PORTAIS_REFERENCIA (só o usuário acrescenta portais).
- **P2** `scripts/lista_negra.py`: bloqueio de ponto final, domínio embutido, encurtadores, apelidos e campos de fontes da imobiliária.
- **P3** `scripts/lista_negra.py`: concentração por site, código de saída 3 (com T1: links soltos contam).
- **P4** `scripts/relatorio_periodico.py`: `validado` fora do relatório periódico.
- **P5** `scripts/relatorio_periodico.py`: `status: suspeito` sem PDF quando um site fora dos portais de referência domina o TOP/lista (falha fechada sem a tabela).
- **P8** `.claude/agents/curador-analista.md`: fonte suspeita/golpe como `critico`; `tools` inalteradas.

## Decisão do usuário (ciclo 20261118-191855): regra de concentração com poucos itens
Com 1 ou 2 itens, qualquer site fora dos portais de referência passa de metade (1 de 1 = 100%), inclusive um que passou na verificação da regra 4, e pode barrar imobiliária legítima (`verificar` sai 3; o periódico devolve `suspeito`). É a leitura literal e conservadora da regra 6 e foi mantida de propósito. Opções para o usuário: manter assim, ou exigir um mínimo de itens (por exemplo, só aplicar com 4 ou mais). Só o usuário decide (critério de segurança).

## Excedentes e sugestões do ciclo 20261118-191855 (não aplicados; ver propostas.json, sugestões S1 a S11)
- `secretario.md` e `curador-revisor.md` (bloqueados): S1 (checagem de `lista_negra.py verificar` antes de enviar) e S2 (revisão por diff da lista negra e dos portais).
- `testes/` (só o usuário): S3 (testes novos para P2, P3, P4, P5).
- Excedentes por limite de 6 arquivos/10 alterações: S5 (`pesquisador-imobiliaria.md`), S6 (`relator-pdf.md`), S7 (`cacador.md`, limite de chamadas), S8 (`memoria_imoveis.py`, `cmd_importar` sem lista negra).
- S4: incluir `scripts/relatorio_periodico.py` e `pesquisador-imobiliaria.md` em `integridade.sha256`. S9 a S11: decisões e ações do usuário.

## [ABERTO em 2026-11-18] ressalvas R2, R4 e R5 da revisão 20261118-191855 (para o usuário decidir)
- R2: `lista_negra.py verificar` falha aberta quanto à concentração se a tabela de portais de referência sumir (a lista negra em si continua valendo). Opção: avisar em stderr ou sair com código 2.
- R4: `relatorio_periodico.py gerar` devolve `status: suspeito` com código de saída 0; o Orquestrador precisa ler o `status` (o comando já manda).
- R5: o domínio próprio de uma imobiliária (anonimizada aqui; redirecionava ao Deztop) não foi identificado nos logs; só o apelido está na lista negra. Incluir exige evidência ou decisão do usuário.
- Concentração com 1 ou 2 itens: com 1 item, qualquer site fora dos portais de referência dá 100% (código 3). Pode barrar imobiliária legítima; hoje é a escolha conservadora.
