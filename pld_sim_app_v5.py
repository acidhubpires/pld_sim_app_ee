# =====================================================
# pld_sim_app_v5.py
# Simulador de Modulação de PLD – Versão 5 (Intelligence Layer)
# Complementa a v4 com 7 índices, gráficos avançados e rankings
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v5 – Intelligence", layout="wide")
st.title("⚡ Simulador de Modulação de PLD – v5 (Intelligence Layer)")

# ------------------------------
# Utils robustos
# ------------------------------
def to_num(x):
    try:
        return pd.to_numeric(x)
    except Exception:
        return x

@st.cache_data(show_spinner=False)
def read_sheet(file):
    df = pd.read_excel(file, sheet_name="Consumo", header=4)
    df = df.dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]

    # Data & Hora robusto
    if "Data" not in df.columns or "Hora" not in df.columns:
        st.error("❌ A planilha precisa conter as colunas 'Data' e 'Hora'.")
        st.stop()

    df["Data"] = df["Data"].astype(str).str.strip()
    df["Data"] = pd.to_datetime(df["Data"], errors="coerce", dayfirst=True)

    df["Hora"] = (
        df["Hora"].astype(str)
        .str.extract(r"(\d{1,2})")[0]
        .fillna("0")
        .astype(int)
        .clip(0, 23)
        .astype(str)
        .str.zfill(2)
    )

    df = df[df["Data"].notna()].copy()
    df["timestamp"] = pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00")
    df = df[df["timestamp"].notna()].copy()
    df = df.set_index("timestamp").sort_index()

    # Numéricos chave (se existirem)
    for c in [
        "Consumo (MWh)", "Contrato Flat (MWh)", "Consumo - Contrato (MWh)",
        "PLD SUL (R$/MWh)", "Efeito Modulação (R$)",
        "Consumo RD (MWh)", "Contrato Flat RD (MWh)",
        "Consumo RD - Contrato (MWh)", "Efeito Modulação RD (R$)"
    ]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    # remove linhas sem os campos-chave que usaremos
    keys = [k for k in ["Consumo (MWh)", "Contrato Flat (MWh)", "PLD SUL (R$/MWh)"] if k in df.columns]
    df = df.dropna(subset=keys, how="any")
    df = df[~df.index.duplicated(keep="first")].copy()
    return df

def read_params_top(file):
    raw = pd.read_excel(file, sheet_name="Consumo", header=None)
    def get(i,j,default):
        try: return float(raw.iat[i,j])
        except Exception: return default
    return {
        "preco_contrato": get(1,4,300.0),
        "banda":          get(2,4,0.20),
        "pld_down":       get(1,6,360.0),
        "pld_up":         get(2,6,240.0),
        "frac_down":      get(1,8,0.05),
        "frac_up":        get(2,8,0.15),
    }

# ------------------------------
# Upload
# ------------------------------
file = st.file_uploader("📁 Faça upload da planilha Modulacao.xlsx", type=["xlsx"])
if not file:
    st.stop()

df = read_sheet(file)
params = read_params_top(file)

# ------------------------------
# Sidebar – parâmetros + elasticidade
# ------------------------------
st.sidebar.header("⚙️ Parâmetros do Cenário")
p_contrato = st.sidebar.number_input("Preço Contrato (R$/MWh)", value=float(params["preco_contrato"]))
banda      = st.sidebar.number_input("Banda de preço (%)", min_value=0.0, max_value=1.0, step=0.01, value=float(params["banda"]))
pld_down   = st.sidebar.number_input("PLD Gatilho Redução (R$/MWh)", value=float(params["pld_down"]))
pld_up     = st.sidebar.number_input("PLD Gatilho Aumento (R$/MWh)",  value=float(params["pld_up"]))
frac_down  = st.sidebar.number_input("Redução Consumo (fração)", min_value=0.0, max_value=1.0, step=0.01, value=float(params["frac_down"]))
frac_up    = st.sidebar.number_input("Aumento Consumo (fração)",  min_value=0.0, max_value=1.0, step=0.01, value=float(params["frac_up"]))
sens_c     = st.sidebar.slider("Ajuste Contrato (±%)", -30, 30, 0)
sens_d     = st.sidebar.slider("Ajuste Consumo (±%)", -30, 30, 0)

st.sidebar.markdown("### ⏱️ Elasticidade por Hora (pesos)")
cols = st.sidebar.columns(4)
elasticity = {}
for i,h in enumerate(range(24)):
    col = cols[i%4]
    elasticity[str(h).zfill(2)] = col.number_input(f"{h:02d}h", value=1.0, step=0.1, key=f"elas_{h}")

# ------------------------------
# Simulação A (ajustada) e B (modulada ou RD planilha)
# ------------------------------
# Ajustes sensibilidade
df["Contrato_A"] = df["Contrato Flat (MWh)"] * (1 + sens_c/100.0)
df["Consumo_A"]  = df["Consumo (MWh)"]       * (1 + sens_d/100.0)

# RD da planilha, se existir
if "Consumo RD (MWh)" in df.columns and df["Consumo RD (MWh)"].notna().any():
    df["Consumo_B"] = df["Consumo RD (MWh)"]
else:
    df["Consumo_B"] = df["Consumo_A"]
    mask_down = df["PLD SUL (R$/MWh)"] > (pld_down * (1 + banda))
    mask_up   = df["PLD SUL (R$/MWh)"] < (pld_up   * (1 - banda))
    for h in range(24):
        mh = (df["Hora"] == str(h).zfill(2))
        w  = elasticity[str(h).zfill(2)]
        df.loc[mask_down & mh, "Consumo_B"] *= (1 - frac_down * w)
        df.loc[mask_up   & mh, "Consumo_B"] *= (1 + frac_up   * w)

# Contrato B
if "Contrato Flat RD (MWh)" in df.columns and df["Contrato Flat RD (MWh)"].notna().any():
    df["Contrato_B"] = df["Contrato Flat RD (MWh)"]
else:
    df["Contrato_B"] = df["Contrato_A"]

# Efeitos e deltas por período
df["Efeito_A"] = (df["Consumo_A"] - df["Contrato_A"]) * df["PLD SUL (R$/MWh)"]
df["Efeito_B"] = (df["Consumo_B"] - df["Contrato_B"]) * df["PLD SUL (R$/MWh)"]
df["Δ Exposição (R$)"] = df["Efeito_B"] - df["Efeito_A"]          # pedido v4
df["Δ Consumo (MWh)"]  = df["Consumo_B"] - df["Consumo_A"]

# ---------------------------------
# TABS
# ---------------------------------
tab_sim, tab_intel, tab_heat, tab_rank = st.tabs(["Simulação (v4+)", "Índices (v5)", "Heatmaps", "Ranking & Export"])

# ================================
# TAB 1 – Simulação (KPIs + Gráficos principais)
# ================================
with tab_sim:
    st.subheader("📊 KPIs do Cenário (somatório)")
    sum_base      = df["Consumo_A"].sum()
    sum_mod       = df["Consumo_B"].sum()
    dif_cons      = (df["Consumo_B"] - df["Consumo_A"]).sum()
    sum_flat      = df["Contrato_A"].sum()
    sum_flat_rd   = df["Contrato_B"].sum()
    dif_flat      = (df["Contrato_B"] - df["Contrato_A"]).sum()
    efeito_mod    = df["Efeito_A"].sum()
    efeito_mod_rd = df["Efeito_B"].sum()
    dif_mod       = (df["Efeito_B"] - df["Efeito_A"]).sum()

    c1,c2,c3 = st.columns(3)
    with c1:
        st.metric("Consumo (MWh)", f"{sum_base:.6f}")
        st.metric("Consumo RD (MWh)", f"{sum_mod:.6f}")
        st.metric("Δ Consumo (MWh)", f"{dif_cons:.6f}")
    with c2:
        st.metric("Contrato Flat (MWh)", f"{sum_flat:.6f}")
        st.metric("Contrato Flat RD (MWh)", f"{sum_flat_rd:.6f}")
        st.metric("Δ Contrato (MWh)", f"{dif_flat:.6f}")
    with c3:
        st.metric("Efeito Modulação (R$)", f"{efeito_mod:,.2f}")
        st.metric("Efeito Modulação RD (R$)", f"{efeito_mod_rd:,.2f}")
        st.metric("Δ Modulação (R$)", f"{dif_mod:,.2f}")

    st.markdown("---")

    dfp = df.reset_index().rename(columns={"index":"timestamp"})

    # PLD timeline
    if "PLD SUL (R$/MWh)" in dfp.columns:
        fig_pld = px.line(dfp, x="timestamp", y="PLD SUL (R$/MWh)", title="PLD SUL (R$/MWh) – Timeline")
        st.plotly_chart(fig_pld, use_container_width=True)

    # Consumo Ajustado vs Modulado
    fig_cons = px.line(
        dfp, x="timestamp", y=["Consumo_A","Consumo_B"],
        labels={"value":"MWh","variable":"Série"},
        title="Consumo Ajustado (A) vs Modulado (B)"
    )
    fig_cons.update_layout(legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig_cons, use_container_width=True)

    # Δ Exposição por período
    fig_delta = px.bar(
        dfp, x="timestamp", y="Δ Exposição (R$)",
        title="Δ Exposição PLD por Período (R$) – (B - A)",
        labels={"timestamp":"Tempo","Δ Exposição (R$)":"R$"}
    )
    st.plotly_chart(fig_delta, use_container_width=True)

# ================================
# TAB 2 – Índices (v5): 7 KPIs inteligentes
# ================================
with tab_intel:
    st.subheader("🧠 Índices Inteligentes")

    # Preparos
    C_A   = df["Consumo_A"]
    C_B   = df["Consumo_B"]
    PLD   = df["PLD SUL (R$/MWh)"]
    dC    = C_B - C_A
    dPLD  = PLD.diff()

    # 1) IEH – Índice de Elasticidade Horária
    # IEH_t = (ΔC/C_prev) / (ΔPLD/PLD_prev); robustez: evitar divisões por zero
    C_prev   = C_A.shift(1).replace(0, np.nan)
    PLD_prev = PLD.shift(1).replace(0, np.nan)
    ieh_t = ( (C_A - C_prev) / C_prev ) / ( (PLD - PLD_prev) / PLD_prev )
    ieh_t = ieh_t.replace([np.inf, -np.inf], np.nan)
    IEH = np.nanmedian(ieh_t)  # robustez: mediana

    # 2) ρCP – Correlação Consumo–PLD (com A ou B? usamos A para estrutura base)
    rhoCP = pd.Series(C_A).corr(pd.Series(PLD))

    # 3) IDT – Deslocamento temporal (pico de consumo vs pico de PLD) por dia → média
    df_day = df.copy()
    df_day["dia"] = df_day.index.date
    df_day["h"] = df_day["Hora"].astype(int)
    def peak_hour(s):
        # retorna hora do máximo
        if s.empty: return np.nan
        idx = s.idxmax()
        try:
            return df_day.loc[idx, "h"]
        except Exception:
            return np.nan

    peak_cons_by_day = df_day.groupby("dia")["Consumo_B"].apply(peak_hour)
    peak_pld_by_day  = df_day.groupby("dia")["PLD SUL (R$/MWh)"].apply(peak_hour)
    idt_series = peak_cons_by_day - peak_pld_by_day
    IDT = np.nanmedian(idt_series)

    # 4) IMD – Margem Dinâmica
    IMD = ( (PLD * (C_A - C_B)).sum() ) / (C_A.sum() if C_A.sum()!=0 else np.nan)

    # 5) IEM – Eficiência da Modulação
    num = ( (df["Efeito_B"] - df["Efeito_A"]).abs().sum() )
    den = ( (C_B - C_A).abs().sum() )
    IEM = num / den if den and den!=0 else np.nan

    # 6) IVD – Variabilidade Direcional
    # sinal de (ΔC * ΔPLD) → variância do sinal
    sign_series = np.sign((C_B - C_A).fillna(0) * dPLD.fillna(0))
    IVD = np.nanvar(sign_series)

    # 7) IAO – Aderência Operacional
    pld_mean = PLD.mean()
    corretos = ((PLD > pld_mean) & (C_B < C_A)) | ((PLD < pld_mean) & (C_B > C_A))
    IAO = corretos.mean()

    # Painel dos 7 índices
    colA, colB, colC, colD = st.columns(4)
    with colA:
        st.metric("IEH (mediana)", f"{IEH:.3f}" if pd.notna(IEH) else "NaN")
        st.metric("ρCP (Consumo vs PLD)", f"{rhoCP:.3f}" if pd.notna(rhoCP) else "NaN")
    with colB:
        st.metric("IDT (h pico C − pico PLD)", f"{IDT:.2f} h" if pd.notna(IDT) else "NaN")
        st.metric("IMD (R$/MWh mod.)", f"{IMD:,.2f}" if pd.notna(IMD) else "NaN")
    with colC:
        st.metric("IEM (R$/MWh Δ)", f"{IEM:,.3f}" if pd.notna(IEM) else "NaN")
        st.metric("IVD (var sinal)", f"{IVD:.3f}" if pd.notna(IVD) else "NaN")
    with colD:
        st.metric("IAO (0–1)", f"{IAO:.3f}" if pd.notna(IAO) else "NaN")

    st.markdown("---")

    # Scatter “para o Leonardo”: IMD × IEH, cor por IAO, tamanho por |Δ Exposição|
    df_sc = pd.DataFrame({
        "IEH": ieh_t,
        "IMD_contrib_t": (PLD * (C_A - C_B)),  # contribuição instantânea
        "IAO_flag": corretos.replace({True:1, False:0}),
        "abs_ΔExp": (df["Δ Exposição (R$)"]).abs(),
        "timestamp": df.index
    }).dropna()

    # Agrega por hora para suavizar
    sc_agg = df_sc.resample("1H").agg({
        "IEH":"median",
        "IMD_contrib_t":"sum",
        "IAO_flag":"mean",
        "abs_ΔExp":"sum"
    }).dropna()

    if not sc_agg.empty:
        fig_sc = px.scatter(
            sc_agg.reset_index(),
            x="IEH", y="IMD_contrib_t",
            color="IAO_flag", size="abs_ΔExp",
            color_continuous_scale="Turbo",
            title="Margem vs Elasticidade • cor=IAO (aderência), tamanho=|Δ Exposição|",
            labels={"IMD_contrib_t":"Σ(PLD*(C_A−C_B)) (R$)", "IEH":"Elasticidade (mediana hora)", "IAO_flag":"Aderência média"}
        )
        st.plotly_chart(fig_sc, use_container_width=True)
    else:
        st.info("Série muito curta para scatter agregado. Carregue mais períodos.")

# ================================
# TAB 3 – Heatmaps
# ================================
with tab_heat:
    st.subheader("🗓️ Heatmaps – Dia da Semana × Hora")

    dh = df.copy()
    # weekday PT
    try:
        dh["weekday"] = dh.index.day_name(locale="pt_BR.utf8")
    except Exception:
        dh["weekday"] = dh.index.day_name()
    trad = {"Monday":"Seg","Tuesday":"Ter","Wednesday":"Qua","Thursday":"Qui","Friday":"Sex","Saturday":"Sáb","Sunday":"Dom"}
    dh["weekday"] = dh["weekday"].astype(str).replace(trad)
    dh["hora"] = dh["Hora"].astype(int)

    h1, h2, h3 = st.tabs(["PLD médio", "Δ Exposição médio", "Elasticidade (pesos)"])

    with h1:
        if "PLD SUL (R$/MWh)" in dh.columns:
            p = dh.pivot_table(index="weekday", columns="hora", values="PLD SUL (R$/MWh)", aggfunc="mean")
            fig1 = px.imshow(p, aspect="auto", labels=dict(x="Hora", y="Dia", color="R$/MWh"), title="PLD médio por dia × hora")
            st.plotly_chart(fig1, use_container_width=True)
        else:
            st.info("Sem PLD para heatmap.")

    with h2:
        p = dh.pivot_table(index="weekday", columns="hora", values="Δ Exposição (R$)", aggfunc="mean")
        fig2 = px.imshow(p, aspect="auto", labels=dict(x="Hora", y="Dia", color="R$"), title="Δ Exposição médio (R$) por dia × hora")
        st.plotly_chart(fig2, use_container_width=True)

    with h3:
        elas = pd.DataFrame({f"{h:02d}": elasticity[f"{h:02d}"] for h in range(24)}, index=["peso"])
        fig3 = px.imshow(elas, aspect="auto", labels=dict(x="Hora", y="", color="Peso"), title="Elasticidade configurada (pesos por hora)")
        st.plotly_chart(fig3, use_container_width=True)

# ================================
# TAB 4 – Ranking & Export
# ================================
with tab_rank:
    st.subheader("🏆 Ranking e Exportação")

    # Ranking horário por “ganho marginal” (Δ Exposição negativo é saving)
    rk = df.copy()
    rk["weekday"] = df.index.dayofweek
    rk["hora_int"] = rk["Hora"].astype(int)
    grp = rk.groupby(["weekday","hora_int"]).agg({
        "Δ Exposição (R$)":"mean",
        "PLD SUL (R$/MWh)":"mean",
        "Consumo_A":"mean",
        "Consumo_B":"mean"
    }).rename(columns={
        "Δ Exposição (R$)":"ΔExpos_médio_R$",
        "PLD SUL (R$/MWh)":"PLD_médio",
        "Consumo_A":"Consumo_A_médio",
        "Consumo_B":"Consumo_B_médio"
    }).reset_index()

    # Ordena pelos melhores (menores custos médios / maior saving → valores mais negativos)
    grp = grp.sort_values(by="ΔExpos_médio_R$", ascending=True)
    st.dataframe(grp.head(50), use_container_width=True)

    # Export
    st.download_button(
        "💾 Baixar resultados (v5) – linhas completas",
        df.reset_index().to_csv(index=False).encode("utf-8"),
        file_name="resultado_modulacao_v5.csv",
        mime="text/csv"
    )

    idx_tbl = pd.DataFrame({
        "IEH_mediana":[IEH],
        "rhoCP":[rhoCP],
        "IDT_horas":[IDT],
        "IMD_R$_por_MWh_mod":[IMD],
        "IEM_R$_por_MWh_delta":[IEM],
        "IVD_var_sinal":[IVD],
        "IAO_0a1":[IAO]
    })
    st.download_button(
        "💾 Baixar Índices Inteligentes (v5)",
        idx_tbl.to_csv(index=False).encode("utf-8"),
        file_name="indices_inteligentes_v5.csv",
        mime="text/csv"
    )

st.success("🚀 v5 pronta: 7 índices, gráficos avançados, heatmaps, ranking e export. Ideal para discussão executiva e técnica.")
