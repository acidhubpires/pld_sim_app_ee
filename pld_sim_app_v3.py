# =====================================================
# pld_sim_app_v3.py
# Simulador de Modulação de PLD – Versão 3 (Consolidada)
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v3", layout="wide")
st.title("⚡ Simulador de Modulação de PLD – Versão 3 (Consolidada)")

# -----------------------------------------------------
# Funções auxiliares
# -----------------------------------------------------
@st.cache_data
def read_modulacao(file):
    """Lê a planilha e detecta automaticamente estrutura e blocos RD/base."""
    df_raw = pd.read_excel(file, sheet_name="Consumo", header=None)
    df = pd.read_excel(file, sheet_name="Consumo", header=4)
    df = df.dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]

    # Ajustes básicos
    if "Data" in df.columns and "Hora" in df.columns:
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce")
        df["Hora"] = df["Hora"].astype(str).str.zfill(2)
        df["timestamp"] = pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00")
        df = df.set_index("timestamp")

    # Conversões seguras
    for c in df.columns:
        try:
            df[c] = pd.to_numeric(df[c])
        except Exception:
            pass

    # Detecta duplicidades: base + RD empilhados
    duplicated = df.index.duplicated(keep=False)
    if duplicated.any():
        df_base = df.loc[~df.index.duplicated(keep="first")].copy()
        df_rd = df.loc[~df.index.duplicated(keep="last")].copy()
        df_rd.columns = [c + " RD" if "RD" not in c else c for c in df_rd.columns]
        df_merged = pd.merge(df_base, df_rd, left_index=True, right_index=True, how="outer")
    else:
        df_merged = df.copy()

    return df_merged, df_raw


def extract_params(df_raw):
    """Extrai parâmetros do cabeçalho da planilha (linhas 1-3)."""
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
# Elasticidade horária
# -----------------------------------------------------
st.sidebar.markdown("### ⏱️ Elasticidade por Hora")
cols = st.sidebar.columns(4)
elasticity = {}
for i, h in enumerate(range(24)):
    col = cols[i % 4]
    elasticity[str(h).zfill(2)] = col.number_input(f"{h:02d}h", value=1.0, step=0.1, key=f"elas_{h}")

# -----------------------------------------------------
# Cálculos de modulação e cenários A/B
# -----------------------------------------------------
if "Consumo (MWh)" not in df.columns or "PLD SUL (R$/MWh)" not in df.columns:
    st.error("⚠️ A planilha precisa conter as colunas 'Consumo (MWh)' e 'PLD SUL (R$/MWh)'.")
    st.stop()

# Cenário A (base)
df["Contrato_A"] = df["Contrato Flat (MWh)"] * (1 + sens_c/100)
df["Consumo_A"] = df["Consumo (MWh)"] * (1 + sens_d/100)
df["Efeito_A"] = (df["Consumo_A"] - df["Contrato_A"]) * df["PLD SUL (R$/MWh)"]

# Cenário B (modulado)
df["Consumo_B"] = df["Consumo_A"]
mask_down = df["PLD SUL (R$/MWh)"] > pld_down * (1 + banda)
mask_up   = df["PLD SUL (R$/MWh)"] < pld_up * (1 - banda)

for h in range(24):
    mask_h = df["Hora"] == str(h).zfill(2)
    peso = elasticity[str(h).zfill(2)]
    df.loc[mask_down & mask_h, "Consumo_B"] *= (1 - frac_down * peso)
    df.loc[mask_up & mask_h, "Consumo_B"] *= (1 + frac_up * peso)

df["Contrato_B"] = df["Contrato_A"]
df["Efeito_B"] = (df["Consumo_B"] - df["Contrato_B"]) * df["PLD SUL (R$/MWh)"]
df["Δ_Exposição"] = df["Efeito_B"] - df["Efeito_A"]

# -----------------------------------------------------
# KPIs consolidados (corrigindo duplicidade)
# -----------------------------------------------------
df_kpi = df[~df.index.duplicated(keep="first")]

sum_base = df_kpi["Consumo_A"].sum()
sum_mod  = df_kpi["Consumo_B"].sum()
dif_cons = sum_mod - sum_base
sum_flat = df_kpi["Contrato_A"].sum()
sum_flat_rd = df_kpi["Contrato_B"].sum()
dif_flat = sum_flat_rd - sum_flat
ef_mod = df_kpi["Efeito_A"].sum()
ef_mod_rd = df_kpi["Efeito_B"].sum()
dif_mod = ef_mod_rd - ef_mod

st.subheader("📊 Indicadores Agregados (somatório)")
c1, c2, c3 = st.columns(3)
with c1:
    st.metric("Consumo (MWh)", f"{sum_base:.6f}")
    st.metric("Consumo RD (MWh)", f"{sum_mod:.6f}")
    st.metric("Dif. Consumo (MWh)", f"{dif_cons:.6f}")
with c2:
    st.metric("Contrato Flat (MWh)", f"{sum_flat:.6f}")
    st.metric("Contrato Flat RD (MWh)", f"{sum_flat_rd:.6f}")
    st.metric("Dif. Contrato (MWh)", f"{dif_flat:.6f}")
with c3:
    st.metric("Efeito Modulação (R$)", f"{ef_mod:,.2f}")
    st.metric("Efeito Modulação RD (R$)", f"{ef_mod_rd:,.2f}")
    st.metric("Dif. Modulação (R$)", f"{dif_mod:,.2f}")

# -----------------------------------------------------
# Gráficos
# -----------------------------------------------------
df_plot = df_kpi.reset_index().rename(columns={"index": "timestamp"})
if "timestamp" not in df_plot.columns:
    if "Data" in df_plot.columns and "Hora" in df_plot.columns:
        df_plot["timestamp"] = pd.to_datetime(df_plot["Data"].astype(str) + " " + df_plot["Hora"].astype(str) + ":00")

if all(c in df_plot.columns for c in ["Consumo_A", "Consumo_B"]):
    fig1 = px.line(
        df_plot,
        x="timestamp",
        y=["Consumo_A", "Consumo_B"],
        labels={"value": "MWh", "timestamp": "Tempo", "variable": "Cenário"},
        title="Consumo Ajustado (A) vs Modulado (B)"
    )
    fig1.update_layout(legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig1, use_container_width=True)

if "Δ_Exposição" in df_plot.columns:
    fig2 = px.bar(
        df_plot,
        x="timestamp",
        y="Δ_Exposição",
        title="Δ Exposição PLD (R$) – Cenário B - A",
        labels={"timestamp": "Tempo", "Δ_Exposição": "R$"}
    )
    st.plotly_chart(fig2, use_container_width=True)

# -----------------------------------------------------
# Exportação
# -----------------------------------------------------
csv = df.reset_index().to_csv(index=False).encode("utf-8")
st.download_button("💾 Baixar resultados (CSV)", csv, "resultado_modulacao_v3.csv", "text/csv")

st.success("✅ Simulação consolidada concluída com detecção automática de blocos RD/base e gráficos corrigidos.")
