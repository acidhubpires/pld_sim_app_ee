
import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(page_title="PLD Modulação – Simulador", layout="wide")

st.title("📈 Simulador de Modulação de PLD")
st.caption("Carregue a planilha `Modulacao.xlsx` (aba **Consumo**) para simular cenários de consumo, contrato e bandas de preço.")

uploaded = st.file_uploader("Upload da planilha Excel", type=["xlsx"])

def _parse_params(df_raw):
    # df_raw is read with header=None
    params = {}
    # Células/linhas fixas conforme arquivo enviado
    try:
        params["preco_contrato"] = float(df_raw.iat[1,4])  # row 1 col 4 (0-based)
    except Exception:
        params["preco_contrato"] = np.nan
    try:
        params["banda_preco_gatilho"] = float(df_raw.iat[2,4])
    except Exception:
        params["banda_preco_gatilho"] = np.nan
    try:
        params["pld_gatilho_reducao"] = float(df_raw.iat[1,6])
    except Exception:
        params["pld_gatilho_reducao"] = np.nan
    try:
        params["pld_gatilho_aumento"] = float(df_raw.iat[2,6])
    except Exception:
        params["pld_gatilho_aumento"] = np.nan
    try:
        params["redução_consumo_frac"] = float(df_raw.iat[1,8])
    except Exception:
        params["redução_consumo_frac"] = np.nan
    try:
        params["aumento_consumo_frac"] = float(df_raw.iat[2,8])
    except Exception:
        params["aumento_consumo_frac"] = np.nan
    return params

def _read_table(path_or_buffer):
    # Lê tabela com header na linha 4 (0-based)
    df = pd.read_excel(path_or_buffer, sheet_name="Consumo", header=4)
    # Remover colunas totalmente vazias
    df = df.dropna(axis=1, how="all")
    # Normalizar nomes
    df.columns = [str(c).strip() for c in df.columns]
    # Coerção de tipos
    if "Data" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
    if "Hora" in df.columns:
        # Hora pode vir como string ou número; tentar padronizar
        df["Hora"] = df["Hora"].astype(str).str.zfill(2)
    # Garantir colunas numéricas chave se existirem
    for c in ["Consumo (MWh)", "Contrato Flat (MWh)", "Consumo - Contrato (MWh)", "PLD SUL (R$/MWh)",
              "Efeito Modulação (R$)", "Consumo RD (MWh)", "Contrato Flat RD (MWh)", 
              "Consumo RD - Contrato (MWh)", "Efeito Modulação RD (R$)"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    # Índice temporal (se possível)
    if "Data" in df.columns and "Hora" in df.columns:
        try:
            df["timestamp"] = pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00")
            df = df.set_index("timestamp")
        except Exception:
            pass
    return df

if uploaded is not None:
    # Lê dados brutos (sem header) para extrair parâmetros
    df_raw = pd.read_excel(uploaded, sheet_name="Consumo", header=None)
    params = _parse_params(df_raw)
    # UI de parâmetros (com defaults lidos da planilha)
    st.sidebar.header("Parâmetros do Cenário")
    preco_contrato = st.sidebar.number_input("Preço do Contrato (R$/MWh)", value=float(params.get("preco_contrato", 300.0)))
    banda_pct = st.sidebar.number_input("Banda de preço para gatilho (%)", min_value=0.0, max_value=1.0, step=0.01, value=float(params.get("banda_preco_gatilho", 0.2)))
    pld_gatilho_down = st.sidebar.number_input("PLD Gatilho redução (R$/MWh)", value=float(params.get("pld_gatilho_reducao", 360.0)))
    pld_gatilho_up = st.sidebar.number_input("PLD Gatilho aumento (R$/MWh)", value=float(params.get("pld_gatilho_aumento", 240.0)))
    frac_down = st.sidebar.number_input("Redução de consumo (fração)", min_value=0.0, max_value=1.0, step=0.01, value=float(params.get("redução_consumo_frac", 0.05)))
    frac_up = st.sidebar.number_input("Aumento de consumo (fração)", min_value=0.0, max_value=1.0, step=0.01, value=float(params.get("aumento_consumo_frac", 0.15)))

    st.sidebar.divider()
    st.sidebar.caption("Ajuste fatores de sensibilidade para testar cenários.")
    sensibilidade_contrato = st.sidebar.slider("Ajuste de Contrato Flat (±%)", -30, 30, 0, step=1)
    sensibilidade_consumo = st.sidebar.slider("Ajuste de Consumo (±%)", -30, 30, 0, step=1)

    df = _read_table(uploaded)

    if df is not None and len(df):
        # Aplicar ajustes de sensibilidade
        if "Contrato Flat (MWh)" in df.columns:
            df["Contrato Flat (MWh) [adj]"] = df["Contrato Flat (MWh)"] * (1 + sensibilidade_contrato/100.0)
        if "Consumo (MWh)" in df.columns:
            df["Consumo (MWh) [adj]"] = df["Consumo (MWh)"] * (1 + sensibilidade_consumo/100.0)

        # Recalcular diferença Consumo - Contrato
        if "Consumo (MWh) [adj]" in df.columns and "Contrato Flat (MWh) [adj]" in df.columns:
            df["Δ Consumo-Contrato (MWh)"] = df["Consumo (MWh) [adj]"] - df["Contrato Flat (MWh) [adj]"]

        # Regras de modulação (exemplo): se PLD > gatilho_reducao  => reduzir consumo (aplicar frac_down)
        #                              se PLD < gatilho_aumento  => aumentar consumo (aplicar frac_up)
        if "PLD SUL (R$/MWh)" in df.columns and "Consumo (MWh) [adj]" in df.columns:
            consumo_mod = df["Consumo (MWh) [adj]"].copy()
            mask_down = df["PLD SUL (R$/MWh)"] > pld_gatilho_down * (1 + banda_pct)
            mask_up   = df["PLD SUL (R$/MWh)"] < pld_gatilho_up * (1 - banda_pct)

            consumo_mod = np.where(mask_down, consumo_mod * (1 - frac_down), consumo_mod)
            consumo_mod = np.where(mask_up,   consumo_mod * (1 + frac_up),   consumo_mod)
            df["Consumo (MWh) [modulado]"] = consumo_mod

        # Cálculo financeiro simplificado: custo com contrato + exposição ao PLD
        # Receita/Despesa modulação = (Consumo_mod - Contrato_adj)*PLD  -  (Consumo_adj - Contrato_adj)*PLD  (delta)
        if all(c in df.columns for c in ["Consumo (MWh) [modulado]", "Contrato Flat (MWh) [adj]", "PLD SUL (R$/MWh)", "Consumo (MWh) [adj]"]):
            delta_mwh = (df["Consumo (MWh) [modulado]"] - df["Contrato Flat (MWh) [adj]"]) - (df["Consumo (MWh) [adj]"] - df["Contrato Flat (MWh) [adj]"])
            df["Δ Exposição PLD (R$)"] = delta_mwh * df["PLD SUL (R$/MWh)"]

        st.subheader("Prévia dos dados (com colunas derivadas)")
        st.dataframe(df.head(48))

        # KPIs
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            if "Consumo (MWh) [adj]" in df.columns:
                st.metric("Consumo médio (MWh) [adj]", f"{df['Consumo (MWh) [adj]'].mean():.2f}")
        with col2:
            if "Consumo (MWh) [modulado]" in df.columns:
                st.metric("Consumo médio (MWh) [modulado]", f"{df['Consumo (MWh) [modulado]'].mean():.2f}")
        with col3:
            if "Δ Exposição PLD (R$)" in df.columns:
                st.metric("Δ Exposição PLD total (R$)", f"{df['Δ Exposição PLD (R$)'].sum():,.0f}")
        with col4:
            if "PLD SUL (R$/MWh)" in df.columns:
                st.metric("PLD médio (R$/MWh)", f"{df['PLD SUL (R$/MWh)'].mean():.2f}")

        # Gráficos (Plotly) – timeline
        try:
            import plotly.express as px
            if "PLD SUL (R$/MWh)" in df.columns:
                st.plotly_chart(px.line(df.reset_index(), x=df.index.name or "index", y="PLD SUL (R$/MWh)", title="PLD SUL (R$/MWh) – Timeline"), use_container_width=True)
            if all(c in df.columns for c in ["Consumo (MWh) [adj]", "Consumo (MWh) [modulado]"]):
                st.plotly_chart(px.line(df.reset_index(), x=df.index.name or "index", y=["Consumo (MWh) [adj]", "Consumo (MWh) [modulado]"], title="Consumo Ajustado vs. Modulado"), use_container_width=True)
            if all(c in df.columns for c in ["Δ Exposição PLD (R$)"]):
                st.plotly_chart(px.bar(df.reset_index(), x=df.index.name or "index", y="Δ Exposição PLD (R$)", title="Δ Exposição PLD por período"), use_container_width=True)
        except Exception as e:
            st.warning(f"Gráficos interativos requerem Plotly. Erro: {e}")

        # Exportar resultados
        st.subheader("Exportar")
        out = df.reset_index()
        st.download_button("Baixar CSV com colunas derivadas", out.to_csv(index=False).encode("utf-8"), file_name="resultado_modulacao.csv", mime="text/csv")
    else:
        st.info("Não foi possível ler a aba 'Consumo'. Verifique o arquivo.")
else:
    st.markdown("💡 Dica: use a mesma estrutura da planilha enviada. O app detecta automaticamente os **gatilhos de PLD** e **frações de aumento/redução** nos locais esperados.")
