#!/usr/bin/env python3
"""Lista negra de sites (golpes e fontes nao confiaveis). 100% offline.

Fonte unica: tabela da secao 7 de LIMITES_E_SEGURANCA.md, entre os marcadores
<!-- LISTA_NEGRA:INICIO --> e <!-- LISTA_NEGRA:FIM -->. Este modulo so le; nunca altera a lista.

Uso:
  python scripts/lista_negra.py listar
  python scripts/lista_negra.py verificar <link-ou-dominio> [...]
  python scripts/lista_negra.py verificar --arquivo itens.json
      itens.json: lista de textos (links/dominios) ou de objetos com "link" (ou "url") e, opcionalmente, "portal"
      saida: JSON {"verificados": N, "bloqueados": [{"entrada", "dominio"}], "concentracao": {...}};
      codigos de saida: 0 = nada bloqueado e sem concentracao suspeita; 1 = algum item da lista negra (prevalece);
      2 = lista ilegivel; 3 = concentracao suspeita (um site fora dos portais de referencia com mais da metade dos
      itens). Com UM item so, qualquer site fora dos portais de referencia da 3 (1 de 1 = 100%): nesse caso o 3 so
      indica "nao e portal de referencia" (aplique a verificacao da secao 7, regra 4), nao que esteja na lista negra.
      Sem a tabela de portais de referencia a concentracao nao e calculada.
  python scripts/lista_negra.py verificar --arquivo itens.json --verificados mapeador.json
      (2026-12-02) Sites de imobiliarias que o mapeador-imobiliarias verificou (secao 8 de LIMITES_E_SEGURANCA.md)
      nao contam como "site suspeito" na concentracao (uma imobiliaria legitima pode ter a maioria dos candidatos
      de uma passada de imobiliarias). mapeador.json: lista de dominios ou objetos com "site"/"dominio", ou a saida
      do mapeador (chave "imobiliarias"). NUNCA isenta a lista negra: ela prevalece (codigo 1).

Casa o dominio e qualquer subdominio (www.deztop.com, m.deztop.com). Tambem bloqueia o item cujo nome de
portal seja o nome de um dominio da lista (ex.: portal "Deztop"). Se a lista nao puder ser lida, falha
(codigo 2): nunca segue "sem lista".

Variavel de ambiente LISTA_NEGRA_ARQ troca o arquivo de origem (uso em testes).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

RAIZ = Path(__file__).resolve().parent.parent
ARQ = Path(os.environ.get("LISTA_NEGRA_ARQ") or RAIZ / "LIMITES_E_SEGURANCA.md")
INICIO = "<!-- LISTA_NEGRA:INICIO -->"
FIM = "<!-- LISTA_NEGRA:FIM -->"
PORT_INI = "<!-- PORTAIS_REFERENCIA:INICIO -->"
PORT_FIM = "<!-- PORTAIS_REFERENCIA:FIM -->"
DOMINIO = re.compile(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$")
ENCURTADORES = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "cutt.ly", "is.gd", "rb.gy", "ow.ly", "tiny.cc",
                "shorturl.at", "lnkd.in"}
SUFIXOS_2 = ("com.br", "net.br", "org.br", "adv.br", "imb.br", "eti.br")  # sufixos de 2 niveis (site = 3 rotulos)


def _norm(s: object) -> str:
    """Minusculo, sem acento e so [a-z0-9]: forma comparavel de nomes de portal."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", s)


def host_de(texto: object) -> str | None:
    """Dominio (sem www.) de um link ou de um dominio solto; None se nao der para extrair."""
    t = str(texto or "").strip()
    if not t:
        return None
    h = urlparse(t if "//" in t else "//" + t).hostname
    return h.lower().removeprefix("www.") if h else None


def carregar() -> list[str]:
    """Lista de dominios da lista negra (minusculos, sem www.). Falha se a secao estiver ausente ou vazia."""
    try:
        texto = ARQ.read_text(encoding="utf-8")
    except OSError as e:
        sys.exit(f"lista negra ilegivel ({ARQ}): {e}")
    if INICIO not in texto or FIM not in texto:
        sys.exit(f"lista negra ausente: marcadores nao encontrados em {ARQ.name}")
    bloco = texto.split(INICIO, 1)[1].split(FIM, 1)[0]
    dominios: list[str] = []
    for linha in bloco.splitlines():
        if not linha.strip().startswith("|"):
            continue
        celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
        primeira = celulas[0].replace("`", "").strip().lower().removeprefix("www.")
        if DOMINIO.match(primeira) and primeira not in dominios:
            dominios.append(primeira)
    if not dominios:
        sys.exit(f"lista negra vazia em {ARQ.name}: confira a tabela da secao 7")
    return dominios


def _embutidos(link: object) -> list[str]:
    """Dominios escondidos no caminho ou nos parametros de um link (ex.: google.com/url?q=https://site.com/...)."""
    s = unquote(unquote(str(link or ""))).lower()
    p = urlparse(s if "//" in s else "//" + s)
    resto = f"{p.path}?{p.query}#{p.fragment}"
    return re.findall(r"(?<![a-z0-9.-])((?:[a-z0-9-]+\.)+[a-z]{2,})(?![a-z0-9-])", resto)


def bloqueado(link: object, dominios: list[str] | None = None) -> str | None:
    """Dominio da lista que casa com o link (ou dominio) dado, ou None. Cobre subdominio, ponto final
    ("deztop.com."), dominio escondido em parametros (google.com/url?q=...) e encurtadores, que nao sao
    verificaveis (devolve "encurtador:<host>")."""
    h = host_de(link)
    if not h:
        return None
    h = h.rstrip(".")
    if h in ENCURTADORES:
        return "encurtador:" + h
    dominios = dominios if dominios is not None else carregar()
    for cand in [h] + _embutidos(link):
        for d in dominios:
            if cand == d or cand.endswith("." + d):
                return d
    return None


def apelidos() -> dict[str, str]:
    """Nomes alternativos (entre aspas na 2a coluna da tabela da lista negra) com que o site aparece como
    'portal': {nome normalizado: dominio}. Arquivo ilegivel devolve {} (quem decide a falha e `carregar`)."""
    try:
        texto = ARQ.read_text(encoding="utf-8")
    except OSError:
        return {}
    bloco = texto.split(INICIO, 1)[-1].split(FIM, 1)[0]
    mapa: dict[str, str] = {}
    for linha in bloco.splitlines():
        if not linha.strip().startswith("|"):
            continue
        celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
        dom = celulas[0].replace("`", "").strip().lower().removeprefix("www.")
        if len(celulas) > 1 and DOMINIO.match(dom):
            for nome in re.findall(r'"([^"]+)"', celulas[1]):
                if _norm(nome):
                    mapa[_norm(nome)] = dom
    return mapa


def bloqueado_item(item: dict[str, Any], dominios: list[str] | None = None) -> str | None:
    """Para dict de imovel: casa pelo link/url, pelo site e pelas fontes da imobiliaria (links que vao ao PDF)
    e pelo nome do portal (nome do dominio ou apelido da tabela). Devolve o dominio ou None."""
    dominios = dominios if dominios is not None else carregar()
    campos = [item.get("link"), item.get("url"), item.get("imobiliaria_site")]
    for lista in ("imobiliaria_fontes", "seguranca_fontes"):
        for f in item.get(lista) or []:
            campos.append(f.get("link") if isinstance(f, dict) else f)
    for c in campos:
        d = bloqueado(c, dominios)
        if d:
            return d
    portal = _norm(item.get("portal") or "")
    if portal:
        for d in dominios:
            if portal == _norm(d.split(".")[0]):
                return d
        return apelidos().get(portal)
    return None


def cmd_listar(_a: argparse.Namespace) -> None:
    """Subcomando `listar`: imprime os dominios da lista negra como JSON."""
    print(json.dumps(carregar(), ensure_ascii=False))


def cmd_verificar(a: argparse.Namespace) -> None:
    """Subcomando `verificar`: imprime o JSON de resultado e sai com 0, 1 (lista negra) ou 3 (concentracao)."""
    dominios = carregar()
    entradas = list(a.itens)
    if a.arquivo:
        with open(a.arquivo, encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, dict):  # dados.json do relatorio (ou resposta do Cacador): usa a lista de imoveis
            dados = dados.get("imoveis") or dados.get("imoveis_aprovados") or []
        entradas += dados
    achados = []
    for e in entradas:
        d = bloqueado_item(e, dominios) if isinstance(e, dict) else bloqueado(e, dominios)
        if d:
            rotulo = (e.get("link") or e.get("url") or e.get("id") or e.get("portal")) if isinstance(e, dict) else e
            achados.append({"entrada": rotulo, "dominio": d})
    saida: dict[str, Any] = {"verificados": len(entradas), "bloqueados": achados}
    isentos = _verificados(a.verificados) if getattr(a, "verificados", None) else set()
    conc = concentracao_suspeita([e for e in entradas if isinstance(e, (dict, str))], isentos=isentos)  # links soltos tambem contam
    if conc.get("total"):
        saida["concentracao"] = conc
        if isentos:
            saida["verificados_isentos"] = sorted(isentos)  # regra 6 da secao 7: site fora dos portais de referencia com mais da metade
    print(json.dumps(saida, ensure_ascii=False))
    if achados:
        sys.exit(1)
    sys.exit(3 if conc.get("suspeitos") else 0)


def referencia() -> list[str]:
    """Dominios dos portais de referencia (tabela PORTAIS_REFERENCIA da secao 7); [] se a tabela nao existir."""
    try:
        texto = ARQ.read_text(encoding="utf-8")
    except OSError:
        return []
    if PORT_INI not in texto or PORT_FIM not in texto:
        return []
    doms: list[str] = []
    for linha in texto.split(PORT_INI, 1)[1].split(PORT_FIM, 1)[0].splitlines():
        if linha.strip().startswith("|"):
            c = linha.strip().strip("|").split("|")[0].replace("`", "").strip().lower().removeprefix("www.")
            if DOMINIO.match(c) and c not in doms:
                doms.append(c)
    return doms


def site_de(item: dict[str, Any] | str) -> str | None:
    """Site (dominio registrado) de um imovel pelo link; sem link, 'portal:<nome normalizado>'; None se nada."""
    h = host_de(item.get("link") or item.get("url")) if isinstance(item, dict) else host_de(item)
    if h:
        partes = h.rstrip(".").split(".")
        n = 3 if len(partes) >= 3 and ".".join(partes[-2:]) in SUFIXOS_2 else 2
        return ".".join(partes[-n:])
    portal = _norm(item.get("portal") or "") if isinstance(item, dict) else ""
    return "portal:" + portal if portal else None


def _verificados(arquivo: str) -> set[str]:
    """Dominios de imobiliarias verificadas pelo mapeador (nunca os da lista negra)."""
    try:
        with open(arquivo, encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        return set()
    if isinstance(dados, dict):
        dados = dados.get("imobiliarias") or dados.get("verificados") or []
    negra = carregar()
    out: set[str] = set()
    for e in dados if isinstance(dados, list) else []:
        bruto = e if isinstance(e, str) else (e.get("site") or e.get("dominio") or e.get("link") or "") if isinstance(e, dict) else ""
        h = host_de(bruto)
        if h and not bloqueado(h, negra):
            out.add(h)
    return out


def concentracao_suspeita(itens: list[Any], ref: list[str] | None = None,
                          isentos: set[str] | None = None) -> dict[str, Any]:
    """Regra de concentracao (secao 7, regra 6): site que nao e portal de referencia com mais da metade dos
    imoveis. Devolve {total, por_site, suspeitos: [{site, qtd, percentual}]}, ou {'erro': ...} se a tabela
    PORTAIS_REFERENCIA nao existir (quem a usa como barreira deve tratar 'erro' como falha)."""
    ref = ref if ref is not None else referencia()
    if not ref:
        return {"erro": "portais_de_referencia_ausentes"}
    nomes_ref = {_norm(r.split(".")[0]) for r in ref}
    por_site: dict[str, int] = {}
    for it in itens:
        s = site_de(it)
        if s:
            por_site[s] = por_site.get(s, 0) + 1
    total = sum(por_site.values())
    suspeitos = []
    for s, q in sorted(por_site.items(), key=lambda kv: -kv[1]):
        eh_ref = (s[7:] in nomes_ref) if s.startswith("portal:") else any(s == r or s.endswith("." + r) for r in ref)
        if not eh_ref and isentos and not s.startswith("portal:") and any(s == r or s.endswith("." + r) or r.endswith("." + s) for r in isentos):
            eh_ref = True
        if not eh_ref and q * 2 > total:
            suspeitos.append({"site": s, "qtd": q, "percentual": round(100 * q / total)})
    return {"total": total, "por_site": por_site, "suspeitos": suspeitos}


def main() -> None:
    """Ponto de entrada da CLI (`listar` e `verificar`)."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listar").set_defaults(f=cmd_listar)
    p = sub.add_parser("verificar")
    p.add_argument("itens", nargs="*")
    p.add_argument("--arquivo")
    p.add_argument("--verificados", help="saida do mapeador-imobiliarias (dominios verificados; isenta so da concentracao)")
    p.set_defaults(f=cmd_verificar)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
