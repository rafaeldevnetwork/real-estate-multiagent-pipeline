#!/usr/bin/env python3
"""Relatorios periodicos (quinzenal TOP 10 e mensal TOP 20), 100% offline, a partir de memoria/imoveis_vistos.json.

Autorizado pelo usuario em 2026-11-16 (LIMITES_E_SEGURANCA.md, secao E-mail). Nao usa web nem e-mail; so le a memoria
(dados publicos de anuncios, distancia ao destino como numero, imobiliaria e nota) e grava PDF e o estado em
memoria/periodicos.json.

Uso:
  relatorio_periodico.py pendentes [--hoje AAAA-MM-DD]
      -> JSON com os relatorios devidos e ainda nao enviados.
  relatorio_periodico.py verificar --periodo-id ID [--hoje AAAA-MM-DD]
      -> JSON com os links do periodo que o Orquestrador deve conferir (disponibilidade) antes de gerar.
  relatorio_periodico.py gerar --periodo-id ID --saida PASTA --disponibilidade ARQ.json [--hoje AAAA-MM-DD]
      -> grava PASTA/relatorio-periodico-ID.pdf (painel com encontrados x disponiveis + tabelas so com os
         disponiveis) e imprime JSON {status, pdf, tipo, periodo, itens, encontrados, disponiveis, ...}.
         Sem --disponibilidade: status "sem_verificacao" (nao gera PDF). Sem nenhum disponivel: "sem_disponiveis".
         ARQ.json (feito pelo Orquestrador so com leitura publica das paginas): lista de
         {"link", "http", "url_final", "texto"} ou {"link", "erro"}; a classificacao e feita aqui (offline).
  relatorio_periodico.py marcar --periodo-id ID --run-id RUN
      -> registra o periodo como enviado (so depois de o e-mail sair).

Periodos (ID): AAAA-MM-Q1 (dias 1 a 15, devido no dia 15, TOP 10) e AAAA-MM-M (mes inteiro, devido no ultimo dia,
TOP 20 + TOP 10 da 2a quinzena + mapa de calor por bairro + rank de imobiliarias). Um periodo devido fica pendente por
ate 5 dias (primeira execucao depois do dia devido), uma vez so.

Dependencia externa (so no comando `gerar`): reportlab (ver requirements.txt).
"""
from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lista_negra import bloqueado_item, carregar as carregar_lista_negra, concentracao_suspeita  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
MEM = Path(os.environ.get("MEMORIA_ARQ") or RAIZ / "memoria" / "imoveis_vistos.json")
ESTADO = Path(os.environ.get("PERIODICOS_ARQ") or RAIZ / "memoria" / "periodicos.json")
APROVADOS = {"apresentado", "aprovado", "enviado"}  # "validado" fica de fora: o usuario ainda nao viu (envio que falhou ou execucao interrompida)
JANELA_DIAS = 5
LARGURA_UTIL_MM = 277  # A4 paisagem (297 mm) menos as margens laterais de 10 mm

Periodo = dict[str, Any]  # {id, tipo, inicio, fim, devido, top}

FRASES_INDISPONIVEL = (
    "nao esta mais disponivel", "anuncio nao esta disponivel", "anuncio expirado", "anuncio desativado",
    "anuncio foi desativado", "anuncio nao encontrado", "imovel indisponivel", "imovel nao esta disponivel",
    "imovel foi alugado", "imovel ja foi alugado", "ja foi alugado", "pagina nao encontrada",
    "nao encontramos esta pagina", "nao encontramos o anuncio", "este imovel nao esta mais",
    "anuncio removido", "imovel removido", "oferta encerrada",
)
FRASES_BLOQUEIO = ("captcha", "verificando se voce e humano", "verify you are human", "access denied", "just a moment")


def norm(s: object) -> str:
    """Minusculo, sem acento, espacos colapsados."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def carregar_json(p: Path, padrao: Any) -> Any:
    """Le um JSON; devolve `padrao` se o arquivo nao existir."""
    if p.exists():
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return padrao


def salvar_estado(est: dict[str, Any]) -> None:
    """Grava o estado dos periodos enviados de forma atomica (tmp + replace)."""
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ESTADO.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(est, f, ensure_ascii=False, indent=1)
        os.replace(tmp, ESTADO)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)  # nao deixa .tmp orfao se a gravacao falhar
        raise


def periodos_do_mes(ano: int, mes: int) -> list[Periodo]:
    """Os dois periodos do mes: quinzenal (dias 1-15, devido dia 15) e mensal (devido no ultimo dia)."""
    ult = calendar.monthrange(ano, mes)[1]
    base = f"{ano:04d}-{mes:02d}"
    return [
        {"id": f"{base}-Q1", "tipo": "quinzenal", "inicio": date(ano, mes, 1), "fim": date(ano, mes, 15),
         "devido": date(ano, mes, 15), "top": 10},
        {"id": f"{base}-M", "tipo": "mensal", "inicio": date(ano, mes, 1), "fim": date(ano, mes, ult),
         "devido": date(ano, mes, ult), "top": 20},
    ]


def periodo_por_id(pid: str) -> Periodo:
    """Resolve `AAAA-MM-Q1` ou `AAAA-MM-M`; id invalido encerra com mensagem (codigo 1)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(Q1|M)", pid)
    if not m:
        sys.exit(f"periodo-id invalido: {pid!r} (use AAAA-MM-Q1 ou AAAA-MM-M)")
    for p in periodos_do_mes(int(m.group(1)), int(m.group(2))):
        if p["id"] == pid:
            return p
    sys.exit(f"periodo nao encontrado: {pid}")


def hoje_arg(a: argparse.Namespace) -> date:
    """`--hoje` (AAAA-MM-DD, usado em testes) ou a data atual."""
    return date.fromisoformat(a.hoje) if getattr(a, "hoje", None) else date.today()


def pendentes(hoje: date) -> list[Periodo]:
    """Periodos devidos (hoje dentro da janela de JANELA_DIAS apos o dia devido) e ainda nao enviados."""
    est = carregar_json(ESTADO, {"enviados": {}})
    res = []
    for delta in (0, 1):  # mes atual e mes anterior (um devido no fim do mes anterior ainda pode estar na janela)
        ano, mes = hoje.year, hoje.month - delta
        if mes == 0:
            ano, mes = ano - 1, 12
        for p in periodos_do_mes(ano, mes):
            if p["devido"] <= hoje <= p["devido"] + timedelta(days=JANELA_DIAS) and p["id"] not in est["enviados"]:
                res.append(p)
    return sorted(res, key=lambda p: p["devido"])


def bairro_limpo(b: object) -> str:
    """Bairro sem parenteses nem complemento apos a virgula, em Title Case (so o bairro, nunca endereco)."""
    if not b:
        return "Não informado"
    b = re.sub(r"\(.*?\)", "", str(b))
    b = b.split(",")[0].strip()
    return b.title() if b else "Não informado"


def imob_chave(nome: object) -> str | None:
    """Chave normalizada da imobiliaria; None para anunciante particular ou nao identificado."""
    if not nome:
        return None
    n = re.sub(r"\(.*?\)", "", str(nome))
    n = re.split(r"\s+-\s+|,", n)[0]
    n = norm(n)
    if not n or n.startswith(("anunciante", "proprietario", "nao informad", "n/d")):
        return None
    return n


def coletar(p: Periodo) -> list[dict[str, Any]]:
    """Imoveis aprovados do periodo, com distancia registrada, sem duplicados e fora da lista negra.

    Ordenados por menor distancia e, no empate, menor aluguel.
    """
    db = carregar_json(MEM, {"imoveis": {}})
    vistos: set[str] = set()
    itens: list[dict[str, Any]] = []
    negra = carregar_lista_negra()
    for e in sorted(db["imoveis"].values(), key=lambda x: x.get("primeira_vez", "")):
        if e.get("status") not in APROVADOS or e.get("distancia_km") is None:
            continue
        if bloqueado_item(e, negra):  # site da lista negra (LIMITES_E_SEGURANCA.md, seção 7): nunca entra
            continue
        quando = datetime.fromisoformat(e["primeira_vez"]).date()
        if not (p["inicio"] <= quando <= p["fim"]):
            continue
        ident = e.get("impressao") or e["chave"]
        if ident in vistos:
            continue
        vistos.add(ident)
        itens.append({
            "link": e.get("link"), "portal": e.get("portal"), "titulo": e.get("titulo"),
            "bairro": bairro_limpo(e.get("bairro")), "aluguel": e.get("aluguel"),
            "distancia_km": float(e["distancia_km"]), "tempo_transporte_min": e.get("tempo_transporte_min"),
            "imobiliaria": e.get("imobiliaria") if imob_chave(e.get("imobiliaria")) else "Anunciante particular ou não identificado",
            "imob_chave": imob_chave(e.get("imobiliaria")),
            "nota": e.get("nota_seguranca"), "data": quando.isoformat(),
        })
    itens.sort(key=lambda i: (i["distancia_km"], i["aluguel"] if i["aluguel"] is not None else 1e9))
    return itens


def classificar_obs(o: Any) -> str:
    """disponivel | indisponivel | nao_verificado, a partir de uma observacao publica da pagina do anuncio."""
    if not isinstance(o, dict) or o.get("erro"):
        return "nao_verificado"
    try:
        http = int(o.get("http") or 0)
    except (TypeError, ValueError):
        http = 0
    texto = norm(o.get("texto") or "")
    if http in (404, 410):
        return "indisponivel"
    if http == 0 or http in (401, 403, 429) or http >= 500 or any(f in texto for f in FRASES_BLOQUEIO):
        return "nao_verificado"
    if any(f in texto for f in FRASES_INDISPONIVEL):
        return "indisponivel"
    ids = re.findall(r"\d{5,}", o.get("link") or "")
    final = o.get("url_final") or ""
    if ids and final and max(ids, key=len) not in final:  # redirecionou para busca/home: anuncio saiu do ar
        return "indisponivel"
    if http == 200 and len(texto) >= 200:
        return "disponivel"
    return "nao_verificado"


def estado_disponibilidade(itens: list[dict[str, Any]], obs: list[Any]) -> list[dict[str, Any]]:
    """Anota `disponibilidade` em cada item a partir das observacoes (sem observacao = nao_verificado)."""
    por_link = {o.get("link"): classificar_obs(o) for o in obs if isinstance(o, dict)}
    for i in itens:
        i["disponibilidade"] = por_link.get(i["link"], "nao_verificado")
    return itens


def resumo_disp(itens: list[dict[str, Any]]) -> dict[str, int]:
    """Contagens de encontrados / disponiveis / indisponiveis / nao verificados."""
    r = {"encontrados": len(itens), "disponiveis": 0, "indisponiveis": 0, "nao_verificados": 0}
    for i in itens:
        r[{"disponivel": "disponiveis", "indisponivel": "indisponiveis"}.get(i["disponibilidade"], "nao_verificados")] += 1
    return r


def heat(itens: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """Imoveis por bairro, do mais para o menos frequente (desempate alfabetico)."""
    cont: dict[str, int] = {}
    for i in itens:
        cont[i["bairro"]] = cont.get(i["bairro"], 0) + 1
    return sorted(cont.items(), key=lambda kv: (-kv[1], kv[0]))


def rank_imob(itens: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """Imobiliarias por numero de imoveis anunciados (particulares/nao identificados ficam de fora)."""
    cont: dict[str, int] = {}
    nome: dict[str, str] = {}
    for i in itens:
        k = i["imob_chave"]
        if not k:
            continue
        cont[k] = cont.get(k, 0) + 1
        nome.setdefault(k, re.split(r"\s+-\s+|,", re.sub(r"\(.*?\)", "", i["imobiliaria"]))[0].strip())
    return sorted(((nome[k], n) for k, n in cont.items()), key=lambda kv: (-kv[1], kv[0].lower()))


def build_pdf(p: Periodo, itens: list[dict[str, Any]], saida: str | os.PathLike[str],
              todos: list[dict[str, Any]] | None = None) -> None:
    """Grava o PDF do periodo: painel de disponibilidade (sobre `todos`) e tabelas so com `itens` disponiveis.

    reportlab e importado aqui para que os demais comandos funcionem sem a dependencia instalada.
    """
    todos = todos if todos is not None else itens
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=16, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=3)
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=8.5, leading=11)
    cell = ParagraphStyle("cell", parent=body, fontSize=7.5, leading=9.5)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")

    def esc(v: Any) -> str:
        return escape(str(v)) if v not in (None, "") else "não informado"

    def money(v: Any) -> str:
        return f"R$ {float(v):,.0f}".replace(",", ".") if v is not None else "não informado"

    def tabela_top(lista: list[dict[str, Any]]) -> Table:
        rows = [[Paragraph(h, head) for h in ("#", "Imóvel", "Bairro", "Aluguel", "Dist. (km)", "Transp. (min)", "Imobiliária", "Segurança")]]
        for n, i in enumerate(lista, 1):
            url = escape(i["link"] or "", {'"': "&quot;"})
            rows.append([
                Paragraph(str(n), cell),
                Paragraph(f'<a href="{url}" color="#1a56b0">{esc(i.get("titulo") or "Anúncio")}</a><br/>{esc(i.get("portal"))}', cell),
                Paragraph(esc(i["bairro"]), cell), Paragraph(money(i["aluguel"]), cell),
                Paragraph(f"{i['distancia_km']:.2f}", cell), Paragraph(esc(i.get("tempo_transporte_min")), cell),
                Paragraph(esc(i.get("imobiliaria")), cell), Paragraph(esc(i.get("nota")), cell),
            ])
        w = [8, 70, 32, 20, 16, 18, 52, 24]
        t = Table(rows, colWidths=[x * (LARGURA_UTIL_MM / sum(w)) * mm for x in w], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa5b1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f9")]),
        ]))
        return t

    def tabela_calor(pares: list[tuple[str, int]]) -> Table:
        mx = max(n for _, n in pares)
        rows = [[Paragraph("Bairro", head), Paragraph("Imóveis compatíveis", head), Paragraph("Intensidade", head)]]
        estilos: list[Any] = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                              ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa5b1")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        for r, (b, n) in enumerate(pares, 1):
            f = n / mx
            cor = colors.Color(1.0, 0.93 - 0.63 * f, 0.80 - 0.70 * f)  # amarelo claro -> vermelho
            rows.append([Paragraph(esc(b), cell), Paragraph(str(n), cell), Paragraph("█" * max(1, round(f * 30)), cell)])
            estilos.append(("BACKGROUND", (2, r), (2, r), cor))
            estilos.append(("BACKGROUND", (1, r), (1, r), cor))
        t = Table(rows, colWidths=[80 * mm, 45 * mm, 100 * mm], repeatRows=1)
        t.setStyle(TableStyle(estilos))
        return t

    def tabela_rank(pares: list[tuple[str, int]]) -> Table:
        rows = [[Paragraph(h, head) for h in ("#", "Imobiliária", "Imóveis compatíveis anunciados")]]
        for n, (nome, q) in enumerate(pares, 1):
            rows.append([Paragraph(str(n), cell), Paragraph(esc(nome), cell), Paragraph(str(q), cell)])
        t = Table(rows, colWidths=[12 * mm, 120 * mm, 60 * mm], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                               ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa5b1"))]))
        return t

    def dashboard() -> list[Any]:
        r = resumo_disp(todos)
        verde = colors.HexColor("#2e7d32")
        azul = colors.HexColor("#1f3a5f")
        big = ParagraphStyle("big", parent=body, fontSize=20, leading=24, alignment=1, fontName="Helvetica-Bold")
        lab = ParagraphStyle("lab", parent=cell, alignment=1)
        cards = [("Encontrados no período", r["encontrados"], "#1f3a5f"),
                 ("Ainda disponíveis", r["disponiveis"], "#2e7d32"),
                 ("Indisponíveis", r["indisponiveis"], "#c62828"),
                 ("Não verificados", r["nao_verificados"], "#6b7280")]
        t = Table([[Paragraph(f'<font color="{c}">{n}</font>', big) for _, n, c in cards],
                   [Paragraph(lbl, lab) for lbl, _, _ in cards]], colWidths=[69 * mm] * 4)
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#9aa5b1")),
                               ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d5dbe3")),
                               ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f9fc")),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        por: dict[str, list[int]] = {}
        for i in todos:
            d = por.setdefault(i.get("portal") or "não informado", [0, 0])
            d[0] += 1
            d[1] += i["disponibilidade"] == "disponivel"
        rows = [[Paragraph(h, head) for h in ("Portal", "Encontrados", "Disponíveis", "Proporção disponível")]]
        est: list[Any] = [("BACKGROUND", (0, 0), (-1, 0), azul),
                          ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa5b1")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        for k, (nome, (tot, ok)) in enumerate(sorted(por.items(), key=lambda kv: -kv[1][0]), 1):
            rows.append([Paragraph(esc(nome), cell), Paragraph(str(tot), cell), Paragraph(str(ok), cell),
                         Paragraph("█" * round(ok / tot * 30) or "-", cell)])
            est.append(("TEXTCOLOR", (3, k), (3, k), verde))
        tp = Table(rows, colWidths=[70 * mm, 40 * mm, 40 * mm, 126 * mm], repeatRows=1)
        tp.setStyle(TableStyle(est))
        return [Paragraph("Painel de disponibilidade", h2), t, Spacer(1, 4), tp,
                Paragraph("Disponibilidade conferida na data de geração, só pela leitura pública da página do anúncio. "
                          "&ldquo;Não verificado&rdquo; (bloqueio do portal, página sem conteúdo) não entra nas tabelas.", body)]

    titulo = ("TOP 10 da quinzena" if p["tipo"] == "quinzenal" else "TOP 20 do mês")
    story: list[Any] = [
        Paragraph(f"{titulo} - imóveis para alugar", h1),
        Paragraph(f"Período: {p['inicio'].strftime('%d/%m/%Y')} a {p['fim'].strftime('%d/%m/%Y')} | "
                  f"gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')} | "
                  f"{len(todos)} imóvel(is) compatível(is) encontrado(s) no período, {len(itens)} ainda disponível(is)", body),
        Paragraph("Ranking por <b>menor distância</b> ao destino (distância da rota de carro, aproximada quando o anúncio "
                  "não traz a rua); desempate pelo menor aluguel. Só entram imóveis que passaram nos critérios "
                  "(raio, ônibus, pets, entrada).", body)]
    story += dashboard()
    story += [Paragraph(titulo + " (só imóveis ainda disponíveis)", h2), tabela_top(itens[:p["top"]])]
    if p["tipo"] == "mensal":
        q2 = [i for i in itens if i["data"] >= p["inicio"].replace(day=16).isoformat()]
        if q2:
            story += [Paragraph("TOP 10 da 2ª quinzena (16 ao fim do mês)", h2), tabela_top(q2[:10])]
        story += [Paragraph("Mapa de calor por bairro (imóveis disponíveis)", h2), tabela_calor(heat(itens))]
        rk = rank_imob(itens)
        story += [Paragraph("Rank de imobiliárias (imóveis disponíveis anunciados no mês)", h2),
                  tabela_rank(rk[:10]) if rk else Paragraph("Sem imobiliária identificada nos anúncios do período.", body)]
    story += [Spacer(1, 6), Paragraph(
        "Ressalvas: dados de anúncios públicos coletados nas buscas do período; preços e disponibilidade devem ser "
        "confirmados com a imobiliária; distâncias e notas de segurança são aproximações (percepção baseada em fontes "
        "públicas). O mapa de calor é por bairro, sem endereço exato.", body)]

    def rodape(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(10 * mm, 6 * mm, f"Relatório periódico {p['id']} | página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(saida), pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                            topMargin=10 * mm, bottomMargin=12 * mm, title=titulo)
    doc.build(story, onFirstPage=rodape, onLaterPages=rodape)


def cmd_pendentes(a: argparse.Namespace) -> None:
    """Subcomando `pendentes`: JSON com os periodos devidos e ainda nao enviados."""
    out = [{"periodo_id": p["id"], "tipo": p["tipo"], "inicio": p["inicio"].isoformat(), "fim": p["fim"].isoformat(),
            "devido": p["devido"].isoformat(), "top": p["top"]} for p in pendentes(hoje_arg(a))]
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_verificar(a: argparse.Namespace) -> None:
    """Subcomando `verificar`: JSON com os links do periodo cuja disponibilidade o Orquestrador deve conferir."""
    p = periodo_por_id(a.periodo_id)
    itens = coletar(p)
    print(json.dumps({"periodo": p["id"], "total": len(itens),
                      "links": [{"link": i["link"], "portal": i["portal"]} for i in itens]}, ensure_ascii=False, indent=1))


def cmd_gerar(a: argparse.Namespace) -> None:
    """Subcomando `gerar`: imprime sempre um JSON com `status` (ok, sem_dados, sem_verificacao, sem_disponiveis ou
    suspeito); so grava o PDF no status `ok`."""
    p = periodo_por_id(a.periodo_id)
    todos = coletar(p)
    if not todos:
        print(json.dumps({"status": "sem_dados", "periodo": p["id"], "tipo": p["tipo"], "itens": 0}, ensure_ascii=False))
        return
    if not a.disponibilidade:
        print(json.dumps({"status": "sem_verificacao", "periodo": p["id"], "tipo": p["tipo"], "encontrados": len(todos),
                          "erro": "confira a disponibilidade dos links (comando verificar) e passe --disponibilidade"},
                         ensure_ascii=False))
        return
    obs = carregar_json(Path(a.disponibilidade), [])
    estado_disponibilidade(todos, obs)
    resumo = resumo_disp(todos)
    itens = [i for i in todos if i["disponibilidade"] == "disponivel"]
    if not itens:
        print(json.dumps({"status": "sem_disponiveis", "periodo": p["id"], "tipo": p["tipo"], **resumo}, ensure_ascii=False))
        return
    # Barreira de concentracao (LIMITES_E_SEGURANCA.md, secao 7, regra 6): site que nao e portal de referencia com
    # mais da metade do TOP (ou da lista) e suspeito: nao gera PDF. Sem a tabela de portais de referencia, tambem recusa.
    conc_top = concentracao_suspeita(itens[:p["top"]])
    conc_todos = concentracao_suspeita(itens)
    if "erro" in conc_top or conc_top["suspeitos"] or conc_todos["suspeitos"]:
        print(json.dumps({"status": "suspeito", "periodo": p["id"], "tipo": p["tipo"], "itens": len(itens),
                          "concentracao_top": conc_top, "concentracao_todos": conc_todos}, ensure_ascii=False))
        return
    pasta = Path(a.saida)
    pasta.mkdir(parents=True, exist_ok=True)
    pdf = pasta / f"relatorio-periodico-{p['id']}.pdf"
    build_pdf(p, itens, pdf, todos)
    print(json.dumps({"status": "ok", "pdf": str(pdf), "tipo": p["tipo"], "periodo": p["id"], "itens": len(itens), **resumo,
                      "bairros": len(heat(itens)), "tamanho_bytes": pdf.stat().st_size,
                      "por_portal": conc_top["por_site"]}, ensure_ascii=False))


def cmd_marcar(a: argparse.Namespace) -> None:
    """Subcomando `marcar`: registra o periodo como enviado (chamar so depois de o e-mail sair)."""
    periodo_por_id(a.periodo_id)
    est = carregar_json(ESTADO, {"enviados": {}})
    est["enviados"][a.periodo_id] = {"enviado_em": datetime.now().isoformat(timespec="seconds"), "run_id": a.run_id}
    salvar_estado(est)
    print(f"periodo {a.periodo_id} marcado como enviado")


def main() -> None:
    """Ponto de entrada da CLI (subcomandos descritos no docstring do modulo)."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pendentes")
    p.add_argument("--hoje")
    p.set_defaults(f=cmd_pendentes)
    p = sub.add_parser("gerar")
    p.add_argument("--periodo-id", required=True)
    p.add_argument("--saida", required=True)
    p.add_argument("--disponibilidade")
    p.add_argument("--hoje")
    p.set_defaults(f=cmd_gerar)
    p = sub.add_parser("verificar")
    p.add_argument("--periodo-id", required=True)
    p.add_argument("--hoje")
    p.set_defaults(f=cmd_verificar)
    p = sub.add_parser("marcar")
    p.add_argument("--periodo-id", required=True)
    p.add_argument("--run-id", required=True)
    p.set_defaults(f=cmd_marcar)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
