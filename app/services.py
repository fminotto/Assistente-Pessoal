import json
import traceback
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.ai import IntentParser, MediaProcessorFactory
from app.formatters import fmt_date, fmt_currency, valid_date
from app.messaging import TwilioMessenger
from app.repositories import AppointmentRepository, ExpenseRepository, UserRepository


# ---------------------------------------------------------------------------
# AppointmentService — SRP: gerencia apenas compromissos
# ---------------------------------------------------------------------------

class AppointmentService:
    def __init__(self, repository: AppointmentRepository):
        self._repo = repository

    def create(self, user_id: str, details: dict) -> str:
        self._repo.save(user_id, details['date'], details['time'], details['description'])
        return (
            f"Anotado! Você tem \"{details['description']}\" marcado para "
            f"{fmt_date(details['date'])} às {details['time']}. Pode deixar que eu te lembro no dia!"
        )

    def get_by_date(self, user_id: str, date: str) -> list:
        return self._repo.find_by_date(user_id, date)


# ---------------------------------------------------------------------------
# ExpenseService — SRP: gerencia apenas despesas
# ---------------------------------------------------------------------------

class ExpenseService:
    def __init__(self, repository: ExpenseRepository):
        self._repo = repository

    def create(self, user_id: str, details: dict) -> str:
        today = datetime.now().strftime('%Y-%m-%d')
        issue_date = details.get('issue_date', today)
        due_date = details.get('due_date', today)
        try:
            amount = Decimal(str(details['amount']))
        except (InvalidOperation, TypeError):
            amount = Decimal('0')
        category = details.get('category', 'Geral')
        description = details.get('description', '')

        self._repo.save(user_id, issue_date, due_date, amount, category, description)
        vencimento = (
            f'com vencimento em {fmt_date(due_date)}'
            if due_date != issue_date
            else f'lançado em {fmt_date(issue_date)}'
        )
        return (
            f'Pronto! Já anotei seu gasto de R$ {fmt_currency(amount)} '
            f'com {description.lower().replace("gasto com ", "")} ({category}), {vencimento}. '
            f'Qualquer coisa é só falar!'
        )

    def normalize(self, details: dict) -> dict:
        """Valida e preenche datas e categoria antes de persistir."""
        today = datetime.now().strftime('%Y-%m-%d')
        details['issue_date'] = valid_date(details.get('issue_date'), today)
        details['due_date'] = valid_date(details.get('due_date'), details['issue_date'])
        details['category'] = details.get('category', 'Outros').capitalize()
        return details

    def get_by_due_date(self, user_id: str, date: str) -> list:
        return self._repo.find_by_due_date(user_id, date)

    def get_recent(self, user_id: str, days: int = 30) -> list:
        return self._repo.find_by_issue_period(user_id, days)


# ---------------------------------------------------------------------------
# SummaryService — SRP: gera resumos de compromissos e despesas
# ---------------------------------------------------------------------------

class SummaryService:
    def __init__(self, appointment_repo: AppointmentRepository, expense_repo: ExpenseRepository):
        self._appointments = appointment_repo
        self._expenses = expense_repo

    def get(self, user_id: str, details: dict) -> str:
        summary_type = details.get('type', 'all')
        expense_filter = details.get('expense_filter', 'due')
        today = datetime.now().strftime('%Y-%m-%d')
        start = details.get('start_date', today)
        end = details.get('end_date', start)

        appointments = (
            self._appointments.find_by_date_range(user_id, start, end)
            if summary_type in ('appointments', 'all') else None
        )

        expenses = None
        if summary_type in ('expenses', 'all'):
            if expense_filter == 'issued':
                expenses = sorted(
                    self._expenses.find_by_issue_date_range(user_id, start, end),
                    key=lambda e: e['issue_date'],
                )
            else:
                expenses = sorted(
                    self._expenses.find_by_due_date_range(user_id, start, end),
                    key=lambda e: e['due_date'],
                )

        return self._format(appointments, expenses, start, end, expense_filter)

    def _expense_date_key(self, expense: dict, expense_filter: str) -> str:
        return expense['issue_date'] if expense_filter == 'issued' else expense['due_date']

    def _format(self, appointments, expenses, start: str, end: str, expense_filter: str = 'due') -> str:
        period = (
            f'Olha o que encontrei para {fmt_date(start)}:'
            if start == end
            else f'Olha o que encontrei de {fmt_date(start)} a {fmt_date(end)}:'
        )
        lines = [period]
        if appointments is not None:
            lines.append('')
            if appointments:
                lines.append('Seus compromissos:')
                for a in appointments:
                    lines.append(f"  • {fmt_date(a['date'])} às {a['time']} — {a['description']}")
            else:
                lines.append('Nenhum compromisso agendado nesse período, ótimo para descansar!')
        if expenses is not None:
            lines.append('')
            if expenses:
                if expense_filter == 'issued':
                    total = sum(float(e['amount']) for e in expenses)
                    lines.append(f'Despesas lançadas ({len(expenses)} no total, R$ {fmt_currency(total)}):')
                    for e in expenses:
                        venc = f'vence {fmt_date(e["due_date"])}' if e['due_date'] > datetime.now().strftime('%Y-%m-%d') else f'venceu {fmt_date(e["due_date"])}'
                        lines.append(f"  • Lançado {fmt_date(e['issue_date'])} — {e['description']} — R$ {fmt_currency(e['amount'])} ({venc})")
                else:
                    lines.append('Despesas a vencer:')
                    for e in expenses:
                        lines.append(f"  • Vence {fmt_date(e['due_date'])} — {e['description']} (R$ {fmt_currency(e['amount'])})")
            else:
                msg = 'Nenhuma despesa lançada nesse período.' if expense_filter == 'issued' else 'Sem despesas a vencer nesse período, tudo em dia!'
                lines.append(msg)
        return '\n'.join(lines)


# ---------------------------------------------------------------------------
# FinancialService — SRP: análise financeira via OpenAI
# ---------------------------------------------------------------------------

class FinancialService:
    def __init__(self, expense_repo: ExpenseRepository, openai_service):
        self._expense_repo = expense_repo
        self._openai = openai_service

    def analyze(self, user_id: str, days: int = 30) -> str:
        expenses = self._expense_repo.find_by_issue_period(user_id, days)
        if not expenses:
            return 'Não encontrei nenhum gasto registrado nesse período. Que tal começar a anotar agora?'

        expense_list = [
            {
                'data': e.get('issue_date', ''),
                'vencimento': e.get('due_date', ''),
                'valor': float(e.get('amount', 0)),
                'categoria': e.get('category', 'Geral'),
                'descricao': e.get('description', ''),
            }
            for e in expenses
        ]
        total = sum(e['valor'] for e in expense_list)

        prompt = (
            f'Analise os gastos do usuário nos últimos {days} dias e retorne APENAS JSON válido:\n'
            '{\n'
            '  "resumo_categorias": {"<categoria>": <total_R$>},\n'
            '  "total_gasto": <número>,\n'
            '  "analise": "<parágrafo>",\n'
            '  "sugestoes_corte": ["<sugestão>"],\n'
            '  "oportunidades_investimento": ["<oportunidade>"]\n'
            '}\n\n'
            f'Total geral: R$ {fmt_currency(total)}\n'
            f'Gastos: {json.dumps(expense_list, ensure_ascii=False)}'
        )
        system = (
            'Você é um assessor financeiro pessoal experiente. Analise os gastos e produza '
            'conselhos práticos e personalizados. Sugestões de investimento devem ser adequadas '
            'ao mercado brasileiro (Tesouro Direto, CDB, fundos, etc.). '
            'Retorne apenas JSON válido, sem markdown.'
        )
        try:
            from app.formatters import strip_json_markdown
            raw = self._openai.chat_raw(system, prompt)
            details = json.loads(strip_json_markdown(raw))
            details['period_days'] = days
            return self._format(details)
        except Exception as e:
            print(f'[FINANCIAL][ERRO] {type(e).__name__}: {e}')
            return f'Erro ao gerar análise financeira: {e}'

    def _format(self, details: dict) -> str:
        if not details.get('total_gasto'):
            return details.get('analise', 'Nenhum dado disponível.')
        lines = [
            f"*Relatório Financeiro — últimos {details.get('period_days', 30)} dias*\n",
            f"Total gasto: R$ {fmt_currency(details['total_gasto'])}\n",
        ]
        if details.get('resumo_categorias'):
            lines.append('*Por categoria:*')
            for cat, val in details['resumo_categorias'].items():
                lines.append(f'  • {cat}: R$ {fmt_currency(val)}')
            lines.append('')
        if details.get('analise'):
            lines.append(f"*Análise:*\n{details['analise']}\n")
        if details.get('sugestoes_corte'):
            lines.append('*Sugestões de corte de gastos:*')
            for s in details['sugestoes_corte']:
                lines.append(f'  • {s}')
            lines.append('')
        if details.get('oportunidades_investimento'):
            lines.append('*Oportunidades de investimento:*')
            for o in details['oportunidades_investimento']:
                lines.append(f'  • {o}')
        return '\n'.join(lines)


# ---------------------------------------------------------------------------
# ActionRouter — roteia intenção parseada para o serviço correto
# ---------------------------------------------------------------------------

class ActionRouter:
    def __init__(
        self,
        intent_parser: IntentParser,
        appointment_service: AppointmentService,
        expense_service: ExpenseService,
        summary_service: SummaryService,
        financial_service: FinancialService,
    ):
        self._parser = intent_parser
        self._appointments = appointment_service
        self._expenses = expense_service
        self._summary = summary_service
        self._financial = financial_service

    def route(self, user_id: str, text: str) -> str:
        parsed = self._parser.parse(text)
        action = parsed.get('action')
        details = parsed.get('details', {})

        if action == 'schedule':
            return self._appointments.create(user_id, details)
        if action == 'expense':
            return self._expenses.create(user_id, details)
        if action == 'summary':
            return self._summary.get(user_id, details)
        if action == 'financial_analysis':
            return self._financial.analyze(user_id, days=details.get('period', 30))
        if action == 'help':
            return self._help()
        if action == 'greeting':
            return self._greeting()
        return 'Instrução não reconhecida. Digite "o que você faz?" para ver as funcionalidades disponíveis.'

    @staticmethod
    def _greeting() -> str:
        from datetime import datetime
        hour = datetime.now().hour
        if hour < 12:
            saudacao = 'Bom dia'
        elif hour < 18:
            saudacao = 'Boa tarde'
        else:
            saudacao = 'Boa noite'
        return (
            f'{saudacao}! Que bom ter você por aqui!\n\n'
            'Lembre-se: cada passo dado hoje é um investimento no seu amanhã. '
            'Organizar sua vida financeira e sua agenda é um desses passos — e você já está no caminho certo!\n\n'
            'Estou aqui para te ajudar a organizar o seu dia. '
            'Posso anotar seus gastos, agendar compromissos, te mostrar um resumo do que está por vir '
            'e até analisar suas finanças.\n\n'
            'Como posso te ajudar hoje? Se quiser saber tudo o que faço, é só perguntar "o que você faz?"'
        )

    @staticmethod
    def _help() -> str:
        return (
            'Olá! Sou seu assistente pessoal e estou aqui para facilitar sua vida. '
            'Veja tudo o que posso fazer por você:\n'
            '\n'
            '*Registrar despesas*\n'
            'Me conta o gasto e eu anoto tudo pra você.\n'
            '  - "Gastei 45 reais no almoço hoje"\n'
            '  - "Paguei 120 reais de internet, vence dia 10"\n'
            '  - Tire uma foto da nota fiscal ou boleto\n'
            '  - Mande um áudio descrevendo o gasto\n'
            '  - Envie um PDF da fatura ou comprovante\n'
            '\n'
            '*Agendar compromissos*\n'
            'Guardo seus compromissos e te lembro no dia.\n'
            '  - "Agenda consulta médica sexta às 9h"\n'
            '  - "Reunião com cliente na segunda às 14h"\n'
            '\n'
            '*Consultar resumos*\n'
            'Te mostro o que tem pra hoje, essa semana ou qualquer período.\n'
            '  - "O que tenho pra hoje?"\n'
            '  - "Minhas despesas que vencem essa semana"\n'
            '  - "Compromissos de amanhã"\n'
            '\n'
            '*Análise financeira*\n'
            'Analiso seus gastos e sugiro onde você pode economizar.\n'
            '  - "Analisa meus gastos"\n'
            '  - "Relatório financeiro dos últimos 30 dias"\n'
            '\n'
            '*Lembrete diário*\n'
            'Todo dia de manhã você recebe automaticamente um resumo dos seus compromissos e contas do dia.\n'
            '\n'
            'Pode falar comigo por texto, áudio, foto ou PDF. Estou aqui pra ajudar!'
        )


# ---------------------------------------------------------------------------
# MediaHandlerService — SRP: orquestra recebimento e processamento de mídia
# ---------------------------------------------------------------------------

class MediaHandlerService:
    def __init__(
        self,
        processor_factory: MediaProcessorFactory,
        expense_service: ExpenseService,
        action_router: ActionRouter,
        messenger: TwilioMessenger,
    ):
        self._factory = processor_factory
        self._expenses = expense_service
        self._router = action_router
        self._messenger = messenger

    def handle(self, user_id: str, from_number: str, media_url: str, media_type: str) -> None:
        processor = self._factory.get_processor(media_type)
        if processor is None:
            self._messenger.send(from_number, 'Hmm, esse tipo de arquivo eu ainda não consigo processar. Tenta me mandar um texto, áudio, imagem ou PDF!')
            return

        try:
            result = processor.process(media_url, media_type)
            result_type = result.get('result_type')

            if result_type == 'error':
                response_text = result['error']
            elif result_type == 'text':
                # Áudio transcrito — roteia como texto (suporta qualquer intenção)
                response_text = self._router.route(user_id, result['text'])
            elif result_type == 'expense':
                details = self._expenses.normalize(result)
                response_text = self._expenses.create(user_id, details)
            else:
                response_text = 'Não consegui processar esse arquivo. Tenta de novo?'

        except Exception as e:
            print(f'[MEDIA][ERRO] {type(e).__name__}: {e}\n{traceback.format_exc()}')
            response_text = 'Eita, aconteceu algo inesperado aqui do meu lado. Pode tentar de novo? Se o problema continuar, me avisa!'

        self._messenger.send(from_number, response_text)


# ---------------------------------------------------------------------------
# NotificationService — SRP: envia resumo diário para todos os usuários
# ---------------------------------------------------------------------------

class NotificationService:
    def __init__(
        self,
        user_repo: UserRepository,
        appointment_service: AppointmentService,
        expense_service: ExpenseService,
        messenger: TwilioMessenger,
    ):
        self._users = user_repo
        self._appointments = appointment_service
        self._expenses = expense_service
        self._messenger = messenger

    def send_daily_summary(self) -> None:
        today = datetime.now().strftime('%Y-%m-%d')
        for user in self._users.find_all():
            user_id = user['user_id']
            whatsapp_number = user['whatsapp_number']
            appointments = self._appointments.get_by_date(user_id, today)
            expenses = self._expenses.get_by_due_date(user_id, today)
            self._messenger.send(whatsapp_number, self._format(appointments, expenses))

    def _format(self, appointments: list, expenses: list) -> str:
        lines = ['Bom dia! Estou aqui para te ajudar a organizar o seu dia. Veja o que separei para você:']

        if appointments:
            lines.append('\nVocê tem os seguintes compromissos hoje:')
            for a in appointments:
                lines.append(f"  - {a['description']} às {a['time']}")
        else:
            lines.append('\nVocê não tem nenhum compromisso agendado para hoje. Aproveite!')

        if expenses:
            lines.append('\nAlém disso, fique de olho nas despesas que vencem hoje:')
            for e in expenses:
                lines.append(f"  - {e['description']}: R$ {fmt_currency(e['amount'])}")
        else:
            lines.append('\nNenhuma despesa vence hoje. Tudo tranquilo por aqui!')

        lines.append('\nTenha um ótimo dia!')
        return '\n'.join(lines)
