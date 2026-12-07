#!/usr/bin/env python3
"""Gera o PDF do relatorio de imoveis a partir de um dados.json.

Uso: python scripts/gerar_pdf.py <dados.json> <saida.pdf>

O PDF e propositalmente leve (sem imagens, fontes padrao) para poder ser
anexado ao e-mail em base64 sem custo excessivo. O diretorio de saida e criado se nao existir.

Codigos de saida: 0 = PDF gerado; 1 = uso incorreto ou lista negra ilegivel; 2 = algum imovel
pertence a um site da lista negra (nenhum PDF e gerado; ver LIMITES_E_SEGURANCA.md, secao 7).
Dependencia externa: reportlab (ver requirements.txt).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ND = "não informado"
TEL_ND = "não informado publicamente (o número completo só aparece atrás do formulário de contato do portal)"
LARGURA_UTIL_MM = 277  # A4 paisagem (297 mm) menos as margens laterais de 10 mm
LARGURAS_COMPARATIVO = [9, 50, 23, 25, 22, 42, 15, 38, 22, 18]  # pesos relativos das colunas da tabela comparativa
ENTRADA_ROTULOS = {
    "independente": "entrada independente",
    "nao_informada": "entrada NÃO confirmada",
    "nao_confirmada": "entrada NÃO confirmada",
}
PETS_ROTULOS = {"aceita": "aceita animais", "nao_confirmado": "NÃO confirmado", "nao_informado": "NÃO confirmado"}


def nd(v: Any) -> Any:
    """Valor, ou 'não informado' quando nulo/vazio."""
    return ND if v is None or v == "" else v


def esc(v: Any) -> str:
    """Texto seguro para Paragraph (XML escapado), com 'não informado' para nulo/vazio."""
    return escape(str(nd(v)))


def tel(v: Any) -> str:
    """Telefone da imobiliaria; sinaliza quando o portal so exibe um trecho do numero."""
    if v is None or v == "":
        return TEL_ND
    s = str(v)
    if "…" in s or "..." in s:
        return escape(s) + " <i>(trecho visível; número completo oculto no portal)</i>"
    return escape(s)


def vagas(v: Any) -> str:
    """Vagas de garagem; vazio significa que o criterio nao exige vaga."""
    return "sem exigência" if v is None or v == "" else esc(v)


def money(v: Any) -> str:
    """Valor em reais com separador de milhar por ponto, sem centavos."""
    if v is None or v == "":
        return ND
    try:
        return "R$ " + f"{float(v):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return esc(v)


def minutes(v: Any) -> str:
    """Minutos como 'N min' ou 'XhYY' a partir de 60 min."""
    if v is None or v == "":
        return ND
    v = int(v)
    return f"{v // 60}h{v % 60:02d}" if v >= 60 else f"{v} min"


def link(url: str | None, text: Any = None) -> str:
    """Hiperlink clicavel (href escapado); sem URL devolve so o texto."""
    if not url:
        return esc(text)
    return f'<a href="{escape(url, {chr(34): "&quot;"})}" color="#1a56b0">{esc(text or url)}</a>'


def fonte_tel(i: dict[str, Any]) -> str:
    """Anotacao da fonte do telefone pesquisado (vazia se nao ha telefone ou fonte)."""
    f = i.get("imobiliaria_telefone_fonte")
    if not f or not i.get("imobiliaria_telefone"):
        return ""
    return f" <i>(fonte: {escape(str(f))})</i>"


def anunciante(i: dict[str, Any]) -> str:
    """Destaque de anúncio direto com o proprietário (pedido do usuário, 2026-12-02)."""
    return "<b>DIRETO COM O PROPRIETÁRIO</b>" if i.get("anunciante_tipo") == "proprietario" else ""


def origem(i: dict[str, Any]) -> str:
    """Aviso quando a distância foi estimada por ponto de referência, rua ou bairro (imobiliárias)."""
    if not i.get("origem_aproximada"):
        return ""
    return escape(str(i.get("alerta_origem") or "distância estimada por localização aproximada: confirmar o endereço com a imobiliária"))


def entrada(i: dict[str, Any]) -> str:
    """Rotulo da situacao da entrada (relevante para quem tem pets); vazio se nao informada."""
    st = i.get("entrada_status")
    if st is None or st == "":
        return ""
    txt = ENTRADA_ROTULOS.get(st, escape(str(st)))
    if i.get("entrada_area_comum"):
        txt += "; área comum (vila/condomínio)"
    return txt


def contato_imobiliaria(i: dict[str, Any]) -> str:
    """Contato público pesquisado da imobiliária (campos opcionais; ausente = não informado)."""
    tels = i.get("imobiliaria_telefones") or []
    if isinstance(tels, str):
        tels = [tels]
    site = i.get("imobiliaria_site")
    fontes = "; ".join(link(f.get("link"), f.get("titulo")) for f in (i.get("imobiliaria_fontes") or []))
    partes = [
        f"Endereço: {esc(i.get('imobiliaria_endereco'))}",
        f"Telefones: {esc(', '.join(str(t) for t in tels)) if tels else 'não informado publicamente'}",
        f"Site: {link(site) if site else 'não informado publicamente'}",
        f"CRECI: {esc(i.get('imobiliaria_creci'))}",
    ]
    if i.get("imobiliaria_horario"):
        partes.append(f"Horário: {esc(i.get('imobiliaria_horario'))}")
    txt = "<b>Contato da imobiliária (pesquisa pública):</b> " + " | ".join(partes)
    if i.get("imobiliaria_confianca"):
        txt += f" | Confiança: {esc(i.get('imobiliaria_confianca'))}"
    if fontes:
        txt += f"<br/>Fontes do contato: {fontes}"
    return txt


def reduzido(i: dict[str, Any], curto: bool) -> str:
    """Selo 'PREÇO REDUZIDO' (com o valor anterior, se houver); `curto` usa quebra de linha em vez de separador."""
    if not i.get("preco_reduzido"):
        return ""
    ant = f" (antes {money(i.get('preco_anterior'))})" if i.get("preco_anterior") else ""
    return f"<br/><b>PREÇO REDUZIDO</b>{ant}" if curto else f" | <b>PREÇO REDUZIDO</b>{ant}"


def _criterios_html(c: dict[str, Any]) -> str:
    """Linha de criterios da busca exibida no topo do relatorio."""
    return (
        f"<b>Destino (referência):</b> {esc(c.get('destino'))} &nbsp;|&nbsp; "
        f"<b>Tipo:</b> {esc(c.get('tipo_imovel'))} &nbsp;|&nbsp; "
        f"<b>Quartos (mín.):</b> {esc(c.get('quartos'))} &nbsp;|&nbsp; "
        f"<b>Vagas:</b> {vagas(c.get('vagas'))} &nbsp;|&nbsp; "
        f"<b>Pets:</b> {esc(c.get('pets'))}<br/>"
        f"<b>Teto de aluguel considerado:</b> {money(c.get('teto_aluguel_final'))} "
        f"(inicial {money(c.get('teto_aluguel_inicial'))}) &nbsp;|&nbsp; "
        f"<b>Raio máx.:</b> {esc(c.get('raio_max_km'))} km &nbsp;|&nbsp; "
        f"<b>Máx. linhas de ônibus:</b> {esc(c.get('max_linhas_onibus'))} &nbsp;|&nbsp; "
        f"<b>Horário de referência do trajeto:</b> {esc(c.get('horario_trajeto'))}"
    )


def _tabela_comparativo(imoveis: list[dict[str, Any]], cell: ParagraphStyle, head: ParagraphStyle) -> Table:
    """Tabela comparativa (uma linha por imovel), com cabecalho repetido a cada pagina."""
    header = ["#", "Imóvel", "Bairro", "Aluguel / Total", "Pets", "Imobiliária / contato",
              "Dist.", "A pé / Carro / Transp.", "Ônibus", "Segurança"]
    rows = [[Paragraph(h, head) for h in header]]
    for i in imoveis:
        onibus = f"{nd(i.get('linhas_onibus'))} linha(s)" + (", c/ integração" if i.get("integracao") else "")
        rows.append([
            Paragraph(esc(i.get("id")), cell),
            Paragraph(link(i.get("link"), i.get("titulo") or "Anúncio") + f"<br/>{esc(i.get('portal'))}", cell),
            Paragraph(esc(i.get("bairro")), cell),
            Paragraph(f"{money(i.get('aluguel'))}<br/><b>{money(i.get('total'))}</b>" + reduzido(i, True), cell),
            Paragraph(esc(i.get("pets_status")) + (f"<br/><i>{entrada(i)}</i>" if entrada(i) else ""), cell),
            Paragraph(f"{esc(i.get('imobiliaria_nome'))}<br/>{tel(i.get('imobiliaria_telefone'))}"
                      + (f"<br/>{anunciante(i)}" if anunciante(i) else ""), cell),
            Paragraph(f"{esc(i.get('distancia_km'))} km" + ("<br/><i>aprox.</i>" if i.get("origem_aproximada") else ""), cell),
            Paragraph(f"{minutes(i.get('tempo_a_pe_min'))} / {minutes(i.get('tempo_carro_min'))} / "
                      f"{minutes(i.get('tempo_transporte_min'))}", cell),
            Paragraph(onibus, cell),
            Paragraph(f"<b>{esc(i.get('seguranca_nota'))}</b>"
                      + ("<br/><i>sem dados suficientes</i>" if str(i.get('seguranca_nota')).upper().startswith("N/D") else ""),
                      cell),
        ])
    scale = LARGURA_UTIL_MM / sum(LARGURAS_COMPARATIVO)
    t = Table(rows, colWidths=[w * scale * mm for w in LARGURAS_COMPARATIVO], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9aa5b1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f9")]),
    ]))
    return t


def _bloco_detalhe(i: dict[str, Any], body: ParagraphStyle) -> KeepTogether:
    """Ficha detalhada de um imovel (mantida numa unica pagina)."""
    linhas = ", ".join(i.get("linhas_detalhe") or []) or ND
    fontes = "; ".join(link(f.get("link"), f.get("titulo")) for f in (i.get("seguranca_fontes") or [])) or ND
    bloco = [
        Paragraph(f"<b>#{esc(i.get('id'))} - {esc(i.get('titulo'))}</b> ({esc(i.get('bairro'))})", body),
        Paragraph(f"Anúncio: {link(i.get('link'))}", body),
        Paragraph(
            f"Endereço aproximado: {esc(i.get('endereco'))} | Quartos: {esc(i.get('quartos'))} | "
            f"Vagas: {esc(i.get('vagas'))} | Aluguel {money(i.get('aluguel'))}, condomínio {money(i.get('condominio'))}, "
            f"IPTU {money(i.get('iptu'))} = <b>{money(i.get('total'))}</b>" + reduzido(i, False), body),
        Paragraph(f"Pets: {esc(i.get('pets_status'))} - {esc(i.get('pets_evidencia'))}", body),
        Paragraph(f"Entrada: {entrada(i) or ND} - {esc(i.get('entrada_evidencia'))}", body),
        Paragraph(f"Imobiliária/anunciante: {esc(i.get('imobiliaria_nome'))} | "
                  f"Telefone: {tel(i.get('imobiliaria_telefone'))}{fonte_tel(i)}", body),
        *([Paragraph(f"{anunciante(i)}: anúncio direto, sem imobiliária. Nunca pague caução, depósito, taxa ou reserva antes de "
                     "visitar o imóvel e conferir a matrícula, o IPTU e o documento do proprietário; peça contrato por escrito.",
                     body)] if anunciante(i) else []),
        Paragraph(contato_imobiliaria(i), body),
        Paragraph(f"Trajeto: {esc(i.get('distancia_km'))} km | Ônibus: {esc(linhas)}"
                  + (f" | <b>Atenção:</b> {origem(i)}" if origem(i) else ""), body),
        Paragraph(f"Segurança (nota {esc(i.get('seguranca_nota'))}): {esc(i.get('seguranca_justificativa'))}", body),
        Paragraph(f"Fontes: {fontes}", body),
    ]
    if i.get("observacoes"):
        bloco.append(Paragraph(f"Observações: {esc(i.get('observacoes'))}", body))
    bloco.append(Spacer(1, 6))
    return KeepTogether(bloco)


def build(dados: dict[str, Any], saida: str | os.PathLike[str]) -> None:
    """Monta e grava o PDF em `saida` a partir do dict de `dados.json` (campos ausentes viram 'não informado').

    Normaliza `pets_status` dos imoveis em `dados` (efeito colateral em memoria, usado pelas duas secoes).
    """
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=16, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=3)
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=8.5, leading=11)
    cell = ParagraphStyle("cell", parent=body, fontSize=7.2, leading=9)
    head = ParagraphStyle("head", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")

    story: list[Any] = [Paragraph(esc(dados.get("titulo", "Relatório de imóveis para alugar")), h1)]
    story.append(Paragraph(f"Gerado em {esc(dados.get('gerado_em'))}", body))
    story += [Spacer(1, 4), Paragraph(_criterios_html(dados.get("criterios", {})), body), Spacer(1, 6)]

    imoveis = dados.get("imoveis", [])
    for i in imoveis:
        i["pets_status"] = PETS_ROTULOS.get(i.get("pets_status"), i.get("pets_status"))
    story += [Paragraph("Comparativo", h2), _tabela_comparativo(imoveis, cell, head)]

    story.append(CondPageBreak(70 * mm))
    story.append(Paragraph("Detalhes por imóvel", h2))
    story += [_bloco_detalhe(i, body) for i in imoveis]

    story.append(Paragraph("Ressalvas", h2))
    for r in dados.get("ressalvas", []):
        story.append(Paragraph("- " + esc(r), body))

    def rodape(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawRightString(landscape(A4)[0] - 10 * mm, 6 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(saida), pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                            topMargin=10 * mm, bottomMargin=12 * mm, title="Relatório de imóveis para alugar")
    doc.build(story, onFirstPage=rodape, onLaterPages=rodape)


def main(argv: list[str] | None = None) -> None:
    """CLI: valida contra a lista negra e gera o PDF (ver docstring do modulo para os codigos de saida)."""
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        sys.exit("Uso: python scripts/gerar_pdf.py <dados.json> <saida.pdf>")
    entrada_json, saida = argv
    with open(entrada_json, encoding="utf-8") as f:
        dados = json.load(f)
    # Barreira da lista negra (LIMITES_E_SEGURANCA.md, secao 7): imovel de site da lista nunca vira PDF.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lista_negra import bloqueado_item, carregar as carregar_lista_negra
    negra = carregar_lista_negra()
    barrados = [(i.get("id"), i.get("link"), bloqueado_item(i, negra)) for i in dados.get("imoveis", [])
                if bloqueado_item(i, negra)]
    if barrados:
        for iid, url, dom in barrados:
            print(f"BLOQUEADO (lista negra, {dom}): imóvel {iid} {url}", file=sys.stderr)
        sys.exit(2)
    Path(saida).parent.mkdir(parents=True, exist_ok=True)  # unico ajuste de comportamento do refino: cria o diretorio de saida
    build(dados, saida)
    print(f"PDF gerado: {saida}")


if __name__ == "__main__":
    main()
