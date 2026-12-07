# Curadoria da execução 0 (baseline, versão 1 dos agentes)

Execução de teste: casas de 2+ quartos, aluguel até um teto de exemplo, pets de pequeno porte, destino em um bairro de uma capital. O usuário não escolheu nenhum imóvel; nenhum e-mail foi enviado. Esta é a base para as regras da v2 e o **modelo** de relatório do `curador-analista`.

| Agente | Nota | Fortes | Fracos |
|---|---|---|---|
| Triagem | Boa | Barrou a busca com dados incompletos; JSON consistente | 3 rodadas de perguntas; schema sem tipo de imóvel e sem "sem teto total" |
| Caçador | Boa (honestidade) / Média (cobertura) | Relatou com franqueza que não havia imóveis no critério; descartou "não aceita pets" e duplicatas | Só 2 portais (Cloudflare bloqueou VivaReal, Zap, Imovelweb); ~14 min e 35 chamadas; aceitou barracões como casa; pets genérico |
| Logístico | Boa | Mesmo horário para todas as rotas; linhas e alternativas | ~13 min com rotas de imóveis > 20 km; tempo a pé de 5 h sem utilidade |
| Analista de Risco | Fraca (base de dados) | Honesto: "N/D" em 3 de 6 bairros | Só uma fonte (jornal local); Google/DDG com captcha; portal oficial de segurança pública fora do ar |
| Orquestrador | Boa | Paralelizou; perguntas objetivas | Sem portão de viabilidade: ~15 min gastos em imóveis distantes |
| Secretário | Não testado | - | Envio real pelo Gmail não validado |

Melhorias que originaram a v2: portão de raio e de linhas de ônibus (Logístico antes do Risco), meta de 5 resultados, escalonamento de orçamento limitado, WebSearch/WebFetch para Caçador e Analista de Risco, mínimo de 2 fontes por bairro, campos de imobiliária no comparativo, PDF anexo, logs por agente e limites/segurança.
