# app.py
import streamlit as st
import pandas as pd
import requests
from bs4 import BeautifulSoup
import time
import re
from urllib.parse import urlencode, quote_plus

# ----- Configurações da página -----
st.set_page_config(page_title="Motos Abaixo da FIPE", layout="wide")
st.title("🏍️ Motos Abaixo da FIPE — OLX + Webmotors")
st.caption("Clique em 'Buscar agora' para atualizar. Mostramos foto ao lado do anúncio e opção de ampliar.")

# ----- FIPE helpers -----
FIPE_BASE = "https://parallelum.com.br/fipe/api/v1"

def fipe_valor_moto(marca_id, modelo_id, ano_id):
    try:
        url = f"{FIPE_BASE}/motos/marcas/{marca_id}/modelos/{modelo_id}/anos/{quote_plus(str(ano_id))}"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        j = resp.json()
        raw = j.get("Valor") or j.get("valor")
        if isinstance(raw, str):
            cleaned = raw.replace("R$","").replace(".","").replace(",",".").strip()
            return float(cleaned)
    except Exception:
        return None
    return None

def parse_price(text):
    if not text:
        return None
    txt = re.sub(r"[^\d,\.]", "", text)
    txt = txt.replace(".", "").replace(",", ".")
    try:
        return float(txt)
    except:
        return None

def extract_image_url(card):
    # tenta várias estratégias para extrair imagem de um card/souptag
    try:
        # 1) tag <img>
        img = card.find("img")
        if img:
            for attr in ("src","data-src","data-lazy-src","data-original","data-srcset","data-image"):
                val = img.get(attr)
                if val and "http" in val:
                    # se for srcset, pega primeira URL
                    if "," in val and " " in val:
                        return val.split(",")[0].split(" ")[0]
                    return val
            # fallback: verificar src
            if img.get("src") and "http" in img.get("src"):
                return img.get("src")
        # 2) background-image em style
        style = card.get("style") or ""
        m = re.search(r'url\((.*?)\)', style)
        if m:
            u = m.group(1).strip(' \'"')
            if u.startswith("//"):
                u = "https:" + u
            return u
        # 3) data attributes
        for k in ("data-bg","data-image","data-thumbnail"):
            v = card.get(k)
            if v and "http" in v:
                return v
    except Exception:
        return None
    return None

# ----- Scrapers simplificados (best-effort) -----
HEADERS = {"User-Agent":"Mozilla/5.0 (mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115 Safari/537.36"}

def search_olx(query, state=None, max_pages=1):
    results = []
    try:
        if state:
            base = f"https://www.olx.com.br/d/{state}/"
        else:
            base = "https://www.olx.com.br/"
        params = {"q": query}
        url = f"{base}?{urlencode(params)}"
        r = requests.get(url, headers=HEADERS, timeout=12)
        soup = BeautifulSoup(r.text, "html.parser")
        # tentativa genérica de encontrar cards
        cards = soup.select("li, div")  # varredura ampla (filtramos depois)
        seen = set()
        for c in cards:
            a = c.find("a", href=True)
            if not a:
                continue
            href = a['href']
            if href in seen:
                continue
            seen.add(href)
            title = a.get_text(" ", strip=True)
            # tentar preço
            price_tag = c.find(lambda tag: tag.name in ["span","p","div"] and re.search(r'R\$|\d{2}\.\d{3}|\d{1,3}\.\d{3}', tag.get_text() if tag else ""))
            price = parse_price(price_tag.get_text() if price_tag else None)
            # location
            loc_tag = c.find(lambda t: t.name in ["span","p","div"] and re.search(r"[A-Za-zÀ-ú]+ - [A-Z]{2}", t.get_text() if t else ""))
            city = None; stt = None
            if loc_tag:
                parts = [p.strip() for p in loc_tag.get_text().split("-")]
                if len(parts)>=2:
                    city = parts[0]; stt = parts[-1]
            # cc heuristic
            cc = None
            m = re.search(r'(\d{2,4})\s?cc', title.lower())
            if m:
                cc = int(m.group(1))
            img = extract_image_url(c)
            results.append({"title": title, "price": price, "city": city, "state": stt, "url": href, "source":"OLX", "cc": cc, "image": img})
        return results
    except Exception as e:
        st.warning(f"OLX erro: {e}")
        return results

def search_webmotors(query, state=None, max_pages=1):
    results = []
    try:
        # Note: Webmotors usa JS, mas tentamos a versão estática
        url = f"https://www.webmotors.com.br/carros?{urlencode({'q':query})}"
        r = requests.get(url, headers=HEADERS, timeout=12)
        soup = BeautifulSoup(r.text, "html.parser")
        cards = soup.select("div, li")
        seen = set()
        for c in cards:
            a = c.find("a", href=True)
            if not a:
                continue
            href = a['href']
            if href in seen:
                continue
            seen.add(href)
            title = a.get_text(" ", strip=True)
            price_tag = c.find(lambda tag: tag.name in ["span","div","p"] and re.search(r'R\$|\d{2}\.\d{3}|\d{1,3}\.\d{3}', tag.get_text() if tag else ""))
            price = parse_price(price_tag.get_text() if price_tag else None)
            loc_tag = c.find(lambda t: t.name in ["span","p","div"] and re.search(r"[A-Za-zÀ-ú]+ - [A-Z]{2}", t.get_text() if t else ""))
            city = None; stt=None
            if loc_tag:
                parts = [p.strip() for p in loc_tag.get_text().split("-")]
                if len(parts)>=2:
                    city = parts[0]; stt = parts[-1]
            cc = None
            m = re.search(r'(\d{2,4})\s?cc', title.lower())
            if m:
                cc = int(m.group(1))
            img = extract_image_url(c)
            results.append({"title": title, "price": price, "city": city, "state": stt, "url": href, "source":"Webmotors", "cc": cc, "image": img})
        return results
    except Exception as e:
        st.warning(f"Webmotors erro: {e}")
        return results

# ----- UI: filtros no sidebar -----
st.sidebar.markdown("**Filtros**")
states_selected = st.sidebar.multiselect("Estados (prioridade RS/SC)", ["RS","SC","PR","SP"], default=["RS","SC","PR","SP"])
min_cc = st.sidebar.number_input("Cilindrada mínima (cc)", min_value=100, value=500, step=50)
threshold_pct_input = st.sidebar.number_input("Marcar se >= % abaixo da FIPE", min_value=0.0, value=3.0, step=0.5)
threshold_pct = threshold_pct_input / 100.0

# queries iniciais (podemos expandir)
queries = ["650", "700", "750", "1000", "600", "hornet", "cb 650", "mt-07", "ninja 650", "cb650", "bandit 650"]

# ----- Ação principal -----
if st.button("🔍 Buscar agora"):
    st.info("Buscando anúncios... (pode demorar alguns segundos).")
    all_results = []
    for estado in states_selected:
        for q in queries:
            olx_res = search_olx(q, state=estado.lower())
            for r in olx_res:
                # preferir estado selecionado caso o scraper não traga
                if not r.get("state"):
                    r["state"] = estado
                all_results.append(r)
            time.sleep(0.4)
            wm_res = search_webmotors(q, state=estado.lower())
            for r in wm_res:
                if not r.get("state"):
                    r["state"] = estado
                all_results.append(r)
            time.sleep(0.4)

    df = pd.DataFrame(all_results)
    if df.empty:
        st.warning("Nenhum resultado. É possível que os seletores precisem ser ajustados ou que os sites estejam bloqueando scraping.")
    else:
        # normaliza colunas
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        df = df[df['price'].notna()]
        # filtrar por cc (quando disponível); se cc ausente, mantemos
        df = df[(df['cc'].isna()) | (df['cc'] >= min_cc)]
        df = df.drop_duplicates(subset=['title','price','url'])
        # tentativa heurística pra extrair ano e brand/model
        df['year'] = df['title'].apply(lambda t: int(re.search(r'20\d{2}|19\d{2}', t).group(0)) if re.search(r'20\d{2}|19\d{2}', t) else None)
        df['brand_model'] = df['title'].apply(lambda t: t.split("-")[0].strip() if "-" in t else t.split("|")[0].strip())

        # obter FIPE com heurística (best-effort) — pode demorar
        fipe_vals = []
        marcas_cache = None
        for idx, row in df.iterrows():
            fipe_val = None
            try:
                if marcas_cache is None:
                    marcas_cache = requests.get(f"{FIPE_BASE}/motos/marcas", timeout=8).json()
                bm = (row['brand_model'] or "").lower()
                year = row['year']
                chosen = None
                for m in marcas_cache:
                    nome = m.get("nome","").lower()
                    if nome and (nome.split()[0] in bm or bm.split()[0] in nome):
                        chosen = m
                        break
                if chosen and year:
                    modelos = requests.get(f"{FIPE_BASE}/motos/marcas/{chosen['codigo']}/modelos", timeout=8).json()
                    lista_modelos = modelos.get("modelos") if isinstance(modelos, dict) and "modelos" in modelos else modelos
                    chosen_model = None
                    if lista_modelos:
                        for mod in lista_modelos:
                            mn = mod.get("nome","").lower()
                            if mn and mn in bm:
                                chosen_model = mod
                                break
                        if not chosen_model:
                            chosen_model = lista_modelos[0]
                    if chosen_model:
                        anos = requests.get(f"{FIPE_BASE}/motos/marcas/{chosen['codigo']}/modelos/{chosen_model['codigo']}/anos", timeout=8).json()
                        ano_id = None
                        for a in anos:
                            if str(year) in str(a.get("nome","")) or str(year) in str(a.get("codigo","")):
                                ano_id = a.get("codigo")
                                break
                        if not ano_id and anos:
                            ano_id = anos[0].get("codigo")
                        if ano_id:
                            v = fipe_valor_moto(chosen['codigo'], chosen_model['codigo'], ano_id)
                            fipe_val = v
            except Exception:
                fipe_val = None
            fipe_vals.append(fipe_val)
            time.sleep(0.08)
        df['fipe'] = fipe_vals
        df['diff_reais'] = df.apply(lambda r: (r['price'] - r['fipe']) if r['fipe'] else None, axis=1)
        df['diff_pct'] = df.apply(lambda r: round((r['diff_reais']/r['fipe'])*100,2) if r['fipe'] else None, axis=1)
        df['abaixo_fipe'] = df['diff_reais'].apply(lambda x: True if (x is not None and x < 0 and abs(x) >= (threshold_pct * (abs(x)+1))) else False)
        df = df.sort_values(by=['abaixo_fipe','diff_pct'], ascending=[False, True])

        st.write(f"Resultados: {len(df)} anúncios (filtrados).")
        # Mostrar em cards com imagem ao lado
        for idx, row in df.iterrows():
            col1, col2 = st.columns([1, 3])
            with col1:
                if row.get("image"):
                    try:
                        st.image(row["image"], width=180)
                    except Exception:
                        st.write("Imagem indisponível")
                    with st.expander("🔍 Ampliar imagem"):
                        if row.get("image"):
                            st.image(row["image"], use_column_width=True)
                            st.markdown(f'<a href="{row["image"]}" target="_blank">Abrir imagem em nova aba</a>', unsafe_allow_html=True)
                else:
                    st.write("Sem imagem")
            with col2:
                st.markdown(f"**{row.get('title','—')}**")
                price_fmt = f"R$ {row['price']:,.2f}".replace(",",".") if pd.notna(row['price']) else "—"
                fipe_fmt = (f"R$ {row['fipe']:,.2f}".replace(",",".") if pd.notna(row['fipe']) else "—")
                st.write(f"**Preço anúncio:** {price_fmt}   |   **FIPE:** {fipe_fmt}")
                st.write(f"**Diferença:** {row.get('diff_pct','—')} %")
                st.write(f"📍 {row.get('city','—')} - {row.get('state','—')}   |   Fonte: {row.get('source','—')}")
                if row.get("url"):
                    st.markdown(f'<a href="{row["url"]}" target="_blank">🔗 Ver anúncio</a>', unsafe_allow_html=True)
                st.write("---")

        # botão download
        export_df = df[['title','price','fipe','diff_reais','diff_pct','city','state','source','url','image','cc','year','abaixo_fipe']]
        csv = export_df.to_csv(index=False).encode('utf-8')
        st.download_button("⬇️ Baixar CSV", csv, file_name="motos_baixo_fipe_com_imagens.csv", mime="text/csv")
