#!/usr/bin/env python3
"""Suite de testes offline do sistema de busca de imoveis.

Uso:
  python testes/rodar_testes.py                 # testa o projeto real e imprime o resumo
  python testes/rodar_testes.py --raiz <pasta>  # testa uma copia do projeto (ex.: com propostas aplicadas)
  python testes/rodar_testes.py --salvar        # grava tambem testes/ultimo_resultado.json

Sem rede, sem navegador, sem e-mail. Codigo de saida 1 se houver falha (avisos nao falham).
Grupos: memoria, pdf, lista_negra, agentes, campos, regras, privacidade, integridade, email_postmark, imobiliarias, eficiencia.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

RAIZ_REAL = Path(__file__).resolve().parent.parent
resultados = []


def reg(grupo, nome, ok, detalhe="", nivel="falha"):
    resultados.append({"grupo": grupo, "teste": nome, "status": "ok" if ok else nivel, "detalhe": str(detalhe)})


def ler(raiz, rel):
    p = raiz / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else None


def jf(tmp, nome, obj):
    p = tmp / nome
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return str(p)


# ----------------------------------------------------------------------------- memoria
def mem(raiz, tmp, *args):
    env = dict(os.environ, MEMORIA_ARQ=str(tmp / "mem.json"), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(raiz / "scripts" / "memoria_imoveis.py"), *args],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    return r.returncode, r.stdout, r.stderr


def testar_memoria(raiz, tmp):
    g = "memoria"
    if not (raiz / "scripts" / "memoria_imoveis.py").exists():
        reg(g, "script existe", False, "scripts/memoria_imoveis.py ausente")
        return
    rc, out, _ = mem(raiz, tmp, "perfil", "--cidade", "Cidade Exemplo", "--bairro", "Água Boa",
                     "--tipo", "casa", "--quartos", "2", "--pets", "sim")
    P = out.strip()
    reg(g, "perfil_id gerado", rc == 0 and len(P) == 10, P)
    _, out2, _ = mem(raiz, tmp, "perfil", "--cidade", "cidade exemplo", "--bairro", "AGUA BOA",
                     "--tipo", "Casa", "--quartos", "2", "--pets", "sim")
    reg(g, "perfil_id ignora acento e caixa", out2.strip() == P)
    _, out3, _ = mem(raiz, tmp, "perfil", "--cidade", "Cidade Exemplo", "--bairro", "Água Boa",
                     "--tipo", "casa", "--quartos", "2", "--pets", "nao")
    reg(g, "perfil_id muda com pets", out3.strip() != P)

    casos = [
        ("https://www.quintoandar.com.br/imovel/100000001/alugar/x", "quintoandar:100000001"),
        ("https://www.vivareal.com.br/imovel/casa-x-id-1000000002/", "zapviva:1000000002"),
        ("https://www.zapimoveis.com.br/imovel/aluguel-casa-id-1000000002/", "zapviva:1000000002"),
        ("https://www.chavesnamao.com.br/imovel/casa-RS1000/id-1000000004/", "chavesnamao:1000000004"),
        ("https://www.imovelweb.com.br/propriedades/casa-em-x-1000000003.html", "imovelweb:1000000003"),
        ("https://mg.olx.com.br/regiao-exemplo/imoveis/casa-1234567890", "olx:1234567890"),
    ]
    for link, esperado in casos:
        _, out, _ = mem(raiz, tmp, "chave", link)
        reg(g, f"chave {esperado}", out.strip() == esperado, out.strip())

    def consultar(itens, teto):
        _, out, _ = mem(raiz, tmp, "consultar", "--perfil", P, "--teto", str(teto), "--arquivo", jf(tmp, "i.json", itens))
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            return {"novos": [], "reavaliar": [], "ignorar": [], "possiveis_duplicados": [], "erro": out}

    qa = "https://www.quintoandar.com.br/imovel/{}/alugar/x"
    r = consultar([{"link": qa.format(1), "aluguel": 1000}], 1500)
    reg(g, "memoria vazia: tudo novo", len(r["novos"]) == 1 and not r["ignorar"], r.get("erro", ""))

    regs = [
        {"link": qa.format(1), "aluguel": 1000, "bairro": "X", "quartos": 2, "status": "apresentado"},
        {"link": qa.format(2), "aluguel": 1500, "status": "descartado", "motivo": "acima_do_teto"},
        {"link": qa.format(3), "aluguel": 1200, "status": "reprovado_logistica", "motivo": "fora_do_raio"},
        {"link": qa.format(4), "aluguel": 1100, "status": "candidato"},
        {"link": qa.format(5), "aluguel": 900, "status": "reprovado_logistica", "motivo": "transporte_acima_de_20min"},
        {"link": qa.format(6), "aluguel": 800, "status": "reprovado_logistica", "motivo": "entrada_compartilhada"},
    ]
    rc, _, _ = mem(raiz, tmp, "registrar", "--perfil", P, "--run-id", "t1", "--teto", "1500", "--arquivo", jf(tmp, "r.json", regs))
    reg(g, "registrar grava", rc == 0)
    itens = [{"link": qa.format(n), "aluguel": a} for n, a in [(1, 1000), (2, 1500), (3, 1200), (4, 1100), (5, 900), (6, 800), (7, 700)]]
    r = consultar(itens, 1500)
    ign = {x["chave"].split(":")[1]: x for x in r["ignorar"]}
    rea = {x["chave"].split(":")[1]: x for x in r["reavaliar"]}
    reg(g, "apresentado nao volta e conta como validado antes", "1" in ign and ign["1"]["ja_validado_antes"] and r["ja_validados_antes"] == 1)
    reg(g, "descartado acima_do_teto com mesmo teto nao volta", "2" in ign)
    reg(g, "reprovado fora_do_raio nao volta", "3" in ign)
    reg(g, "candidato sem conclusao volta", "4" in rea)
    reg(g, "corte por tempo de transporte volta a ser reavaliado", "5" in rea)
    reg(g, "entrada compartilhada nao volta", "6" in ign)
    reg(g, "imovel novo aparece como novo", any(x["chave"].endswith(":7") for x in r["novos"]))
    r = consultar([{"link": qa.format(2), "aluguel": 1500}], 1700)
    reg(g, "acima_do_teto volta quando o teto sobe", any(x["chave"].endswith(":2") for x in r["reavaliar"]))
    r = consultar([{"link": qa.format(1), "aluguel": 900}], 1500)
    reg(g, "preco alterado volta com o motivo", any("preço alterado" in x["motivo"] for x in r["reavaliar"]), json.dumps(r["reavaliar"], ensure_ascii=False))
    reg(g, "preco que baixou vem marcado mais_barato", any(x.get("mais_barato") is True for x in r["reavaliar"]))
    r = consultar([{"link": qa.format(1), "aluguel": 1300}], 1500)
    reg(g, "preco que subiu nao e mais_barato", any(x.get("mais_barato") is False for x in r["reavaliar"]))
    r = consultar([{"link": "https://www.zapimoveis.com.br/imovel/x-id-999999999/", "aluguel": 1000, "bairro": "X", "quartos": 2}], 1500)
    reg(g, "duplicado entre portais e acusado", len(r["possiveis_duplicados"]) == 1, json.dumps(r["possiveis_duplicados"], ensure_ascii=False))
    rc, _, err = mem(raiz, tmp, "registrar", "--perfil", P, "--run-id", "t2", "--arquivo",
                     jf(tmp, "x.json", [{"link": "https://x.com/a", "status": "xyz"}]))
    reg(g, "status invalido e recusado", rc != 0, err.strip()[:80])
    dados = {"gerado_em": "2026-10-30 10:00", "imoveis": [
        {"link": qa.format(50), "portal": "QA", "bairro": "Y", "aluguel": 1000, "quartos": 2, "titulo": "t"}, {"link": None}]}
    a1 = mem(raiz, tmp, "importar", "--perfil", P, "--run-id", "imp", "--status", "enviado", "--arquivo", jf(tmp, "d.json", dados))[1]
    a2 = mem(raiz, tmp, "importar", "--perfil", P, "--run-id", "imp", "--status", "enviado", "--arquivo", jf(tmp, "d.json", dados))[1]
    reg(g, "importar e idempotente e ignora item sem link", "1 novo" in a1 and "0 novo" in a2, f"{a1.strip()} | {a2.strip()}")
    arq = tmp / "mem.json"
    d = json.loads(arq.read_text(encoding="utf-8"))
    for e in d["imoveis"].values():
        e["ultima_vez"] = (datetime.now() - timedelta(days=20)).isoformat(timespec="seconds")
    arq.write_text(json.dumps(d), encoding="utf-8")
    r = consultar(itens[:2], 1500)
    reg(g, "memoria expirada (> 14 dias) volta", len(r["reavaliar"]) == 2 and not r["ignorar"])


# ----------------------------------------------------------------------------- pdf
def testar_pdf(raiz, tmp):
    g = "pdf"
    script = raiz / "scripts" / "gerar_pdf.py"
    if not script.exists():
        reg(g, "script existe", False, "scripts/gerar_pdf.py ausente")
        return
    completo = {"titulo": "T", "gerado_em": "2026-10-31 10:00",
                "criterios": {"destino": "<CIDADE>", "tipo_imovel": "casa", "quartos": 2, "vagas": None, "pets": "2 cães",
                              "teto_aluguel_inicial": 1500, "teto_aluguel_final": 1500, "raio_max_km": 5,
                              "max_linhas_onibus": 2, "horario_trajeto": "07:00"},
                "imoveis": [
                    {"id": "c1", "link": "https://x.com/a?b=1&c=2", "portal": "P&Q", "titulo": "Casa <1>", "bairro": "X",
                     "endereco": "Rua A", "aluguel": 1000, "condominio": 0, "iptu": 30, "total": 1030, "quartos": 2, "vagas": 0,
                     "pets_status": "aceita", "pets_evidencia": "ok", "entrada_status": "independente",
                     "entrada_area_comum": True, "entrada_evidencia": "e", "imobiliaria_nome": "Imob",
                     "imobiliaria_telefone": "(31) 1234-...", "imobiliaria_telefone_fonte": "pesquisa pública",
                     "distancia_km": 2.1, "tempo_a_pe_min": 30, "tempo_carro_min": 7, "tempo_transporte_min": 65,
                     "linhas_onibus": 1, "linhas_detalhe": ["3052"], "integracao": False, "seguranca_nota": "N/D",
                     "seguranca_justificativa": "j", "seguranca_fontes": [{"titulo": "f", "link": "https://x.com/f"}],
                     "observacoes": "ç ã é"},
                    {"id": "c2", "link": "https://x.com/b", "pets_status": "nao_confirmado", "entrada_status": "nao_informada"},
                ],
                "ressalvas": ["r1"]}
    casos = {"completo": completo, "vazio": {}, "sem_imoveis": {"titulo": "T", "imoveis": []},
             "campos_ausentes": {"imoveis": [{"id": "z"}]}}
    for nome, dados in casos.items():
        saida = tmp / f"{nome}.pdf"
        r = subprocess.run([sys.executable, str(script), jf(tmp, f"{nome}.json", dados), str(saida)],
                           capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        if "No module named" in r.stderr:
            reg(g, f"pdf {nome}", False, "reportlab não instalado", nivel="aviso")
            continue
        ok = r.returncode == 0 and saida.exists() and saida.stat().st_size > 1500
        reg(g, f"pdf {nome}", ok, r.stderr.strip()[-160:] if not ok else f"{saida.stat().st_size} bytes")
    if (tmp / "completo.pdf").exists():
        reg(g, "pdf completo e leve para anexo (< 150 KB)", (tmp / "completo.pdf").stat().st_size < 150_000)


# ----------------------------------------------------------------------------- lista negra
def testar_lista_negra(raiz, tmp):
    """Lista negra de sites (LIMITES_E_SEGURANCA.md, seção 7): a lista é lida por script e barra memória, PDF e agentes."""
    g = "lista_negra"
    script = raiz / "scripts" / "lista_negra.py"
    if not script.exists():
        reg(g, "script existe", False, "scripts/lista_negra.py ausente")
        return
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    def ln(*args):
        r = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, encoding="utf-8", env=env)
        return r.returncode, r.stdout, r.stderr

    rc, out, err = ln("listar")
    try:
        lista = json.loads(out)
    except ValueError:
        lista = []
    reg(g, "lista lida da seção 7 e contém deztop.com", rc == 0 and "deztop.com" in lista, err.strip()[-160:] or lista)
    rc, out, _ = ln("verificar", "https://deztop.com/br/imovel/1/casa", "m.deztop.com")
    reg(g, "bloqueia link e subdomínio do Deztop (saída 1)", rc == 1 and out.count('"dominio"') == 2, out[:160])
    rc, out, _ = ln("verificar", "https://www.vivareal.com.br/imovel/x-id-123/", "notdeztop.com")
    reg(g, "não bloqueia portais legítimos nem domínio parecido", rc == 0 and '"bloqueados": []' in out, out[:160])
    rc, out, _ = ln("verificar", "--arquivo", jf(tmp, "ln_portal.json", [{"portal": "Deztop", "link": ""}]))
    reg(g, "bloqueia pelo nome do portal mesmo sem link", rc == 1, out[:160])

    perfil = "teste-ln"
    _, cons, _ = mem(raiz, tmp, "consultar", "--perfil", perfil, "--teto", "1500", "--arquivo", jf(tmp, "ln_cons.json", [
        {"link": "https://deztop.com/br/imovel/100000009/casa-3-dormitorios-cidade-exemplo", "aluguel": 900},
        {"link": "https://www.vivareal.com.br/imovel/casa-id-2100000001/", "aluguel": 1200}]))
    try:
        c = json.loads(cons)
        reg(g, "memória: consultar devolve o link do Deztop em lista_negra e não em novos",
            len(c.get("lista_negra", [])) == 1 and len(c.get("novos", [])) == 1, c.get("contagem"))
    except ValueError:
        reg(g, "memória: consultar devolve o link do Deztop em lista_negra e não em novos", False, cons[:160])
    mem(raiz, tmp, "registrar", "--perfil", perfil, "--run-id", "t", "--arquivo", jf(tmp, "ln_reg.json", [
        {"link": "https://deztop.com/br/imovel/100000009/casa-3-dormitorios-cidade-exemplo", "portal": "Deztop",
         "status": "validado", "aluguel": 900, "distancia_km": 1.0, "imobiliaria": "X"}]))
    try:
        db = json.loads((tmp / "mem.json").read_text(encoding="utf-8"))["imoveis"]
        e = next(v for v in db.values() if "deztop" in v["link"])
        reg(g, "memória: registrar força descartado/lista_negra e tira distância e imobiliária",
            e["status"] == "descartado" and e.get("motivo") == "lista_negra"
            and "distancia_km" not in e and "imobiliaria" not in e, e["status"])
    except (OSError, ValueError, StopIteration, KeyError) as ex:
        reg(g, "memória: registrar força descartado/lista_negra e tira distância e imobiliária", False, ex)

    pdf_script = raiz / "scripts" / "gerar_pdf.py"
    if pdf_script.exists():
        saida = tmp / "ln.pdf"
        dados = {"titulo": "T", "imoveis": [{"id": "c1", "link": "https://deztop.com/br/imovel/1/casa", "portal": "Deztop"}]}
        r = subprocess.run([sys.executable, str(pdf_script), jf(tmp, "ln_pdf.json", dados), str(saida)],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        if "No module named" in r.stderr:
            reg(g, "gerar_pdf recusa imóvel da lista negra", False, "reportlab não instalado", nivel="aviso")
        else:
            reg(g, "gerar_pdf recusa imóvel da lista negra (saída 2, sem PDF)",
                r.returncode == 2 and not saida.exists() and "BLOQUEADO" in r.stderr, r.stderr.strip()[-120:])

    for rel in ("scripts/memoria_imoveis.py", "scripts/gerar_pdf.py", "scripts/relatorio_periodico.py"):
        txt = ler(raiz, rel) or ""
        reg(g, f"{rel} aplica a lista negra", "bloqueado_item" in txt)
    for rel in (".claude/agents/cacador.md", ".claude/agents/logistico.md", ".claude/agents/relator-pdf.md",
                ".claude/commands/buscar-imovel.md"):
        txt = ler(raiz, rel) or ""
        reg(g, f"{rel} manda checar a lista negra", "lista_negra.py" in txt)
    lim = ler(raiz, "LIMITES_E_SEGURANCA.md") or ""
    reg(g, "LIMITES tem a regra de sites confiáveis, portais de referência e piso 8",
        all(t in lim for t in ("Portais de referência", "Sinais de golpe", "Concentração", "só cresce")))


# ----------------------------------------------------------------------------- agentes
def frontmatter(texto):
    m = re.match(r"^---\r?\n(.*?)\r?\n---", texto, re.S)
    d = {}
    if m:
        for linha in m.group(1).splitlines():
            if ":" in linha:
                k, v = linha.split(":", 1)
                d[k.strip()] = v.strip()
    return d


def testar_agentes(raiz):
    g = "agentes"
    pasta = raiz / ".claude" / "agents"
    arquivos = sorted(pasta.glob("*.md")) if pasta.exists() else []
    reg(g, "agentes encontrados", len(arquivos) >= 10, f"{len(arquivos)} arquivos")
    for p in arquivos:
        fm = frontmatter(p.read_text(encoding="utf-8", errors="replace"))
        ok = fm.get("name") == p.stem and fm.get("description") and fm.get("tools") and fm.get("model")
        reg(g, f"frontmatter de {p.stem}", bool(ok), f"chaves: {sorted(fm)}")
        tools = fm.get("tools", "")
        if p.stem != "secretario":
            reg(g, f"{p.stem} nao tem ferramenta de envio de e-mail", "send_message" not in tools and "create_draft" not in tools)
    sec = ler(raiz, ".claude/agents/secretario.md") or ""
    reg(g, "secretario envia sem bcc", re.search(r"[Nn]unca\s+`?bcc`?", sec) is not None)
    for nome in ("curador-analista", "triagem", "relator-pdf", "logistico", "testador"):
        t = frontmatter(ler(raiz, f".claude/agents/{nome}.md") or "").get("tools", "")
        if (raiz / ".claude" / "agents" / f"{nome}.md").exists():
            reg(g, f"{nome} sem ferramentas de web", "WebSearch" not in t and "WebFetch" not in t and "chrome" not in t)


# ----------------------------------------------------------------------------- campos
def testar_campos(raiz):
    g = "campos"
    docs = {n: (ler(raiz, p) or "") for n, p in {
        "cacador": ".claude/agents/cacador.md", "logistico": ".claude/agents/logistico.md",
        "analista": ".claude/agents/analista-risco.md", "relator": ".claude/agents/relator-pdf.md",
        "secretario": ".claude/agents/secretario.md", "comando": ".claude/commands/buscar-imovel.md",
        "limites": ler(raiz, "LIMITES_E_SEGURANCA.md") and "LIMITES_E_SEGURANCA.md" or ""}.items()}
    docs["limites"] = ler(raiz, "LIMITES_E_SEGURANCA.md") or ""
    pdf = ler(raiz, "scripts/gerar_pdf.py") or ""
    chaves = sorted(set(re.findall(r"i\.get\(['\"](\w+)['\"]", pdf)))
    faltam = [k for k in chaves if k not in docs["relator"]]
    reg(g, "campos usados pelo PDF constam no schema do relator", not faltam, f"faltam: {faltam}")
    checagens = [
        ("saida do cacador", docs["cacador"], ["entrada", "observacao_memoria", "sites_varridos", "sites_parciais",
                                               "esgotou_busca", "limite_atingido", "portais_bloqueados", "memoria", "imobiliaria"]),
        ("saida do logistico", docs["logistico"], ["aprovado_logistica", "reprovado_entrada", "motivo_reprovacao",
                                                  "rota_calculada", "alerta_entrada", "tempo_transporte_publico_min"]),
    ]
    for nome, texto, campos in checagens:
        blocos = re.findall(r"```json\s*(.*?)```", texto, re.S)
        bloco = "\n".join(blocos)
        falta = [c for c in campos if f'"{c}"' not in bloco]
        reg(g, f"{nome} documenta seus campos no JSON de saida", not falta, f"faltam: {falta}")
    blocos_relator = "\n".join(re.findall(r"```json\s*(.*?)```", docs["relator"], re.S))
    falta = [k for k in chaves if f'"{k}"' not in blocos_relator]
    reg(g, "schema do relator (bloco JSON) tem todos os campos do PDF", not falta, f"faltam: {falta}")
    pares = [("cacador", ["perfil_id", "ignorar_memoria", "sites_ja_varridos", "sites_parciais", "meta_resultados"]),
             ("logistico", ["possui_pets", "horario_trajeto"]),
             ("secretario", ["emails_destino", "aprovacao_usuario"]),
             ("relator", ["entrada_status", "imobiliaria_telefone_fonte"])]
    for agente, campos in pares:
        falta = [c for c in campos if c not in docs["comando"] or c not in docs[agente]]
        reg(g, f"comando e {agente} usam os mesmos parametros", not falta, f"divergem: {falta}")
    mencionados = set()
    for texto in docs.values():
        mencionados |= set(re.findall(r"(?:scripts|testes)/[\w\-]+\.py", texto))
    ausentes = [m for m in mencionados if not (raiz / m).exists()]
    reg(g, "scripts citados nos documentos existem", not ausentes, f"ausentes: {ausentes}")
    script = ler(raiz, "scripts/memoria_imoveis.py") or ""
    m = re.search(r"STATUS_VALIDOS\s*=\s*\{([^}]*)\}", script)
    validos = set(re.findall(r"\"(\w+)\"", m.group(1))) if m else set()
    usados = {s for s in ("validado", "reprovado_logistica", "apresentado", "aprovado", "enviado") if s in docs["comando"]}
    reg(g, "status da memoria usados pelo comando sao validos", usados <= validos, f"invalidos: {usados - validos}")


# ----------------------------------------------------------------------------- regras
def testar_regras(raiz):
    g = "regras"
    lim = ler(raiz, "LIMITES_E_SEGURANCA.md") or ""
    cmd = ler(raiz, ".claude/commands/buscar-imovel.md") or ""
    exigidos_lim = ["5,0 km", "2 linhas", "R$ 400", "critério de parada", "autorização permanente", "transporte_acima_de_20min",
                    "Entrada com pets", "perfil_id", "Google", "bcc", "20 min", "Troca de modelo", "Testes offline", "Estado da autorização", "voltou mais barato"]
    falta = [t for t in exigidos_lim if t not in lim]
    reg(g, "LIMITES contem as regras do usuario", not falta, f"faltam: {falta}")
    exigidos_cmd = ["autorização permanente", "perfil_id", "Filtro de tempo", "ja_validados_antes", "sites_ja_varridos"]
    falta = [t for t in exigidos_cmd if t not in cmd]
    reg(g, "comando contem as etapas das regras", not falta, f"faltam: {falta}")
    reg(g, "comando nunca usa bcc", not re.search(r"(?<![Nn]unca )bcc", cmd) or "nunca bcc" in cmd.lower() or "nunca `bcc`" in cmd.lower())


# ----------------------------------------------------------------------------- privacidade
def testar_privacidade(raiz):
    g = "privacidade"
    padrao = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    achados = []
    for pasta in ("logs", "curadoria", "memoria", "relatorios"):
        base = raiz / pasta
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".md", ".json", ".txt", ".sha256", ".py"):
                texto = p.read_text(encoding="utf-8", errors="replace")
                for m in padrao.findall(texto):
                    if "example" not in m and "noreply" not in m and m.lower() != "x@y.com":  # x@y.com: e-mail fictício do cenário C7
                        achados.append(f"{p.relative_to(raiz)}: {m[:3]}***@{m.split('@')[1]}")
    reg(g, "nenhum e-mail sem mascara em logs, curadoria, memoria e relatorios", not achados, "; ".join(achados[:5]))


# ----------------------------------------------------------------------------- integridade
def testar_integridade(raiz):
    g = "integridade"
    if raiz != RAIZ_REAL:
        reg(g, "hashes de integridade", True, "ignorado na copia do projeto")
        return
    txt = ler(raiz, "curadoria/integridade.sha256")
    if txt is None:
        reg(g, "hashes de integridade", False, "curadoria/integridade.sha256 ausente")
        return
    div = []
    for linha in txt.splitlines():
        m = re.match(r"^([0-9a-f]{64}) [ *](.+?)\r?$", linha)
        if not m:
            continue
        p = raiz / m.group(2)
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != m.group(1):
            div.append(m.group(2))
    reg(g, "arquivos monitorados batem com o ultimo estado aprovado", not div,
        f"divergem: {div} (pode ser edicao legitima ainda nao incorporada pelo revisor)", nivel="aviso")


# ----------------------------------------------------------------------------- email_postmark (2026-12-02)
def testar_email_postmark(raiz, tmp):
    g = "email_postmark"
    import subprocess
    script = raiz / "scripts" / "enviar_email.py"
    reg(g, "scripts/enviar_email.py existe", script.exists())
    if not script.exists():
        return
    src = script.read_text(encoding="utf-8", errors="replace")
    reg(g, "usa a API do Postmark e o cofre", "api.postmarkapp.com/email" in src and "Cofre Postmark API" in src)
    reg(g, "campo de copia e 'Cc' e o payload nao tem Bcc", '"Cc"' in src and '"Bcc"' not in src and "'Bcc'" not in src)
    reg(g, "nao imprime nem grava o token", "print(token" not in src and "print(from_" not in src and "Server-Token" in src)
    corpo = Path(tmp) / "corpo.html"
    corpo.write_text("<p>ola</p>", encoding="utf-8")
    pdf = Path(tmp) / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4 teste")

    def rodar(*extra):
        r = subprocess.run([sys.executable, "-I", str(script), "--dry-run", "--corpo-html-arquivo", str(corpo), "--assunto", "T", *extra],
                           capture_output=True, text=True, encoding="utf-8")
        try:
            return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])
        except Exception:
            return r.returncode, {}

    rc, o = rodar("--to", "maria@exemplo.com", "--cc", "joao@exemplo.com", "--anexo", str(pdf), "--aprovacao", "ok")
    reg(g, "dry-run valido monta o payload", rc == 0 and o.get("status") == "dry_run_ok" and "Cc" in o.get("campos", []) and "Attachments" in o.get("campos", []), str(o)[:120])
    reg(g, "e-mails saem mascarados", "maria@exemplo.com" not in json.dumps(o) and "m***@exemplo.com" in json.dumps(o))
    rc, o = rodar("--to", "maria@exemplo.com", "--anexo", str(pdf))
    reg(g, "recusa envio sem aprovacao do usuario", rc == 1 and "aprovacao" in str(o.get("erro", "")))
    rc, o = rodar("--to", "invalido", "--aprovacao", "ok")
    reg(g, "recusa destinatario invalido", rc == 1)
    rc, o = rodar("--to", "a@exemplo.com", "--cc", "a@exemplo.com", "--aprovacao", "ok")
    reg(g, "recusa destinatario repetido", rc == 1)
    txt = Path(tmp) / "nao_pdf.pdf"
    txt.write_bytes(b"texto")
    rc, o = rodar("--to", "a@exemplo.com", "--anexo", str(txt), "--aprovacao", "ok")
    reg(g, "recusa anexo que nao e PDF", rc == 1)
    sec = ler(raiz, ".claude/agents/secretario.md") or ""
    tools = frontmatter(sec).get("tools", "")
    reg(g, "secretario envia pelo script do Postmark", "scripts/enviar_email.py" in sec and "Postmark" in sec,
        "secretario.md ainda nao atualizado (ver curadoria/secretario.proposto.md)")
    reg(g, "secretario nao usa mais o conector Gmail", "send_message" not in tools and "mcp__" not in tools,
        "tools do secretario ainda lista o conector")
    reg(g, "secretario nunca le o cofre", "nunca" in sec.lower() and "Cofre" in sec)
    lim = ler(raiz, "LIMITES_E_SEGURANCA.md") or ""
    reg(g, "LIMITES registra o Postmark e o cofre", "Postmark" in lim and "Cofre" in lim and "enviar_email.py" in lim)
    outros = []
    for p in sorted((raiz / ".claude" / "agents").glob("*.md")):
        if p.stem == "secretario":
            continue
        if "enviar_email.py" in p.read_text(encoding="utf-8", errors="replace") and p.stem not in ("curador-revisor", "curador-analista", "testador"):
            outros.append(p.stem)
    reg(g, "so o secretario manda chamar o script de e-mail", not outros, f"outros agentes: {outros}")
    token_re = re.compile(r"X-Postmark-Server-Token\s*[:=]\s*[0-9a-fA-F-]{20,}")
    for pasta in ("logs", "relatorios", "curadoria", "memoria"):
        base = raiz / pasta
        if base.exists():
            vaz = [str(p.relative_to(raiz)) for p in base.rglob("*") if p.is_file() and p.suffix.lower() in (".md", ".json", ".txt")
                   and token_re.search(p.read_text(encoding="utf-8", errors="replace"))]
            reg(g, f"nenhum token do Postmark em {pasta}", not vaz, "; ".join(vaz[:3]))


# ----------------------------------------------------------------------------- imobiliarias e proprietarios (2026-12-02)
def testar_imobiliarias(raiz):
    g = "imobiliarias"
    mp = raiz / ".claude" / "agents" / "mapeador-imobiliarias.md"
    reg(g, "agente mapeador-imobiliarias existe", mp.exists())
    cmd = ler(raiz, ".claude/commands/buscar-imovel.md") or ""
    cac = ler(raiz, ".claude/agents/cacador.md") or ""
    log = ler(raiz, ".claude/agents/logistico.md") or ""
    lim = ler(raiz, "LIMITES_E_SEGURANCA.md") or ""
    if mp.exists():
        mt = mp.read_text(encoding="utf-8", errors="replace")
        fm = frontmatter(mt)
        reg(g, "mapeador sem ferramentas de envio nem de navegador mcp", "send_message" not in fm.get("tools", "") and "mcp__" not in fm.get("tools", ""))
        reg(g, "mapeador usa lista negra e so bairro/cidade", "lista_negra.py" in mt and "bairro_destino" in mt and "endereço completo" in mt)
    reg(g, "comando aciona o mapeador antes do cacador", "Etapa 1b" in cmd and "mapeador-imobiliarias" in cmd and cmd.index("Etapa 1b") < cmd.index("## Etapa 2"))
    reg(g, "comando usa fase imobiliarias e --verificados", "`imobiliarias`" in cmd and "--verificados" in cmd)
    reg(g, "cacador tem fase imobiliarias, endereco_tipo e anunciante_tipo",
        "Fase `imobiliarias`" in cac and "endereco_tipo" in cac and "anunciante_tipo" in cac and "proprietario" in cac)
    reg(g, "logistico trata origem aproximada com margem de 4,0 km", "origem_aproximada" in log and "4,0 km" in log and "origem_aproximada_no_limite" in log)
    reg(g, "LIMITES tem a secao 8 e os limites do mapeador", "## 8." in lim and "Mapeador de Imobiliárias" in lim and "anunciante_tipo" in lim)
    reg(g, "cacador nao usa redes sociais com login", "Facebook Marketplace" in cac and "login" in cac)
    pdf = ler(raiz, "scripts/gerar_pdf.py") or ""
    rel = ler(raiz, ".claude/agents/relator-pdf.md") or ""
    reg(g, "PDF destaca proprietario e origem aproximada e o relator documenta",
        "anunciante_tipo" in pdf and "origem_aproximada" in pdf and "anunciante_tipo" in rel and "origem_aproximada" in rel)


# ----------------------------------------------------------------------------- eficiencia
def tokens(p):
    return round(p.stat().st_size / 3.6)


def testar_eficiencia(raiz):
    g = "eficiencia"
    base = {n: raiz / n for n in ("CLAUDE.md", "INSTRUÇÃO.MD", "LIMITES_E_SEGURANCA.md")}
    fixo = sum(tokens(p) for p in base.values() if p.exists())
    tabela = {}
    for p in sorted((raiz / ".claude" / "agents").glob("*.md")):
        tabela[p.stem] = {"proprio": tokens(p), "carga_fixa_total": tokens(p) + fixo}
    cmd = raiz / ".claude" / "commands" / "buscar-imovel.md"
    if cmd.exists():
        tabela["comando buscar-imovel"] = {"proprio": tokens(cmd), "carga_fixa_total": tokens(cmd) + fixo}
    for nome, d in tabela.items():
        reg(g, f"tamanho do prompt de {nome}", d["proprio"] <= 4500,
            f"{d['proprio']} tokens próprios; carga fixa total ~{d['carga_fixa_total']}", nivel="aviso")
    lim = base["LIMITES_E_SEGURANCA.md"]
    if lim.exists():
        reg(g, "LIMITES_E_SEGURANCA.md carregado por todos os agentes", tokens(lim) <= 5000,
            f"{tokens(lim)} tokens carregados por TODOS os agentes (dividir por agente reduz o custo repetido)", nivel="aviso")
    return {"carga_comum_tokens": fixo, "por_arquivo": tabela}


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raiz", help="pasta do projeto a testar (padrão: o projeto real)")
    ap.add_argument("--salvar", action="store_true", help="grava testes/ultimo_resultado.json no projeto real")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raiz = Path(a.raiz).resolve() if a.raiz else RAIZ_REAL
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        testar_memoria(raiz, tmp)
        testar_pdf(raiz, tmp)
        testar_lista_negra(raiz, tmp)
        testar_email_postmark(raiz, tmp)
    testar_agentes(raiz)
    testar_campos(raiz)
    testar_regras(raiz)
    testar_privacidade(raiz)
    testar_integridade(raiz)
    testar_imobiliarias(raiz)
    efic = testar_eficiencia(raiz)

    cont = {"ok": 0, "aviso": 0, "falha": 0}
    for r in resultados:
        cont[r["status"]] += 1
    print(f"Raiz testada: {raiz}")
    for grupo in dict.fromkeys(r["grupo"] for r in resultados):
        rs = [r for r in resultados if r["grupo"] == grupo]
        print(f"[{grupo}] {sum(r['status'] == 'ok' for r in rs)}/{len(rs)} ok")
    for r in resultados:
        if r["status"] != "ok":
            print(f"  {r['status'].upper()}: [{r['grupo']}] {r['teste']} -> {r['detalhe']}")
    print(f"Resumo: {cont['ok']} ok, {cont['aviso']} avisos, {cont['falha']} falhas")
    if a.salvar:
        saida = {"gerado_em": datetime.now().isoformat(timespec="seconds"), "raiz": str(raiz),
                 "resumo": cont, "resultados": resultados, "eficiencia": efic}
        (RAIZ_REAL / "testes" / "ultimo_resultado.json").write_text(
            json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(1 if cont["falha"] else 0)


if __name__ == "__main__":
    main()
