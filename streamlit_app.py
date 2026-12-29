"""Página pública do Three Horizons. Para abrir: streamlit run streamlit_app.py

A análise e o desenho são os de horizontes.py; aqui ficam só a tela e os limites de uso.
"""

import os
import threading
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

import horizontes

# A página é aberta e usa a chave do dono: estes limites seguram o custo.
ANALISES_POR_DIA = 3  # somando todos os visitantes
MAX_INICIATIVAS = 12
MAX_EMPRESA = 300
MAX_NOME = 100
MAX_DESCRICAO = 300

BRASILIA = timezone(timedelta(hours=-3))


class CotaDiaria:
    """Conta as análises do dia. Fica em memória: zera se o servidor reiniciar."""

    def __init__(self):
        self.trava = threading.Lock()
        self.dia = None
        self.usadas = 0

    def _virar_dia(self):
        hoje = datetime.now(BRASILIA).date()
        if hoje != self.dia:
            self.dia, self.usadas = hoje, 0

    def restantes(self):
        with self.trava:
            self._virar_dia()
            return ANALISES_POR_DIA - self.usadas

    def reservar(self):
        """Gasta uma análise; devolve False se o dia já esgotou."""
        with self.trava:
            self._virar_dia()
            if self.usadas >= ANALISES_POR_DIA:
                return False
            self.usadas += 1
            return True


@st.cache_resource
def cota_diaria():
    return CotaDiaria()  # uma só para todos os visitantes


def carregar_chave():
    """Usa st.secrets; sem ele (uso local), horizontes.py lê o .env."""
    try:
        os.environ["ANTHROPIC_API_KEY"] = st.secrets["ANTHROPIC_API_KEY"]
    except (KeyError, FileNotFoundError):
        pass


def carregar_exemplo():
    st.session_state["empresa"] = horizontes.EMPRESA
    st.session_state["texto"] = horizontes.INICIATIVAS.strip()


def problema_nos_dados(empresa, iniciativas):
    """Devolve a mensagem do primeiro problema encontrado, ou None."""
    if not empresa:
        return "Descreva a empresa: o horizonte de uma iniciativa depende do negócio atual."
    if len(empresa) > MAX_EMPRESA:
        return f"Use até {MAX_EMPRESA} letras na descrição da empresa."
    if len(iniciativas) < 2:
        return "Escreva pelo menos duas iniciativas ou carregue o exemplo."
    if len(iniciativas) > MAX_INICIATIVAS:
        return f"São {len(iniciativas)} iniciativas; o limite é {MAX_INICIATIVAS} por análise."
    for numero, i in enumerate(iniciativas, 1):
        if not i["nome"]:
            return f"Iniciativa {numero}: falta o nome antes da barra ( | )."
        if len(i["nome"]) > MAX_NOME or len(i["descricao"]) > MAX_DESCRICAO:
            return f"Iniciativa {numero}: use até {MAX_NOME} letras no nome e {MAX_DESCRICAO} na descrição."
    return None


def analisar(empresa, iniciativas):
    problema = problema_nos_dados(empresa, iniciativas)
    if problema:
        st.warning(problema)
        return
    if not cota_diaria().reservar():
        st.warning(f"O limite de {ANALISES_POR_DIA} análises por dia foi atingido. Volte amanhã.")
        return
    carregar_chave()
    try:
        with st.spinner(f"Analisando {len(iniciativas)} iniciativas. Pode levar meio minuto..."):
            carteira, balanco = horizontes.analisar(iniciativas, empresa)
    except horizontes.ErroHorizontes as erro:
        st.error(str(erro))
        return
    exemplo = horizontes.separar_iniciativas(horizontes.INICIATIVAS)
    if empresa == horizontes.EMPRESA and iniciativas == exemplo:
        empresa += " (exemplo fictício)"
    st.session_state["resultado"] = (carteira, balanco, empresa)


def mostrar_resultado(carteira, balanco, empresa):
    # gerar_html escapa todo texto do usuário e da IA, então é seguro no iframe.
    pagina = horizontes.gerar_html(carteira, balanco, empresa)
    st.iframe(pagina, alt="Iniciativas nas curvas dos três horizontes e leitura do balanço")
    st.subheader("Tabela")
    tabela = pd.DataFrame({
        "Iniciativa": [i["nome"] for i in carteira],
        "Horizonte": [i["horizonte"] for i in carteira],
        "Confiança": [horizontes.CONFIANCAS[i["confianca"]] for i in carteira],
        "Justificativa": [i["justificativa"] for i in carteira],
    })
    st.dataframe(tabela, hide_index=True, width="stretch")
    st.download_button("Baixar resultado (HTML)", pagina, "horizontes.html", "text/html", on_click="ignore")


st.set_page_config(page_title="Three Horizons", layout="wide")
st.title("Three Horizons: balanço da carteira")
st.write("Descreva a empresa e as iniciativas dela. A IA classifica cada uma em H1 (negócio atual), "
         "H2 (emergentes) ou H3 (futuro) e avalia o equilíbrio da carteira.")

with st.expander("Como funciona"):
    st.markdown(f"""
**Método**
- **H1, negócio atual:** defender e otimizar o core. Curto prazo, risco baixo.
- **H2, emergentes:** negócios novos com sinais de demanda, a escalar. Médio prazo, risco médio.
- **H3, futuro:** apostas transformacionais, ainda sem modelo provado. Longo prazo, risco alto.
- Uma carteira saudável tem os três ao mesmo tempo, mas não em partes iguais.
- O Claude Haiku classifica cada iniciativa e depois avalia o conjunto. O código faz a contagem e desenha.

**Limites**
- É uma leitura a validar, não uma decisão final. Ela se baseia só no texto que você escreve, sem pesquisa na web, \
e pode mudar de uma rodada para outra.
- A contagem é de iniciativas, não de investimento. As curvas são ilustrativas.
- São {ANALISES_POR_DIA} análises por dia, somando todos os visitantes, com até {MAX_INICIATIVAS} iniciativas cada.

**Dados**
- O exemplo é fictício. O que você digita é enviado à API da Anthropic para a análise, e este app não grava \
em arquivo nem em banco. **Não cole dados confidenciais ou pessoais.**
""")

st.button("Carregar exemplo", on_click=carregar_exemplo)
empresa = st.text_input(
    "Empresa: o que ela faz hoje",
    key="empresa",
    placeholder="Rede regional de academias, com 30 unidades próprias",
    help="O horizonte depende disto: o que é core para uma empresa é aposta para outra.",
)
texto = st.text_area(
    f"Iniciativas, uma por linha: nome | descrição (de 2 a {MAX_INICIATIVAS})",
    key="texto",
    height=300,
    placeholder="Aulas on-line por assinatura | Piloto pago com 200 alunos há 3 meses",
    help="Na descrição, diga em que estágio está: ideia, piloto, em operação. Sem ela, a confiança cai.",
)

if st.button("Analisar", type="primary"):
    analisar(empresa.strip(), horizontes.separar_iniciativas(texto))
st.caption(f"Análises restantes hoje: {cota_diaria().restantes()} de {ANALISES_POR_DIA}")

if "resultado" in st.session_state:
    mostrar_resultado(*st.session_state["resultado"])
