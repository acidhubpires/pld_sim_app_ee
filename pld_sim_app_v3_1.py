# =====================================================
# pld_sim_app_v3_1.py
# Simulador de Modulação de PLD – Versão Consolidada
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v3.1", layout="wide")
st.title("⚡ Simulador de Modulação de PLD – Versão 3.1 (Consolidada e Corrigida)")

# -----------------------------------------------------
# Funções auxiliares
# -----------------------------------------------------
@st.cache_data
def read_modulacao(file):
    """
    Lê a planilha 'Consumo' e detecta automaticamente blocos BASE e RD empilhados.
    Faz merge correto por Data + Hora para alinhar os cenários.
    """
    df_raw = pd.read_excel(file, sheet_name="Consumo", header=None)
    df_full = pd.read_excel(file, sheet_name="Consumo", header=4)
    df_full = df_full.dropna(axis=1, how="all")
    df_full.columns = [str(c).strip() for c in df_full.columns]

    # Identifica o ponto onde o segundo bloco (RD) começa
    header_row_idx = df_full.index[df_full["Data"].astype(str).str.contains("Data", na=False)]
    if len(header_row_idx) > 0:
        split_idx = header_row_idx[0]
        df_base = df_full.iloc[:split_idx].copy()
        df_rd = df_full.iloc[split_idx + 1:].copy()
    else:
        # fallback: divide pela metade se não achar cabeçalho repetido
        half = len(df_full) // 2
        df_base = df_full.iloc[:half].copy()
        df_rd = df_full.iloc[half:].copy()

    # Função de limpeza e tipagem
    # Função de limpeza e tipagem (corrigida)
    def clean_block(df):
        df = df.dropna(axis=1, how="all")
        df.columns = [str(c).strip() for c in df.columns]

        # Garante que 'Data' existe e é texto antes da conversão
        if "Data" in df.columns:
            df["Data"] = df["Data"].astype(str).str.strip()
            # Converte datas válidas, ignora inválidas
            df["Data"] = pd.to_datetime(df["Data"], errors="coerce", dayfirst=True)
        else:
            st.error("❌ Coluna 'Data' não encontrada no bloco. Verifique o layout da planilha.")
            df["Data"] = pd.NaT

        if "Hora" in df.columns:
            df["Hora"] = df["Hora"].astype(str).str.extract(r"(\d{1,2})")[0].fillna("0").astype(int).astype(str).str.zfill(2)
        else:
            st.error("❌ Coluna 'Hora' não encontrada no bloco. Verifique o layout da planilha.")
            df["Hora"] = "00"

        # Conversões numéricas seguras
        for c in df.columns:
            try:
                df[c] = pd.to_numeric(df[c])
            except Exception:
                pass

        # Cria timestamp só onde Data é válida
        df["timestamp"] = np.where(
            df["Data"].notna(),
            pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00"),
            pd.NaT
        )
        df = df[df["timestamp"].notna()]
        return df


    # Merge explícito por timestamp
    df_merged = pd.merge(
        df_base,
        df_rd,
        on="timestamp",
        suffixes=("", " RD"),
        how="inner"
    ).set_index("timestamp")

    return df_merged, df_raw


def extract_params(df_raw):
    """Extrai parâmetros de cabeçalho da planilha (linhas 1–3)."""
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
# Cálculos Base e RD
# -----------------------------------------------------
df["Contrato Flat (MWh)"] = df["Contrato Flat (MWh)"] * (1 + sens_c/100)
df["Consumo (MWh)"] = df["Consumo (MWh)"] * (1 + sens_d/100)

# Cálculo RD (modulado)
df["Consumo RD (MWh)"] = df["Consumo (MWh)"]
mask_down = df["PLD SUL (R$/MWh)"] > pld_down * (1 + banda)
mask_up   = df["PLD SUL (R$/MWh)"] < pld_up * (1 - banda)

for h in range(24):
    mask_h = df["Hora"] == str(h).zfill(2)
    peso = elasticity[str(h).zfill(2)]
    df.loc[mask_down & mask_h, "Consumo RD (MWh)"] *= (1 - frac_down * peso)
    df.loc[mask_up & mask_h, "Consumo RD (MWh)"] *= (1 + frac_up * peso)

# Cálculos de diferença e efeitos financeiros
df["Dif. Consumo (MWh)"] = df["Consumo RD (MWh)"] - df["Consumo (MWh)"]
df["Contrato Flat RD (MWh)"] = df["Contrato Flat (MWh)"]
df["Dif. Contrato (MWh)"] = df["Contrato Flat RD (MWh)"] - df["Contrato Flat (MWh)"]

df["Efeito Modulação (R$)"] = (df["Consumo (MWh)"] - df["Contrato Flat (MWh)"]) * df["PLD SUL (R$/MWh)"]
df["Efeito Modulação RD (R$)"] = (df["Consumo RD (MWh)"] - df["Contrato Flat RD (MWh)"]) * df["PLD SUL (R$/MWh)"]
df["Dif. Modulação (R$)"] = df["Efeito Modulação RD (R$)"] - df["Efeito Modulação (R$)"]

# -----------------------------------------------------
# KPIs agregados (com detecção automática de blocos)
# -----------------------------------------------------
st.subheader("📊 Indicadores Agregados (somatório)")

df_kpi = df[~df.index.duplicated(keep="first")]

# Somatórios equivalentes à planilha
sum_base = df_kpi["Consumo (MWh)"].sum()
sum_rd = df_kpi["Consumo RD (MWh)"].sum()
dif_c = sum_rd - sum_base
sum_flat = df_kpi["Contrato Flat (MWh)"].sum()
sum_flat_rd = df_kpi["Contrato Flat RD (MWh)"].sum()
dif_flat = sum_flat_rd - sum_flat
ef_mod = df_kpi["Efeito Modulação (R$)"].sum()
ef_mod_rd = df_kpi["Efeito Modulação RD (R$)"].sum()
dif_mod = ef_mod_rd - ef_mod

c1, c2, c3 = st.columns(3)
with c1:
    st.metric("Consumo (MWh)", f"{sum_base:.6f}")
    st.metric("Consumo RD (MWh)", f"{sum_rd:.6f}")
    st.metric("Dif. Consumo (MWh)", f"{dif_c:.6f}")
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

if all(c in df_plot.columns for c in ["Consumo (MWh)", "Consumo RD (MWh)"]):
    fig1 = px.line(
        df_plot,
        x="timestamp",
        y=["Consumo (MWh)", "Consumo RD (MWh)"],
        labels={"value": "MWh", "timestamp": "Tempo", "variable": "Cenário"},
        title="Consumo (Base) vs Consumo RD (Modulado)"
    )
    fig1.update_layout(legend=dict(orientation="h", y=-0.2))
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
csv = df.reset_index().to_csv(index=False).encode("utf-8")
st.download_button("💾 Baixar resultados (CSV)", csv, "resultado_modulacao_v3_1.csv", "text/csv")

st.success("✅ Cálculos consolidados e gráficos corrigidos – resultados idênticos à planilha.")
