import pandas as pd
from . import db
from .models import LancamentoFinanceiro

def importar_unidade_completa(path, unidade_selecionada):
    """
    Importa Excel replicando a lógica exata de Merge por NIVEL + CCONTABIL.
    Inclui os 12 meses + a coluna TOTAL.
    """
    
    # 1. Identifica as Abas
    try:
        xls = pd.ExcelFile(path)
        aba_orcado = next((a for a in xls.sheet_names if 'orc' in a.lower() or 'orç' in a.lower()), None)
        aba_real = next((a for a in xls.sheet_names if 'real' in a.lower()), None)
        
        if not aba_orcado or not aba_real:
            raise Exception("O arquivo precisa ter as abas 'Orcado' e 'Real'.")

        df_o = pd.read_excel(path, sheet_name=aba_orcado, dtype=object)
        df_r = pd.read_excel(path, sheet_name=aba_real, dtype=object)

    except Exception as e:
        raise Exception(f"Erro na leitura do Excel: {str(e)}")

    # 2. Padronização dos Nomes das Colunas
    def normalizar_colunas(df):
        df.columns = [str(c).upper().strip() for c in df.columns]
        mapa = {}
        for col in df.columns:
            if 'CONTABIL' in col and 'DESC' not in col: mapa[col] = 'CCONTABIL'
            elif 'DESC' in col: mapa[col] = 'DESCRICAO'
            elif 'NIVEL' in col or 'NÍVEL' in col: mapa[col] = 'NIVEL'
            elif 'JAN' in col: mapa[col] = 'JANEIRO'
            elif 'FEV' in col: mapa[col] = 'FEVEREIRO'
            elif 'MAR' in col: mapa[col] = 'MARÇO'
            elif 'ABR' in col: mapa[col] = 'ABRIL'
            elif 'MAI' in col: mapa[col] = 'MAIO'
            elif 'JUN' in col: mapa[col] = 'JUNHO'
            elif 'JUL' in col: mapa[col] = 'JULHO'
            elif 'AGO' in col: mapa[col] = 'AGOSTO'
            elif 'SET' in col: mapa[col] = 'SETEMBRO'
            elif 'OUT' in col: mapa[col] = 'OUTUBRO'
            elif 'NOV' in col: mapa[col] = 'NOVEMBRO'
            elif 'DEZ' in col: mapa[col] = 'DEZEMBRO'
            # Mapeia TOTAL também
            elif 'TOTAL' in col: mapa[col] = 'TOTAL'
        
        df.rename(columns=mapa, inplace=True)
        return df

    df_o = normalizar_colunas(df_o)
    df_r = normalizar_colunas(df_r)

    # 3. Limpeza das Chaves
    def limpar_chave(v):
        if pd.isna(v): return ""
        s = str(v).strip()
        if s.endswith('.0'): s = s[:-2]
        return s

    for df in [df_o, df_r]:
        if 'CCONTABIL' in df.columns: df['CCONTABIL'] = df['CCONTABIL'].apply(limpar_chave)
        if 'NIVEL' in df.columns: df['NIVEL'] = df['NIVEL'].apply(limpar_chave)

    df_o = df_o[df_o['CCONTABIL'] != ""]
    df_r = df_r[df_r['CCONTABIL'] != ""]

    # 4. PREPARAÇÃO DO MERGE (Incluindo TOTAL)
    colunas_valores = [
        'JANEIRO', 'FEVEREIRO', 'MARÇO', 'ABRIL', 'MAIO', 'JUNHO', 
        'JULHO', 'AGOSTO', 'SETEMBRO', 'OUTUBRO', 'NOVEMBRO', 'DEZEMBRO', 
        'TOTAL' # <--- ADICIONADO AQUI
    ]
    
    # Garante que as colunas existem no Real
    for col in colunas_valores:
        if col not in df_r.columns: df_r[col] = 0

    colunas_chaves = ['NIVEL', 'CCONTABIL']
    colunas_selecao_real = colunas_chaves + colunas_valores
    
    df_r_clean = df_r[colunas_selecao_real].copy()

    # 5. MERGE
    df_merged = pd.merge(
        df_o, 
        df_r_clean, 
        on=['NIVEL', 'CCONTABIL'], 
        how='left', 
        suffixes=('_o', '_r')
    )

    # 6. Salvar no Banco
    LancamentoFinanceiro.query.filter_by(unidade=unidade_selecionada).delete()

    novos = []
    
    def p_v(v):
        if pd.isna(v): return 0.0
        try:
            if isinstance(v, str):
                v = v.replace('R$', '').replace(' ', '')
                if ',' in v and '.' in v: v = v.replace('.', '').replace(',', '.')
                elif ',' in v: v = v.replace(',', '.')
            return float(v)
        except: return 0.0
    
    # Mapa DB agora inclui TOTAL -> total
    mapa_db = {
        'JANEIRO': 'jan', 'FEVEREIRO': 'fev', 'MARÇO': 'mar', 'ABRIL': 'abr',
        'MAIO': 'mai', 'JUNHO': 'jun', 'JULHO': 'jul', 'AGOSTO': 'ago',
        'SETEMBRO': 'set', 'OUTUBRO': 'out', 'NOVEMBRO': 'nov', 'DEZEMBRO': 'dez',
        'TOTAL': 'total' # <--- ADICIONADO AQUI
    }

    for _, row in df_merged.iterrows():
        cc = row.get('CCONTABIL')
        if not cc: continue

        lancamento = LancamentoFinanceiro(
            unidade=unidade_selecionada,
            codigo_contabil=cc,
            nivel=str(row.get('NIVEL', '')),
            descricao_conta=str(row.get('DESCRICAO', ''))
        )

        # Preenche Meses + Total
        for mes_excel, mes_db in mapa_db.items():
            val_o = row.get(f"{mes_excel}_o")
            val_r = row.get(f"{mes_excel}_r")
            
            setattr(lancamento, f"{mes_db}_o", p_v(val_o))
            setattr(lancamento, f"{mes_db}_r", p_v(val_r))

        novos.append(lancamento)

    if novos:
        db.session.add_all(novos)
        db.session.commit()
    else:
        raise Exception("Nenhum dado encontrado.")

    return True