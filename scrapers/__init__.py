"""Pacote modular de coletores de editais (FAPEAL, FAPs brasileiras, CONFAP e PCI Concursos)."""

from .models import Anexo, Edital

__all__ = ["Anexo", "Edital"]
