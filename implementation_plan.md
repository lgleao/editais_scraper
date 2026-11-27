# Plano de Implementação — Melhorias para FAPEAL e Fundações de Apoio à Pesquisa (FAPs)

## Goal Description

Evoluir o projeto **Rastreia Editais** ([scraper.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scraper.py), [index.html](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/index.html), [app.js](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/app.js)) de um coletor monolítico voltado apenas a concursos públicos (PCI Concursos) para um **portal estático unificado de Editais de Pesquisa/Fomento e Concursos Públicos**, mantendo arquitetura leve (Python + JSON + HTML/JS) com foco inicial profundo na **FAPEAL (Alagoas)** e arquitetura modular preparada para o ecossistema brasileiro de FAPs (**CONFAP + Nordeste** inicialmente).

### Problemas atuais identificados na auditoria do repositório
1. **Fonte única:** apenas `pciconcursos.com.br` é coletado; não há suporte à FAPEAL nem a nenhuma outra FAP.
2. **Bugs na coleta atual:**
   - Registros duplicados no [editais.json](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/editais.json) (ex.: `Com1ºDN`, `EBSERH`, `IBGE`, `TRF3` repetidos por ausência de deduplicação).
   - Regex de vagas trunca números com separador de milhar (`"27.279 vagas"` é salvo como `"279"`).
   - Classificador sem normalização de acentos (`"saude"`, `"educacao"` perdem termos como `"saúde"`, `"educação"`, `"inovação"`).
3. **Modelo de dados rígido:** voltado apenas a `salario` e `vagas`, incapaz de representar editais de pesquisa (status, nº do edital, prazo de submissão, valor de fomento/bolsas, elegibilidade, PDFs oficiais e retificações).
4. **Front-end limitado:** sem filtros por tipo (Fomento vs. Concurso), fonte/fundação ou status, sem exibição de PDFs/anexos, sem paginação (renderiza >1.000 cards simultaneamente) e sem sanitização de HTML (`escapeHtml`).

### Descobertas técnicas validadas nos portais reais
- **FAPEAL (AL):** utiliza WordPress com **WP REST API aberta** (`/wp-json/wp/v2/posts` e `/wp-json/wp/v2/categories`), categorias oficiais estruturadas (`chamadas-abertas` [id `61`], `editais-vigentes` [id `48`], `editais-encerrados` [id `47`], `editais` [id `46`], `internacional` [ids `1302`/`1303`/`1304`], `resultados` [id `59`], anos `2026`/`2025`/`2024` — incluindo o slug atípico `204` para 2024) e PDFs oficiais extraíveis em `wp-content/uploads/`. Dentro de `chamadas-abertas`, a FAPEAL também publica resultados e listas de consultores, exigindo classificação de `subtipo`.
- **FAPESB (BA)** e **FAPEMA (MA):** também expõem **WP REST API aberta** com categorias de editais abertos/encerrados — podem compartilhar diretamente uma classe base `WordPressFAPScraper`.
- **CONFAP (Nacional/Internacional):** portal acessível em `https://confap.org.br/pt/editais` com páginas estruturadas `/pt/editais/<id>/<slug>`.
- **FAPITEC (SE):** HTML limpo em `https://fapitec.se.gov.br/editais-abertos/` e `/editais-em-andamento/`.
- **FAPESQ (PB):** portal Plone onde `/editais` raiz exige login, mas as listagens públicas ficam acessíveis em `https://fapesq.rpp.br/editais/2026/editais-2026` e `/noticias/editais-com-prazo-de-submissao-de-propostas-aberto`.

---

## User Review Required

> [!IMPORTANT]
> **Compatibilidade do `editais.json` e metadados de coleta (`meta.json`)**
> Para manter compatibilidade total com qualquer consumidor existente, `editais.json` continuará sendo um **array JSON na raiz**, acrescido dos novos campos estruturados de fomento (`tipo`, `subtipo`, `fonte`, `status`, `prazo_submissao`, `valor_fomento`, `elegibilidade`, `anexos`, etc.). Um segundo arquivo leve, `meta.json`, armazenará o resumo da execução (data/hora da última coleta, contagem por fonte e eventuais erros isolados de rede).

> [!IMPORTANT]
> **Dependências Python e extração de PDFs**
> O ambiente atual já possui `beautifulsoup4` e `/usr/bin/pdftotext`, mas não possui `pypdf` nem `pytest`. Ao aprovar o plano, adicionaremos um `requirements.txt` (incluindo `pypdf`, `requests`, `beautifulsoup4`, `cloudscraper` e `pytest`). O extrator de PDF usará **`pypdf` como engine primária** (portátil no GitHub Actions sem dependências de sistema) com **fallback automático para `pdftotext`**, além de **cache em disco** (`.cache/pdf_metadata.json`, ignorado no git) e limite configurável (`--max-pdfs`) para não sobrecarregar os servidores da FAPEAL nem deixar o CI lento.

> [!NOTE]
> **Resiliência por fonte (*Stale-While-Revalidate*)**
> Portais estaduais de FAPs sofrem instabilidades pontuais (ex.: timeouts ou TLS). Se uma fonte falhar durante a coleta, o orquestrador registrará o erro em `meta.json`, continuará coletando normalmente as demais fontes e **preservará os registros anteriores da fonte que falhou** (a partir do `editais.json` prévio) em vez de zerá-los.

---

## Arquitetura Proposta

```mermaid
flowchart TD
    CLI["scraper.py (CLI / Orquestrador)"] --> REG["scrapers/registry.py"]
    REG --> WP["WordPressFAPScraper (WP REST API + Fallback HTML)"]
    REG --> BASE["BaseScraper (HTTP + Retry + Timeout)"]

    WP --> FAPEAL["FAPEALScraper (AL) — Foco Fase 1"]
    WP --> FAPESB["FAPESBScraper (BA)"]
    WP --> FAPEMA["FAPEMAScraper (MA)"]

    BASE --> CONFAP["CONFAPScraper (Nacional/Internacional)"]
    BASE --> FAPITEC["FAPITECScraper (SE)"]
    BASE --> FAPESQ["FAPESQScraper (PB)"]
    BASE --> PCI["PCIConcursosScraper (Concursos)"]

    FAPEAL --> PIPE["Pipeline de Enriquecimento"]
    FAPESB --> PIPE
    FAPEMA --> PIPE
    CONFAP --> PIPE
    FAPITEC --> PIPE
    FAPESQ --> PIPE
    PCI --> PIPE

    PIPE --> PDF["pdf_extractor.py (pypdf / pdftotext + cache)"]
    PIPE --> CLS["classifier.py (sem acentos, subtipo, categorias)"]
    PIPE --> DEDUP["Deduplicador por ID/URL + Merge Stale-While-Revalidate"]

    DEDUP --> JSON["editais.json + meta.json"]
    JSON --> UI["Portal Unificado (index.html + app.js)"]
    GHA["GitHub Actions (cron diário opcional)"] --> CLI
```

---

## Proposed Changes

### 1. Núcleo de Dados, Conectores Base, Classificador e Extrator de PDF

#### [NEW] [__init__.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/__init__.py)
Inicialização do pacote modular `scrapers`.

#### [NEW] [models.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/models.py)
Define as dataclasses `Anexo` e `Edital` com serialização estável para `editais.json` e geração de ID determinístico (`sha1` de `fonte + link_canonico`) para eliminar duplicações.

```python
@dataclass
class Anexo:
    titulo: str
    url: str
    tipo: str = "anexo"  # edital | retificacao | resultado | formulario | anexo

@dataclass
class Edital:
    id: str
    titulo: str
    descricao: str
    link: str
    uf: str
    categorias: list[str]
    tipo: str                          # "fomento" | "concurso"
    subtipo: str                       # "edital" | "chamada" | "bolsa" | "resultado" | "retificacao" | "aviso" | "concurso"
    fonte: str                         # "FAPEAL", "CONFAP", "FAPESB", "FAPEMA", "FAPITEC", "FAPESQ", "PCI Concursos"
    orgao: str
    status: str = "nao_informado"      # "aberto" | "vigente" | "em_julgamento" | "encerrado" | "nao_informado"
    numero_edital: str | None = None
    data_publicacao: str | None = None # YYYY-MM-DD
    data_atualizacao: str | None = None
    prazo_submissao: str | None = None # YYYY-MM-DD ou texto resumido ("Fluxo contínuo")
    valor_fomento: str | None = None   # Ex.: "R$ 80.000,00" ou "R$ 2.100,00/mês"
    elegibilidade: list[str] = field(default_factory=list)
    modalidades: list[str] = field(default_factory=list)
    abrangencia: str = "estadual"      # "estadual" | "nacional" | "internacional"
    anexos: list[Anexo] = field(default_factory=list)
    pdf_extraido: bool = False
    # Campos mantidos para compatibilidade com concursos públicos (PCI)
    salario: str | None = None
    vagas: str | None = None
```

#### [NEW] [base.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/base.py)
- **`BaseScraper`**: gerencia sessão `requests.Session` com `HTTPAdapter` + `Retry` (backoff exponencial para `429/5xx`), headers consistentes, timeout configurável e interface padronizada `coletar(include_closed=False) -> list[Edital]`.
- **`WordPressFAPScraper(BaseScraper)`**: implementação reutilizável para qualquer FAP baseada em WordPress com REST API aberta (`FAPEAL`, `FAPESB`, `FAPEMA` e futuras FAPs):
  - Consulta `/wp-json/wp/v2/categories` para descobrir/validar IDs dinamicamente por slug (resiliente a mudanças de ID).
  - Pagina `/wp-json/wp/v2/posts` respeitando `X-WP-TotalPages` e limite de páginas configurável.
  - Decodifica entidades HTML (`html.unescape`), limpa snippets de texto com BeautifulSoup e extrai automaticamente todos os links `.pdf` / anexos do corpo `content.rendered`, classificando cada anexo (`edital`, `retificacao`, `resultado`, `anexo`).

#### [NEW] [classifier.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/classifier.py)
- Normalização Unicode sem acentos (`unicodedata.normalize("NFKD", ...)`).
- Extração de **número do edital** (ex.: `Edital Nº 06/2026`, `Chamada Pública 14/2026`, `Edital 01/2026`).
- Classificação de **subtipo** (`resultado`, `retificacao`, `bolsa`, `chamada`, `edital`, `aviso`) — essencial para separar resultados e listas de consultores publicados dentro das categorias de editais da FAPEAL.
- Classificação temática unificada:
  - **Fomento/Pesquisa:** `pesquisa`, `bolsas`, `inovacao`, `internacional`, `publicacao_eventos`, `resultados`.
  - **Concursos (mantidas e corrigidas com acentuação):** `saude`, `tecnologia`, `educacao`, `seguranca`, `geral`.
- Extração de **modalidades** (`Subvenção Econômica`, `Bolsa de Doutorado/Mestrado/IC`, `Auxílio à Pesquisa`, `Mobilidade Internacional`, `Publicação Científica`, `Inovação/Empreendedorismo`).

#### [NEW] [pdf_extractor.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/pdf_extractor.py)
Extrator de metadados de PDFs de editais de fomento, calibrado com o padrão real observado nos documentos da FAPEAL:
- **Engine dupla:** tenta `pypdf.PdfReader` em memória (`BytesIO`); se indisponível, recorre a `pdftotext - -` via `subprocess`.
- **Segurança e performance:** valida `Content-Type` / cabeçalho `%PDF-`, limita tamanho máximo (padrão `15 MB`), lê até as primeiras 20 páginas (onde concentram-se objeto, elegibilidade, recursos financeiros e cronograma) e salva resultados em cache local `.cache/pdf_metadata.json` indexado por URL.
- **Heurísticas de extração estruturada:**
  1. **Prazo de submissão (`prazo_submissao`):** busca janelas de texto próximas a termos de cronograma (`submissão`, `inscrições`, `recebimento de propostas`, `data limite`, `encerramento`, `até o dia`) extraindo datas `DD/MM/AAAA` ou `"Fluxo contínuo"` (priorizando datas futuras ou a maior data de submissão em retificações de cronograma).
  2. **Valores de fomento/bolsas (`valor_fomento`):** normaliza quebras de linha (`R$\s*[\d\.,]+(?:\s*(?:mil|milh[õo]es))?`) priorizando contextos de `valor global`, `recursos financeiros`, `subvenção`, `limite por proposta`, `valor da bolsa`, `mensalidade`.
  3. **Elegibilidade (`elegibilidade`):** analisa seções de `elegibilidade`, `requisitos`, `público-alvo`, `quem pode participar`, `proponente` e mapeia etiquetas padronizadas e legíveis (ex.: `Doutores`, `Mestres/Mestrandos`, `Doutorandos`, `Graduandos/IC`, `Pesquisadores vinculados a ICT`, `Startups/Empreendedores`, `Empresas/MEI`, `Instituições de Ensino/Pesquisa`).

---

### 2. Foco Inicial — Conector Especializado FAPEAL (Alagoas)

#### [NEW] [fapeal.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/fapeal.py)
Implementação dedicada `FAPEALScraper(WordPressFAPScraper)` para a **Fundação de Amparo à Pesquisa do Estado de Alagoas**:
- **Mapeamento validado de categorias da FAPEAL:**
  - `chamadas-abertas` (id `61`) → `status = "aberto"`
  - `editais-vigentes` (id `48`) → `status = "vigente"`
  - `editais-encerrados` (id `47`) → `status = "encerrado"` (coletados os mais recentes ou via `--include-closed`)
  - `internacional`, `internacional-internacional`, `internacional-2` → `abrangencia = "internacional"` + categoria `internacional`
  - `resultados` (id `59`) → `subtipo = "resultado"` + categoria `resultados`
  - Anos `2026`, `2025`, `2024` (tratando explicitamente o slug `204` encontrado no portal).
- **Seleção inteligente de PDF para enriquecimento:** quando um post da FAPEAL tem múltiplos anexos (como o *Edital Nº 06/2026 – Centelha 3 AL*, que possui *Resultado Final*, *2ª Retificação*, *1ª Retificação* e *Chamada Original*), o extrator prioriza:
  1. A **retificação mais recente do edital** (para capturar o cronograma atualizado);
  2. O **PDF do edital/chamada original** (para capturar valor de fomento e elegibilidade se a retificação for apenas de cronograma);
  3. Ignora PDFs puramente de lista nominal de aprovados na extração de valor/elegibilidade.
- **Fallback HTML:** caso `/wp-json/wp/v2/posts` retorne erro de rede/HTTP, executa raspagem direta de `https://www.fapeal.br/pesquisador/editais/` extraindo os blocos `Chamadas Abertas`, `Chamadas Internacionais` e `Editais Vigentes`.

---

### 3. Expansão — CONFAP, FAPs do Nordeste e Refatoração do PCI Concursos

#### [NEW] [confap.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/confap.py)
Conector `CONFAPScraper(BaseScraper)` para `https://confap.org.br/pt/editais`:
- Coleta a listagem de chamadas nacionais e internacionais conjuntas (`/pt/editais/<id>/<slug>`).
- Visita a página de detalhes de cada chamada ativa para extrair descrição limpa, status, datas/prazos, anexos PDF e `abrangencia` (`internacional` ou `nacional`, `uf = "Nacional/Geral"`).

#### [NEW] [faps_nordeste.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/faps_nordeste.py)
Conectores leves e isolados para as FAPs do Nordeste validadas na inspeção:
- **`FAPESBScraper(WordPressFAPScraper)` (BA):** `https://www.fapesb.ba.gov.br` — categorias `aberto` (id `11`), `edital` (id `1`), `bolsa` (id `15`), `resultado-edital` (id `16`).
- **`FAPEMAScraper(WordPressFAPScraper)` (MA):** `https://www.fapema.br` — categorias `editais-em-aberto` (id `22`), `editais-em-julgamento` (id `288`), `editais-encerrados` (id `23`).
- **`FAPITECScraper(BaseScraper)` (SE):** parsing HTML de `https://fapitec.se.gov.br/editais-abertos/` (`status="aberto"`) e `https://fapitec.se.gov.br/editais-em-andamento/` (`status="vigente"`).
- **`FAPESQScraper(BaseScraper)` (PB):** parsing HTML das rotas públicas `https://fapesq.rpp.br/editais/2026/editais-2026` e `https://fapesq.rpp.br/noticias/editais-com-prazo-de-submissao-de-propostas-aberto`.

#### [NEW] [pci_concursos.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/pci_concursos.py)
Migração do scraper atual do PCI Concursos para a nova arquitetura `BaseScraper`:
- Mantém `cloudscraper` para compatibilidade com proteção do PCI Concursos.
- **Corrige bug de vagas:** `r'(\d+(?:\.\d{3})*)\s*vagas?'` (captura `"27.279"` corretamente).
- **Extrai prazo de inscrição** já presente nos cards do PCI (`DD/MM/AAAA` → `prazo_submissao` em ISO `YYYY-MM-DD`).
- **Deduplica** concursos repetidos entre blocos/regiões usando o link canônico.
- Marca `tipo="concurso"`, `subtipo="concurso"`, `fonte="PCI Concursos"`, `status="aberto"`.

#### [NEW] [registry.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scrapers/registry.py)
Mapeamento central de conectores disponíveis (`fapeal`, `confap`, `fapesb`, `fapema`, `fapitec`, `fapesq`, `pci`) e grupos de atalho (`all`, `faps`, `nordeste`), documentando o padrão para inclusão futura de FAPESP, FAPEMIG, FAPERJ, CNPq e FINEP.

---

### 4. Orquestrador CLI, Dependências e Automação (GitHub Actions)

#### [MODIFY] [scraper.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/scraper.py)
Refatorado como orquestrador limpo com interface CLI (`argparse`), mantendo execução direta `python3 scraper.py` sem argumentos funcionando perfeitamente (padrão `--sources all`):
- `--sources`: lista separada por vírgula ou alias (`all`, `faps`, `nordeste`, `fapeal`, `pci`).
- `--max-pdfs`: limite de PDFs a processar por execução (padrão `40`; prioriza editais `aberto` e `vigente` da FAPEAL primeiro).
- `--no-pdf`: desabilita download/leitura de PDFs para execuções ultrarrápidas.
- `--include-closed`: inclui histórico maior de editais encerrados.
- Gera `editais.json` (ordenado com **FAPEAL e editais abertos/recentes bem indexados**, deduplicado) e `meta.json` (timestamp UTC/local, total por fonte, total por tipo e eventuais alertas de falha).
- Implementa **stale-while-revalidate**: se uma fonte falhar, reaproveita os itens dessa fonte presentes no `editais.json` anterior.

#### [NEW] [requirements.txt](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/requirements.txt)
Lista explícita de dependências: `requests`, `beautifulsoup4`, `cloudscraper`, `pypdf`, `pytest`.

#### [NEW] [.gitignore](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/.gitignore)
Ignora `.cache/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.venv/`, `venv/`.

#### [NEW] [update_editais.yml](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/.github/workflows/update_editais.yml)
Workflow opcional do GitHub Actions:
- Disparo agendado diário (`0 9 * * *` UTC = 06h BRT) + disparo manual (`workflow_dispatch` com input opcional de `sources`).
- Instala `requirements.txt`, executa `python scraper.py` e faz commit automático de `editais.json` e `meta.json` apenas se houver alterações.

---

### 5. Portal Unificado — Front-end Estático

#### [MODIFY] [index.html](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/index.html)
Evolução da interface para suportar com clareza editais de pesquisa/fomento e concursos no mesmo portal:
- **Cabeçalho com resumo dinâmico:** título, subtítulo e data/hora da última atualização (carregada de `meta.json`) + contadores rápidos (*FAPEAL*, *Outras FAPs*, *Concursos*).
- **Abas principais de tipo:** `Todos` | `Pesquisa & Fomento (FAPs)` | `Concursos Públicos` + atalho de destaque **`Foco: FAPEAL (AL)`**.
- **Barra de controles combináveis:**
  - Campo de busca textual (título, descrição, nº do edital, órgão, modalidades e elegibilidade — ignorando acentos).
  - Seletor de **Fonte/Fundação** (preenchido dinamicamente a partir dos dados).
  - Seletor de **Estado (UF)**.
  - Seletor de **Status** (`Todos`, `Aberto`, `Vigente`, `Em julgamento`, `Encerrado`).
  - Seletor de **Ordenação** (`Mais recentes`, `Prazo mais próximo`, `A–Z`).
- **Botões de categoria contextuais:** ajustados conforme a aba ativa (`Pesquisa`, `Bolsas`, `Inovação`, `Internacional`, `Publicação/Eventos`, `Resultados`, `Tecnologia`, `Saúde`, `Educação`, `Segurança`).
- **Estilos dos cards enriquecidos:**
  - Badges semânticos por **Fonte** (destaque visual para `FAPEAL`), **UF**, **Status** (verde `Aberto`, azul `Vigente`, âmbar `Em julgamento`, cinza `Encerrado`) e **Subtipo** (`Resultado`, `Retificação`, `Edital`).
  - Bloco de metadados adaptativo:
    - Para **Fomento (FAPs):** exibe `Nº do Edital`, `Prazo`, `Fomento/Bolsa`, `Publicação`, chips de `Elegibilidade` e seção compacta de **PDFs e Retificações** clicáveis diretamente no card.
    - Para **Concursos (PCI):** exibe `Salário`, `Vagas` e `Inscrições até`.
- **Paginação progressiva ("Carregar mais"):** exibe 24 cards iniciais por página para manter o navegador instantâneo mesmo com mais de 1.000 editais.

#### [MODIFY] [app.js](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/app.js)
- Carrega `editais.json` e `meta.json` em paralelo (degradação graciosa caso `meta.json` não exista).
- Normalização de texto sem acentos (`normalize('NFD').replace(/[\u0300-\u036f]/g, '')`) para buscas precisas em português.
- Sanitização de strings dinâmicas via `escapeHtml()` e validação de URLs (`http://` / `https://`) antes de injetar no DOM.
- Sincronização de estado de filtros (Aba + Fonte + UF + Status + Categoria + Busca + Ordenação) e renderização paginada.

---

### 6. Testes Automatizados

#### [NEW] [test_classifier.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/tests/test_classifier.py)
Testa normalização sem acentos, classificação de categorias de pesquisa e concursos, extração de `numero_edital` e detecção de `subtipo` (`edital`, `resultado`, `retificacao`, `aviso`).

#### [NEW] [test_pdf_extractor.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/tests/test_pdf_extractor.py)
Testa parsing de prazos de cronograma, valores globais/bolsas (incluindo quebras de linha após `R$`), fluxo contínuo e etiquetas de elegibilidade usando trechos realistas de editais da FAPEAL — 100% offline.

#### [NEW] [test_fapeal_scraper.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/tests/test_fapeal_scraper.py)
Testa o `FAPEALScraper` com payloads simulados idênticos aos da WP REST API real da FAPEAL: mapeamento de status (`chamadas-abertas` vs `editais-vigentes` vs `editais-encerrados`), slug `204` de 2024, separação de resultados/listas, priorização de PDFs de retificação e fallback HTML.

#### [NEW] [test_pipeline.py](file:///home/lgleao/Desktop/Projetos/Editais/editais_scraper/tests/test_pipeline.py)
Testa correção do bug `27.279 vagas` no PCI Concursos, deduplicação global por ID/link, merge *stale-while-revalidate* quando uma fonte falha e compatibilidade do schema gerado em `editais.json`.

---

## Verification Plan

### Automated Tests
Após a implementação, executaremos a suíte completa de testes unitários offline:
```bash
pytest -v
```

E validações de integração real (CLI):
1. **Foco FAPEAL com extração de PDFs:**
   ```bash
   python3 scraper.py --sources fapeal --max-pdfs 8
   ```
   Verificar: contagem > 0, presença de `status`, `numero_edital`, `anexos` (PDFs), campos `prazo_submissao`/`valor_fomento`/`elegibilidade` preenchidos nos editais analisados e criação do cache `.cache/pdf_metadata.json`.
2. **Coleta unificada multi-fonte:**
   ```bash
   python3 scraper.py --sources all --max-pdfs 15
   ```
   Verificar: zero registros duplicados em `editais.json`, presença de itens de `FAPEAL`, `CONFAP`, FAPs do Nordeste e `PCI Concursos`, ausência do bug `"279"` para `"27.279 vagas"` e integridade de `meta.json`.

### Manual Verification
1. Subir um servidor estático local na raiz do projeto:
   ```bash
   python3 -m http.server 8000
   ```
2. Abrir `http://localhost:8000` no navegador e validar:
   - Alternância entre as abas **Todos**, **Pesquisa & Fomento (FAPs)**, **Concursos Públicos** e o atalho **Foco: FAPEAL (AL)**.
   - Filtros combinados (Busca sem acento, Fonte, UF, Status, Categoria e Ordenação).
   - Exibição dos cards da **FAPEAL** com badges de status, número do edital, prazo, fomento, elegibilidade e links diretos de PDFs/retificações abrindo em nova aba.
   - Botão **Carregar mais** e layout responsivo em tela estreita (mobile), sem erros no console do navegador.
