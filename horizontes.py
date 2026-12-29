"""Three Horizons (McKinsey): classificação e balanço de uma carteira por IA.

Claude classifica cada iniciativa e avalia o balanço; este código conta e desenha.
O resultado é uma leitura a validar, não decisão final.

Para rodar: C:\\venvs\\horizontes\\Scripts\\python horizontes.py
"""

import html
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
from dotenv import load_dotenv

# ============================== EDITE AQUI ==============================

# O horizonte depende de quem faz: o core de uma empresa é a aposta de outra.
EMPRESA = "Grande corporação industrial diversificada, com várias plantas, frota própria e venda de equipamentos a outras empresas"

# Uma iniciativa por linha: nome | breve descrição (opcional). Estágios e números são fictícios.
INICIATIVAS = """
Automação de processos administrativos com RPA | Em operação no financeiro e no RH; expansão para compras em andamento
Programa de eficiência energética nas plantas | Em execução em 6 das 14 plantas, com redução medida no consumo
Migração do ERP para a nuvem | Contrato assinado; primeira unidade migrada e as demais planejadas para os próximos 12 meses
Otimização da malha logística da frota | Novo roteirizador em uso em metade da frota
Plataforma digital de serviços B2B para clientes | Nova linha de receita; 25 clientes pagantes, ainda pequena diante da venda de equipamentos
Modelo "equipamento como serviço" (as-a-service) | Piloto pago com 3 clientes, que cobra por hora de uso; contratos em renovação
Marketplace de peças e insumos | Versão inicial no ar em uma região, com 30 fornecedores externos e pedidos crescendo a cada trimestre
Copiloto de IA generativa para a força de vendas | Teste com 40 vendedores para preparar propostas mais rápido; sem receita própria
Hidrogênio verde como nova linha de energia | Estudo de viabilidade com parceiros; nenhum cliente nem planta piloto
Fábrica autônoma | Operação sem intervenção humana; conceito em estudo com uma universidade, nada testado em planta real
Materiais avançados para captura de carbono | Amostras em laboratório; sem produto definido nem modelo de receita
"""

MODELO = "claude-haiku-5-5"

# ========================================================================

PASTA = Path(__file__).resolve().parent
ARQUIVO_HTML = PASTA / "horizontes.html"
ARQUIVO_PNG = PASTA / "evidencias" / "horizontes.png"

HORIZONTES = {
    "H1": {"nome": "Negócio atual", "papel": "Defender e otimizar o core", "prazo": "Curto prazo", "cor": "#257de0"},
    "H2": {"nome": "Emergentes", "papel": "Construir negócios em ascensão", "prazo": "Médio prazo", "cor": "#f47230"},
    "H3": {"nome": "Futuro", "papel": "Criar opções transformacionais", "prazo": "Longo prazo", "cor": "#00b894"},
}
CONFIANCAS = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}

CONCEITO = """Você é consultor de estratégia e aplica o modelo Three Horizons (McKinsey).

- H1: o negócio atual. Defende, estende ou otimiza o core. Curto prazo, risco baixo.
- H2: oportunidades emergentes. Negócio novo para a empresa, já com sinais de demanda, a escalar. Médio prazo, risco médio.
- H3: opções de futuro. Apostas transformacionais, ainda em pesquisa ou experimento, sem modelo de negócio provado. Longo prazo, risco alto.

Escreva em português do Brasil, em linguagem simples e direta. Use só o que foi informado; não invente números nem fatos."""

INSTRUCOES_CLASSIFICAR = CONCEITO + """

Classifique a iniciativa recebida e registre com a ferramenta classificar_iniciativa.
Julgue pela relação com o negócio atual desta empresa e pela maturidade descrita, não por a tecnologia parecer moderna.
Confiança: "alta" se a descrição aponta para um só horizonte; "media" se há um sinal contrário; "baixa" se dois horizontes são igualmente defensáveis."""

INSTRUCOES_BALANCO = CONCEITO + """

Avalie o balanço da carteira recebida e registre com a ferramenta avaliar_balanco.
Carteira saudável tem os três horizontes ativos ao mesmo tempo, mas não em partes iguais: é normal o H1 ter mais peso.
Aponte o desequilíbrio com clareza se ele existir; se não existir, diga que não existe.
A contagem mostra só o número de iniciativas, não o investimento de cada uma: não trate uma coisa como a outra."""

TEXTO = {"type": "string"}


def criar_ferramenta(nome, descricao, campos):
    return {
        "name": nome,
        "description": descricao,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": campos,
            "required": list(campos),
            "additionalProperties": False,
        },
    }


FERRAMENTA_CLASSIFICAR = criar_ferramenta(
    "classificar_iniciativa",
    "Registra o horizonte de uma iniciativa.",
    {
        "justificativa": {**TEXTO, "description": "Por que este horizonte. Uma frase, até 25 palavras."},
        "horizonte": {**TEXTO, "enum": list(HORIZONTES)},
        "confianca": {**TEXTO, "enum": list(CONFIANCAS)},
    },
)

FERRAMENTA_BALANCO = criar_ferramenta(
    "avaliar_balanco",
    "Registra a avaliação do balanço da carteira entre os três horizontes.",
    {
        "diagnostico": {**TEXTO, "description": "Como a carteira se distribui e o que isso revela. Até 45 palavras."},
        "situacao": {**TEXTO, "enum": ["equilibrada", "desequilibrada"]},
        "em_excesso": {**TEXTO, "enum": [*HORIZONTES, "nenhum"], "description": "Horizonte com peso demais."},
        "em_falta": {**TEXTO, "enum": [*HORIZONTES, "nenhum"], "description": "Horizonte mais descoberto."},
        "titulo": {**TEXTO, "description": "O diagnóstico em até 10 palavras, sem ponto final."},
        "risco": {**TEXTO, "description": "O que pode acontecer se nada mudar. Até 30 palavras."},
        "proximo_passo": {**TEXTO, "description": "Uma ação concreta para discutir com a liderança. Até 30 palavras."},
    },
)


class ErroHorizontes(Exception):
    """Erro com mensagem pronta para mostrar ao usuário."""


# ------------------------ IA: classifica e avalia ------------------------

def separar_iniciativas(texto):
    iniciativas = []
    for linha in texto.strip().splitlines():
        if linha.strip():
            nome, _, descricao = linha.partition("|")
            iniciativas.append({"nome": nome.strip(), "descricao": descricao.strip()})
    return iniciativas


def pedir(cliente, empresa, instrucoes, ferramenta, mensagem):
    """Faz uma chamada e devolve os dados estruturados da ferramenta."""
    resposta = cliente.messages.create(
        model=MODELO,
        max_tokens=4000,  # sobra para o raciocínio e limita o custo de cada chamada
        system=instrucoes,
        # "auto" deixa o modelo raciocinar antes; forçar a ferramenta pularia essa etapa.
        tool_choice={"type": "auto", "disable_parallel_tool_use": True},
        output_config={"effort": "medium"},
        tools=[ferramenta],
        messages=[{"role": "user", "content": f"Empresa analisada: {empresa}\n\n{mensagem}"}],
    )
    if resposta.stop_reason != "tool_use":
        raise ErroHorizontes(f"A IA não devolveu dados válidos (stop_reason: {resposta.stop_reason}). Rode de novo.")
    return next(bloco.input for bloco in resposta.content if bloco.type == "tool_use")


def classificar(cliente, empresa, iniciativa):
    mensagem = f"Iniciativa: {iniciativa['nome']}"
    if iniciativa["descricao"]:
        mensagem += f"\nDescrição: {iniciativa['descricao']}"
    return {**iniciativa, **pedir(cliente, empresa, INSTRUCOES_CLASSIFICAR, FERRAMENTA_CLASSIFICAR, mensagem)}


def contar(carteira):
    return {h: sum(i["horizonte"] == h for i in carteira) for h in HORIZONTES}


def avaliar_balanco(cliente, empresa, carteira):
    contagem = ", ".join(f"{h}: {n}" for h, n in contar(carteira).items())
    linhas = "\n".join(
        f"- [{i['horizonte']}, confiança {CONFIANCAS[i['confianca']].lower()}] {i['nome']}"
        + (f": {i['descricao']}" if i["descricao"] else "")
        for i in carteira
    )
    mensagem = f"Contagem ({len(carteira)} iniciativas): {contagem}\n\nCarteira:\n{linhas}"
    return pedir(cliente, empresa, INSTRUCOES_BALANCO, FERRAMENTA_BALANCO, mensagem)


def analisar(iniciativas, empresa):
    """Classifica cada iniciativa (em paralelo) e depois avalia o conjunto."""
    load_dotenv(PASTA / ".env")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ErroHorizontes("Falta a chave. Preencha ANTHROPIC_API_KEY no .env ou nos secrets do Streamlit.")
    cliente = anthropic.Anthropic()
    try:
        with ThreadPoolExecutor(max_workers=8) as executor:
            carteira = list(executor.map(lambda i: classificar(cliente, empresa, i), iniciativas))
        return carteira, avaliar_balanco(cliente, empresa, carteira)
    except anthropic.AuthenticationError as erro:
        raise ErroHorizontes("A API recusou a chave. Confira ANTHROPIC_API_KEY.") from erro
    except anthropic.RateLimitError as erro:
        raise ErroHorizontes("Limite de uso da API atingido. Espere um pouco e rode de novo.") from erro
    except anthropic.APIStatusError as erro:
        raise ErroHorizontes(f"Erro da API ({erro.status_code}): {erro.message}") from erro
    except anthropic.APIConnectionError as erro:
        raise ErroHorizontes(f"Sem conexão com a API: {erro.__cause__ or erro}") from erro


# ---------------------------- Código: desenha ----------------------------

LARGURA, ALTURA, BASE = 1320, 400, 350  # área do gráfico; BASE é o y do eixo do tempo
FAIXA = LARGURA / 3
# Curva em S de cada horizonte: x do meio da subida e altura final.
CURVAS = {"H1": (120, 110), "H2": (600, 205), "H3": (1060, 295)}

CSS = """
* { box-sizing: border-box; margin: 0; }
body { max-width: 1400px; padding: 40px; background: #fff; color: #191919;
       font: 15px/1.45 "Segoe UI", system-ui, sans-serif; }
h1 { font-size: 30px; }
h2 { font-size: 20px; margin: 36px 0 12px; }
.sub { color: #595959; margin-top: 4px; }
svg { display: block; width: 100%; height: auto; margin-top: 20px; }
svg text { font-family: inherit; fill: #595959; font-size: 14px; }
svg .nome { fill: #191919; font-size: 18px; font-weight: 600; }
svg .num { fill: #191919; font-size: 14px; font-weight: 700; text-anchor: middle; }
.colunas { display: grid; grid-template-columns: repeat(3, 1fr); margin-top: 12px; }
.coluna { padding: 0 14px; }
.cartao { border: 1px solid #ddd; border-left: 4px solid var(--cor); border-radius: 4px;
          padding: 12px 14px; margin-bottom: 10px; }
.cartao b { display: block; font-size: 16px; }
.cartao small { display: block; color: #595959; font-size: 13px; margin-top: 6px; }
.vazio { color: #595959; border: 1px dashed #aaa; border-radius: 4px; padding: 14px; }
.barra { display: flex; gap: 2px; height: 22px; }
.barra i { background: var(--cor); border-radius: 4px; }
.contagem { display: flex; gap: 32px; margin: 10px 0 20px; }
.contagem span::before { content: ""; display: inline-block; width: 12px; height: 12px;
                         border-radius: 3px; background: var(--cor); margin-right: 8px; }
.titulo { font-size: 24px; font-weight: 600; line-height: 1.3; }
.sinais { color: #595959; margin: 4px 0 18px; }
.leitura { display: grid; grid-template-columns: repeat(3, 1fr); gap: 32px; }
.leitura b { display: block; margin-bottom: 4px; }
@media (max-width: 800px) { body { padding: 12px; } .colunas, .leitura { grid-template-columns: 1fr; } }
.aviso { margin-top: 32px; padding-top: 14px; border-top: 1px solid #ddd; color: #595959; }
"""


def altura_curva(horizonte, x):
    """y da curva em S do horizonte no ponto x."""
    meio, topo = CURVAS[horizonte]
    return BASE - topo / (1 + math.exp(-(x - meio) / 75))


def desenhar_curvas(carteira):
    partes = []
    for n, (h, info) in enumerate(HORIZONTES.items()):
        esquerda = n * FAIXA
        if n:
            partes.append(f'<line x1="{esquerda}" y1="0" x2="{esquerda}" y2="{BASE}" stroke="#ddd"/>')
        partes.append(
            f'<text class="nome" x="{esquerda + 14}" y="20">{h} · {info["nome"]}</text>'
            f'<text x="{esquerda + 14}" y="42">{info["papel"]}</text>'
            f'<text x="{esquerda + FAIXA / 2}" y="{BASE + 24}" text-anchor="middle">{info["prazo"]}</text>'
        )
        # Forte dentro da própria faixa; clara no resto, para mostrar a sobreposição no tempo.
        for inicio, fim, opacidade in ((max(0, esquerda - 240), LARGURA, 0.3), (esquerda, esquerda + FAIXA, 1)):
            pontos = " ".join(f"{x},{altura_curva(h, x):.1f}" for x in range(int(inicio), int(fim) + 1, 8))
            partes.append(
                f'<polyline points="{pontos}" fill="none" stroke="{info["cor"]}" '
                f'stroke-width="3" stroke-linecap="round" opacity="{opacidade}"/>'
            )
    for n, (h, info) in enumerate(HORIZONTES.items()):
        do_horizonte = [i for i in carteira if i["horizonte"] == h]
        for k, iniciativa in enumerate(do_horizonte):
            x = n * FAIXA + FAIXA * (k + 1) / (len(do_horizonte) + 1)
            y = altura_curva(h, x)
            partes.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="15" fill="#fff" stroke="{info["cor"]}" stroke-width="3"/>'
                f'<text class="num" x="{x:.1f}" y="{y + 5:.1f}">{iniciativa["numero"]}</text>'
            )
    return (
        f'<svg viewBox="0 0 {LARGURA} {ALTURA}">'
        f'<line x1="0" y1="{BASE}" x2="{LARGURA}" y2="{BASE}" stroke="#777"/>{"".join(partes)}'
        f'<text x="{LARGURA}" y="{BASE + 44}" text-anchor="end">Tempo →</text></svg>'
    )


def desenhar_cartoes(carteira):
    colunas = []
    for h, info in HORIZONTES.items():
        cartoes = "".join(
            f'<div class="cartao"><b>{i["numero"]}. {html.escape(i["nome"])}</b>'
            f'{html.escape(i["justificativa"])}<small>Confiança: {CONFIANCAS[i["confianca"]]}</small></div>'
            for i in carteira if i["horizonte"] == h
        )
        vazio = '<p class="vazio">Nenhuma iniciativa neste horizonte</p>'
        colunas.append(f'<div class="coluna" style="--cor:{info["cor"]}">{cartoes or vazio}</div>')
    return f'<div class="colunas">{"".join(colunas)}</div>'


def desenhar_balanco(carteira, balanco):
    contagem = contar(carteira)
    barra = "".join(f'<i style="--cor:{HORIZONTES[h]["cor"]};flex:{n}"></i>' for h, n in contagem.items() if n)
    numeros = "".join(
        f'<span style="--cor:{HORIZONTES[h]["cor"]}">{h}: <b>{n}</b> de {len(carteira)}</span>'
        for h, n in contagem.items()
    )
    sinais = [f"Carteira {balanco['situacao']}"]
    if balanco["em_excesso"] != "nenhum":
        sinais.append(f"peso demais em {balanco['em_excesso']}")
    if balanco["em_falta"] != "nenhum":
        sinais.append(f"mais descoberto: {balanco['em_falta']}")
    leitura = "".join(
        f"<div><b>{rotulo}</b>{html.escape(balanco[campo])}</div>"
        for rotulo, campo in (("Diagnóstico", "diagnostico"), ("Risco", "risco"), ("Para discutir", "proximo_passo"))
    )
    return (
        f'<div class="barra">{barra}</div><div class="contagem">{numeros}</div>'
        f'<p class="titulo">{html.escape(balanco["titulo"])}</p><p class="sinais">{" · ".join(sinais)}</p>'
        f'<div class="leitura">{leitura}</div>'
    )


def gerar_html(carteira, balanco, empresa):
    carteira = [{**i, "numero": n} for n, i in enumerate(carteira, 1)]
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Three Horizons</title><style>{CSS}</style></head><body>
<h1>Três Horizontes de crescimento</h1>
<p class="sub">{html.escape(empresa)}</p>
{desenhar_curvas(carteira)}
{desenhar_cartoes(carteira)}
<h2>Balanço da carteira</h2>
{desenhar_balanco(carteira, balanco)}
<p class="aviso"><b>Leitura de IA a validar, não decisão final.</b>
As curvas são ilustrativas: a faixa indica o horizonte; a posição dentro dela não mede prazo nem valor.
A contagem é de iniciativas, não de investimento.</p>
</body></html>"""


def renderizar_png(arquivo_html, arquivo_png):
    """Fotografa a página inteira com o Edge do Windows (não baixa outro navegador)."""
    from playwright.sync_api import sync_playwright  # só aqui: o app Streamlit não precisa dele

    arquivo_png.parent.mkdir(exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="msedge")
        pagina = navegador.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
        pagina.goto(arquivo_html.as_uri())
        pagina.screenshot(path=arquivo_png, full_page=True)
        navegador.close()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    iniciativas = separar_iniciativas(INICIATIVAS)
    print(f"Classificando {len(iniciativas)} iniciativas com {MODELO}...")
    try:
        carteira, balanco = analisar(iniciativas, EMPRESA)
    except ErroHorizontes as erro:
        sys.exit(str(erro))
    for i in carteira:
        print(f"- {i['horizonte']} (confiança {CONFIANCAS[i['confianca']].lower()}): {i['nome']}")
    print(f"\nBalanço: {contar(carteira)}\n{balanco['titulo']}\n{balanco['diagnostico']}")
    ARQUIVO_HTML.write_text(gerar_html(carteira, balanco, f"{EMPRESA} (exemplo fictício)"), encoding="utf-8")
    renderizar_png(ARQUIVO_HTML, ARQUIVO_PNG)
    print(f"\nHTML: {ARQUIVO_HTML}\nPNG:  {ARQUIVO_PNG}")


if __name__ == "__main__":
    main()
