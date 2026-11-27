const ITENS_POR_PAGINA = 24;

let todosEditais = [];
let metaColeta = null;
let filtradosAtuais = [];
let limiteExibicao = ITENS_POR_PAGINA;

let abaAtual = 'todos'; // 'todos' | 'fapeal' | 'fomento' | 'concurso'
let filtroCategoriaAtual = 'todos';

const container = document.getElementById('lista-concursos');
const inputBusca = document.getElementById('busca');
const selectFonte = document.getElementById('filtro-fonte');
const selectEstado = document.getElementById('filtro-estado');
const selectStatus = document.getElementById('filtro-status');
const selectOrdenacao = document.getElementById('ordenacao');
const containerFiltros = document.getElementById('botoes-filtro');
const containerAbas = document.getElementById('abas-tipo');
const contadorEl = document.getElementById('contador-resultados');
const btnLimpar = document.getElementById('btn-limpar');
const containerPaginacao = document.getElementById('container-paginacao');
const btnCarregarMais = document.getElementById('btn-carregar-mais');
const ultimaAtualizacaoEl = document.getElementById('ultima-atualizacao');
const kpisEl = document.getElementById('kpis-resumo');

const TODOS_ESTADOS = [
    'Nacional/Geral', 'AL', 'AC', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA',
    'MG', 'MS', 'MT', 'PA', 'PB', 'PE', 'PI', 'PR', 'RJ', 'RN', 'RO', 'RR',
    'RS', 'SC', 'SE', 'SP', 'TO'
];

const LABELS_CATEGORIA = {
    todos: 'Todas',
    pesquisa: 'Pesquisa',
    bolsas: 'Bolsas',
    inovacao: 'Inovação',
    internacional: 'Internacional',
    publicacao_eventos: 'Publicação / Eventos',
    resultados: 'Resultados',
    tecnologia: 'Tecnologia',
    saude: 'Saúde',
    educacao: 'Educação',
    seguranca: 'Segurança',
    geral: 'Geral'
};

const LABELS_STATUS = {
    aberto: 'Aberto',
    vigente: 'Vigente',
    em_julgamento: 'Em julgamento',
    encerrado: 'Encerrado',
    nao_informado: 'Status N/I'
};

const LABELS_ANEXO = {
    retificacao: 'Retificação',
    edital: 'Edital',
    resultado: 'Resultado',
    formulario: 'Formulário',
    anexo: 'PDF'
};

function normalizarTexto(str) {
    return String(str || '')
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase();
}

function escapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function safeUrl(url) {
    const u = String(url || '').trim();
    if (u.startsWith('https://') || u.startsWith('http://')) {
        return escapeHtml(u);
    }
    return '#';
}

function formatarDataBr(isoStr) {
    if (!isoStr) return null;
    if (!/^\d{4}-\d{2}-\d{2}/.test(isoStr)) return isoStr;
    const [ano, mes, dia] = isoStr.slice(0, 10).split('-');
    return `${dia}/${mes}/${ano}`;
}

function prazoProximo(prazoStr) {
    if (!prazoStr || !/^\d{4}-\d{2}-\d{2}$/.test(prazoStr)) return false;
    const hoje = new Date();
    hoje.setHours(0, 0, 0, 0);
    const prazo = new Date(`${prazoStr}T00:00:00`);
    const diffDias = (prazo - hoje) / (1000 * 60 * 60 * 24);
    return diffDias >= 0 && diffDias <= 15;
}

function normalizarRegistro(raw) {
    const tipo = raw.tipo || 'concurso';
    return {
        id: raw.id || `${raw.fonte || 'pci'}-${raw.link || raw.titulo}`,
        titulo: raw.titulo || 'Sem título',
        descricao: raw.descricao || '',
        link: raw.link || '#',
        uf: raw.uf || 'Nacional/Geral',
        categorias: Array.isArray(raw.categorias) && raw.categorias.length ? raw.categorias : ['geral'],
        tipo,
        subtipo: raw.subtipo || (tipo === 'concurso' ? 'concurso' : 'edital'),
        fonte: raw.fonte || 'PCI Concursos',
        orgao: raw.orgao || raw.fonte || '',
        status: raw.status || 'nao_informado',
        numero_edital: raw.numero_edital || null,
        data_publicacao: raw.data_publicacao || null,
        prazo_submissao: raw.prazo_submissao || null,
        valor_fomento: raw.valor_fomento || null,
        elegibilidade: Array.isArray(raw.elegibilidade) ? raw.elegibilidade : [],
        modalidades: Array.isArray(raw.modalidades) ? raw.modalidades : [],
        abrangencia: raw.abrangencia || 'nacional',
        anexos: Array.isArray(raw.anexos) ? raw.anexos : [],
        pdf_extraido: Boolean(raw.pdf_extraido),
        salario: raw.salario || null,
        vagas: raw.vagas || null
    };
}

async function carregarEditais() {
    try {
        const [respEditais, respMeta] = await Promise.all([
            fetch('./editais.json'),
            fetch('./meta.json').catch(() => null)
        ]);

        if (!respEditais.ok) {
            throw new Error(`HTTP ${respEditais.status}`);
        }
        const dadosBrutos = await respEditais.json();
        todosEditais = Array.isArray(dadosBrutos) ? dadosBrutos.map(normalizarRegistro) : [];

        if (respMeta && respMeta.ok) {
            metaColeta = await respMeta.json();
        }

        renderizarCabecalhoResumo();
        gerarOpcoesFontes();
        gerarOpcoesEstados();
        criarBotoesFiltro();
        processarExibicao(true);
    } catch (erro) {
        container.innerHTML = '<p class="estado-vazio">Erro ao carregar editais. Execute <code>python3 scraper.py</code> primeiro.</p>';
        ultimaAtualizacaoEl.textContent = 'Dados indisponíveis';
        console.error(erro);
    }
}

function renderizarCabecalhoResumo() {
    if (metaColeta && metaColeta.atualizado_em) {
        const dt = new Date(metaColeta.atualizado_em);
        const formatada = Number.isNaN(dt.getTime())
            ? metaColeta.atualizado_em
            : dt.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
        ultimaAtualizacaoEl.textContent = `Atualizado em ${formatada}`;
    } else {
        ultimaAtualizacaoEl.textContent = `${todosEditais.length} editais carregados`;
    }

    const totalFapeal = todosEditais.filter(e => e.fonte === 'FAPEAL').length;
    const totalOutrasFaps = todosEditais.filter(e => e.tipo === 'fomento' && e.fonte !== 'FAPEAL').length;
    const totalConcursos = todosEditais.filter(e => e.tipo === 'concurso').length;

    kpisEl.innerHTML = `
        <button type="button" class="kpi-pill" data-atalho="fapeal"><strong>${totalFapeal}</strong> FAPEAL (AL)</button>
        <button type="button" class="kpi-pill" data-atalho="fomento"><strong>${totalOutrasFaps}</strong> Outras FAPs / CONFAP</button>
        <button type="button" class="kpi-pill" data-atalho="concurso"><strong>${totalConcursos}</strong> Concursos Públicos</button>
    `;

    kpisEl.querySelectorAll('.kpi-pill').forEach(btn => {
        btn.addEventListener('click', () => selecionarAba(btn.dataset.atalho));
    });
}

function gerarOpcoesFontes() {
    const fontesSet = new Set(todosEditais.map(e => e.fonte));
    const ordemPreferencial = ['FAPEAL', 'CONFAP', 'FAPESB', 'FAPEMA', 'FAPITEC', 'FAPESQ', 'PCI Concursos'];
    const fontesOrdenadas = Array.from(fontesSet).sort((a, b) => {
        const ia = ordemPreferencial.indexOf(a);
        const ib = ordemPreferencial.indexOf(b);
        if (ia !== -1 && ib !== -1) return ia - ib;
        if (ia !== -1) return -1;
        if (ib !== -1) return 1;
        return a.localeCompare(b);
    });

    selectFonte.innerHTML = '<option value="todos">Todas as Fontes</option>';
    fontesOrdenadas.forEach(fonte => {
        const option = document.createElement('option');
        option.value = fonte;
        option.textContent = fonte;
        selectFonte.appendChild(option);
    });
}

function gerarOpcoesEstados() {
    selectEstado.innerHTML = '<option value="todos">Todos os Estados</option>';
    TODOS_ESTADOS.forEach(uf => {
        const option = document.createElement('option');
        option.value = uf;
        option.textContent = uf;
        selectEstado.appendChild(option);
    });
}

function obterCategoriasContextuais() {
    if (abaAtual === 'concurso') {
        return ['todos', 'geral', 'tecnologia', 'saude', 'educacao', 'seguranca'];
    }
    if (abaAtual === 'fapeal' || abaAtual === 'fomento') {
        return ['todos', 'pesquisa', 'bolsas', 'inovacao', 'internacional', 'publicacao_eventos', 'resultados'];
    }
    return ['todos', 'pesquisa', 'bolsas', 'inovacao', 'internacional', 'publicacao_eventos', 'tecnologia', 'saude', 'educacao', 'seguranca', 'resultados'];
}

function criarBotoesFiltro() {
    const categorias = obterCategoriasContextuais();
    if (!categorias.includes(filtroCategoriaAtual)) {
        filtroCategoriaAtual = 'todos';
    }
    containerFiltros.innerHTML = categorias.map(cat => `
        <button type="button" class="btn-filtro ${cat === filtroCategoriaAtual ? 'ativo' : ''}" data-cat="${escapeHtml(cat)}">
            ${escapeHtml(LABELS_CATEGORIA[cat] || cat)}
        </button>
    `).join('');

    containerFiltros.querySelectorAll('.btn-filtro').forEach(btn => {
        btn.addEventListener('click', () => {
            filtroCategoriaAtual = btn.dataset.cat;
            containerFiltros.querySelectorAll('.btn-filtro').forEach(b => b.classList.remove('ativo'));
            btn.classList.add('ativo');
            processarExibicao(true);
        });
    });
}

function selecionarAba(novaAba) {
    abaAtual = novaAba;
    containerAbas.querySelectorAll('.btn-aba').forEach(btn => {
        btn.classList.toggle('ativo', btn.dataset.aba === novaAba);
    });

    if (novaAba === 'fapeal') {
        selectFonte.value = 'FAPEAL';
    } else if (selectFonte.value === 'FAPEAL') {
        selectFonte.value = 'todos';
    }

    criarBotoesFiltro();
    processarExibicao(true);
}

function ordenarLista(lista, modo) {
    const copia = [...lista];
    if (modo === 'az') {
        copia.sort((a, b) => a.titulo.localeCompare(b.titulo, 'pt-BR'));
        return copia;
    }
    if (modo === 'recentes') {
        copia.sort((a, b) => (b.data_publicacao || '').localeCompare(a.data_publicacao || ''));
        return copia;
    }
    if (modo === 'prazo') {
        const hojeIso = new Date().toISOString().slice(0, 10);
        const chavePrazo = (e) => {
            if (!e.prazo_submissao) return '9999-99-99';
            if (normalizarTexto(e.prazo_submissao).includes('fluxo')) return '9998-01-01';
            if (/^\d{4}-\d{2}-\d{2}$/.test(e.prazo_submissao)) {
                return e.prazo_submissao >= hojeIso ? `0-${e.prazo_submissao}` : `8-${e.prazo_submissao}`;
            }
            return '9999-99-98';
        };
        copia.sort((a, b) => chavePrazo(a).localeCompare(chavePrazo(b)));
        return copia;
    }
    // relevancia: preserva a ordenação canônica vinda do scraper (FAPEAL -> FAPs ativas -> Concursos)
    return copia;
}

function possuiFiltrosAtivos() {
    return (
        abaAtual !== 'todos' ||
        filtroCategoriaAtual !== 'todos' ||
        inputBusca.value.trim() !== '' ||
        selectFonte.value !== 'todos' ||
        selectEstado.value !== 'todos' ||
        selectStatus.value !== 'todos'
    );
}

function processarExibicao(resetarPaginacao = false) {
    if (resetarPaginacao) {
        limiteExibicao = ITENS_POR_PAGINA;
    }

    const termoBusca = normalizarTexto(inputBusca.value.trim());
    const fonteSelecionada = selectFonte.value;
    const estadoSelecionado = selectEstado.value;
    const statusSelecionado = selectStatus.value;
    const ordenacao = selectOrdenacao.value;

    const filtrados = todosEditais.filter(edital => {
        if (abaAtual === 'fapeal' && edital.fonte !== 'FAPEAL') return false;
        if (abaAtual === 'fomento' && edital.tipo !== 'fomento') return false;
        if (abaAtual === 'concurso' && edital.tipo !== 'concurso') return false;

        if (filtroCategoriaAtual !== 'todos' && !edital.categorias.includes(filtroCategoriaAtual)) {
            return false;
        }
        if (fonteSelecionada !== 'todos' && edital.fonte !== fonteSelecionada) {
            return false;
        }
        if (estadoSelecionado !== 'todos' && edital.uf !== estadoSelecionado) {
            return false;
        }
        if (statusSelecionado !== 'todos' && edital.status !== statusSelecionado) {
            return false;
        }
        if (termoBusca) {
            const textoPesquisavel = normalizarTexto([
                edital.titulo,
                edital.descricao,
                edital.orgao,
                edital.fonte,
                edital.numero_edital,
                ...edital.modalidades,
                ...edital.elegibilidade
            ].join(' '));
            if (!textoPesquisavel.includes(termoBusca)) return false;
        }
        return true;
    });

    filtradosAtuais = ordenarLista(filtrados, ordenacao);
    btnLimpar.hidden = !possuiFiltrosAtivos();
    renderizar();
}

function renderizarAnexos(anexos) {
    if (!anexos || anexos.length === 0) return '';
    const renderItem = (a) => {
        const tipo = escapeHtml(a.tipo || 'anexo');
        const labelTipo = escapeHtml(LABELS_ANEXO[a.tipo] || 'PDF');
        return `
            <a class="anexo-link" href="${safeUrl(a.url)}" target="_blank" rel="noopener noreferrer">
                <span class="anexo-tipo anexo-tipo-${tipo}">${labelTipo}</span>
                <span class="anexo-texto">${escapeHtml(a.titulo)}</span>
            </a>
        `;
    };

    const principais = anexos.slice(0, 3).map(renderItem).join('');
    const extras = anexos.slice(3);
    const blocoExtras = extras.length > 0
        ? `<details><summary>Ver mais ${extras.length} documento(s)</summary>${extras.map(renderItem).join('')}</details>`
        : '';

    return `
        <div class="anexos">
            <span class="anexos-titulo">Documentos e PDFs (${anexos.length})</span>
            ${principais}
            ${blocoExtras}
        </div>
    `;
}

function renderizarCard(edital) {
    const card = document.createElement('article');
    const ehFapeal = edital.fonte === 'FAPEAL';
    const ehFomento = edital.tipo === 'fomento';
    card.className = `card ${ehFapeal ? 'card-fapeal' : (ehFomento ? 'card-fomento' : '')}`;

    const classeFonte = ehFapeal
        ? 'badge-fonte-fapeal'
        : (edital.fonte === 'PCI Concursos' ? 'badge-fonte-pci' : 'badge-fonte');
    const labelStatus = LABELS_STATUS[edital.status] || edital.status;
    const badgeEdital = edital.numero_edital
        ? `<span class="badge badge-edital-num">Nº ${escapeHtml(edital.numero_edital)}</span>`
        : '';
    const badgeSubtipo = (ehFomento && ['resultado', 'retificacao', 'aviso'].includes(edital.subtipo))
        ? `<span class="badge badge-subtipo">${escapeHtml(edital.subtipo)}</span>`
        : '';
    const badgePdf = edital.pdf_extraido
        ? '<span class="badge badge-pdf" title="Metadados extraídos do PDF oficial">PDF lido</span>'
        : '';

    let metadadosHtml = '';
    if (ehFomento) {
        const prazoFmt = formatarDataBr(edital.prazo_submissao) || 'Consultar edital';
        const pubFmt = formatarDataBr(edital.data_publicacao) || '—';
        const classePrazo = prazoProximo(edital.prazo_submissao) ? 'meta-valor meta-urgente' : 'meta-valor';
        metadadosHtml = `
            <div class="metadados">
                <div class="meta-item">
                    <span class="meta-label">Prazo</span>
                    <span class="${classePrazo}">${escapeHtml(prazoFmt)}</span>
                </div>
                <div class="meta-item">
                    <span class="meta-label">Fomento / Bolsa</span>
                    <span class="meta-valor">${escapeHtml(edital.valor_fomento || 'Ver edital')}</span>
                </div>
                <div class="meta-item">
                    <span class="meta-label">Publicado</span>
                    <span class="meta-valor">${escapeHtml(pubFmt)}</span>
                </div>
                <div class="meta-item">
                    <span class="meta-label">Abrangência</span>
                    <span class="meta-valor">${escapeHtml(edital.abrangencia)}</span>
                </div>
            </div>
        `;
    } else {
        const prazoFmt = formatarDataBr(edital.prazo_submissao) || 'Consultar';
        metadadosHtml = `
            <div class="metadados">
                <div class="meta-item">
                    <span class="meta-label">Salário</span>
                    <span class="meta-valor">${escapeHtml(edital.salario || 'Não informado')}</span>
                </div>
                <div class="meta-item">
                    <span class="meta-label">Vagas</span>
                    <span class="meta-valor">${escapeHtml(edital.vagas || 'CR')}</span>
                </div>
                <div class="meta-item">
                    <span class="meta-label">Inscrições até</span>
                    <span class="meta-valor">${escapeHtml(prazoFmt)}</span>
                </div>
                <div class="meta-item">
                    <span class="meta-label">Abrangência</span>
                    <span class="meta-valor">${escapeHtml(edital.abrangencia)}</span>
                </div>
            </div>
        `;
    }

    const elegibilidadeHtml = edital.elegibilidade.length > 0
        ? `<div class="elegibilidade">${edital.elegibilidade.map(el => `<span class="chip-eleg">${escapeHtml(el)}</span>`).join('')}</div>`
        : '';

    const tagsHtml = edital.categorias
        .map(cat => `<span class="tag">${escapeHtml(LABELS_CATEGORIA[cat] || cat)}</span>`)
        .join('');

    const orgaoHtml = (ehFomento && edital.orgao && edital.orgao !== edital.titulo)
        ? `<div class="card-orgao">${escapeHtml(edital.orgao)}</div>`
        : '';

    const descricaoCurta = edital.descricao.length > 180
        ? `${edital.descricao.substring(0, 180)}...`
        : edital.descricao;

    card.innerHTML = `
        <div class="card-badges">
            <span class="badge ${classeFonte}">${escapeHtml(edital.fonte)}</span>
            <span class="badge badge-uf">${escapeHtml(edital.uf)}</span>
            <span class="badge badge-status-${escapeHtml(edital.status)}">${escapeHtml(labelStatus)}</span>
            ${badgeEdital}
            ${badgeSubtipo}
            ${badgePdf}
        </div>
        <h3>${escapeHtml(edital.titulo)}</h3>
        ${orgaoHtml}
        ${metadadosHtml}
        <p class="card-descricao">${escapeHtml(descricaoCurta)}</p>
        ${elegibilidadeHtml}
        <div class="tags">${tagsHtml}</div>
        ${renderizarAnexos(edital.anexos)}
        <a href="${safeUrl(edital.link)}" class="btn-link" target="_blank" rel="noopener noreferrer">
            ${ehFomento ? 'Abrir Página do Edital' : 'Ler Edital'}
        </a>
    `;
    return card;
}

function renderizar() {
    container.innerHTML = '';

    const total = filtradosAtuais.length;
    const exibidos = filtradosAtuais.slice(0, limiteExibicao);

    contadorEl.textContent = total === 0
        ? 'Nenhum edital encontrado com os filtros atuais.'
        : `Exibindo ${exibidos.length} de ${total} edital(is)`;

    if (total === 0) {
        container.innerHTML = '<p class="estado-vazio">Nenhum edital encontrado para os critérios selecionados. Tente limpar os filtros ou mudar a aba.</p>';
        containerPaginacao.hidden = true;
        return;
    }

    const fragment = document.createDocumentFragment();
    exibidos.forEach(edital => fragment.appendChild(renderizarCard(edital)));
    container.appendChild(fragment);

    const restantes = total - exibidos.length;
    containerPaginacao.hidden = restantes <= 0;
    if (restantes > 0) {
        btnCarregarMais.textContent = `Carregar mais (${restantes} restante${restantes > 1 ? 's' : ''})`;
    }
}

// Listeners de interação
containerAbas.querySelectorAll('.btn-aba').forEach(btn => {
    btn.addEventListener('click', () => selecionarAba(btn.dataset.aba));
});

inputBusca.addEventListener('input', () => processarExibicao(true));
selectFonte.addEventListener('change', () => processarExibicao(true));
selectEstado.addEventListener('change', () => processarExibicao(true));
selectStatus.addEventListener('change', () => processarExibicao(true));
selectOrdenacao.addEventListener('change', () => processarExibicao(true));

btnLimpar.addEventListener('click', () => {
    inputBusca.value = '';
    selectFonte.value = 'todos';
    selectEstado.value = 'todos';
    selectStatus.value = 'todos';
    selectOrdenacao.value = 'relevancia';
    filtroCategoriaAtual = 'todos';
    selecionarAba('todos');
});

btnCarregarMais.addEventListener('click', () => {
    limiteExibicao += ITENS_POR_PAGINA;
    renderizar();
});

// Inicializa o portal
carregarEditais();
