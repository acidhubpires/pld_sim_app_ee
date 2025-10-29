# =====================================================
# pld_sim_app_v1_1.py
# Simulador de Modulação de PLD – Versão Revisada
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v1.1", layout="wide")
st.title("📈 Simulador de Modulação de PLD – Versão 1.1 (Revisada)")

# -----------------------------------------------------
# Funções auxiliares
# -----------------------------------------------------
@st.cache_data
def read_modulacao(file):
    df_raw = pd.read_excel(file, sheet_name="Consumo", header=None)
    df = pd.read_excel(file, sheet_name="Consumo", header=4)
    df = df.dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]
    if "Data" in df.columns and "Hora" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
        df["Hora"] = df["Hora"].astype(str).str.zfill(2)
        df["timestamp"] = pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00")
        df = df.set_index("timestamp")
    for c in df.columns:
        try:
            df[c] = pd.to_numeric(df[c])
        except Exception:
            pass
    return df, df_raw

def extract_params(df_raw):
    p = {}
    try: p["preco_contrato"] = float(df_raw.iat[1,4])
    except: p["preco_contrato"] = 300
    try: p["banda"] = float(df_raw.iat[2,4])
    except: p["banda"] = 0.2
    try: p["pld_down"] = float(df_raw.iat[1,6])
    except: p["pld_down"] = 360
    try: p["pld_up"] = float(df_raw.iat[2,6])
    except: p["pld_up"] = 240
    try: p["frac_down"] = float(df_raw.iat[1,8])
    except: p["frac_down"] = 0.05
    try: p["frac_up"] = float(df_raw.iat[2,8])
    except: p["frac_up"] = 0.15
    return p

# -----------------------------------------------------
# Upload e parâmetros
# -----------------------------------------------------
file = st.file_uploader("📁 Faça upload da planilha Modulacao.xlsx", type=["xlsx"])
if not file:
    st.stop()

df, df_raw = read_modulacao(file)
params = extract_params(df_raw)

st.sidebar.header("⚙️ Parâmetros do Cenário")
p_contrato = st.sidebar.number_input("Preço Contrato (R$/MWh)", value=params["preco_contrato"])
banda = st.sidebar.number_input("Banda de preço (%)", min_value=0.0, max_value=1.0, step=0.01, value=params["banda"])
pld_down = st.sidebar.number_input("PLD Gatilho Redução", value=params["pld_down"])
pld_up = st.sidebar.number_input("PLD Gatilho Aumento", value=params["pld_up"])
frac_down = st.sidebar.number_input("Redução Consumo (%)", min_value=0.0, max_value=1.0, step=0.01, value=params["frac_down"])
frac_up = st.sidebar.number_input("Aumento Consumo (%)", min_value=0.0, max_value=1.0, step=0.01, value=params["frac_up"])

# -----------------------------------------------------
# Cálculos principais
# -----------------------------------------------------
df["Consumo (MWh)"] = df["Consumo (MWh)"].astype(float)
df["Contrato Flat (MWh)"] = df["Contrato Flat (MWh)"].astype(float)
df["PLD SUL (R$/MWh)"] = df["PLD SUL (R$/MWh)"].astype(float)

# Cenário RD – modulado
df["Consumo RD (MWh)"] = df["Consumo (MWh)"]
mask_down = df["PLD SUL (R$/MWh)"] > pld_down * (1 + banda)
mask_up   = df["PLD SUL (R$/MWh)"] < pld_up * (1 - banda)
df.loc[mask_down, "Consumo RD (MWh)"] *= (1 - frac_down)
df.loc[mask_up,   "Consumo RD (MWh)"] *= (1 + frac_up)

# Contrato RD
df["Contrato Flat RD (MWh)"] = df["Contrato Flat (MWh)"]

# Diferenças
df["Dif. Consumo (MWh)"] = df["Consumo RD (MWh)"] - df["Consumo (MWh)"]
df["Dif. Contrato (MWh)"] = df["Contrato Flat RD (MWh)"] - df["Contrato Flat (MWh)"]

# Efeitos financeiros
df["Efeito Modulação (R$)"] = (df["Consumo (MWh)"] - df["Contrato Flat (MWh)"]) * df["PLD SUL (R$/MWh)"]
df["Efeito Modulação RD (R$)"] = (df["Consumo RD (MWh)"] - df["Contrato Flat RD (MWh)"]) * df["PLD SUL (R$/MWh)"]
df["Dif. Modulação (R$)"] = df["Efeito Modulação RD (R$)"] - df["Efeito Modulação (R$)"]

## -----------------------------------------------------
# KPIs agregados – corrigido para evitar duplicidade
# -----------------------------------------------------
st.subheader("📊 Indicadores Agregados (somatório)")

# Filtra apenas linhas válidas (descarta duplicados RD, se existirem)
if "Consumo RD (MWh)" in df.columns:
    df_valid = df.loc[df["Consumo (MWh)"].notna()].copy()
else:
    df_valid = df.copy()

# Soma apenas a metade “base” (se houver linhas duplicadas)
# Detecta se há duplicidade por data/hora
if df_valid.index.duplicated().any():
    df_valid = df_valid[~df_valid.index.duplicated(keep="first")]

# Agregações coerentes com a planilha Excel
sum_base = df_valid["Consumo (MWh)"].sum()
sum_rd   = df_valid["Consumo RD (MWh)"].sum()
dif_c    = sum_rd - sum_base

sum_flat = df_valid["Contrato Flat (MWh)"].sum()
sum_flat_rd = df_valid["Contrato Flat RD (MWh)"].sum()
dif_flat = sum_flat_rd - sum_flat

efeito_mod = df_valid["Efeito Modulação (R$)"].sum()
efeito_mod_rd = df_valid["Efeito Modulação RD (R$)"].sum()
dif_mod = efeito_mod_rd - efeito_mod

# KPIs formatados
col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Consumo (MWh)", f"{sum_base:.6f}")
    st.metric("Consumo RD (MWh)", f"{sum_rd:.6f}")
    st.metric("Dif. Consumo (MWh)", f"{dif_c:.6f}")
with col2:
    st.metric("Contrato Flat (MWh)", f"{sum_flat:.6f}")
    st.metric("Contrato Flat RD (MWh)", f"{sum_flat_rd:.6f}")
    st.metric("Dif. Contrato (MWh)", f"{dif_flat:.6f}")
with col3:
    st.metric("Efeito Modulação (R$)", f"{efeito_mod:,.2f}")
    st.metric("Efeito Modulação RD (R$)", f"{efeito_mod_rd:,.2f}")
    st.metric("Dif. Modulação (R$)", f"{dif_mod:,.2f}")


# -----------------------------------------------------
# Gráficos
# -----------------------------------------------------
df_plot = df.reset_index()
if "timestamp" not in df_plot.columns:
    if "Data" in df_plot.columns and "Hora" in df_plot.columns:
        df_plot["timestamp"] = pd.to_datetime(df_plot["Data"].astype(str) + " " + df_plot["Hora"].astype(str) + ":00")

if all(c in df_plot.columns for c in ["Consumo (MWh)", "Consumo RD (MWh)"]):
    fig1 = px.line(
        df_plot,
        x="timestamp",
        y=["Consumo (MWh)", "Consumo RD (MWh)"],
        labels={"value": "MWh", "timestamp": "Tempo", "variable": "Série"},
        title="Consumo vs Consumo RD (MWh)"
    )
    st.plotly_chart(fig1, use_container_width=True)

if "Dif. Modulação (R$)" in df_plot.columns:
    fig2 = px.bar(
        df_plot,
        x="timestamp",
        y="Dif. Modulação (R$)",
        title="Δ Efeito Modulação (R$)",
        labels={"timestamp": "Tempo", "Dif. Modulação (R$)": "Δ R$"}
    )
    st.plotly_chart(fig2, use_container_width=True)

# -----------------------------------------------------
# Exportação
# -----------------------------------------------------
st.subheader("💾 Exportar Resultados")
st.download_button(
    "Baixar CSV com resultados",
    df.reset_index().to_csv(index=False).encode("utf-8"),
    "resultado_modulacao_v1_1.csv",
    "text/csv"
)

st.success("✅ Cálculos concluídos com as variáveis de análise da planilha.")
