
# Simulador de Modulação de PLD (Streamlit)

## Como rodar
1. Crie um ambiente virtual (opcional, mas recomendado):
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\Scripts\activate
   ```
2. Instale dependências:
   ```bash
   pip install -r requirements.txt
   ```
3. Execute:
   ```bash
   streamlit run pld_sim_app.py
   ```

## Uso
- Faça upload da planilha `Modulacao.xlsx`.
- Ajuste os parâmetros na barra lateral (gatilhos de PLD, bandas e frações de modulação).
- Explore KPIs e gráficos interativos.
- Exporte o CSV com as colunas derivadas para auditoria/BI.


