from flask import render_template, request, redirect, url_for, flash, session, send_file, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from . import db
from .models import Usuario, LancamentoFinanceiro, Permissao, Cargo, Atividade, ParametrosSimulador, CenarioTurno, ItemCenario, Headcount
from sqlalchemy import func
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import os
import tempfile
import pyotp
import qrcode
import io
from functools import wraps

# RECEBE O LIMITER COMO PARÂMETRO
def init_routes(app, limiter):
    
    # --- FUNÇÃO AUXILIAR: REDIRECIONAMENTO INTELIGENTE ---
    def get_redirect_target(user):
        if user.tem_permissao('ADMIN') or user.tem_permissao('VER_VISAO_GERAL'):
            return url_for('visao_geral')
        elif user.tem_permissao('VER_BRIDGE'):
            return url_for('dashboard_executivo')
        elif user.tem_permissao('VER_TABELA'):
            return url_for('dashboard')
        elif user.tem_permissao('VER_HEADCOUNT'):
            return url_for('headcount_dashboard')
        elif user.tem_permissao('VER_PDCA'):
            return url_for('pdca_index')
        elif user.tem_permissao('SIMULADOR'):
            return url_for('simulador')
        elif user.tem_permissao('UPLOAD'):
            return url_for('upload')
        else:
            return url_for('login') 

    # --- DECORATOR: O PORTEIRO DE CRACHÁ ---
    def check_permission(permission_name):
        def decorator(f):
            @wraps(f)
            def decorated_function(*args, **kwargs):
                if not current_user.tem_permissao(permission_name) and not current_user.tem_permissao('ADMIN'):
                    flash(f"Acesso negado. Necessita da permissão: {permission_name}", "danger")
                    return redirect(get_redirect_target(current_user))
                return f(*args, **kwargs)
            return decorated_function
        return decorator

    # --- O PORTEIRO DE 2FA ---
    @app.before_request
    def check_2fa_setup():
        if current_user.is_authenticated:
            if not current_user.totp_secret:
                allowed_routes = ['configurar_2fa', 'gerar_qrcode', 'validar_configuracao_2fa', 'logout', 'static']
                if request.endpoint not in allowed_routes:
                    flash('Configuração de segurança obrigatória para o primeiro acesso.', 'warning')
                    return redirect(url_for('configurar_2fa'))

    @app.route('/')
    def index(): 
        return redirect(url_for('login'))

    @app.route('/login', methods=['GET', 'POST'])
    @limiter.limit("5 per minute") 
    def login():
        if request.method == 'POST':
            user = Usuario.query.filter_by(username=request.form.get('username')).first()
            
            if user and user.verificar_senha(request.form.get('password')):
                if user.totp_secret:
                    session['2fa_user_id'] = user.id
                    return redirect(url_for('validar_2fa'))
                
                login_user(user)
                return redirect(url_for('configurar_2fa'))
                
            flash('Login ou senha inválidos.')
        return render_template('login.html')

    @app.route('/validar-2fa', methods=['GET', 'POST'])
    def validar_2fa():
        if request.method == 'POST':
            token = request.form.get('token')
            user_id = session.get('2fa_user_id')
            if not user_id:
                return redirect(url_for('login'))
                
            user = Usuario.query.get(user_id)
            
            if user and user.verify_totp(token):
                login_user(user)
                session.pop('2fa_user_id', None) 
                return redirect(get_redirect_target(user))
            else:
                flash('Código incorreto ou expirado!', 'danger')
                
        return render_template('validar_2fa.html')

    @app.route('/configurar-2fa')
    @login_required
    def configurar_2fa():
        if current_user.totp_secret:
            return redirect(get_redirect_target(current_user))
        return render_template('configurar_2fa.html')

    @app.route('/gerar_qrcode')
    @login_required
    def gerar_qrcode():
        if 'temp_secret' not in session:
            session['temp_secret'] = pyotp.random_base32()
        
        secret = session['temp_secret']
        
        uri = pyotp.totp.TOTP(secret).provisioning_uri(
            name=current_user.username, 
            issuer_name='FinFlow'
        )
        
        img = qrcode.make(uri)
        buf = io.BytesIO()
        img.save(buf)
        buf.seek(0)
        return send_file(buf, mimetype='image/png')

    @app.route('/validar-configuracao-2fa', methods=['POST'])
    @login_required
    def validar_configuracao_2fa():
        token = request.form.get('token')
        secret = session.get('temp_secret')
        
        if not secret:
            flash("Erro na geração do código. Tente recarregar a página.", "danger")
            return redirect(url_for('configurar_2fa'))
            
        if pyotp.totp.TOTP(secret).verify(token):
            current_user.totp_secret = secret
            db.session.commit()
            session.pop('temp_secret', None)
            flash("Segurança ativada com sucesso!", "success")
            return redirect(get_redirect_target(current_user))
        else:
            flash("Código incorreto. Escaneie novamente e digite o código da app.", "danger")
            return redirect(url_for('configurar_2fa'))


    # --- VISÃO GERAL ---
    @app.route('/visao_geral')
    @login_required
    @check_permission('VER_VISAO_GERAL')
    def visao_geral():
        mes_ativo = 'total'
        col_r, col_o = "total_r", "total_o"

        kpis = {
            'Manaus':   {'fat': 0, 'gross': 0},
            'Jaboatão': {'fat': 0, 'gross': 0},
            'Sumaré':   {'fat': 0, 'gross': 0}
        }

        dados_mapa = db.session.query(
            LancamentoFinanceiro.unidade,
            LancamentoFinanceiro.codigo_contabil,
            getattr(LancamentoFinanceiro, col_r),
            getattr(LancamentoFinanceiro, col_o)
        ).filter(
            LancamentoFinanceiro.codigo_contabil.in_(['15', '40', '45']), 
            LancamentoFinanceiro.unidade.in_(['Manaus', 'Jaboatão', 'Sumaré'])
        ).all()

        for unidade, codigo, valor_r, valor_o in dados_mapa:
            if unidade in kpis:
                cc = str(codigo).strip()
                if cc == '15': 
                    kpis[unidade]['fat'] = valor_r or 0
                elif cc in ['40', '45']: 
                    kpis[unidade]['gross'] = valor_r or 0

        total_fat = sum(u['fat'] for u in kpis.values())
        total_gross = sum(u['gross'] for u in kpis.values())

        codigos_cards = ['15', '20', '30.01', '30.02', '30.03']
        
        dados_dinamicos = {
            'Total': {}, 'Manaus': {}, 'Jaboatão': {}, 'Sumaré': {}
        }
        
        for u in dados_dinamicos:
            for c in codigos_cards:
                dados_dinamicos[u][c] = {'diff': 0.0, 'pct': 0.0, 'r': 0.0, 'o': 0.0}

        query_cards = db.session.query(
            LancamentoFinanceiro.unidade,
            LancamentoFinanceiro.codigo_contabil,
            func.sum(getattr(LancamentoFinanceiro, col_r)).label('soma_r'),
            func.sum(getattr(LancamentoFinanceiro, col_o)).label('soma_o')
        ).filter(
            LancamentoFinanceiro.codigo_contabil.in_(codigos_cards),
            LancamentoFinanceiro.unidade.in_(['Manaus', 'Jaboatão', 'Sumaré'])
        ).group_by(LancamentoFinanceiro.unidade, LancamentoFinanceiro.codigo_contabil).all()

        for row in query_cards:
            u = row.unidade
            c = str(row.codigo_contabil).strip()
            r = float(row.soma_r or 0)
            o = float(row.soma_o or 0)

            if u in dados_dinamicos and c in codigos_cards:
                diff = r - o
                pct = ((r / o) - 1) * 100 if o != 0 else 0.0
                dados_dinamicos[u][c] = {'diff': diff, 'pct': pct}
                
                dados_dinamicos['Total'][c]['diff'] += diff
                dados_dinamicos['Total'][c]['r'] += r
                dados_dinamicos['Total'][c]['o'] += o

        for c in codigos_cards:
            tot_r = dados_dinamicos['Total'][c]['r']
            tot_o = dados_dinamicos['Total'][c]['o']
            dados_dinamicos['Total'][c]['pct'] = ((tot_r / tot_o) - 1) * 100 if tot_o != 0 else 0.0

        return render_template('visao_geral.html', 
                               kpis=kpis, 
                               total_fat=total_fat, 
                               total_gross=total_gross,
                               cards_data=dados_dinamicos, 
                               unidade_ativa='Visão Geral', 
                               mes_ativo='total')

    # --- BRIDGE ANALYSIS (CASCATA) ---
    @app.route('/dashboard_executivo')
    @login_required
    @check_permission('VER_BRIDGE')
    def dashboard_executivo():
        unidade = request.args.get('unidade', 'Consolidado Divisão de Peças')
        mes_ativo = request.args.get('mes', 'total') or 'total'
        
        if current_user.unidade_acesso not in ['Todas', 'Diretoria'] and unidade != current_user.unidade_acesso:
            unidade = current_user.unidade_acesso

        u_titulo = unidade.replace('Consolidado ', '').upper()
        col_o = f"{mes_ativo.lower()}_o"
        col_r = f"{mes_ativo.lower()}_r"

        if unidade != 'Consolidado Divisão de Peças':
            unidades_filtro = [unidade]
        else:
            unidades_filtro = ['Sumaré', 'Jaboatão', 'Manaus']

        dados_brutos = LancamentoFinanceiro.query.filter(
            LancamentoFinanceiro.unidade.in_(unidades_filtro)
        ).all()

        somas = {}

        def limpar_codigo_db(v):
            s = str(v).strip()
            if s.endswith('.0'): s = s[:-2]
            return s

        for item in dados_brutos:
            cc = limpar_codigo_db(item.codigo_contabil)
            vo = getattr(item, col_o) or 0.0
            vr = getattr(item, col_r) or 0.0
            
            if cc not in somas: somas[cc] = {'o': 0.0, 'r': 0.0}
            somas[cc]['o'] += float(vo)
            somas[cc]['r'] += float(vr)

        def get_pair(codigos):
            if not isinstance(codigos, list): codigos = [str(codigos)]
            else: codigos = [str(c) for c in codigos]
            
            t_o, t_r = 0.0, 0.0
            for c in codigos:
                c_limpo = limpar_codigo_db(c)
                if c_limpo in somas:
                    t_o += somas[c_limpo]['o']
                    t_r += somas[c_limpo]['r']
            return t_o, t_r

        fat_o, fat_r = get_pair('15')
        
        fig_fat = go.Figure(go.Waterfall(
            measure = ["absolute", "relative", "absolute"],
            x = ["Orçado", "Variação", "Real"],
            textposition = "outside",
            textfont = {"family": "Arial", "size": 14, "color": "black"},
            text = [f"R$ {fat_o:,.0f}", f"R${fat_r-fat_o:+,.0f}", f"R$ {fat_r:,.0f}"],
            y = [fat_o, fat_r - fat_o, fat_r],
            connector = {"line":{"color":"#666", "dash":"dot"}},
            increasing = {"marker":{"color":"#198754"}}, decreasing = {"marker":{"color":"#dc3545"}}, totals = {"marker":{"color": "#0d6efd"}}
        ))
        fig_fat.update_layout(title=f"FATURAMENTO NET - {u_titulo}", plot_bgcolor='rgba(0,0,0,0)', height=450, margin=dict(t=60, b=20, l=20, r=20))
        graph_fat = pio.to_html(fig_fat, full_html=False, config={'displayModeBar':True}) 

        ros_o, ros_r = get_pair('55')     
        rat_o, rat_r = get_pair('53')     
        bruto_o, bruto_r = get_pair('45') 

        def get_diff(code):
            vo, vr = get_pair(code)
            return vo - vr 

        diff_var = get_diff('20')     
        diff_mo = get_diff('30.01')   
        diff_imo = get_diff('30.02')  
        diff_ind = get_diff('30.03')  

        bruto_orc_calc = ros_o + rat_o
        delta_necessario = bruto_r - bruto_orc_calc
        soma_variacoes = diff_var + diff_mo + diff_imo + diff_ind
        diff_outros = delta_necessario - soma_variacoes

        measures = [
            "absolute", "relative", "total",     
            "relative", "relative", "relative", "relative", "relative", 
            "total", "relative", "total"      
        ]
        
        x_vals = [
            "Orç ROS (55)", "+ Orç Rateio (53)", "Orç Bruto (45)", 
            "Variaveis (20)", "MO (30.01)", "Imobilizado (30.02)", "Indiretas (30.03)", "Faturamento", 
            "Real Bruto (45)", "- Real Rateio (53)", "Real ROS (55)"
        ]
        
        val_rateio_display = -rat_r 

        y_vals = [
            ros_o, rat_o, 0,           
            diff_var, diff_mo, diff_imo, diff_ind, diff_outros, 
            0, val_rateio_display, 0            
        ]

        text_vals = []
        text_vals.append(f"R$ {ros_o:,.0f}")
        text_vals.append(f"R$ +{rat_o:,.0f}")
        text_vals.append(f"R$ {bruto_orc_calc:,.0f}")
        
        deltas = [diff_var, diff_mo, diff_imo, diff_ind, diff_outros]
        curr_val = bruto_orc_calc
        for d in deltas:
            curr_val += d
            txt = f"R$ {d:,.0f}" if abs(d) >= 1000 else f"R$ {d:,.0f}"
            if d > 0: txt = "+" + txt
            text_vals.append(txt)
            
        text_vals.append(f"R$ {curr_val:,.0f}")
        txt_rat = f"R$ {val_rateio_display:,.0f}" if abs(val_rateio_display) >= 1000 else f"R$ {val_rateio_display:,.0f}"
        text_vals.append(txt_rat)
        final_ros = curr_val + val_rateio_display
        text_vals.append(f"R$ {final_ros:,.0f}")

        fig_lucro = go.Figure(go.Waterfall(
            orientation = "v", 
            measure = measures, 
            x = x_vals, 
            textposition = "outside", 
            textfont = {"family": "Arial", "size": 13, "color": "black"},
            text = text_vals, 
            y = y_vals,
            connector = {"line":{"color":"#666", "dash":"dot"}},
            increasing = {"marker":{"color":"#198754"}}, 
            decreasing = {"marker":{"color":"#dc3545"}}, 
            totals = {"marker":{"color": "#6f42c1"}}
        ))
        
        fig_lucro.update_layout(title=f"BRIDGE DE RESULTADO - {u_titulo}", plot_bgcolor='rgba(0,0,0,0)', height=550, margin=dict(t=60, b=20, l=20, r=20))
        graph_lucro = pio.to_html(fig_lucro, full_html=False, config={'displayModeBar':True})

        return render_template('executivo.html', graph_fat=graph_fat, graph_lucro=graph_lucro, unidade_ativa=unidade, mes_ativo=mes_ativo, unidade_titulo=u_titulo)


    # --- DASHBOARD DETALHADO (TABELA) ---
    @app.route('/dashboard')
    @login_required
    @check_permission('VER_TABELA')
    def dashboard():
        unidade = request.args.get('unidade', 'Consolidado Divisão de Peças')
        mes_ativo = request.args.get('mes', 'total') or 'total'
        col_o, col_r = f"{mes_ativo.lower()}_o", f"{mes_ativo.lower()}_r"

        if current_user.unidade_acesso not in ['Todas', 'Diretoria'] and unidade != current_user.unidade_acesso:
            unidade = current_user.unidade_acesso

        esqueleto = db.session.query(LancamentoFinanceiro.codigo_contabil, LancamentoFinanceiro.nivel, LancamentoFinanceiro.descricao_conta).group_by(LancamentoFinanceiro.codigo_contabil, LancamentoFinanceiro.nivel, LancamentoFinanceiro.descricao_conta).all()
        def natural_sort_key(item):
            try: return [int(s) for s in str(item.nivel).split('.') if s.isdigit()]
            except: return [0]
        esqueleto.sort(key=natural_sort_key)

        if unidade == 'Consolidado Divisão de Peças': unidades_alvo = ['Sumaré', 'Jaboatão', 'Manaus']
        else: unidades_alvo = [unidade]

        dados_brutos = LancamentoFinanceiro.query.filter(LancamentoFinanceiro.unidade.in_(unidades_alvo)).all()
        acumulador = {}
        f_o, f_r, lucro_gross_o, lucro_gross_r, ros_val_o, ros_val_r = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

        for item in dados_brutos:
            cc = str(item.codigo_contabil).strip()
            v_o, v_r = getattr(item, col_o) or 0.0, getattr(item, col_r) or 0.0
            if cc not in acumulador: acumulador[cc] = {'v_o': 0.0, 'v_r': 0.0}
            acumulador[cc]['v_o'] += v_o
            acumulador[cc]['v_r'] += v_r
            if cc == '15': f_o += v_o; f_r += v_r
            elif cc == '45': lucro_gross_o += v_o; lucro_gross_r += v_r
            elif cc == '55': ros_val_o += v_o; ros_val_r += v_r

        processados = []
        for i, base in enumerate(esqueleto):
            cc_base = str(base.codigo_contabil).strip()
            dados_soma = acumulador.get(cc_base, {'v_o': 0.0, 'v_r': 0.0})
            v_o, v_r = dados_soma['v_o'], dados_soma['v_r']
            nv = str(base.nivel).strip()
            depth = nv.count('.')
            parent_id = nv.rsplit('.', 1)[0].replace('.', '_') if '.' in nv else None
            is_parent = False
            if i + 1 < len(esqueleto):
                if str(esqueleto[i+1].nivel).strip().startswith(nv + '.'): is_parent = True

            is_pct = (cc_base in ['46', '56'])
            if unidade == 'Consolidado Divisão de Peças' and is_pct:
                if cc_base == '46': v_o, v_r = (lucro_gross_o/f_o*100 if f_o else 0), (lucro_gross_r/f_r*100 if f_r else 0)
                elif cc_base == '56': v_o, v_r = (ros_val_o/f_o*100 if f_o else 0), (ros_val_r/f_r*100 if f_r else 0)

            processados.append({'obj': base, 'v_o': v_o, 'v_r': v_r, 'diff': v_r-v_o, 'diff_per': ((v_r/v_o)-1)*100 if v_o!=0 and not is_pct else 0, 'nivel': nv, 'descricao': base.descricao_conta, 'clean_id': nv.replace('.', '_'), 'is_percent': is_pct, 'depth': depth, 'parent_id': parent_id, 'is_parent': is_parent})

        margem_o, margem_r = (lucro_gross_o/f_o*100 if f_o else 0), (lucro_gross_r/f_r*100 if f_r else 0)
        ros_per_o, ros_per_r = (ros_val_o/f_o*100 if f_o else 0), (ros_val_r/f_r*100 if f_r else 0)

        return render_template('dashboard.html', dados=processados, unidade_ativa=unidade, mes_ativo=mes_ativo, fat_net_o=f_o, fat_net_r=f_r, lucro_gross_o=lucro_gross_o, lucro_gross_r=lucro_gross_r, margem_o=margem_o, margem_r=margem_r, ros_val_o=ros_val_o, ros_val_r=ros_val_r, ros_per_o=ros_per_o, ros_per_r=ros_per_r, unidade_titulo=unidade.upper())

    # --- UPLOAD DE ARQUIVOS E GERENCIAMENTO ---
    @app.route('/upload', methods=['GET', 'POST'])
    @login_required
    @check_permission('UPLOAD')
    def upload():
        if current_user.unidade_acesso != 'Todas': 
            return redirect(url_for('dashboard_executivo'))
        
        if request.method == 'POST':
            file = request.files.get('file')
            unidade = request.form.get('unidade')
            
            if file and unidade:
                fd, path = tempfile.mkstemp(suffix='.xlsx')
                try:
                    from .utils import importar_unidade_completa
                    with os.fdopen(fd, 'wb') as tmp:
                        file.save(tmp)
                    
                    importar_unidade_completa(path, unidade)
                    flash(f"Sucesso! Dados de {unidade} atualizados.", "success")
                except Exception as e: 
                    print(f"Erro no upload: {e}") 
                    flash(f"Erro no processamento: {str(e)}", "danger")
                finally:
                    if os.path.exists(path):
                        try: os.remove(path)
                        except: pass
                
                return redirect(url_for('upload')) 

        stats = db.session.query(
            LancamentoFinanceiro.unidade, 
            func.count(LancamentoFinanceiro.id)
        ).group_by(LancamentoFinanceiro.unidade).all()
        
        unidades_com_dados = {r[0]: r[1] for r in stats}
        
        return render_template('upload.html', 
                               unidade_ativa='Upload', 
                               mes_ativo='total',
                               status_dados=unidades_com_dados)

    @app.route('/excluir_dados/<unidade>')
    @login_required
    @check_permission('EXCLUIR_DADOS')
    def excluir_dados(unidade):
        try:
            num_rows = LancamentoFinanceiro.query.filter_by(unidade=unidade).delete()
            db.session.commit()
            
            if num_rows > 0:
                flash(f"Base de dados de {unidade} excluída com sucesso ({num_rows} registos removidos).", "success")
            else:
                flash(f"A unidade {unidade} já estava vazia.", "info")
                
        except Exception as e:
            db.session.rollback()
            flash(f"Erro ao excluir: {str(e)}", "danger")
            
        return redirect(url_for('upload'))


    # --- GOVERNANÇA DO SIMULADOR ---
    @app.route('/config_simulador', methods=['GET', 'POST'])
    @login_required
    @check_permission('CONFIG_SIMULADOR')
    def config_simulador():
        params = ParametrosSimulador.query.first()
        if not params:
            params = ParametrosSimulador()
            db.session.add(params)
            db.session.commit()

        if request.method == 'POST':
            tipo = request.form.get('tipo')
            if tipo == 'parametros':
                params.divisor_horas = float(request.form.get('divisor').replace(',', '.'))
                params.encargos_percentual = float(request.form.get('encargos').replace(',', '.'))
                params.dsr_dias_uteis = float(request.form.get('dsr_uteis').replace(',', '.'))
                params.dsr_dias_dsr = float(request.form.get('dsr_descanso').replace(',', '.'))
                params.custo_taxi = float(request.form.get('custo_taxi').replace(',', '.'))
                db.session.commit()
                flash('Parâmetros globais atualizados!', 'success')

            elif tipo == 'cargo':
                nome = request.form.get('nome_cargo')
                salario = float(request.form.get('salario').replace(',', '.'))
                novo = Cargo(nome=nome, salario_base=salario)
                db.session.add(novo)
                flash(f'Cargo {nome} adicionado!', 'success')
                db.session.commit()
                
            elif tipo == 'atividade':
                nome = request.form.get('nome_atividade')
                valor = float(request.form.get('valor_unit').replace(',', '.'))
                novo = Atividade(nome=nome, valor_unitario=valor)
                db.session.add(novo)
                flash(f'Atividade {nome} adicionada!', 'success')
                db.session.commit()
            
            return redirect(url_for('config_simulador'))

        cargos = Cargo.query.all()
        atividades = Atividade.query.all()
        return render_template('config_simulador.html', cargos=cargos, atividades=atividades, params=params, unidade_ativa='Simulador', mes_ativo='total')


    @app.route('/delete_item_simulador/<tipo>/<int:id>')
    @login_required
    @check_permission('CONFIG_SIMULADOR')
    def delete_item_simulador(tipo, id):
        if tipo == 'cargo':
            item = Cargo.query.get(id)
        else:
            item = Atividade.query.get(id)
        
        if item:
            db.session.delete(item)
            db.session.commit()
        return redirect(url_for('config_simulador'))


    # --- SIMULADOR DE HORAS EXTRAS ---
    @app.route('/simulador')
    @login_required
    @check_permission('SIMULADOR') 
    def simulador():
        cargos = Cargo.query.all()
        atividades = Atividade.query.all()
        params = ParametrosSimulador.query.first()
        if not params:
            params = ParametrosSimulador()
        
        return render_template('simulador.html', cargos=cargos, atividades=atividades, params=params, unidade_ativa='Simulador', mes_ativo='total')

    @app.route('/salvar_cenario_pdca', methods=['POST'])
    @login_required
    @check_permission('SIMULADOR')
    def salvar_cenario_pdca():
        import json 
        from . import db

        dados = request.get_json()
        nome_cenario = dados.get('nome')
        itens_simulacao = dados.get('itens', [])

        if not nome_cenario or not itens_simulacao:
            return jsonify({'sucesso': False, 'erro': 'Dados incompletos'}), 400

        try:
            novo_cenario = CenarioTurno(nome=nome_cenario)
            db.session.add(novo_cenario)
            db.session.flush() 

            for item in itens_simulacao:
                novo_item = ItemCenario(
                    cenario_id=novo_cenario.id,
                    atividade_nome=item.get('atividade', 'N/A'),
                    volume_plan=item.get('volume', 0),
                    pessoas_plan=item.get('pessoas', 0),
                    receita_plan=item.get('receita', 0.0),
                    custo_plan=item.get('custoTotal', 0.0),
                    lucro_plan=item.get('lucro', 0.0),
                    equipe_plan=json.dumps(item.get('equipe', [])) 
                )
                db.session.add(novo_item)

            db.session.commit()
            return jsonify({'sucesso': True, 'mensagem': 'Cenário salvo com sucesso!'})

        except Exception as e:
            db.session.rollback()
            return jsonify({'sucesso': False, 'erro': str(e)}), 500


    # --- MÓDULO PDCA (ORÇADO vs REALIZADO) ---
    @app.route('/pdca')
    @login_required
    @check_permission('VER_PDCA')
    def pdca_index():
        cenarios = CenarioTurno.query.order_by(CenarioTurno.data_criacao.desc()).all()
        params = ParametrosSimulador.query.first()
        if not params:
            params = ParametrosSimulador()
            db.session.add(params)
            db.session.commit()
            
        cargos = Cargo.query.order_by(Cargo.nome).all()
        atividades = Atividade.query.order_by(Atividade.nome).all()
        
        return render_template('pdca.html', cenarios=cenarios, params=params, cargos=cargos, atividades=atividades)

    @app.route('/api/pdca/<int:cenario_id>')
    @login_required
    @check_permission('VER_PDCA')
    def get_cenario(cenario_id):
        import json
        cenario = CenarioTurno.query.get_or_404(cenario_id)
        itens = []
        for item in cenario.itens:
            eq_plan = json.loads(item.equipe_plan) if item.equipe_plan else []
            eq_real = json.loads(item.equipe_real) if item.equipe_real else eq_plan
            
            itens.append({
                'id': item.id,
                'atividade': item.atividade_nome,
                'vol_p': item.volume_plan, 'vol_r': item.volume_real or 0,
                'pes_p': item.pessoas_plan, 'pes_r': item.pessoas_real or 0,
                'rec_p': item.receita_plan, 'rec_r': item.receita_real or 0,
                'cus_p': item.custo_plan, 'cus_r': item.custo_real or 0,
                'luc_p': item.lucro_plan, 'luc_r': item.lucro_real or 0,
                'eq_plan': eq_plan,
                'eq_real': eq_real
            })
        return jsonify({
            'id': cenario.id, 
            'nome': cenario.nome, 
            'status': cenario.status,
            'data': cenario.data_criacao.strftime('%d/%m/%Y %H:%M'),
            'itens': itens
        })

    @app.route('/api/pdca/<int:cenario_id>/salvar', methods=['POST'])
    @login_required
    @check_permission('VER_PDCA')
    def salvar_cenario_real(cenario_id):
        import json
        cenario = CenarioTurno.query.get_or_404(cenario_id)
        dados = request.get_json()
        
        try:
            for req_item in dados.get('itens', []):
                item_id = req_item.get('id')
                
                if item_id: 
                    item_db = ItemCenario.query.get(item_id)
                    if item_db and item_db.cenario_id == cenario.id:
                        item_db.volume_real = req_item.get('vol_r')
                        item_db.pessoas_real = req_item.get('pes_r')
                        item_db.receita_real = req_item.get('rec_r')
                        item_db.custo_real = req_item.get('cus_r')
                        item_db.lucro_real = req_item.get('luc_r')
                        item_db.equipe_real = json.dumps(req_item.get('eq_real', []))
                else:
                    novo_item = ItemCenario(
                        cenario_id=cenario.id,
                        atividade_nome=req_item.get('atividade'),
                        volume_plan=0, pessoas_plan=0, receita_plan=0, custo_plan=0, lucro_plan=0,
                        equipe_plan="[]",
                        volume_real=req_item.get('vol_r'),
                        pessoas_real=req_item.get('pes_r'),
                        receita_real=req_item.get('rec_r'),
                        custo_real=req_item.get('cus_r'),
                        lucro_real=req_item.get('luc_r'),
                        equipe_real=json.dumps(req_item.get('eq_real', []))
                    )
                    db.session.add(novo_item)
            
            cenario.status = 'Fechado'
            db.session.commit()
            return jsonify({'sucesso': True})
        except Exception as e:
            db.session.rollback()
            return jsonify({'sucesso': False, 'erro': str(e)}), 500
    
    @app.route('/api/pdca/<int:cenario_id>/excluir', methods=['DELETE'])
    @login_required
    @check_permission('VER_PDCA')
    def excluir_cenario(cenario_id):
        cenario = CenarioTurno.query.get_or_404(cenario_id)
        try:
            db.session.delete(cenario)
            db.session.commit()
            return jsonify({'sucesso': True})
        except Exception as e:
            db.session.rollback()
            return jsonify({'sucesso': False, 'erro': str(e)}), 500


    # --- GESTÃO DE PESSOAS (HEADCOUNT) ---
    @app.route('/headcount')
    @login_required
    @check_permission('VER_HEADCOUNT')
    def headcount_dashboard():
        return render_template('headcount.html', unidade_ativa='Gestão de Pessoas')

    @app.route('/headcount_admin')
    @login_required
    @check_permission('ADMIN_HEADCOUNT')
    def headcount_admin():
        resumo_bases = db.session.query(
            Headcount.unidade,
            Headcount.mes,
            Headcount.cenario,
            func.count(Headcount.id).label('total_pessoas'),
            func.max(Headcount.data_upload).label('ultima_att')
        ).group_by(Headcount.unidade, Headcount.mes, Headcount.cenario).all()
        
        bases = []
        for b in resumo_bases:
            bases.append({
                'unidade': b.unidade,
                'mes': b.mes,
                'cenario': b.cenario,
                'total': b.total_pessoas,
                'data': b.ultima_att.strftime('%d/%m/%Y %H:%M') if b.ultima_att else '-'
            })
            
        return render_template('headcount_admin.html', bases=bases, unidade_ativa='Gestão de Pessoas')

    @app.route('/api/excluir_base_headcount', methods=['POST'])
    @login_required
    @check_permission('ADMIN_HEADCOUNT')
    def excluir_base_headcount():
        unidade = request.form.get('unidade')
        mes = request.form.get('mes')
        cenario = request.form.get('cenario')
        
        try:
            Headcount.query.filter_by(unidade=unidade, mes=mes, cenario=cenario).delete()
            db.session.commit()
            flash(f'Base de {unidade} ({mes.upper()} - {cenario}) excluída com sucesso!', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao excluir base: {str(e)}', 'danger')
            
        return redirect(url_for('headcount_admin'))

    @app.route('/api/upload_headcount', methods=['POST'])
    @login_required
    @check_permission('ADMIN_HEADCOUNT')
    def upload_headcount():
        unidade = request.form.get('unidade')
        mes = request.form.get('mes')
        cenario = request.form.get('cenario')
        arquivo = request.files.get('arquivo')

        if not arquivo:
            return jsonify({'sucesso': False, 'erro': 'Nenhum arquivo selecionado.'}), 400

        try:
            import pandas as pd
            df = pd.read_excel(arquivo)
            df.columns = [str(c).strip().upper() for c in df.columns]
            
            Headcount.query.filter_by(unidade=unidade, mes=mes, cenario=cenario).delete()

            registros_salvos = 0
            for index, row in df.iterrows():
                nome = row.get('NOME COMPLETO')
                if pd.isna(nome) or str(nome).strip() == '' or str(nome).lower() == 'nan':
                    continue
                    
                novo_func = Headcount(
                    unidade=unidade, mes=mes, cenario=cenario,
                    matricula=str(row.get('MATRICULA', row.get('MATRÍCULA', ''))),
                    nome_completo=str(nome),
                    contrato=str(row.get('CONTRATO', '')),
                    centro_custo=str(row.get('CENTRO CUSTO', row.get('CENTRO DE CUSTO', ''))),
                    turno=str(row.get('TURNO', '')),
                    setor=str(row.get('SETOR', '')),
                    cargo=str(row.get('CARGO', '')),
                    segmento=str(row.get('SEGMENTO', ''))
                )
                db.session.add(novo_func)
                registros_salvos += 1
            
            db.session.commit()
            return jsonify({'sucesso': True, 'mensagem': f'{registros_salvos} funcionários salvos com sucesso!'})

        except Exception as e:
            db.session.rollback()
            return jsonify({'sucesso': False, 'erro': str(e)}), 500

    @app.route('/api/extrato_headcount', methods=['GET'])
    @login_required
    @check_permission('VER_HEADCOUNT')
    def extrato_headcount():
        unidade = request.args.get('unidade')
        mes = request.args.get('mes')
        cenario = request.args.get('cenario')
        
        query = Headcount.query
        if unidade: query = query.filter_by(unidade=unidade)
        if mes: query = query.filter_by(mes=mes)
        if cenario: query = query.filter_by(cenario=cenario)
        
        dados = query.order_by(Headcount.nome_completo).all()
        
        resultados = []
        for d in dados:
            resultados.append({
                'matricula': d.matricula,
                'nome': d.nome_completo,
                'contrato': d.contrato,
                'centro_custo': d.centro_custo,
                'turno': d.turno,
                'setor': d.setor,
                'cargo': d.cargo,
                'segmento': d.segmento
            })
            
        return jsonify({'sucesso': True, 'total': len(resultados), 'dados': resultados})

    @app.route('/api/dashboard_headcount', methods=['GET'])
    @login_required
    @check_permission('VER_HEADCOUNT')
    def dashboard_headcount():
        unidade = request.args.get('unidade')
        mes = request.args.get('mes')
        
        query = Headcount.query
        if unidade: query = query.filter_by(unidade=unidade)
        if mes: query = query.filter_by(mes=mes)
        
        dados = query.all()
        
        kpis = {'Orçado': 0, 'Real': 0}
        turnos = {}
        setores = {}
        segmentos = {}
        
        for d in dados:
            c = d.cenario 
            if c in kpis: kpis[c] += 1
            
            t = str(d.turno).strip().upper() if d.turno else 'N/I'
            if t not in turnos: turnos[t] = {'Orçado': 0, 'Real': 0}
            if c in turnos[t]: turnos[t][c] += 1
            
            s = str(d.setor).strip().upper() if d.setor else 'N/I'
            if s not in setores: setores[s] = {'Orçado': 0, 'Real': 0}
            if c in setores[s]: setores[s][c] += 1
            
            seg = str(d.segmento).strip().upper() if d.segmento else 'N/I'
            if seg not in segmentos: segmentos[seg] = {'Orçado': 0, 'Real': 0}
            if c in segmentos[seg]: segmentos[seg][c] += 1

        return jsonify({
            'sucesso': True,
            'kpis': kpis,
            'turnos': turnos,
            'setores': setores,
            'segmentos': segmentos
        })

    
    # --- ADMINISTRAÇÃO ---
    @app.route('/usuarios')
    @login_required
    @check_permission('ADMIN')
    def gerenciar_usuarios():
        usuarios = Usuario.query.all()
        permissoes = Permissao.query.all() 
        return render_template('usuarios.html', usuarios=usuarios, permissoes=permissoes, unidade_ativa='Admin', mes_ativo='total')
    
    @app.route('/forcar_criacao')
    def forcar_criacao():
        from app import db # Importa a instância do banco de dados
        db.create_all()    # Cria todas as tabelas
        return "<h3>Tabelas criadas com sucesso na Nuvem (Supabase)!</h3><p>Agora você já pode usar o sistema.</p>"
    

    @app.route('/criar_primeiro_admin')
    def criar_primeiro_admin():
        from app.models import Usuario, Permissao
        from app import db
        
        # Garante que a permissão ADMIN existe na nuvem
        perm_admin = Permissao.query.filter_by(nome='ADMIN').first()
        if not perm_admin:
            perm_admin = Permissao(nome='ADMIN', descricao='Acesso total do sistema')
            db.session.add(perm_admin)
            db.session.commit()
            
        # Cria o usuário admin se ele não existir
        if not Usuario.query.filter_by(username='admin').first():
            novo_admin = Usuario(username='admin', unidade_acesso='Todas')
            novo_admin.set_senha('admin123') # Senha provisória
            novo_admin.permissoes.append(perm_admin)
            db.session.add(novo_admin)
            db.session.commit()
            return "<h3>Admin criado com sucesso na nuvem!</h3><p>Faça o login em /login com utilizador <b>admin</b> e senha <b>admin123</b>.</p>"
        
        return "<h3>O utilizador admin já existe.</h3><p>Volte para a tela inicial e faça o login.</p>"



    @app.route('/usuarios/add', methods=['POST'])
    @login_required
    @check_permission('ADMIN')
    def add_usuario():
        username = request.form.get('username')
        password = request.form.get('password')
        unidade = request.form.get('unidade_acesso')
        permissoes_selecionadas = request.form.getlist('permissoes') 

        if not Usuario.query.filter_by(username=username).first():
            novo = Usuario(username=username, unidade_acesso=unidade)
            novo.set_senha(password)
            for perm_nome in permissoes_selecionadas:
                p = Permissao.query.filter_by(nome=perm_nome).first()
                if p:
                    novo.permissoes.append(p)
            db.session.add(novo)
            db.session.commit()
            flash(f'Utilizador {username} criado com sucesso!', 'success')
        else:
            flash('Utilizador já existe.', 'danger')
            
        return redirect(url_for('gerenciar_usuarios'))

    @app.route('/usuarios/delete/<int:id>')
    @login_required
    @check_permission('ADMIN')
    def delete_usuario(id):
        if current_user.id != id:
            user = Usuario.query.get(id); db.session.delete(user); db.session.commit()
        return redirect(url_for('gerenciar_usuarios'))
        
    @app.route('/logout')
    def logout():
        logout_user(); return redirect(url_for('login'))
    

    @app.route('/gerar_permissoes')
    def gerar_permissoes():
        from app.models import Permissao
        from app import db
        
        permissoes_padrao = [
            {'nome': 'VER_VISAO_GERAL', 'descricao': 'Acesso à Visão Geral (Kangen)'},
            {'nome': 'VER_BRIDGE', 'descricao': 'Acesso ao Dashboard Executivo (Bridge)'},
            {'nome': 'VER_TABELA', 'descricao': 'Acesso ao Dashboard Detalhado (Tabela)'},
            {'nome': 'UPLOAD', 'descricao': 'Permite fazer upload de arquivos financeiros'},
            {'nome': 'EXCLUIR_DADOS', 'descricao': 'Permite excluir bases de dados financeiras'},
            {'nome': 'SIMULADOR', 'descricao': 'Acesso ao Simulador de Horas Extras'},
            {'nome': 'CONFIG_SIMULADOR', 'descricao': 'Configurar parâmetros, cargos e atividades'},
            {'nome': 'VER_PDCA', 'descricao': 'Acesso à tela de PDCA (Orçado vs Realizado)'},
            {'nome': 'VER_HEADCOUNT', 'descricao': 'Acesso ao Dashboard de Gestão de Pessoas'},
            {'nome': 'ADMIN_HEADCOUNT', 'descricao': 'Upload e exclusão de bases de Headcount'}
        ]
        
        criadas = 0
        for p in permissoes_padrao:
            # Verifica se a permissão já existe para não duplicar
            if not Permissao.query.filter_by(nome=p['nome']).first():
                nova_perm = Permissao(nome=p['nome'], descricao=p['descricao'])
                db.session.add(nova_perm)
                criadas += 1
                
        db.session.commit()
        return f"<h3>Sucesso!</h3><p>{criadas} novas permissões foram adicionadas à Nuvem.</p><p>Pode atualizar a sua página de Governança de Usuários.</p>"


    @app.route('/orcado_real')
    @login_required
    @check_permission('VER_BRIDGE')
    def orcado_real():
        # 1. Captura o mês da URL
        mes = str(request.args.get('mes', '3'))
        
        # Dicionário de mapeamento (Número do Mês -> (Prefixo na Tabela, Nome))
        meses_map = {
            '1': ('jan', 'Janeiro'), '2': ('fev', 'Fevereiro'), '3': ('mar', 'Março'),
            '4': ('abr', 'Abril'), '5': ('mai', 'Maio'), '6': ('jun', 'Junho'),
            '7': ('jul', 'Julho'), '8': ('ago', 'Agosto'), '9': ('set', 'Setembro'),
            '10': ('out', 'Outubro'), '11': ('nov', 'Novembro'), '12': ('dez', 'Dezembro')
        }
        
        prefixo_mes, nome_mes = meses_map.get(mes, ('mar', 'Março'))
        
        # Monta o nome das colunas dinamicamente (Ex: 'mar_o' e 'mar_r')
        col_o = f"{prefixo_mes}_o"
        col_r = f"{prefixo_mes}_r"

        # 2. Busca no banco de dados (Apenas as Unidades e Códigos necessários para performance)
        unidades_alvo = ['Sumaré', 'Jaboatão', 'Manaus']
        codigos_alvo = ['15', '45', '55'] # 15=Sale, 45=Gross Profit, 55=ROS
        
        dados_brutos = db.session.query(
            LancamentoFinanceiro.unidade,
            LancamentoFinanceiro.codigo_contabil,
            getattr(LancamentoFinanceiro, col_o),
            getattr(LancamentoFinanceiro, col_r)
        ).filter(
            LancamentoFinanceiro.unidade.in_(unidades_alvo),
            LancamentoFinanceiro.codigo_contabil.in_(codigos_alvo)
        ).all()

        # 3. Estruturas para acumular os dados
        unidades_data = {
            'SUMARÉ': {'b_sale': 0, 'b_prof': 0, 'r_sale': 0, 'r_prof': 0},
            'JABOATÃO': {'b_sale': 0, 'b_prof': 0, 'r_sale': 0, 'r_prof': 0},
            'MANAUS': {'b_sale': 0, 'b_prof': 0, 'r_sale': 0, 'r_prof': 0}
        }
        t_gross = {'b_sale': 0, 'b_prof': 0, 'r_sale': 0, 'r_prof': 0}
        t_ros = {'b_sale': 0, 'b_prof': 0, 'r_sale': 0, 'r_prof': 0}

        def limpar_codigo(v):
            s = str(v).strip()
            return s[:-2] if s.endswith('.0') else s

        # 4. Agrupa os valores extraídos do banco de dados
        for u, codigo, v_o, v_r in dados_brutos:
            u_upper = str(u).upper()
            if u_upper not in unidades_data: continue
            
            cc = limpar_codigo(codigo)
            val_o, val_r = float(v_o or 0.0), float(v_r or 0.0)

            if cc == '15': # SALE
                unidades_data[u_upper]['b_sale'] += val_o
                unidades_data[u_upper]['r_sale'] += val_r
                t_gross['b_sale'] += val_o; t_gross['r_sale'] += val_r
                t_ros['b_sale'] += val_o; t_ros['r_sale'] += val_r # Receita ROS = Receita Gross
                
            elif cc == '45': # GROSS PROFIT
                unidades_data[u_upper]['b_prof'] += val_o
                unidades_data[u_upper]['r_prof'] += val_r
                t_gross['b_prof'] += val_o; t_gross['r_prof'] += val_r
                
            elif cc == '55': # ROS PROFIT (Usado apenas nos totais)
                t_ros['b_prof'] += val_o; t_ros['r_prof'] += val_r

        # 5. Formatação da Lista de Unidades com os Cálculos
        dados_buscados = []
        for u_nome in ['SUMARÉ', 'JABOATÃO', 'MANAUS']:
            d = unidades_data[u_nome]
            b_s, b_p, r_s, r_p = d['b_sale'], d['b_prof'], d['r_sale'], d['r_prof']
            d_s, d_p = r_s - b_s, r_p - b_p
            
            dados_buscados.append({
                'unidade': u_nome,
                'budget_sale': b_s, 'budget_profit': b_p, 'budget_perc': (b_p/b_s*100) if b_s else 0,
                'real_sale': r_s, 'real_profit': r_p, 'real_perc': (r_p/r_s*100) if r_s else 0,
                'dif_sale': d_s, 'dif_sale_perc': (d_s/b_s*100) if b_s else 0,
                'dif_profit': d_p, 'dif_profit_perc': (d_p/b_p*100) if b_p else 0
            })

        # 6. Cálculos de SG&A e Fechamento dos Totais
        def compilar_totais(d_dict):
            b_s, b_p, r_s, r_p = d_dict['b_sale'], d_dict['b_prof'], d_dict['r_sale'], d_dict['r_prof']
            d_s, d_p = r_s - b_s, r_p - b_p
            return {
                'budget_sale': b_s, 'budget_profit': b_p, 'budget_perc': (b_p/b_s*100) if b_s else 0,
                'real_sale': r_s, 'real_profit': r_p, 'real_perc': (r_p/r_s*100) if r_s else 0,
                'dif_sale': d_s, 'dif_sale_perc': (d_s/b_s*100) if b_s else 0,
                'dif_profit': d_p, 'dif_profit_perc': (d_p/b_p*100) if b_p else 0
            }

        # Dedução matemática: SG&A é a diferença entre Lucro Bruto e Lucro ROS
        sga_b_p = t_gross['b_prof'] - t_ros['b_prof']
        sga_r_p = t_gross['r_prof'] - t_ros['r_prof']
        
        t_sga = {
            'budget_sale': 0, 'budget_profit': sga_b_p, 'budget_perc': (sga_b_p/t_gross['b_sale']*100) if t_gross['b_sale'] else 0,
            'real_sale': 0, 'real_profit': sga_r_p, 'real_perc': (sga_r_p/t_gross['r_sale']*100) if t_gross['r_sale'] else 0,
            'dif_sale': 0, 'dif_sale_perc': 0,
            'dif_profit': sga_r_p - sga_b_p, 'dif_profit_perc': ((sga_r_p - sga_b_p)/sga_b_p*100) if sga_b_p else 0
        }

        totais_compilados = {
            'gross': compilar_totais(t_gross),
            'sga': t_sga,
            'ros': compilar_totais(t_ros)
        }
        
        return render_template('orcado_real.html', 
                               mes_selecionado=mes, 
                               nome_mes=nome_mes,
                               dados_unidades=dados_buscados,
                               totais=totais_compilados)


    @app.route('/atualizar_banco')
    def atualizar_banco():
        db.create_all()
        
        # --- NOVO: Criar as novas permissões automaticamente ---
        permissoes_necessarias = [
            {'nome': 'VER_PDCA', 'desc': 'Acesso à tela de PDCA (Horas Extras)'},
            {'nome': 'VER_HEADCOUNT', 'desc': 'Acesso ao Dashboard de Gestão de Pessoas'},
            {'nome': 'ADMIN_HEADCOUNT', 'desc': 'Upload e exclusão de bases de Gestão de Pessoas'}
        ]
        
        for p in permissoes_necessarias:
            if not Permissao.query.filter_by(nome=p['nome']).first():
                nova_perm = Permissao(nome=p['nome'], descricao=p['desc'])
                db.session.add(nova_perm)
                
        db.session.commit()
        return "<h3>Banco atualizado e Permissões criadas com sucesso!</h3><p>Vá ao menu 'Administração > Usuários' no sistema para aplicar estas novas permissões nos perfis.</p>"