# =====================================================
# pld_sim_app_v2.py
# Simulador de Modulação de PLD – Versão 2
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v2", layout="wide")
st.title("📊 Simulador de Modulação de PLD – Cenários A/B e Elasticidade Horária")

# -----------------------------------------------------
# Funções auxiliares
# -----------------------------------------------------

@st.cache_data
def read_modulacao(file):
    df_raw = pd.read_excel(file, sheet_name="Consumo", header=None)
    df = pd.read_excel(file, sheet_name="Consumo", header=4)
    df = df.dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]
    # Data + hora
    df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
    df["Hora"] = df["Hora"].astype(str).str.zfill(2)
    df["timestamp"] = pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00")
    df = df.set_index("timestamp")
    # numéricos
    for c in df.columns:
        df[c] = pd.to_numeric(df[c], errors="ignore")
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

# Barra lateral
st.sidebar.header("⚙️ Parâmetros de Simulação")
p_contrato = st.sidebar.number_input("Preço Contrato (R$/MWh)", value=params["preco_contrato"])
banda = st.sidebar.number_input("Banda de preço (%)", min_value=0.0, max_value=1.0, step=0.01, value=params["banda"])
pld_down = st.sidebar.number_input("PLD Gatilho Redução", value=params["pld_down"])
pld_up = st.sidebar.number_input("PLD Gatilho Aumento", value=params["pld_up"])
frac_down = st.sidebar.number_input("Redução Consumo (%)", min_value=0.0, max_value=1.0, step=0.01, value=params["frac_down"])
frac_up = st.sidebar.number_input("Aumento Consumo (%)", min_value=0.0, max_value=1.0, step=0.01, value=params["frac_up"])
sens_c = st.sidebar.slider("Ajuste Contrato (±%)", -30, 30, 0)
sens_d = st.sidebar.slider("Ajuste Consumo (±%)", -30, 30, 0)

# -----------------------------------------------------
# Elasticidade por hora
# -----------------------------------------------------
st.sidebar.markdown("### ⏱️ Elasticidade por Hora")
default_elastic = {str(h).zfill(2): 1.0 for h in range(24)}
elasticity = {}
cols = st.sidebar.columns(4)
for i, h in enumerate(range(24)):
    col = cols[i % 4]
    elasticity[str(h).zfill(2)] = col.number_input(f"{h:02d}h", value=1.0, step=0.1, key=f"elas_{h}")

# -----------------------------------------------------
# Cenário A (base)
# -----------------------------------------------------
df["Contrato_A"] = df["Contrato Flat (MWh)"] * (1 + sens_c/100)
df["Consumo_A"] = df["Consumo (MWh)"] * (1 + sens_d/100)
df["Delta_A"] = df["Consumo_A"] - df["Contrato_A"]
df["Efeito_A"] = df["Delta_A"] * df["PLD SUL (R$/MWh)"]

# -----------------------------------------------------
# Cenário B (modulado)
# -----------------------------------------------------
df["Consumo_B"] = df["Consumo_A"]
mask_down = df["PLD SUL (R$/MWh)"] > pld_down * (1 + banda)
mask_up   = df["PLD SUL (R$/MWh)"] < pld_up * (1 - banda)
for h in range(24):
    mask_h = df["Hora"] == str(h).zfill(2)
    peso = elasticity[str(h).zfill(2)]
    df.loc[mask_down & mask_h, "Consumo_B"] *= (1 - frac_down * peso)
    df.loc[mask_up & mask_h, "Consumo_B"] *= (1 + frac_up * peso)

df["Contrato_B"] = df["Contrato_A"]
df["Delta_B"] = df["Consumo_B"] - df["Contrato_B"]
df["Efeito_B"] = df["Delta_B"] * df["PLD SUL (R$/MWh)"]

df["Δ_Exposição"] = df["Efeito_B"] - df["Efeito_A"]

# -----------------------------------------------------
# KPIs
# -----------------------------------------------------
def kpi(label, val_a, val_b, unit=""):
    diff = val_b - val_a
    st.metric(label, f"{val_b:.3f}{unit}", f"{diff:+.3f}{unit}")

st.subheader("📈 Comparativo Cenários A/B")
col1, col2, col3 = st.columns(3)
with col1:
    kpi("Consumo (MWh)", df["Consumo_A"].sum(), df["Consumo_B"].sum())
with col2:
    kpi("Contrato Flat (MWh)", df["Contrato_A"].sum(), df["Contrato_B"].sum())
with col3:
    kpi("Efeito Modulação (R$)", df["Efeito_A"].sum(), df["Efeito_B"].sum(), unit=" R$")

st.write("---")

# -----------------------------------------------------
# Gráficos 
# -----------------------------------------------------
# Garante coluna timestamp explícita
df_plot = df.reset_index().rename(columns={"index": "timestamp"})

if "timestamp" not in df_plot.columns:
    # fallback: tenta recriar timestamp a partir de Data + Hora
    if "Data" in df_plot.columns and "Hora" in df_plot.columns:
        df_plot["timestamp"] = pd.to_datetime(df_plot["Data"].astype(str) + " " + df_plot["Hora"].astype(str) + ":00")

# --- Gráfico 1: Consumo A vs B ---
if all(c in df_plot.columns for c in ["Consumo_A", "Consumo_B"]):
    fig1 = px.line(
        df_plot,
        x="timestamp",
        y=["Consumo_A", "Consumo_B"],
        labels={"value": "Consumo (MWh)", "timestamp": "Tempo", "variable": "Cenário"},
        title="Consumo Ajustado (A) vs Modulado (B)"
    )
    fig1.update_layout(legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig1, use_container_width=True)
else:
    st.warning("⚠️ Colunas 'Consumo_A' e 'Consumo_B' não encontradas — verifique a leitura da planilha.")

# --- Gráfico 2: Δ Exposição PLD ---
if "Δ_Exposição" in df_plot.columns:
    fig2 = px.bar(
        df_plot,
        x="timestamp",
        y="Δ_Exposição",
        title="Δ Exposição PLD (R$) – Cenário B - A",
        labels={"timestamp": "Tempo", "Δ_Exposição": "R$"}
    )
    st.plotly_chart(fig2, use_container_width=True)
else:
    st.warning("⚠️ Coluna 'Δ_Exposição' não encontrada — verifique os cálculos de efeito.")

# -----------------------------------------------------
# Exportação
# -----------------------------------------------------
csv = df.reset_index().to_csv(index=False).encode("utf-8")
st.download_button("💾 Baixar resultados (CSV)", csv, "resultado_modulacao_v2.csv", "text/csv")

st.success("✅ Simulação concluída. Ajuste os parâmetros e veja os efeitos instantaneamente.")
