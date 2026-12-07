#!/usr/bin/env python3
"""Memoria de imoveis ja vistos entre execucoes (evita repetir resultados).

Guarda so dados publicos de anuncios (link, portal, bairro, aluguel, status).
Nada de e-mail, telefone ou endereco do usuario: o perfil da busca e um hash.

Comandos (entradas em arquivos JSON, para evitar problemas de aspas no shell):
  perfil     --cidade C --bairro B --tipo T --quartos N --pets sim|nao   -> imprime o perfil_id
  chave      <link>                                                      -> imprime a chave canonica do anuncio
  consultar  --perfil P --teto N --arquivo itens.json                    -> classifica itens (novos / reavaliar / ignorar)
  registrar  --perfil P --run-id R [--teto N] --arquivo regs.json        -> grava ou atualiza (tambem serve para mudar status)
  resumo     [--perfil P]                                                -> contagens por status
  importar   --perfil P --run-id R --status S --arquivo dados.json       -> importa os imoveis de um relatorio antigo
  purgar-lista-negra --run-id R                                          -> rebaixa a "descartado/lista_negra" tudo que veio de site da lista negra

Lista negra (LIMITES_E_SEGURANCA.md, secao 7; scripts/lista_negra.py): "consultar" devolve esses links em
"lista_negra" (nao abrir), "registrar" nunca grava status de aprovado/pendente para eles (forca
descartado/lista_negra) e entradas com motivo lista_negra nao contam como duplicado nem como "ja validado".

itens.json:  [{"link": "...", "aluguel": 1200, "bairro": "...", "quartos": 2}, ...]   (bairro e quartos opcionais:
             com eles o script acusa "possiveis_duplicados" de outro portal: mesmo bairro, aluguel e quartos)
regs.json:   [{"link": "...", "portal": "...", "titulo": "...", "bairro": "...", "aluguel": 1200,
               "status": "descartado|reprovado_logistica|validado|apresentado|aprovado|enviado|candidato",
               "motivo": "..."}, ...]   (so "link" e "status" sao obrigatorios)

Regras: memoria vale 14 dias desde a ultima vez que o anuncio foi visto; registros com mais de 60 dias
sem serem vistos sao apagados. Reavalia quando o aluguel mudou, a execucao anterior nao terminou,
o descarte foi por "acima_do_teto" e o teto subiu, ou a memoria expirou.

Variavel de ambiente MEMORIA_ARQ troca o arquivo (uso em testes).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lista_negra import bloqueado_item, carregar as carregar_lista_negra  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ARQ = Path(os.environ.get("MEMORIA_ARQ") or RAIZ / "memoria" / "imoveis_vistos.json")
TTL_DIAS = 14
PURGA_DIAS = 60
STATUS_VALIDOS = {"candidato", "descartado", "reprovado_logistica", "validado", "apresentado", "aprovado", "enviado"}
APRESENTADOS = {"apresentado", "aprovado", "enviado"}
PENDENTES = {"candidato", "validado"}
CAMPOS = ("portal", "link", "titulo", "bairro", "aluguel", "quartos", "endereco", "area_m2", "status", "motivo",
          "distancia_km", "tempo_transporte_min", "imobiliaria", "nota_seguranca")
# campos de dados de rota/imobiliaria que nunca sobrevivem num registro de site da lista negra
CAMPOS_ALIMENTAM_RELATORIO = ("distancia_km", "tempo_transporte_min", "imobiliaria", "nota_seguranca")
# campos do dados.json de um relatorio -> campos da memoria (usados por "importar")
EXTRAS_IMPORT = {"distancia_km": "distancia_km", "tempo_transporte_min": "tempo_transporte_min",
                 "imobiliaria_nome": "imobiliaria", "seguranca_nota": "nota_seguranca"}
# (trecho do host, regex do ID no caminho, prefixo da chave canonica); VivaReal e Zap compartilham inventario
PADROES_CHAVE = (
    ("quintoandar", r"/imovel/(\d+)", "quintoandar"),
    ("vivareal", r"id-(\d+)", "zapviva"),
    ("zapimoveis", r"id-(\d+)", "zapviva"),
    ("chavesnamao", r"/id-(\d+)", "chavesnamao"),
    ("imovelweb", r"-(\d{6,})\.html", "imovelweb"),
    ("olx", r"-(\d{6,})(?:/|$)", "olx"),
)


def agora() -> str:
    """Timestamp ISO local, em segundos."""
    return datetime.now().isoformat(timespec="seconds")


def carregar() -> dict[str, Any]:
    """Le a memoria (estrutura vazia se o arquivo ainda nao existe)."""
    if ARQ.exists():
        with open(ARQ, encoding="utf-8") as f:
            return json.load(f)
    return {"versao": 1, "imoveis": {}}


def salvar(db: dict[str, Any]) -> None:
    """Apaga registros nao vistos ha mais de PURGA_DIAS e grava a memoria de forma atomica (tmp + replace)."""
    limite = datetime.now() - timedelta(days=PURGA_DIAS)
    db["imoveis"] = {k: v for k, v in db["imoveis"].items()
                     if datetime.fromisoformat(v["ultima_vez"]) >= limite}
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ARQ.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=1)
        os.replace(tmp, ARQ)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)  # nao deixa .tmp orfao se a gravacao falhar
        raise


def norm(s: object) -> str:
    """Minusculo, sem acento, espacos colapsados: base estavel para hashes de perfil e impressao digital."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def chave(link: str) -> str:
    """Chave canonica do anuncio: `<portal>:<id>` para portais conhecidos, senao `url:<host>:<sha1 do caminho>`."""
    p = urlparse(link.strip())
    host = p.netloc.lower().removeprefix("www.")
    path = p.path
    for trecho, regex, prefixo in PADROES_CHAVE:
        if trecho in host:
            m = re.search(regex, path)
            if m:
                return f"{prefixo}:{m.group(1)}"
    h = hashlib.sha1((host + path.rstrip("/")).encode()).hexdigest()[:12]
    return f"url:{host}:{h}"


def impressao(r: dict[str, Any]) -> str | None:
    """Impressao digital (bairro + aluguel + quartos) para achar o mesmo imovel em portais diferentes."""
    try:
        if not r.get("bairro") or r.get("aluguel") is None or r.get("quartos") is None:
            return None
        bairro = norm(re.sub(r"\(.*?\)", "", str(r["bairro"])))
        base = f"{bairro}|{round(float(r['aluguel']))}|{int(r['quartos'])}"
        return hashlib.sha1(base.encode()).hexdigest()[:12]
    except (TypeError, ValueError):
        return None


def dinheiro(v: object) -> str:
    """Formata valor em reais, sem centavos (usado nos motivos de reavaliacao)."""
    return f"R$ {float(v):.0f}"  # type: ignore[arg-type]


def cmd_perfil(a: argparse.Namespace) -> None:
    """Subcomando `perfil`: imprime o perfil_id (hash de cidade, bairro, tipo, quartos e pets sim/nao)."""
    base = "|".join([norm(a.cidade), norm(a.bairro), norm(a.tipo), str(a.quartos),
                     "pets" if a.pets == "sim" else "sempets"])
    print(hashlib.sha1(base.encode()).hexdigest()[:10])


def cmd_chave(a: argparse.Namespace) -> None:
    """Subcomando `chave`: imprime a chave canonica de um link."""
    print(chave(a.link))


def _mais_barato(novo: object, antigo: object) -> bool:
    """True se `novo` e menor que `antigo` (False quando algum e nulo ou nao numerico)."""
    try:
        return novo is not None and antigo is not None and float(novo) < float(antigo)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def cmd_consultar(a: argparse.Namespace) -> None:
    """Subcomando `consultar`: classifica itens em novos / possiveis_duplicados / reavaliar / ignorar / lista_negra.

    Efeito colateral intencional: itens ignorados tem `ultima_vez` e `vezes_visto` atualizados (renova a validade).
    """
    db = carregar()
    with open(a.arquivo, encoding="utf-8") as f:
        itens = json.load(f)
    teto = float(a.teto)
    negra = carregar_lista_negra()
    res: dict[str, Any] = {"novos": [], "possiveis_duplicados": [], "reavaliar": [], "ignorar": [], "lista_negra": []}
    for it in itens:
        neg = bloqueado_item(it, negra)
        if neg:  # site da lista negra: nunca abrir nem avaliar
            res["lista_negra"].append({"link": it["link"], "dominio": neg})
            continue
        k = chave(it["link"])
        ent = db["imoveis"].get(f"{a.perfil}|{k}")
        if ent is None:
            imp = impressao(it)
            dup = None
            if imp:
                dup = next((e for e in db["imoveis"].values()
                            if e["perfil"] == a.perfil and e.get("impressao") == imp and e["chave"] != k
                            and e.get("motivo") != "lista_negra"), None)
            if dup:
                res["possiveis_duplicados"].append({
                    "chave": k, "link": it["link"], "possivel_duplicado_de": dup["chave"],
                    "link_existente": dup.get("link"), "status_existente": dup["status"]})
            else:
                res["novos"].append({"chave": k, "link": it["link"]})
            continue
        dias = (datetime.now() - datetime.fromisoformat(ent["ultima_vez"])).days
        aluguel, antigo = it.get("aluguel"), ent.get("aluguel")
        motivo = None
        if dias > TTL_DIAS:
            motivo = f"memória expirada ({dias} dias sem ser vista)"
        elif aluguel is not None and antigo is not None and abs(float(aluguel) - float(antigo)) >= 1:
            motivo = f"preço alterado: {dinheiro(antigo)} -> {dinheiro(aluguel)}"
        elif ent["status"] == "reprovado_logistica" and ent.get("motivo") == "transporte_acima_de_20min":
            motivo = "cortado só pelo filtro de tempo de transporte (vale apenas com muitos resultados)"
        elif ent["status"] in PENDENTES:
            motivo = "execução anterior não concluída"
        elif ent["status"] == "descartado" and ent.get("motivo") == "acima_do_teto" \
                and teto > float(ent.get("teto_ref") or 0):
            motivo = "teto subiu desde o descarte"
        if motivo:
            res["reavaliar"].append({"chave": k, "link": it["link"], "motivo": motivo,
                                     "status_anterior": ent["status"],
                                     "preco_anterior": antigo, "preco_novo": aluguel,
                                     "mais_barato": _mais_barato(aluguel, antigo)})
        else:
            res["ignorar"].append({"chave": k, "link": it["link"], "status": ent["status"],
                                   "motivo": ent.get("motivo"), "primeira_vez": ent["primeira_vez"],
                                   "ja_validado_antes": ent["status"] in APRESENTADOS})
            ent["ultima_vez"] = agora()
            ent["vezes_visto"] = ent.get("vezes_visto", 0) + 1
    salvar(db)
    res["contagem"] = {k: len(v) for k, v in res.items() if isinstance(v, list)}
    res["ja_validados_antes"] = sum(1 for x in res["ignorar"] if x["ja_validado_antes"])
    print(json.dumps(res, ensure_ascii=False, indent=1))


def cmd_registrar(a: argparse.Namespace) -> None:
    """Subcomando `registrar`: grava/atualiza imoveis. Status invalido aborta (codigo 1); site da lista negra
    e forcado a descartado/lista_negra sem dados de rota ou imobiliaria."""
    db = carregar()
    with open(a.arquivo, encoding="utf-8") as f:
        regs = json.load(f)
    negra = carregar_lista_negra()
    for r in regs:
        if r.get("status") not in STATUS_VALIDOS:
            sys.exit(f"status inválido: {r.get('status')!r} (use um de {sorted(STATUS_VALIDOS)})")
        neg = bloqueado_item(r, negra)
        if neg:  # site da lista negra: nunca fica como aprovado/pendente nem alimenta relatórios
            print(f"AVISO lista negra ({neg}): {r['link']} gravado como descartado/lista_negra "
                  f"(status pedido: {r['status']})", file=sys.stderr)
            r = {c: v for c, v in r.items() if c not in CAMPOS_ALIMENTAM_RELATORIO}
            r.update({"status": "descartado", "motivo": "lista_negra"})
        k = chave(r["link"])
        key = f"{a.perfil}|{k}"
        ent = db["imoveis"].get(key)
        if ent is None:
            ent = {"chave": k, "perfil": a.perfil, "primeira_vez": agora(), "vezes_visto": 0}
            db["imoveis"][key] = ent
        if ent.get("run_id") != a.run_id:
            ent["vezes_visto"] += 1
        ent.update({c: r[c] for c in CAMPOS if c in r})
        imp = impressao(ent)
        if imp:
            ent["impressao"] = imp
        if "motivo" not in r:
            ent["motivo"] = None
        if a.teto is not None:
            ent["teto_ref"] = float(a.teto)
        ent["run_id"] = a.run_id
        ent["ultima_vez"] = agora()
    salvar(db)
    print(f"{len(regs)} registro(s) gravado(s); total na memória: {len(db['imoveis'])}")


def cmd_importar(a: argparse.Namespace) -> None:
    """Importa os imoveis de um dados.json antigo (relatorio) para a memoria, sem sobrescrever o que ja existe."""
    with open(a.arquivo, encoding="utf-8") as f:
        dados = json.load(f)
    try:
        quando = datetime.fromisoformat(str(dados.get("gerado_em")).replace(" ", "T")).isoformat(timespec="seconds")
    except ValueError:
        quando = agora()
    db = carregar()
    novos = existentes = 0
    for i in dados.get("imoveis", []):
        if not i.get("link"):
            continue
        k = chave(i["link"])
        key = f"{a.perfil}|{k}"
        if key in db["imoveis"]:
            existentes += 1
            ent = db["imoveis"][key]
            for c in ("quartos", "endereco", "bairro", "aluguel"):
                if ent.get(c) is None and i.get(c) is not None:
                    ent[c] = i[c]
            for orig, dest in EXTRAS_IMPORT.items():
                if ent.get(dest) is None and i.get(orig) is not None:
                    ent[dest] = i[orig]
        else:
            ent = {"chave": k, "perfil": a.perfil, "primeira_vez": quando, "vezes_visto": 1,
                   "portal": i.get("portal"), "link": i["link"], "titulo": i.get("titulo"),
                   "bairro": i.get("bairro"), "aluguel": i.get("aluguel"), "quartos": i.get("quartos"),
                   "endereco": i.get("endereco"), "status": a.status, "motivo": "importado",
                   "run_id": a.run_id, "ultima_vez": quando}
            for orig, dest in EXTRAS_IMPORT.items():
                if i.get(orig) is not None:
                    ent[dest] = i[orig]
            db["imoveis"][key] = ent
            novos += 1
        imp = impressao(ent)
        if imp:
            ent["impressao"] = imp
    salvar(db)
    print(f"importados: {novos} novo(s), {existentes} já estava(m) na memória; total: {len(db['imoveis'])}")


def cmd_purgar_lista_negra(a: argparse.Namespace) -> None:
    """Rebaixa a descartado/lista_negra tudo que ja esta na memoria vindo de site da lista negra (e tira
    distancia, imobiliaria e nota, para nao alimentar relatorios). Nao apaga: mantem o registro como evidencia."""
    db = carregar()
    negra = carregar_lista_negra()
    afetados = 0
    antes: dict[str, int] = {}
    for ent in db["imoveis"].values():
        if not bloqueado_item(ent, negra):
            continue
        if ent["status"] == "descartado" and ent.get("motivo") == "lista_negra":
            continue
        afetados += 1
        antes[ent["status"]] = antes.get(ent["status"], 0) + 1
        for c in (*CAMPOS_ALIMENTAM_RELATORIO, "impressao"):
            ent.pop(c, None)
        ent.update({"status": "descartado", "motivo": "lista_negra", "run_id": a.run_id,
                    "ultima_vez": agora()})
    salvar(db)
    print(json.dumps({"rebaixados": afetados, "status_anterior": antes, "total": len(db["imoveis"])},
                     ensure_ascii=False))


def cmd_resumo(a: argparse.Namespace) -> None:
    """Subcomando `resumo`: contagem de imoveis por status (opcionalmente de um so perfil)."""
    db = carregar()
    cont: dict[str, int] = {}
    for ent in db["imoveis"].values():
        if a.perfil and ent["perfil"] != a.perfil:
            continue
        cont[ent["status"]] = cont.get(ent["status"], 0) + 1
    print(json.dumps({"total": sum(cont.values()), "por_status": cont}, ensure_ascii=False))


def main() -> None:
    """Ponto de entrada da CLI (subcomandos descritos no docstring do modulo)."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("perfil")
    for n in ("cidade", "bairro", "tipo"):
        p.add_argument(f"--{n}", required=True)
    p.add_argument("--quartos", required=True, type=int)
    p.add_argument("--pets", required=True, choices=("sim", "nao"))
    p.set_defaults(f=cmd_perfil)

    p = sub.add_parser("chave")
    p.add_argument("link")
    p.set_defaults(f=cmd_chave)

    p = sub.add_parser("consultar")
    p.add_argument("--perfil", required=True)
    p.add_argument("--teto", required=True)
    p.add_argument("--arquivo", required=True)
    p.set_defaults(f=cmd_consultar)

    p = sub.add_parser("registrar")
    p.add_argument("--perfil", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--teto")
    p.add_argument("--arquivo", required=True)
    p.set_defaults(f=cmd_registrar)

    p = sub.add_parser("importar")
    p.add_argument("--perfil", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--status", required=True, choices=sorted(STATUS_VALIDOS))
    p.add_argument("--arquivo", required=True)
    p.set_defaults(f=cmd_importar)

    p = sub.add_parser("purgar-lista-negra")
    p.add_argument("--run-id", required=True)
    p.set_defaults(f=cmd_purgar_lista_negra)

    p = sub.add_parser("resumo")
    p.add_argument("--perfil")
    p.set_defaults(f=cmd_resumo)

    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
