"""Registro declarativo de conectores de editais (extensível para novas FAPs)."""

from __future__ import annotations

from typing import Type

from .base import BaseScraper
from .confap import CONFAPScraper
from .fapeal import FAPEALScraper
from .faps_nordeste import (
    FAPEMAScraper,
    FAPESBScraper,
    FAPESQScraper,
    FAPITECScraper,
)
from .pci_concursos import PCIConcursosScraper

# Ordem prioriza FAPEAL (foco inicial), seguida por CONFAP, FAPs do Nordeste e PCI Concursos.
# Para adicionar novas fundações (ex.: FAPESP, FAPEMIG, FAPERJ, CNPq, FINEP),
# basta implementar uma subclasse de BaseScraper ou WordPressFAPScraper e registrá-la aqui.
SCRAPER_REGISTRY: dict[str, Type[BaseScraper]] = {
    "fapeal": FAPEALScraper,
    "confap": CONFAPScraper,
    "fapesb": FAPESBScraper,
    "fapema": FAPEMAScraper,
    "fapitec": FAPITECScraper,
    "fapesq": FAPESQScraper,
    "pci": PCIConcursosScraper,
}

SOURCE_ALIASES: dict[str, list[str]] = {
    "all": ["fapeal", "confap", "fapesb", "fapema", "fapitec", "fapesq", "pci"],
    "faps": ["fapeal", "confap", "fapesb", "fapema", "fapitec", "fapesq"],
    "nordeste": ["fapeal", "fapesb", "fapema", "fapitec", "fapesq"],
}


def resolver_fontes(spec: str) -> list[str]:
    """Resolve uma string de seleção CLI (ex.: 'all', 'faps', 'fapeal,confap')."""
    if not spec or not spec.strip():
        return list(SOURCE_ALIASES["all"])

    resolvidas: list[str] = []
    for token in spec.split(","):
        chave = token.strip().lower()
        if not chave:
            continue
        if chave in SOURCE_ALIASES:
            for item in SOURCE_ALIASES[chave]:
                if item not in resolvidas:
                    resolvidas.append(item)
        elif chave in SCRAPER_REGISTRY:
            if chave not in resolvidas:
                resolvidas.append(chave)
        else:
            validas = sorted(list(SCRAPER_REGISTRY.keys()) + list(SOURCE_ALIASES.keys()))
            raise ValueError(f"Fonte desconhecida '{chave}'. Opções válidas: {', '.join(validas)}")
    return resolvidas
