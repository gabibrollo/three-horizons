# Three Horizons: balanço da carteira de iniciativas

Prova de conceito que aplica o modelo Three Horizons (McKinsey) com IA. O Claude Haiku:

- classifica cada iniciativa em **H1** (negócio atual), **H2** (emergentes) ou **H3** (futuro), com justificativa e confiança;
- avalia o **balanço** entre os três horizontes: diagnóstico, risco e um próximo passo para discutir.

O código faz a contagem e desenha as curvas, os cartões e a tabela.

## Como testar com os seus dados

1. Abra o app e descreva a empresa em uma frase. O horizonte depende disso: o core de uma é a aposta de outra.
2. Escreva uma iniciativa por linha, no formato `nome | descrição`. Na descrição, diga em que estágio ela está.
   Para só ver funcionando, clique em **Carregar exemplo**.
3. Clique em **Analisar**.

Exemplo de linha:

```
Aulas on-line por assinatura | Piloto pago com 200 alunos há 3 meses
```

## Limites

- É uma leitura a validar, não uma decisão final.
- A IA usa só o texto informado, sem pesquisa na web. O resultado pode mudar de uma rodada para outra.
- A contagem é de iniciativas, não de investimento. As curvas são ilustrativas.
- São 3 análises por dia, somando todos os visitantes, com até 12 iniciativas cada.
  A contagem fica em memória e zera se o servidor reiniciar.

## Dados

A empresa, os estágios e os números do exemplo são fictícios. O texto digitado é enviado à API da Anthropic,
e o app não o grava em arquivo nem em banco. Não cole dados confidenciais ou pessoais.

## Rodar localmente

```
pip install -r requirements.txt
streamlit run streamlit_app.py
```

A chave vem de `ANTHROPIC_API_KEY`, em `.streamlit/secrets.toml` ou em um arquivo `.env` (modelo em `.env.example`).
Os dois ficam fora do repositório.

`python horizontes.py` analisa o exemplo pelo terminal e gera um PNG em `evidencias/`.
Ele precisa também de `pip install playwright` e do Microsoft Edge.

## Publicar no Streamlit Community Cloud

Aponte o app para `streamlit_app.py` e cadastre `ANTHROPIC_API_KEY` em **Settings > Secrets**.
