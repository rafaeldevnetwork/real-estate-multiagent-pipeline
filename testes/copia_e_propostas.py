#!/usr/bin/env python3
"""Cria uma copia do projeto e aplica nela propostas da curadoria, para testar ANTES de aplicar de verdade.

Uso:
  python testes/copia_e_propostas.py copiar  <pasta_destino>
  python testes/copia_e_propostas.py aplicar <pasta_da_copia> <propostas.json>

`copiar` copia o projeto sem logs, relatorios, memoria, backups e caches.
`aplicar` faz substituicao exata (trecho_atual deve existir uma unica vez) das propostas com
`aplicar: true`, so dentro da copia (recusa operar no projeto real) e imprime um JSON com o resultado.
"""
import json
import shutil
import sys
from pathlib import Path

RAIZ_REAL = Path(__file__).resolve().parent.parent
IGNORAR = {"logs", "relatorios", "memoria", "__pycache__", ".git", "backups"}


def copiar(destino):
    destino = Path(destino).resolve()
    if destino == RAIZ_REAL or RAIZ_REAL in destino.parents:
        sys.exit("Destino precisa ficar fora do projeto real.")

    def ignorar(pasta, nomes):
        return [n for n in nomes if n in IGNORAR]

    if destino.exists():
        shutil.rmtree(destino)
    shutil.copytree(RAIZ_REAL, destino, ignore=ignorar)
    print(f"copia criada em {destino}")


def aplicar(copia, propostas):
    copia = Path(copia).resolve()
    if copia == RAIZ_REAL or not (copia / ".claude").exists():
        sys.exit("Recuso: informe a pasta de uma COPIA do projeto (nunca o projeto real).")
    with open(propostas, encoding="utf-8") as f:
        lista = json.load(f).get("propostas", [])
    res = {"aplicadas": [], "falhas": []}
    for p in lista:
        if not p.get("aplicar", False):
            continue
        alvo = (copia / p["arquivo"]).resolve()
        if copia not in alvo.parents or not alvo.exists():
            res["falhas"].append({"id": p.get("id"), "motivo": "arquivo fora da copia ou inexistente"})
            continue
        bruto = alvo.read_bytes().decode("utf-8")
        crlf = "\r\n" in bruto
        texto = bruto.replace("\r\n", "\n")
        antigo = p["trecho_atual"].replace("\r\n", "\n")
        n = texto.count(antigo)
        if n != 1:
            res["falhas"].append({"id": p.get("id"), "motivo": f"trecho_atual aparece {n} vez(es) (precisa ser exatamente 1)"})
            continue
        texto = texto.replace(antigo, p["trecho_novo"].replace("\r\n", "\n"))
        alvo.write_bytes((texto.replace("\n", "\r\n") if crlf else texto).encode("utf-8"))
        res["aplicadas"].append(p.get("id"))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "copiar":
        copiar(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "aplicar":
        aplicar(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
