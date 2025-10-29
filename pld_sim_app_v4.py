# =====================================================
# pld_sim_app_v4.py
# Simulador de Modulação de PLD – Versão 4
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v4", layout="wide")
st.title("⚡ Simulador de Modulação de PLD – v4")

# -----------------------------------------------------
# Helpers robustos
# -----------------------------------------------------

def _to_num(s):
    """Converte para número, retornando NaN quando não possível."""
    try:
        return pd.to_numeric(s)
    except Exception:
        return s

@st.cache_data(show_spinner=False)
def read_sheet(file):
    """
    Lê a planilha 'Consumo' (cabeçalho na linha 5 = header=4) e saneia:
    - remove colunas totalmente vazias
    - normaliza Data/Hora e cria timestamp
    - força colunas numéricas relevantes
    - remove linhas inválidas
    """
    df = pd.read_excel(file, sheet_name="Consumo", header=4)
    df = df.dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]

    # Padroniza Data/Hora
    if "Data" in df.columns:
        df["Data"] = df["Data"].astype(str).str.strip()
        # aceita formatos brasileiros; dayfirst ajuda
        df["Data"] = pd.to_datetime(df["Data"], errors="coerce", dayfirst=True)
    else:
        st.error("❌ Coluna 'Data' não encontrada.")
        st.stop()

    if "Hora" in df.columns:
        # extrai número da hora (0–23) mesmo que venha "0" ou "00:00"
        df["Hora"] = (
            df["Hora"]
            .astype(str)
            .str.extract(r"(\d{1,2})")[0]
            .fillna("0")
            .astype(int)
            .clip(lower=0, upper=23)
            .astype(str)
            .str.zfill(2)
        )
    else:
        st.error("❌ Coluna 'Hora' não encontrada.")
        st.stop()

    # timestamp
    ts_ok = df["Data"].notna()
    df = df.loc[ts_ok].copy()
    df["timestamp"] = pd.to_datetime(
        df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00",
        errors="coerce"
    )
    df = df[df["timestamp"].notna()].copy()
    df = df.set_index("timestamp").sort_index()

    # Converte colunas principais para numérico (quando existirem)
    num_cols = [
        "Consumo (MWh)",
        "Contrato Flat (MWh)",
        "Consumo - Contrato (MWh)",
        "PLD SUL (R$/MWh)",
        "Efeito Modulação (R$)",
        "Consumo RD (MWh)",
        "Contrato Flat RD (MWh)",
        "Consumo RD - Contrato (MWh)",
        "Efeito Modulação RD (R$)",
    ]
    for c in num_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    # Remove linhas totalmente vazias nas colunas-chave
    key_cols = [c for c in ["Consumo (MWh)", "Contrato Flat (MWh)", "PLD SUL (R$/MWh)"] if c in df.columns]
    df = df.dropna(subset=key_cols, how="any")

    # Elimina duplicidades de timestamp mantendo a primeira ocorrência
    df = df[~df.index.duplicated(keep="first")].copy()

    return df

def extract_params_top(file):
    """Extrai parâmetros do topo da aba (linhas 1–3 sem header)."""
    raw = pd.read_excel(file, sheet_name="Consumo", header=None)
    def _get(i, j, default):
        try:
            return float(raw.iat[i, j])
        except Exception:
            return default

    params = {
        "preco_contrato": _get(1, 4, 300.0),
        "banda":          _get(2, 4, 0.20),
        "pld_down":       _get(1, 6, 360.0),
        "pld_up":         _get(2, 6, 240.0),
        "frac_down":      _get(1, 8, 0.05),
        "frac_up":        _get(2, 8, 0.15),
    }
    return params

# -----------------------------------------------------
# Upload
# -----------------------------------------------------
file = st.file_uploader("📁 Faça upload da planilha Modulacao.xlsx", type=["xlsx"])
if not file:
    st.stop()

df = read_sheet(file)
params = extract_params_top(file)

# -----------------------------------------------------
# Sidebar – parâmetros e elasticidade
# -----------------------------------------------------
st.sidebar.header("⚙️ Parâmetros do Cenário")
p_contrato = st.sidebar.number_input("Preço Contrato (R$/MWh)", value=float(params["preco_contrato"]))
banda      = st.sidebar.number_input("Banda de preço (%)", min_value=0.0, max_value=1.0, step=0.01, value=float(params["banda"]))
pld_down   = st.sidebar.number_input("PLD Gatilho Redução (R$/MWh)", value=float(params["pld_down"]))
pld_up     = st.sidebar.number_input("PLD Gatilho Aumento (R$/MWh)",  value=float(params["pld_up"]))
frac_down  = st.sidebar.number_input("Redução Consumo (fração)", min_value=0.0, max_value=1.0, step=0.01, value=float(params["frac_down"]))
frac_up    = st.sidebar.number_input("Aumento Consumo (fração)",  min_value=0.0, max_value=1.0, step=0.01, value=float(params["frac_up"]))
sens_c     = st.sidebar.slider("Ajuste Contrato (±%)", -30, 30, 0)
sens_d     = st.sidebar.slider("Ajuste Consumo (±%)", -30, 30, 0)

st.sidebar.markdown("### ⏱️ Elasticidade por Hora")
cols = st.sidebar.columns(4)
elasticity = {}
for i, h in enumerate(range(24)):
    col = cols[i % 4]
    elasticity[str(h).zfill(2)] = col.number_input(f"{h:02d}h", value=1.0, step=0.1, key=f"elas_{h}")

# -----------------------------------------------------
# Base (Ajustado) e RD (da planilha ou calculado)
# -----------------------------------------------------
# Ajustes “sensibilidade”
df["Contrato_A"] = df["Contrato Flat (MWh)"] * (1 + sens_c / 100.0)
df["Consumo_A"]  = df["Consumo (MWh)"]       * (1 + sens_d / 100.0)

# Se a planilha já traz RD, usamos; senão, calculamos com gatilhos+elasticidade
if "Consumo RD (MWh)" in df.columns and df["Consumo RD (MWh)"].notna().any():
    df["Consumo_B"] = df["Consumo RD (MWh)"]
else:
    df["Consumo_B"] = df["Consumo_A"]
    mask_down = df["PLD SUL (R$/MWh)"] > (pld_down * (1 + banda))
    mask_up   = df["PLD SUL (R$/MWh)"] < (pld_up   * (1 - banda))
    for h in range(24):
        mh = (df["Hora"] == str(h).zfill(2))
        peso = elasticity[str(h).zfill(2)]
        df.loc[mask_down & mh, "Consumo_B"] *= (1 - frac_down * peso)
        df.loc[mask_up   & mh, "Consumo_B"] *= (1 + frac_up   * peso)

# Contrato RD: se existir, usa; senão igual ao contrato ajustado
if "Contrato Flat RD (MWh)" in df.columns and df["Contrato Flat RD (MWh)"].notna().any():
    df["Contrato_B"] = df["Contrato Flat RD (MWh)"]
else:
    df["Contrato_B"] = df["Contrato_A"]

# -----------------------------------------------------
# Efeitos e Δ Exposição por período
# -----------------------------------------------------
# Efeito Base (A) e RD (B)
df["Efeito_A"] = (df["Consumo_A"] - df["Contrato_A"]) * df["PLD SUL (R$/MWh)"]
df["Efeito_B"] = (df["Consumo_B"] - df["Contrato_B"]) * df["PLD SUL (R$/MWh)"]

# Δ Exposição PLD por período (B - A)
df["Δ Exposição (R$)"] = df["Efeito_B"] - df["Efeito_A"]

# Métricas tipo planilha (N7–O17 equivalentes)
df["Dif. Consumo (MWh)"]  = df["Consumo_B"] - df["Consumo_A"]
df["Dif. Contrato (MWh)"] = df["Contrato_B"] - df["Contrato_A"]
df["Dif. Modulação (R$)"] = df["Efeito_B"]  - df["Efeito_A"]

# -----------------------------------------------------
# KPIs agregados (sem duplicidades)
# -----------------------------------------------------
df_kpi = df.copy()  # já saneado e sem merge; índice por timestamp único

sum_base      = df_kpi["Consumo_A"].sum()
sum_mod       = df_kpi["Consumo_B"].sum()
dif_cons      = df_kpi["Dif. Consumo (MWh)"].sum()
sum_flat      = df_kpi["Contrato_A"].sum()
sum_flat_rd   = df_kpi["Contrato_B"].sum()
dif_flat      = df_kpi["Dif. Contrato (MWh)"].sum()
efeito_mod    = df_kpi["Efeito_A"].sum()
efeito_mod_rd = df_kpi["Efeito_B"].sum()
dif_mod       = df_kpi["Dif. Modulação (R$)"].sum()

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
    st.metric("Efeito Modulação (R$)", f"{efeito_mod:,.2f}")
    st.metric("Efeito Modulação RD (R$)", f"{efeito_mod_rd:,.2f}")
    st.metric("Dif. Modulação (R$)", f"{dif_mod:,.2f}")

st.divider()

# -----------------------------------------------------
# Gráficos
# -----------------------------------------------------
df_plot = df_kpi.reset_index().rename(columns={"index": "timestamp"})

# 1) PLD timeline
if "PLD SUL (R$/MWh)" in df_plot.columns:
    fig_pld = px.line(
        df_plot, x="timestamp", y="PLD SUL (R$/MWh)",
        title="PLD SUL (R$/MWh) – Timeline",
        labels={"timestamp": "Tempo", "PLD SUL (R$/MWh)": "R$/MWh"}
    )
    st.plotly_chart(fig_pld, use_container_width=True)

# 2) Consumo Ajustado vs Modulado
fig_cons = px.line(
    df_plot,
    x="timestamp",
    y=["Consumo_A", "Consumo_B"],
    labels={"value": "MWh", "timestamp": "Tempo", "variable": "Série"},
    title="Consumo Ajustado (A) vs Modulado (B)"
)
fig_cons.update_layout(legend=dict(orientation="h", y=-0.2))
st.plotly_chart(fig_cons, use_container_width=True)

# 3) Δ Exposição por período
fig_delta = px.bar(
    df_plot,
    x="timestamp",
    y="Δ Exposição (R$)",
    title="Δ Exposição PLD por Período (R$) – (B - A)",
    labels={"timestamp": "Tempo", "Δ Exposição (R$)": "R$"}
)
st.plotly_chart(fig_delta, use_container_width=True)

st.divider()

# -----------------------------------------------------
# Heatmap Dia-da-semana × Hora
# -----------------------------------------------------
st.subheader("🗓️ Heatmap – Dia da Semana × Hora")

df_hm = df_kpi.copy()
df_hm["weekday"] = df_hm.index.day_name(locale="pt_BR.utf8") if hasattr(pd.Index, "day_name") else df_hm.index.day_name()
# fallback se locale não disponível
try:
    df_hm["weekday"] = df_hm.index.day_name(locale="pt_BR.utf8")
except Exception:
    df_hm["weekday"] = df_hm.index.day_name()

df_hm["weekday"] = pd.Categorical(
    df_hm["weekday"],
    categories=["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],
    ordered=True
)
# Ajusta nomes para PT se desejar:
trad = {
    "Monday": "Seg", "Tuesday": "Ter", "Wednesday": "Qua",
    "Thursday": "Qui", "Friday": "Sex", "Saturday": "Sáb", "Sunday": "Dom"
}
df_hm["weekday"] = df_hm["weekday"].astype(str).replace(trad)

df_hm["hora"] = df_hm["Hora"].astype(int)

tab1, tab2 = st.tabs(["PLD médio", "Elasticidade (pesos)"])
with tab1:
    if "PLD SUL (R$/MWh)" in df_hm.columns:
        pld_pivot = df_hm.pivot_table(index="weekday", columns="hora", values="PLD SUL (R$/MWh)", aggfunc="mean")
        fig_hm_pld = px.imshow(
            pld_pivot,
            aspect="auto",
            title="PLD médio por Dia da Semana × Hora",
            labels=dict(x="Hora", y="Dia", color="R$/MWh")
        )
        st.plotly_chart(fig_hm_pld, use_container_width=True)
    else:
        st.info("PLD não encontrado para o heatmap.")

with tab2:
    # Apenas exibe a matriz dos pesos atuais (elasticidade)
    elas = pd.DataFrame(
        [elasticity[str(h).zfill(2)] for h in range(24)],
        index=[f"{h:02d}" for h in range(24)],
        columns=["peso"]
    ).T  # para exibir horas em colunas
    fig_hm_elas = px.imshow(
        elas,
        aspect="auto",
        title="Elasticidade configurada por Hora (pesos)",
        labels=dict(x="Hora", y="", color="Peso")
    )
    st.plotly_chart(fig_hm_elas, use_container_width=True)

st.divider()

# -----------------------------------------------------
# Exportação
# -----------------------------------------------------
st.subheader("💾 Exportar Resultados")
st.download_button(
    "Baixar CSV (v4) com colunas derivadas",
    df.reset_index().to_csv(index=False).encode("utf-8"),
    file_name="resultado_modulacao_v4.csv",
    mime="text/csv"
)

st.success("✅ v4 pronta: Δ Exposição por período, KPIs, gráficos e heatmap implementados.")
