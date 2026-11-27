"""Extração resiliente de metadados (prazos, valores e elegibilidade) de PDFs de editais."""

from __future__ import annotations

from datetime import date, datetime
import io
import json
import os
import re
import shutil
import subprocess
from typing import Any

import requests

from .classifier import normalizar_espacos, remover_acentos

try:
    from pypdf import PdfReader  # type: ignore
except ImportError:  # pragma: no cover - fallback para pdftotext quando pypdf não instalado
    PdfReader = None


MAX_PDF_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_PDF_PAGES = 20

MESES_PT = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}


def extrair_texto_pdf_bytes(data: bytes, max_pages: int = MAX_PDF_PAGES) -> str:
    """Extrai texto de bytes de PDF usando pypdf (primário) ou pdftotext (fallback)."""
    if not data or not data[:8].lstrip().startswith(b"%PDF-"):
        return ""

    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(data))
            paginas = reader.pages[:max_pages]
            partes = [p.extract_text() or "" for p in paginas]
            texto = "\n".join(partes).strip()
            if texto:
                return texto
        except Exception:
            pass

    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", "-l", str(max_pages), "-", "-"],
                input=data,
                capture_output=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout.decode("utf-8", errors="ignore").strip()
        except Exception:
            pass

    return ""


def _parse_datas_pt(texto: str) -> list[date]:
    """Extrai datas válidas DD/MM/AAAA ou 'DD de <mês> de AAAA'."""
    encontradas: list[date] = []
    # Formato numérico DD/MM/AAAA ou DD/MM/AA
    for d, m, y in re.findall(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", texto):
        di, mi, yi = int(d), int(m), int(y)
        if yi < 100:
            yi += 2000
        if 2020 <= yi <= 2035:
            try:
                encontradas.append(date(yi, mi, di))
            except ValueError:
                pass

    # Formato extenso "15 de outubro de 2026"
    sem_acento = remover_acentos(texto)
    for d, mes_nome, y in re.findall(
        r"\b(\d{1,2})\s+de\s+([a-z]+)\s+de\s+(20\d{2})\b", sem_acento
    ):
        mi = MESES_PT.get(mes_nome)
        if mi:
            try:
                encontradas.append(date(int(y), mi, int(d)))
            except ValueError:
                pass
    return encontradas


def _extrair_prazo_submissao(texto: str, referencia_hoje: date | None = None) -> str | None:
    """Identifica prazo de submissão/inscrição no texto de um edital ou PDF."""
    if not texto:
        return None
    limpo = normalizar_espacos(texto)
    sem_acento = remover_acentos(limpo)

    if re.search(r"\b(fluxo\s+continuo|demanda\s+continua|recebimento\s+continuo)\b", sem_acento):
        return "Fluxo contínuo"

    hoje = referencia_hoje or date.today()
    candidatos_submissao: list[date] = []
    candidatos_cronograma: list[date] = []

    # 1. Janelas específicas próximas a palavras de submissão / inscrição / prazo limite
    padrao_submissao = (
        r"(?:submissao(?:\s+de\s+propostas?)?|inscric(?:ao|oes)|"
        r"recebimento(?:\s+de\s+propostas?)?|envio\s+de\s+propostas?|"
        r"prazo\s+(?:final|limite)|encerramento\s+das\s+inscricoes|"
        r"propostas?\s+(?:ate|poderao\s+ser\s+enviadas\s+ate)|"
        r"deadline|closing\s+date)"
    )
    padrao_corte = re.compile(
        r"\b(?:resultado|divulgacao|homologacao|contratacao|julgamento|recurso|implantacao)\b"
    )

    # Primeiro analisa linha a linha (preserva linhas de tabelas de cronograma)
    for linha in texto.splitlines():
        linha_norm = remover_acentos(normalizar_espacos(linha))
        if not linha_norm:
            continue
        m_sub = re.search(padrao_submissao, linha_norm)
        if m_sub:
            trecho = linha_norm[m_sub.start() :]
            m_corte = padrao_corte.search(trecho)
            if m_corte:
                trecho = trecho[: m_corte.start()]
            datas = _parse_datas_pt(trecho)
            if datas:
                candidatos_submissao.append(max(datas))

    # Se não encontrou na mesma linha, usa janela no texto colapsado parando antes de outras etapas
    if not candidatos_submissao:
        for match in re.finditer(padrao_submissao, sem_acento):
            inicio = max(0, match.start() - 30)
            fim = min(len(sem_acento), match.end() + 120)
            trecho = sem_acento[inicio:fim]
            pos_rel = match.end() - inicio
            m_corte = padrao_corte.search(trecho, pos_rel)
            if m_corte:
                trecho = trecho[: m_corte.start()]
            datas = _parse_datas_pt(trecho)
            if datas:
                candidatos_submissao.append(max(datas))

    if candidatos_submissao:
        futuros = [d for d in candidatos_submissao if d >= hoje]
        escolhido = min(futuros) if futuros else max(candidatos_submissao)
        return escolhido.strftime("%Y-%m-%d")

    # 2. Fallback: bloco de cronograma geral
    for match in re.finditer(r"\bcronograma\b", sem_acento):
        trecho = sem_acento[match.start() : min(len(sem_acento), match.start() + 900)]
        candidatos_cronograma.extend(_parse_datas_pt(trecho))

    if candidatos_cronograma:
        futuros = [d for d in candidatos_cronograma if d >= hoje]
        escolhido = min(futuros) if futuros else max(candidatos_cronograma)
        return escolhido.strftime("%Y-%m-%d")

    return None


def _parse_valor_br(raw_num: str, multiplicador: str | None = None) -> float | None:
    """Converte string monetária brasileira em float para comparação/filtragem."""
    try:
        limpo = raw_num.strip()
        if "," in limpo:
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            # Ex.: "100.000" -> 100000
            if re.match(r"^\d{1,3}(\.\d{3})+$", limpo):
                limpo = limpo.replace(".", "")
        val = float(limpo)
        if multiplicador:
            mult = remover_acentos(multiplicador)
            if "milh" in mult:
                val *= 1_000_000
            elif "mil" in mult:
                val *= 1_000
        return val
    except ValueError:
        return None


def _extrair_valor_fomento(texto: str) -> str | None:
    """Extrai o valor principal de fomento, subvenção ou bolsa mencionado no texto."""
    if not texto:
        return None
    limpo = normalizar_espacos(texto)
    sem_acento = remover_acentos(limpo)

    padrao_dinheiro = re.compile(
        r"r\$\s*([\d\.,]+)(?:\s*(milh(?:[aã]o|[oõ]es)|mil))?(?:\s*(?:/\s*m[eê]s|mensa(?:l|is)))?",
        re.IGNORECASE,
    )

    # Prioridade 1: valores próximos a termos explícitos de recursos/bolsa/subvenção
    padrao_contexto = (
        r"(?:valor\s+global|recursos?\s+financeiros?|montante|orcamento|"
        r"subvencao\s+economica|limite\s+(?:maximo\s+)?por\s+proposta|"
        r"apoio\s+financeiro|teto\s+de|valor\s+da\s+bolsa|bolsa\s+(?:mensal|no\s+valor)|"
        r"financiamento\s+de|ate\s+r\$)"
    )
    matches_prioritarios: list[tuple[float, str]] = []
    for ctx in re.finditer(padrao_contexto, sem_acento):
        inicio = max(0, ctx.start() - 30)
        fim = min(len(limpo), ctx.end() + 140)
        trecho = limpo[inicio:fim]
        for m in padrao_dinheiro.finditer(trecho):
            num_str = m.group(1).rstrip(".,")
            mult = m.group(2)
            val = _parse_valor_br(num_str, mult)
            if val is not None and val >= 200:
                formatado = f"R$ {num_str}" + (f" {mult}" if mult else "")
                if re.search(r"(?:/\s*m[eê]s|mensa)", m.group(0), re.IGNORECASE):
                    formatado += "/mês"
                matches_prioritarios.append((val, formatado))

    if matches_prioritarios:
        # Prefere o maior valor contextual (normalmente valor global ou teto por projeto)
        matches_prioritarios.sort(key=lambda item: item[0], reverse=True)
        return matches_prioritarios[0][1]

    # Prioridade 2: qualquer menção R$ >= 500 (evita taxas de inscrição pequenas)
    gerais: list[tuple[float, str]] = []
    for m in padrao_dinheiro.finditer(limpo):
        num_str = m.group(1).rstrip(".,")
        mult = m.group(2)
        val = _parse_valor_br(num_str, mult)
        if val is not None and val >= 500:
            formatado = f"R$ {num_str}" + (f" {mult}" if mult else "")
            gerais.append((val, formatado))

    if gerais:
        gerais.sort(key=lambda item: item[0], reverse=True)
        return gerais[0][1]

    return None


def _extrair_elegibilidade(texto: str) -> list[str]:
    """Identifica público-alvo e requisitos de elegibilidade em editais de pesquisa."""
    if not texto:
        return []
    sem_acento = remover_acentos(normalizar_espacos(texto))

    # Recorta abertura + janelas relevantes de elegibilidade/requisitos para reduzir falsos positivos
    trechos: list[str] = [sem_acento[:450]]
    for match in re.finditer(
        r"\b(elegibilidade|requisitos|publico[\-\s]alvo|quem\s+pode|proponente|"
        r"destina[\-\s]se|condicoes\s+de\s+participacao|beneficiarios)\b",
        sem_acento,
    ):
        inicio = max(0, match.start() - 120)
        trechos.append(sem_acento[inicio : min(len(sem_acento), match.start() + 900)])

    alvo = " ".join(trechos) if len(trechos) > 1 else sem_acento[:3500]

    regras = [
        ("Doutores", [r"\btitulo\s+de\s+doutor", r"\bdoutores?\b", r"\bpos-doutor"]),
        ("Doutorandos", [r"\bdoutorand[oa]s?\b", r"\balun[oa]s?\s+de\s+doutorado\b"]),
        ("Mestres / Mestrandos", [r"\bmestres?\b", r"\bmestrand[oa]s?\b", r"\bmestrado\b"]),
        ("Graduandos / IC", [r"\bgraduand[oa]s?\b", r"\bestudantes?\s+de\s+graduacao\b", r"\biniciacao\s+cientifica\b"]),
        ("Pesquisadores (ICT)", [r"\bpesquisador", r"\bict\b", r"\binstituicao\s+cientifica", r"\bvinculo\s+empregaticio"]),
        ("Startups / Empreendedores", [r"\bstartup", r"\bempreendedor", r"\bideias?\s+inovadoras?\b", r"\bcentelha\b"]),
        ("Empresas / MEI", [r"\bempresas?\s+brasileiras?\b", r"\bmicro\s+e\s+pequenas?\s+empresas?\b", r"\bpessoa\s+juridica\b", r"\bmei\b"]),
        ("Docentes / Professores", [r"\bdocentes?\b", r"\bprofessores?\b"]),
    ]

    etiquetas: list[str] = []
    for label, padroes in regras:
        if any(re.search(p, alvo) for p in padroes):
            etiquetas.append(label)
    return etiquetas[:5]


def extrair_metadados_texto_pdf(
    texto: str,
    referencia_hoje: date | None = None,
) -> dict[str, Any]:
    """Função pura que extrai prazo, valor de fomento e elegibilidade de texto de PDF."""
    return {
        "prazo_submissao": _extrair_prazo_submissao(texto, referencia_hoje=referencia_hoje),
        "valor_fomento": _extrair_valor_fomento(texto),
        "elegibilidade": _extrair_elegibilidade(texto),
    }


class PDFMetadataExtractor:
    """Baixa, extrai e faz cache em disco de metadados de PDFs de editais."""

    def __init__(
        self,
        cache_path: str | None = None,
        session: requests.Session | None = None,
        timeout: int = 20,
        max_bytes: int = MAX_PDF_BYTES,
    ) -> None:
        self.cache_path = cache_path
        self.session = session or requests.Session()
        self.session.headers.setdefault(
            "User-Agent",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        )
        self.timeout = timeout
        self.max_bytes = max_bytes
        self._cache: dict[str, dict[str, Any]] = self._carregar_cache()

    def _carregar_cache(self) -> dict[str, dict[str, Any]]:
        if not self.cache_path or not os.path.exists(self.cache_path):
            return {}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def salvar_cache(self) -> None:
        if not self.cache_path:
            return
        os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(self._cache, f, ensure_ascii=False, indent=2)

    def extrair_de_url(self, url: str) -> dict[str, Any] | None:
        """Retorna metadados do PDF (do cache local ou via download + extração)."""
        if not url:
            return None
        if url in self._cache:
            return self._cache[url]

        try:
            resp = self.session.get(url, timeout=self.timeout, stream=True)
            if resp.status_code != 200:
                return None

            content_len = resp.headers.get("Content-Length")
            if content_len and int(content_len) > self.max_bytes:
                return None

            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                total += len(chunk)
                if total > self.max_bytes:
                    return None
                chunks.append(chunk)
            data = b"".join(chunks)
        except Exception:
            return None

        texto = extrair_texto_pdf_bytes(data)
        if not texto:
            return None

        meta = extrair_metadados_texto_pdf(texto)
        meta["extraido_em"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        self._cache[url] = meta
        return meta
