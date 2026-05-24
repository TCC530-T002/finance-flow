import pandas as pd
from . import db
from .models import LancamentoFinanceiro

def importar_unidade_completa(path, unidade_selecionada):
    """
    Importa dados de um arquivo Excel contendo duas abas: 'Orcado' e 'Real'.
    Faz o merge (junção) das duas abas baseado no código contábil.
    """
    
    # 1. Verifica as abas existentes no arquivo
    try:
        xls = pd.ExcelFile(path)
        abas_existentes = xls.sheet_names
        print(f"--- ABAS ENCONTRADAS: {abas_existentes} ---")
        
        # Mapa para achar a aba certa mesmo se estiver escrito "orcado", "Orçado", "real", "Realizado"
        mapa_abas = {}
        for aba in abas_existentes:
            nome_limpo = aba.lower().strip()
            if 'orc' in nome_limpo or 'orç' in nome_limpo:
                mapa_abas['orcado'] = aba
            elif 'real' in nome_limpo:
                mapa_abas['real'] = aba
        
        if 'orcado' not in mapa_abas or 'real' not in mapa_abas:
            raise Exception(f"O arquivo precisa ter as abas de Orçamento e Realizado. Abas encontradas: {abas_existentes}")

        # 2. Carrega as duas abas separadamente
        # dtype=object garante que códigos como '010' não percam o zero à esquerda
        df_o = pd.read_excel(path, sheet_name=mapa_abas['orcado'], dtype=object)
        df_r = pd.read_excel(path, sheet_name=mapa_abas['real'], dtype=object)

    except Exception as e:
        raise Exception(f"Erro ao ler o arquivo Excel: {str(e)}")

    # 3. Normalização dos Nomes das Colunas (Para maiúsculo e sem espaços)
    # Garante que 'Janeiro ', 'JANEIRO', 'janeiro' virem 'JANEIRO'
    df_o.columns = [str(c).strip().upper() for c in df_o.columns]
    df_r.columns = [str(c).strip().upper() for c in df_r.columns]

    # 4. Tratamento de Colunas Chave (Sinônimos)
    # Se estiver escrito 'C. CONTABIL', transformamos para 'CCONTABIL' para padronizar
    for df in [df_o, df_r]:
        mapa_renomeacao = {}
        for col in df.columns:
            if 'CONTABIL' in col and 'DESC' not in col: # Identifica coluna de código
                mapa_renomeacao[col] = 'CCONTABIL'
            elif 'NIVEL' in col or 'NÍVEL' in col:
                mapa_renomeacao[col] = 'NIVEL'
            elif 'DESC' in col:
                mapa_renomeacao[col] = 'DESCRICAO'
        df.rename(columns=mapa_renomeacao, inplace=True)

    # 5. Limpeza da Tabela (Remove linhas sem código contábil)
    # Garante que as colunas chaves existam antes de filtrar
    if 'CCONTABIL' not in df_o.columns or 'CCONTABIL' not in df_r.columns:
        raise Exception("Não foi possível encontrar a coluna 'CCONTABIL' ou 'C. CONTABIL' nas abas.")

    df_o = df_o[df_o['CCONTABIL'].notna()]
    df_r = df_r[df_r['CCONTABIL'].notna()]

    # Função auxiliar para limpar código contábil (tira .0 se vier como float)
    def limpar_codigo(v):
        if pd.isna(v): return ""
        s = str(v).strip()
        if s.endswith('.0'): s = s[:-2]
        return s

    df_o['CCONTABIL'] = df_o['CCONTABIL'].apply(limpar_codigo)
    df_r['CCONTABIL'] = df_r['CCONTABIL'].apply(limpar_codigo)
    
    # Garante que NIVEL também esteja limpo para o merge
    if 'NIVEL' in df_o.columns: df_o['NIVEL'] = df_o['NIVEL'].apply(limpar_codigo)
    if 'NIVEL' in df_r.columns: df_r['NIVEL'] = df_r['NIVEL'].apply(limpar_codigo)

    # 6. Merge (Junção) das tabelas Orçado e Real
    # Suffixes: colunas repetidas ganharão _o (Orcado) e _r (Real)
    # Ex: JANEIRO vira JANEIRO_o e JANEIRO_r
    colunas_merge = ['CCONTABIL']
    if 'NIVEL' in df_o.columns and 'NIVEL' in df_r.columns:
        colunas_merge.append('NIVEL')
        
    # how='outer' garante que se uma conta só existe no orçado (ou só no real), ela não some
    df_merged = pd.merge(df_o, df_r, on=colunas_merge, how='outer', suffixes=('_o', '_r'))

    # 7. Limpa dados antigos dessa unidade
    LancamentoFinanceiro.query.filter_by(unidade=unidade_selecionada).delete()

    # 8. Prepara dados para inserção
    novos_lancamentos = []
    
    # Mapeia nomes das colunas do Excel para campos do Banco
    meses_map = {
        'JANEIRO': 'jan', 'FEVEREIRO': 'fev', 'MARÇO': 'mar', 'MARCO': 'mar',
        'ABRIL': 'abr', 'MAIO': 'mai', 'JUNHO': 'jun', 'JULHO': 'jul',
        'AGOSTO': 'ago', 'SETEMBRO': 'set', 'OUTUBRO': 'out', 'NOVEMBRO': 'nov',
        'DEZEMBRO': 'dez'
    }

    # Função segura para converter valores monetários
    def p_v(v):
        if pd.isna(v) or v == '': return 0.0
        try:
            if isinstance(v, str):
                v = v.replace('R$', '').replace(' ', '')
                if ',' in v and '.' in v: v = v.replace('.', '').replace(',', '.')
                elif ',' in v: v = v.replace(',', '.')
            return float(v)
        except: return 0.0

    for index, row in df_merged.iterrows():
        cc = str(row.get('CCONTABIL', '')).strip()
        if not cc or cc == 'nan': continue

        # Tenta pegar a descrição do Orçado, se não tiver, pega do Real
        desc = str(row.get('DESCRICAO_o', row.get('DESCRICAO_r', ''))).strip()
        if desc == 'nan': 
            # Tenta pegar sem sufixo caso não tenha havido conflito
            desc = str(row.get('DESCRICAO', '')) 

        lancamento = LancamentoFinanceiro(
            unidade=unidade_selecionada,
            codigo_contabil=cc,
            nivel=str(row.get('NIVEL', '')),
            descricao_conta=desc
        )

        # Preenche os meses
        for mes_excel, mes_db in meses_map.items():
            # Procura JANEIRO_o (vinda da aba Orçado) e JANEIRO_r (vinda da aba Real)
            val_o = row.get(f"{mes_excel}_o")
            val_r = row.get(f"{mes_excel}_r")
            
            # Fallback: Se o merge não renomeou (ex: coluna só existia em uma aba)
            if pd.isna(val_o) and pd.isna(val_r):
                 # Verifica se existe a coluna pura 'JANEIRO'
                 val_pura = row.get(mes_excel)
                 if pd.notna(val_pura):
                     # Se veio da aba orçado (está no df_o), é orçado
                     if mes_excel in df_o.columns: val_o = val_pura
                     # Se veio da aba real (está no df_r), é real
                     elif mes_excel in df_r.columns: val_r = val_pura
            
            setattr(lancamento, f"{mes_db}_o", p_v(val_o))
            setattr(lancamento, f"{mes_db}_r", p_v(val_r))

        novos_lancamentos.append(lancamento)

    if novos_lancamentos:
        db.session.add_all(novos_lancamentos)
        db.session.commit()
    else:
        raise Exception("Nenhum dado válido encontrado após o processamento.")

    return True