"""Orquestrador CLI do Rastreia Editais (FAPEAL, FAPs brasileiras, CONFAP e PCI Concursos)."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from typing import Any

from scrapers.base import STATUS_PRIORIDADE
from scrapers.fapeal import FAPEALScraper
from scrapers.models import Edital, normalizar_url
from scrapers.pdf_extractor import PDFMetadataExtractor
from scrapers.registry import SCRAPER_REGISTRY, resolver_fontes


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUTPUT = os.path.join(BASE_DIR, "editais.json")
DEFAULT_META_OUTPUT = os.path.join(BASE_DIR, "meta.json")
DEFAULT_PDF_CACHE = os.path.join(BASE_DIR, ".cache", "pdf_metadata.json")


def carregar_editais_existentes(caminho: str) -> list[Edital]:
    """Lê editais.json prévio (compatível com formato antigo e novo)."""
    if not os.path.exists(caminho):
        return []
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            bruto = json.load(f)
        if not isinstance(bruto, list):
            return []
        return [Edital.from_dict(item) for item in bruto if isinstance(item, dict)]
    except Exception as exc:
        print(f"⚠️  Não foi possível ler {caminho} prévio: {exc}")
        return []


def deduplicar_editais(editais: list[Edital]) -> list[Edital]:
    """Remove duplicatas por ID e por (fonte, URL normalizada), preservando o mais rico."""
    por_chave: dict[str, Edital] = {}
    for edital in editais:
        chave = f"{edital.fonte.lower()}|{normalizar_url(edital.link) or edital.id}"
        atual = por_chave.get(chave)
        if atual is None:
            por_chave[chave] = edital
            continue
        # Mantém o registro com status mais ativo, mais anexos ou PDF extraído
        score_novo = (
            STATUS_PRIORIDADE.get(edital.status, 0),
            1 if edital.pdf_extraido else 0,
            len(edital.anexos),
            1 if edital.prazo_submissao else 0,
        )
        score_atual = (
            STATUS_PRIORIDADE.get(atual.status, 0),
            1 if atual.pdf_extraido else 0,
            len(atual.anexos),
            1 if atual.prazo_submissao else 0,
        )
        if score_novo > score_atual:
            por_chave[chave] = edital
    return list(por_chave.values())


def enriquecer_com_pdfs(
    editais: list[Edital],
    extractor: PDFMetadataExtractor,
    max_pdfs: int = 40,
) -> int:
    """Enriquece editais de fomento (priorizando FAPEAL) com metadados extraídos de PDFs."""
    if max_pdfs <= 0:
        return 0

    def prioridade(e: Edital) -> tuple[int, int, int, str]:
        eh_fapeal = 1 if e.fonte == "FAPEAL" else 0
        ativo = 1 if e.status in {"aberto", "vigente"} else 0
        nao_resultado = 1 if e.subtipo not in {"resultado", "aviso"} else 0
        return (eh_fapeal, ativo, nao_resultado, e.data_publicacao or "")

    candidatos = [
        e for e in editais if e.tipo == "fomento" and any(".pdf" in a.url.lower() for a in e.anexos)
    ]
    candidatos.sort(key=prioridade, reverse=True)

    pdfs_analisados = 0
    for edital in candidatos:
        if pdfs_analisados >= max_pdfs:
            break

        urls_pdf = FAPEALScraper.selecionar_pdfs_prioritarios(edital)
        for pdf_url in urls_pdf:
            if pdfs_analisados >= max_pdfs:
                break
            meta = extractor.extrair_de_url(pdf_url)
            pdfs_analisados += 1
            if not meta:
                continue

            # Preenche campos faltantes ou atualiza prazo com retificação mais recente
            prazo_pdf = meta.get("prazo_submissao")
            if prazo_pdf and (not edital.prazo_submissao or pdf_url == urls_pdf[0]):
                edital.prazo_submissao = prazo_pdf

            valor_pdf = meta.get("valor_fomento")
            if valor_pdf and not edital.valor_fomento:
                edital.valor_fomento = valor_pdf

            eleg_pdf = meta.get("elegibilidade") or []
            if eleg_pdf:
                combinada = list(edital.elegibilidade)
                for item in eleg_pdf:
                    if item not in combinada:
                        combinada.append(item)
                edital.elegibilidade = combinada[:5]

            edital.pdf_extraido = True

            # Se já obtivemos todos os metadados principais, não precisa baixar um 2º PDF
            if edital.prazo_submissao and edital.valor_fomento and edital.elegibilidade:
                break

    extractor.salvar_cache()
    return pdfs_analisados


def ordenar_editais(editais: list[Edital]) -> list[Edital]:
    """Ordena o catálogo destacando FAPEAL, depois outras FAPs ativas e concursos."""

    def chave(e: Edital) -> tuple[int, int, int, str, str]:
        peso_tipo = 2 if e.fonte == "FAPEAL" else (1 if e.tipo == "fomento" else 0)
        peso_status = STATUS_PRIORIDADE.get(e.status, 0)
        peso_subtipo = 0 if e.subtipo in {"resultado", "aviso"} else 1
        data_ref = e.data_publicacao or e.prazo_submissao or ""
        return (peso_tipo, peso_status, peso_subtipo, data_ref, e.titulo.lower())

    return sorted(editais, key=chave, reverse=True)


def executar_pipeline(
    fontes: list[str],
    output_path: str = DEFAULT_OUTPUT,
    meta_path: str = DEFAULT_META_OUTPUT,
    pdf_cache_path: str = DEFAULT_PDF_CACHE,
    max_pdfs: int = 40,
    no_pdf: bool = False,
    include_closed: bool = False,
    replace_all: bool = False,
    registry: dict[str, Any] | None = None,
) -> tuple[list[Edital], dict[str, Any]]:
    """Executa a coleta multi-fonte com isolamento de falhas e stale-while-revalidate."""
    reg = registry or SCRAPER_REGISTRY
    existentes = carregar_editais_existentes(output_path)
    existentes_por_fonte: dict[str, list[Edital]] = {}
    for item in existentes:
        existentes_por_fonte.setdefault(item.fonte, []).append(item)

    coletados: list[Edital] = []
    fontes_nomes_executadas: set[str] = set()
    relatorio_fontes: dict[str, dict[str, Any]] = {}

    for slug in fontes:
        scraper_cls = reg[slug]
        scraper = scraper_cls()
        nome_fonte = scraper.fonte
        fontes_nomes_executadas.add(nome_fonte)
        print(f"-> Coletando {nome_fonte} ({slug})...")

        try:
            itens = scraper.coletar(include_closed=include_closed)
            if itens:
                coletados.extend(itens)
                relatorio_fontes[nome_fonte] = {
                    "slug": slug,
                    "status": "ok",
                    "quantidade": len(itens),
                }
                print(f"   ✓ {nome_fonte}: {len(itens)} registro(s) coletado(s).")
            else:
                previos = existentes_por_fonte.get(nome_fonte, [])
                if previos:
                    coletados.extend(previos)
                    relatorio_fontes[nome_fonte] = {
                        "slug": slug,
                        "status": "cache_preservado",
                        "quantidade": len(previos),
                        "aviso": "Coleta retornou 0 itens; registros anteriores preservados.",
                    }
                    print(f"   ⚠️  {nome_fonte}: 0 itens; preservados {len(previos)} anteriores.")
                else:
                    relatorio_fontes[nome_fonte] = {
                        "slug": slug,
                        "status": "vazio",
                        "quantidade": 0,
                    }
                    print(f"   ⚠️  {nome_fonte}: 0 registros encontrados.")
        except Exception as exc:
            previos = existentes_por_fonte.get(nome_fonte, [])
            if previos:
                coletados.extend(previos)
            relatorio_fontes[nome_fonte] = {
                "slug": slug,
                "status": "erro_cache_preservado" if previos else "erro",
                "quantidade": len(previos),
                "erro": str(exc),
            }
            print(f"   ✗ {nome_fonte}: erro ({exc}). Preservados {len(previos)} registros prévios.")

    # Preserva fontes não selecionadas quando executando coleta parcial (ex.: --sources fapeal)
    if not replace_all:
        for nome_fonte, itens_antigos in existentes_por_fonte.items():
            if nome_fonte not in fontes_nomes_executadas:
                coletados.extend(itens_antigos)

    editais_unicos = deduplicar_editais(coletados)

    pdfs_processados = 0
    if not no_pdf and max_pdfs > 0:
        print(f"-> Enriquecendo metadados de PDFs (limite: {max_pdfs})...")
        extractor = PDFMetadataExtractor(cache_path=pdf_cache_path)
        pdfs_processados = enriquecer_com_pdfs(editais_unicos, extractor, max_pdfs=max_pdfs)
        print(f"   ✓ {pdfs_processados} PDF(s) analisado(s) (com cache em disco).")

    editais_finais = ordenar_editais(editais_unicos)

    por_tipo = dict(Counter(e.tipo for e in editais_finais))
    por_fonte = dict(Counter(e.fonte for e in editais_finais))

    meta: dict[str, Any] = {
        "atualizado_em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_editais": len(editais_finais),
        "por_tipo": por_tipo,
        "por_fonte": por_fonte,
        "pdfs_processados": pdfs_processados,
        "fontes_execucao": relatorio_fontes,
    }

    if editais_finais or replace_all:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump([e.to_dict() for e in editais_finais], f, ensure_ascii=False, indent=2)
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        print(f"\n✅ {len(editais_finais)} editais salvos em {output_path} e resumo em {meta_path}.")

    return editais_finais, meta


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Rastreia Editais — Coletor unificado (FAPEAL, FAPs brasileiras, CONFAP e PCI Concursos)."
    )
    parser.add_argument(
        "--sources",
        default="all",
        help="Fontes ou aliases separados por vírgula (ex.: all, faps, nordeste, fapeal, fapeal,confap,pci).",
    )
    parser.add_argument(
        "--max-pdfs",
        type=int,
        default=40,
        help="Número máximo de PDFs de editais a analisar nesta execução (padrão: 40).",
    )
    parser.add_argument(
        "--no-pdf",
        action="store_true",
        help="Desativa a extração de metadados de PDFs para coleta rápida.",
    )
    parser.add_argument(
        "--include-closed",
        action="store_true",
        help="Inclui também editais encerrados recentes nas FAPs.",
    )
    parser.add_argument(
        "--replace-all",
        action="store_true",
        help="Substitui todo o editais.json apenas com as fontes selecionadas (sem mesclar fontes não executadas).",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="Caminho do arquivo JSON de saída (padrão: editais.json).",
    )
    parser.add_argument(
        "--meta-output",
        default=DEFAULT_META_OUTPUT,
        help="Caminho do arquivo de metadados da coleta (padrão: meta.json).",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    fontes = resolver_fontes(args.sources)
    print(f"Iniciando Rastreia Editais — fontes: {', '.join(fontes)}")
    executar_pipeline(
        fontes=fontes,
        output_path=args.output,
        meta_path=args.meta_output,
        max_pdfs=args.max_pdfs,
        no_pdf=args.no_pdf,
        include_closed=args.include_closed,
        replace_all=args.replace_all,
    )


if __name__ == "__main__":
    main()
