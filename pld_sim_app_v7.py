# =====================================================
# pld_sim_app_v6.py
# Simulador de Modulação + ElectraIQ + Carbono Evitado
# =====================================================

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px

st.set_page_config(page_title="Simulador PLD v6 – ElectraIQ & Carbono", layout="wide")
st.title("⚡ Simulador de Modulação – v6 (ElectraIQ + Carbono Evitado)")

# ------------------------------
# Helpers de leitura
# ------------------------------
def to_num(x):
    try: return pd.to_numeric(x)
    except Exception: return x

@st.cache_data(show_spinner=False)
def read_sheet(file):
    df = pd.read_excel(file, sheet_name="Consumo", header=4)
    df = df.dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]

    if "Data" not in df.columns or "Hora" not in df.columns:
        st.error("❌ A planilha precisa conter as colunas 'Data' e 'Hora'.")
        st.stop()

    # Datas e horas robustas
    df["Data"] = pd.to_datetime(df["Data"].astype(str).str.strip(), errors="coerce", dayfirst=True)
    df["Hora"] = (
        df["Hora"].astype(str).str.extract(r"(\d{1,2})")[0]
        .fillna("0").astype(int).clip(0,23).astype(str).str.zfill(2)
    )

    df = df[df["Data"].notna()].copy()
    df["timestamp"] = pd.to_datetime(df["Data"].dt.strftime("%Y-%m-%d") + " " + df["Hora"] + ":00", errors="coerce")
    df = df[df["timestamp"].notna()].copy()
    df = df.set_index("timestamp").sort_index()

    # Numéricos chave
    for c in [
        "Consumo (MWh)","Contrato Flat (MWh)","PLD SUL (R$/MWh)",
        "Consumo RD (MWh)","Contrato Flat RD (MWh)",
        "Efeito Modulação (R$)","Efeito Modulação RD (R$)"
    ]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    keys = [k for k in ["Consumo (MWh)","Contrato Flat (MWh)","PLD SUL (R$/MWh)"] if k in df.columns]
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
# Sidebar – parâmetros
# ------------------------------
st.sidebar.header("⚙️ Parâmetros do Cenário")
p_contrato = st.sidebar.number_input("Preço Contrato (R$/MWh)",step =10.0 ,value=float(params["preco_contrato"]))
p_compra = st.sidebar.number_input("Preço Compra Energia (R$/MWh)", step=10.0, value=150.0)
banda      = st.sidebar.number_input("Banda de preço (%)", min_value=0.0, max_value=1.0, step=0.01, value=float(params["banda"]))
pld_down   = st.sidebar.number_input("PLD Gatilho Redução (R$/MWh)", min_value=58.6, max_value=1542.23, step=10.0, value=float(params["pld_down"]))
pld_up     = st.sidebar.number_input("PLD Gatilho Aumento (R$/MWh)", min_value=58.6, max_value=1542.23, step=10.0, value=float(params["pld_up"]))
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
# Simulação A (ajustada) e B (modulada)
# ------------------------------
df["Contrato_A"] = df["Contrato Flat (MWh)"] * (1 + sens_c/100.0)
df["Consumo_A"]  = df["Consumo (MWh)"]       * (1 + sens_d/100.0)

# RD da planilha se houver; senão, aplicar gatilhos+elasticidade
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

if "Contrato Flat RD (MWh)" in df.columns and df["Contrato Flat RD (MWh)"].notna().any():
    df["Contrato_B"] = df["Contrato Flat RD (MWh)"]
else:
    df["Contrato_B"] = df["Contrato_A"] * (df["Consumo_B"].sum()/df["Consumo_A"].sum()) # antes igualava ao contrato A, agora vamos igualar à media de consumo RD - cliente varejo tem flex de 100%

# Efeitos e deltas
PLD = df["PLD SUL (R$/MWh)"]
df["Efeito_A"] = - (df["Consumo_A"] - df["Contrato_A"]) * PLD
df["Efeito_B"] = - (df["Consumo_B"] - df["Contrato_B"]) * PLD
df["Δ Exposição (R$)"] = df["Efeito_A"] - df["Efeito_B"]
df["Δ Consumo (MWh)"]  = df["Consumo_B"] - df["Consumo_A"]

# ------------------------------
# ElectraIQ – 7 índices + pesos
# ------------------------------
def safe_median(s): 
    return np.nanmedian(s.replace([np.inf,-np.inf], np.nan))

C_A, C_B = df["Consumo_A"], df["Consumo_B"]
dC  = C_B - C_A
dPLD = PLD.diff()

# 1) IEH
C_prev, PLD_prev = C_A.shift(1).replace(0,np.nan), PLD.shift(1).replace(0,np.nan)
ieh_t = ((C_A - C_prev)/C_prev) / ((PLD - PLD_prev)/PLD_prev)
IEH = safe_median(ieh_t)

# 2) rhoCP
rhoCP = pd.Series(C_A).corr(pd.Series(PLD))

# 3) IDT (mediana diária)
tmp = df.copy(); tmp["dia"]=tmp.index.date; tmp["h"]=tmp["Hora"].astype(int)
def peak_hour(s, col):
    if s.empty: return np.nan
    idx = s.idxmax()
    try: return tmp.loc[idx, "h"]
    except: return np.nan
pkC = tmp.groupby("dia")["Consumo_B"].apply(lambda s: peak_hour(s, "Consumo_B"))
pkP = tmp.groupby("dia")["PLD SUL (R$/MWh)"].apply(lambda s: peak_hour(s, "PLD SUL (R$/MWh)"))
IDT = safe_median(pkC - pkP)

# 4) IMD
IMD = ( (PLD * (C_A - C_B)).sum() ) / (C_A.sum() if C_A.sum()!=0 else np.nan)

# 5) IEM
num = ( (df["Efeito_B"] - df["Efeito_A"]).abs().sum() )
den = ( (C_B - C_A).abs().sum() )
IEM = (num/den) if den and den!=0 else np.nan

# 6) IVD
IVD = np.nanvar(np.sign(dC.fillna(0) * dPLD.fillna(0)))

# 7) IAO
pld_mean = PLD.mean()
corretos = ((PLD > pld_mean) & (C_B < C_A)) | ((PLD < pld_mean) & (C_B > C_A))
IAO = corretos.mean()

# Normalização simples para [0,1]
def norm_pos(x):  # quanto maior, melhor
    return np.clip((x - np.nanpercentile(x,5)) / (np.nanpercentile(x,95) - np.nanpercentile(x,5) + 1e-9), 0, 1) if hasattr(x,"__len__") else np.nan
# Para escalares, usar faixas razoáveis (ajustáveis)
def clip01(v, lo, hi):
    return float(np.clip((v - lo)/(hi - lo + 1e-9), 0, 1)) if pd.notna(v) else np.nan

IEH_n = clip01(-IEH, -1.0, 1.0)   # sinal inverso: IEH<0 é bom
rho_n = clip01(-rhoCP, -1.0, 1.0) # correlação negativa é boa
IDT_n = clip01(-abs(IDT), -12.0, 0.0)  # quanto mais perto de 0, melhor (picos alinhados)
IMD_n = clip01(IMD, -50, 200)     # R$/MWh modulado (faixa típica)
IEM_n = clip01(IEM, 0, 500)       # R$/MWh de delta (ajuste se necessário)
IVD_n = clip01(-IVD, -1.0, 0.0)   # variância menor é melhor
IAO_n = clip01(IAO, 0, 1)

st.sidebar.markdown("### 🧠 Pesos do ElectraIQ")
w1 = st.sidebar.slider("w1 • IEH (bom se negativo)", 0.0, 2.0, 1.0, 0.1)
w2 = st.sidebar.slider("w2 • ρCP (bom se negativo)", 0.0, 2.0, 1.0, 0.1)
w3 = st.sidebar.slider("w3 • IMD",                   0.0, 2.0, 1.0, 0.1)
w4 = st.sidebar.slider("w4 • IEM",                   0.0, 2.0, 1.0, 0.1)
w5 = st.sidebar.slider("w5 • IAO",                   0.0, 2.0, 1.0, 0.1)
w6 = st.sidebar.slider("w6 • IVD (penaliza)",        0.0, 2.0, 1.0, 0.1)

ElectraIQ = (w1*IEH_n + w2*rho_n + w3*IMD_n + w4*IEM_n + w5*IAO_n + w6*IVD_n) / max(w1+w2+w3+w4+w5+w6, 1e-9)

# ------------------------------
# Carbono Evitado (tCO2e)
# ------------------------------
st.sidebar.markdown("### 🌍 Parâmetros de Carbono")
modo_fe = st.sidebar.selectbox("Fator de Emissão (FE) por período", ["Constante", "Ponta/Intermediário/FP"], index=0)
preco_carbono = st.sidebar.number_input("Preço do Carbono (R$/tCO₂e)", value=120.0)

if modo_fe == "Constante":
    FE_const = st.sidebar.number_input("Fator de Emissão (tCO₂e/MWh)", value=0.35)
    df["FE_tCO2_MWh"] = FE_const
else:
    FE_ponta = st.sidebar.number_input("FE Ponta (tCO₂e/MWh)", step=0.1, value=0.42)
    FE_inter = st.sidebar.number_input("FE Intermediário (tCO₂e/MWh)", step=0.1, value=0.36)
    FE_fora  = st.sidebar.number_input("FE Fora Ponta (tCO₂e/MWh)", step=0.1, value=0.30)
    # Regra simples por hora (ajuste conforme distribuidora)
    h = df["Hora"].astype(int)
    cond_ponta = h.isin([18,19,20,21])          # exemplo de ponta
    cond_inter = h.isin([10,11,12,13,14,15,16]) # intermediário
    df["FE_tCO2_MWh"] = np.select([cond_ponta, cond_inter], [FE_ponta, FE_inter], default=FE_fora)

# Carbono evitado (positivo = evitado; negativo = adicional)
df["Carbono_ev_t"] = (df["Consumo_A"] - df["Consumo_B"]) * df["FE_tCO2_MWh"]
df["Valor_carbono_R$"] = df["Carbono_ev_t"] * preco_carbono

# ------------------------------
# TABS
# ------------------------------
tab_sim, tab_iq, tab_co2, tab_heat, tab_rank = st.tabs(
    ["Simulação", "Índices & ElectraIQ", "Carbono Evitado", "Heatmaps", "Ranking & Export"]
)

# ===== TAB – Simulação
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
    efeito_fat = dif_flat * (p_contrato - p_compra)

    c1,c2,c3,c4 = st.columns(4)
    with c1:
        st.metric("Consumo (MWh)", f"{sum_base:,.6f}")
        st.metric("Consumo RD (MWh)", f"{sum_mod:,.6f}")
        st.metric("Δ Consumo (MWh)", f"{dif_cons:,.6f}")
    with c2:
        st.metric("Contrato Flat (MWh)", f"{sum_flat:,.6f}")
        st.metric("Contrato Flat RD (MWh)", f"{sum_flat_rd:,.6f}")
        st.metric("Δ Contrato (MWh)", f"{sum_flat_rd - sum_flat:,.6f}")
    with c3:
        st.metric("Efeito Modulação (R$)", f"{efeito_mod:,.2f}")
        st.metric("Efeito Modulação RD (R$)", f"{efeito_mod_rd:,.2f}")
        st.metric("Δ Modulação (R$)", f"{dif_mod:,.2f}")
    with c4:
        st.metric("Faturamento Flat (R$)", f"{sum_flat * p_contrato:,.2f}")
        st.metric("Faturamento RD (R$)", f"{sum_flat_rd * p_contrato:,.2f}")
        st.metric("Δ Faturamento (R$)", f"{efeito_fat:,.2f}")
    result_prd = dif_mod + efeito_fat
    if result_prd < 0:
        st.markdown(f"### ⚠️ Resultado do Programa de Resposta da Demanda: :red[R$ {result_prd:,.2f}]")
    else:
        st.markdown(f"### ✅ Resultado do Programa de Resposta da Demanda: :green[R$ {result_prd:,.2f}]")
    
    st.markdown("---")
    dfp = df.reset_index().rename(columns={"index":"timestamp"})

    if "PLD SUL (R$/MWh)" in dfp.columns:
        fig_pld = px.line(dfp, x="timestamp", y="PLD SUL (R$/MWh)", title="PLD SUL (R$/MWh) – Timeline")
        st.plotly_chart(fig_pld, use_container_width=True)

    fig_cons = px.line(dfp, x="timestamp", y=["Consumo_A","Consumo_B"],
                       title="Consumo Ajustado (A) vs Modulado (B)",
                       labels={"value":"MWh","variable":"Série"})
    fig_cons.update_layout(legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig_cons, use_container_width=True)

    fig_delta = px.bar(dfp, x="timestamp", y="Δ Exposição (R$)",
                       title="Δ Exposição PLD por Período (R$) – (B - A)",
                       labels={"timestamp":"Tempo","Δ Exposição (R$)":"R$"})
    st.plotly_chart(fig_delta, use_container_width=True)

# ===== TAB – Índices & ElectraIQ
with tab_iq:
    st.subheader("🧠 Índices Inteligentes")
    cA,cB,cC,cD = st.columns(4)
    with cA:
        st.metric("IEH (mediana)", f"{IEH:.3f}" if pd.notna(IEH) else "NaN")
        st.metric("ρCP (C vs PLD)", f"{rhoCP:.3f}" if pd.notna(rhoCP) else "NaN")
    with cB:
        st.metric("IDT (h pico C − pico PLD)", f"{IDT:.2f} h" if pd.notna(IDT) else "NaN")
        st.metric("IMD (R$/MWh mod.)", f"{IMD:,.2f}" if pd.notna(IMD) else "NaN")
    with cC:
        st.metric("IEM (R$/MWh Δ)", f"{IEM:,.3f}" if pd.notna(IEM) else "NaN")
        st.metric("IVD (var sinal)", f"{IVD:.3f}" if pd.notna(IVD) else "NaN")
    with cD:
        st.metric("IAO (0–1)", f"{IAO:.3f}" if pd.notna(IAO) else "NaN")
        st.metric("ElectraIQ (0–1)", f"{ElectraIQ:.3f}")

    st.markdown("#### Scatter: Margem vs Elasticidade (cor=IAO, tamanho=|Δ Exposição|)")
    sc = pd.DataFrame({
        "IEH": ieh_t.replace([np.inf,-np.inf], np.nan),
        "IMD_contrib_t": (PLD * (C_A - C_B)),
        "IAO_flag": corretos.replace({True:1, False:0}),
        "abs_ΔExp": df["Δ Exposição (R$)"].abs(),
        "timestamp": df.index
    }).dropna()
    sc_agg = sc.resample("1h").agg({"IEH":"median","IMD_contrib_t":"sum","IAO_flag":"mean","abs_ΔExp":"sum"}).dropna()
    if not sc_agg.empty:
        fig_sc = px.scatter(sc_agg.reset_index(), x="IEH", y="IMD_contrib_t",
                            color="IAO_flag", size="abs_ΔExp", color_continuous_scale="Turbo",
                            labels={"IMD_contrib_t":"Σ(PLD·(C_A−C_B)) (R$)","IEH":"Elasticidade (mediana)","IAO_flag":"Aderência média"},
                            title="Potencial de Margem por Elasticidade")
        st.plotly_chart(fig_sc, use_container_width=True)
    else:
        st.info("Série curta para scatter agregado.")

# ===== TAB – Carbono Evitado
with tab_co2:
    st.subheader("🌍 Carbono Evitado (tCO₂e) e Valor (R$)")
    carbono_total = df["Carbono_ev_t"].sum()
    valor_total   = df["Valor_carbono_R$"].sum()
    c1,c2,c3 = st.columns(3)
    with c1:
        st.metric("Carbono Evitado (tCO₂e)", f"{carbono_total:,.3f}")
    with c2:
        st.metric("Preço do Carbono (R$/t)", f"{preco_carbono:,.2f}")
    with c3:
        st.metric("Valor do Carbono (R$)", f"{valor_total:,.2f}")

    st.markdown("---")
    dfp = df.reset_index().rename(columns={"index":"timestamp"})
    fig_c1 = px.area(dfp, x="timestamp", y="Carbono_ev_t", title="Carbono Evitado por Período (tCO₂e)")
    st.plotly_chart(fig_c1, use_container_width=True)

    dfp["Carbono_cum_t"] = dfp["Carbono_ev_t"].cumsum()
    fig_c2 = px.line(dfp, x="timestamp", y="Carbono_cum_t", title="Carbono Evitado Acumulado (tCO₂e)")
    st.plotly_chart(fig_c2, use_container_width=True)

# ===== TAB – Heatmaps
with tab_heat:
    st.subheader("🗓️ Heatmaps – Dia da Semana × Hora")
    dh = df.copy()
    try: 
        dh["weekday"] = dh.index.day_name()
        trad = {"Monday":"2.Seg","Tuesday":"3.Ter","Wednesday":"4.Qua","Thursday":"5.Qui","Friday":"6.Sex","Saturday":"7.Sáb","Sunday":"1.Dom"}
        dh["weekday"] = dh["weekday"].astype(str).replace(trad)
    except Exception: 
        dh["weekday"] = dh.index.day_name()
        trad = {"Monday":"2.Seg","Tuesday":"3.Ter","Wednesday":"4.Qua","Thursday":"5.Qui","Friday":"6.Sex","Saturday":"7.Sáb","Sunday":"1.Dom"}
        dh["weekday"] = dh["weekday"].astype(str).replace(trad)
    
    dh["hora"] = dh["Hora"].astype(int)

    h1,h2,h3 = st.tabs(["PLD médio", "Δ Exposição média", "Carbono Evitado médio"])
    with h1:
        p = dh.pivot_table(index="weekday", columns="hora", values="PLD SUL (R$/MWh)", aggfunc="mean")
        st.plotly_chart(px.imshow(p, aspect="auto", labels=dict(x="Hora", y="Dia", color="R$/MWh"),
                                  title="PLD médio por dia × hora"), use_container_width=True)
    with h2:
        p = dh.pivot_table(index="weekday", columns="hora", values="Δ Exposição (R$)", aggfunc="mean")
        st.plotly_chart(px.imshow(p, aspect="auto", labels=dict(x="Hora", y="Dia", color="R$"),
                                  title="Δ Exposição média (R$) por dia × hora"), use_container_width=True)
    with h3:
        p = dh.pivot_table(index="weekday", columns="hora", values="Carbono_ev_t", aggfunc="mean")
        st.plotly_chart(px.imshow(p, aspect="auto", labels=dict(x="Hora", y="Dia", color="tCO₂e"),
                                  title="Carbono Evitado médio (tCO₂e) por dia × hora"), use_container_width=True)

# ===== TAB – Ranking & Export
with tab_rank:
    st.subheader("🏆 Ranking de Janelas (melhores savings)")
    rk = df.copy()
    rk["weekday"] = df.index.dayofweek
    rk["hora_int"] = rk["Hora"].astype(int)
    grp = rk.groupby(["weekday","hora_int"]).agg({
        "Δ Exposição (R$)":"mean",
        "PLD SUL (R$/MWh)":"mean",
        "Consumo_A":"mean",
        "Consumo_B":"mean",
        "Carbono_ev_t":"mean"
    }).rename(columns={
        "Δ Exposição (R$)":"ΔExpos_médio_R$",
        "PLD SUL (R$/MWh)":"PLD_médio",
        "Consumo_A":"Consumo_A_médio",
        "Consumo_B":"Consumo_B_médio",
        "Carbono_ev_t":"CO2_ev_médio_t"
    }).reset_index().sort_values(by="ΔExpos_médio_R$", ascending=True)
    st.dataframe(grp.head(60), use_container_width=True)

    st.markdown("### 💾 Exportar")
    st.download_button(
        "Resultados completos (v6) – CSV",
        df.reset_index().to_csv(index=False).encode("utf-8"),
        "resultado_modulacao_v6.csv",
        "text/csv"
    )
    idx_tbl = pd.DataFrame({
        "IEH_mediana":[IEH], "rhoCP":[rhoCP], "IDT_horas":[IDT], "IMD_R$/MWh_mod":[IMD],
        "IEM_R$/MWh_delta":[IEM], "IVD_var_sinal":[IVD], "IAO_0a1":[IAO], "ElectraIQ_0a1":[ElectraIQ],
        "Carbono_evitado_total_tCO2e":[df['Carbono_ev_t'].sum()], "Valor_carbono_total_R$":[df['Valor_carbono_R$'].sum()]
    })
    st.download_button(
        "Índices + Carbono (v6) – CSV",
        idx_tbl.to_csv(index=False).encode("utf-8"),
        "indices_electraiq_carbono_v6.csv",
        "text/csv"
    )

st.success("✅ v6 pronta: ElectraIQ (pesos ajustáveis) + Carbono Evitado (tCO₂e), com KPIs, gráficos, heatmaps e export.")
