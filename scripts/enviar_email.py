#!/usr/bin/env python3
"""Envio de e-mail pela API do Postmark (substitui o conector Gmail; decisão do usuário, 2026-12-02).

Único ponto do projeto que lê o cofre (~/Cofre Postmark API/Cofre.txt, ou o caminho em COFRE_POSTMARK)
e fala com o Postmark. O token e o e-mail do remetente (From) NUNCA são impressos, gravados em log nem
passados a agentes: só este script os lê. Quem chama (o Secretário) informa apenas destinatários,
assunto, corpo e PDF.

Uso:
  python scripts/enviar_email.py --to a@x.com [--cc b@x.com --cc c@x.com] \
      --assunto "..." --corpo-html-arquivo corpo.html [--anexo relatorio.pdf] \
      --aprovacao "frase literal do usuário" [--dry-run]

  --dry-run: monta e valida o payload sem ler o cofre e sem rede (usado pela suíte de testes).

Regras (LIMITES_E_SEGURANCA.md, seção E-mail): 1 destinatário principal em "To", demais em "Cc",
nunca Bcc; PDF anexo de até 5 MB; exige --aprovacao; sem retentativa em outro canal.
Saída: JSON em uma linha, com e-mails mascarados. Código de saída 0 = enviado (ou dry-run ok), 1 = falha.
"""
from __future__ import annotations

import argparse
import base64
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, NoReturn

COFRE = os.environ.get("COFRE_POSTMARK") or os.path.expanduser("~/Cofre Postmark API/Cofre.txt")
URL = "https://api.postmarkapp.com/email"
TIMEOUT_S = 60
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
MAX_ANEXO = 5 * 1024 * 1024  # o Postmark aceita 10 MB no total; base64 incha ~33%
CHAVES_TOKEN = ("token", "server", "api", "chave", "key")
CHAVES_FROM = ("from", "remetente", "sender", "e-mail", "email", "mail")


def mascarar(e: object) -> str:
    """Mascara um e-mail para saída/log (`m***@dominio`); valor sem `@` vira `***`."""
    e = str(e)
    if "@" not in e:
        return "***"
    u, d = e.split("@", 1)
    return f"{u[:1]}***@{d}"


def sair(obj: dict[str, Any], codigo: int) -> NoReturn:
    """Imprime `obj` como JSON de uma linha (contrato com o Secretário) e encerra com `codigo`."""
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(codigo)


def ler_cofre() -> tuple[str, str]:
    """Devolve (token, from_). Aceita 'CHAVE: valor', 'CHAVE=valor' ou valores soltos, um por linha.

    Termina o processo com JSON de erro (código 1) se o cofre não puder ser lido ou estiver incompleto.
    As mensagens de erro nunca incluem o conteúdo do cofre.
    """
    try:
        txt = Path(COFRE).read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        sair({"status": "falhou", "erro": "cofre inacessivel"}, 1)
    pares: list[tuple[str, str]] = []
    soltos: list[str] = []
    for linha in txt.splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        m = re.match(r"^([^:=]{1,40})\s*[:=]\s*(.+)$", linha)
        if m and not linha.lower().startswith(("http://", "https://")):
            pares.append((m.group(1).strip().lower(), m.group(2).strip().strip("\"'")))
        else:
            soltos.append(linha.strip("\"'"))
    token: str | None = None
    from_: str | None = None
    for k, v in pares:
        if from_ is None and "@" in v and any(c in k for c in CHAVES_FROM) and not any(c in k for c in CHAVES_TOKEN):
            from_ = v
        elif token is None and any(c in k for c in CHAVES_TOKEN):
            token = v
    for v in soltos:  # valores sem chave: o que tem "@" é o From, o resto é o token
        if "@" in v and from_ is None:
            from_ = v
        elif "@" not in v and token is None:
            token = v
    if not token or not from_:
        sair({"status": "falhou", "erro": "cofre sem token ou sem remetente (arquivo vazio ou fora do formato)"}, 1)
    return token, from_


def montar(args: argparse.Namespace) -> tuple[dict[str, Any], list[str], list[dict[str, str]]]:
    """Valida os argumentos e monta o payload do Postmark (sem `From`, que só entra após ler o cofre).

    Devolve (payload, destinatários, anexos). Havendo qualquer erro de validação, todos são
    reportados de uma vez em JSON e o processo termina com código 1.
    """
    erros: list[str] = []
    destinos = [args.to] + list(args.cc or [])
    for e in destinos:
        if not EMAIL_RE.match(e or ""):
            erros.append("destinatario invalido")
    if len({e.lower() for e in destinos}) != len(destinos):
        erros.append("destinatario repetido")
    if not (args.aprovacao or "").strip():
        erros.append("sem aprovacao do usuario (--aprovacao)")
    if not (args.assunto or "").strip():
        erros.append("sem assunto")
    corpo = ""
    if args.corpo_html_arquivo:
        try:
            corpo = Path(args.corpo_html_arquivo).read_text(encoding="utf-8")
        except OSError:
            erros.append("corpo inacessivel")
    if not corpo.strip():
        erros.append("corpo vazio")
    anexos: list[dict[str, str]] = []
    if args.anexo:
        dados: bytes | None
        try:
            dados = Path(args.anexo).read_bytes()
        except OSError:
            dados = None
            erros.append("anexo inacessivel")
        if dados is not None:
            if not dados.startswith(b"%PDF"):
                erros.append("anexo nao e PDF")
            if len(dados) > MAX_ANEXO:
                erros.append("anexo maior que 5 MB")
            anexos.append({"Name": os.path.basename(args.anexo), "Content": base64.b64encode(dados).decode("ascii"),
                           "ContentType": "application/pdf"})
    if erros:
        sair({"status": "falhou", "erro": "; ".join(sorted(set(erros)))}, 1)
    payload: dict[str, Any] = {"To": args.to, "Subject": args.assunto, "HtmlBody": corpo, "MessageStream": "outbound"}
    if args.cc:
        payload["Cc"] = ", ".join(args.cc)  # o campo do Postmark é "Cc" (maiúscula/minúscula exatas), lista separada por vírgula
    if anexos:
        payload["Attachments"] = anexos
    return payload, destinos, anexos


def main() -> None:
    """Ponto de entrada da CLI: valida, (opcionalmente) envia e imprime o resultado em JSON."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--to", required=True, help="destinatário principal")
    ap.add_argument("--cc", action="append", help="destinatário em cópia (repita para vários); nunca há Bcc")
    ap.add_argument("--assunto", required=True)
    ap.add_argument("--corpo-html-arquivo", required=True, help="arquivo .html com o corpo curto (os dados vão no PDF)")
    ap.add_argument("--anexo", help="PDF a anexar")
    ap.add_argument("--aprovacao", default="", help="frase literal do usuário que aprovou o envio (obrigatória)")
    ap.add_argument("--dry-run", action="store_true", help="valida e monta o payload sem cofre e sem rede")
    args = ap.parse_args()

    payload, destinos, anexos = montar(args)
    resumo = {"destinatarios_mascarados": [mascarar(e) for e in destinos], "anexos": len(anexos),
              "tamanho_pdf_bytes": sum(len(base64.b64decode(a["Content"])) for a in anexos)}
    if args.dry_run:
        sair({"status": "dry_run_ok", **resumo, "campos": sorted(payload)}, 0)

    token, from_ = ler_cofre()
    payload["From"] = from_
    req = urllib.request.Request(
        URL, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json", "X-Postmark-Server-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            resp = json.loads(r.read().decode("utf-8", errors="replace") or "{}")
    except urllib.error.HTTPError as e:
        try:
            resp = json.loads(e.read().decode("utf-8", errors="replace"))
        except (OSError, http.client.HTTPException, ValueError):  # corpo do erro ilegível/truncado ou não-JSON: reporta só o código HTTP
            resp = {}
        sair({"status": "falhou", "http": e.code, "codigo_postmark": resp.get("ErrorCode"),
              "erro": str(resp.get("Message", "erro HTTP"))[:200], **resumo}, 1)
    except Exception as e:  # rede, DNS, timeout: reporta só o tipo, nunca a mensagem (pode conter o endpoint/cabeçalhos)
        sair({"status": "falhou", "erro": type(e).__name__, **resumo}, 1)
    if resp.get("ErrorCode", 0) != 0:
        sair({"status": "falhou", "codigo_postmark": resp.get("ErrorCode"), "erro": str(resp.get("Message", ""))[:200], **resumo}, 1)
    sair({"status": "enviado", "id_mensagem": resp.get("MessageID", ""), "enviado_em": resp.get("SubmittedAt", ""), **resumo}, 0)


if __name__ == "__main__":
    main()
