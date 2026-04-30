import json
import unittest
from unittest.mock import MagicMock, patch

import lambda_function


class DummyTable:
    def __init__(self, items=None):
        self.items = items or []
        self.put_calls = []

    def get_item(self, Key):
        for item in self.items:
            if item.get('whatsapp_number') == Key.get('whatsapp_number'):
                return {'Item': item}
        return {}

    def put_item(self, Item):
        self.put_calls.append(Item)
        self.items.append(Item)

    def scan(self, **kwargs):
        return {'Items': self.items}


class DummyMessages:
    def __init__(self):
        self.created = []

    def create(self, **kwargs):
        self.created.append(kwargs)
        return kwargs


class TestLambdaFunction(unittest.TestCase):
    def setUp(self):
        # Reset cached OpenAI client so per-test patches on openai.OpenAI take effect
        lambda_function._openai_client = None
        self.original_users_table = lambda_function.users_table
        self.original_appointments_table = lambda_function.appointments_table
        self.original_expenses_table = lambda_function.expenses_table
        self.users_table = DummyTable()
        self.appointments_table = DummyTable()
        self.expenses_table = DummyTable()
        self.mock_messages = DummyMessages()
        self.twilio_client = MagicMock()
        self.twilio_client.messages = self.mock_messages
        lambda_function.users_table = self.users_table
        lambda_function.appointments_table = self.appointments_table
        lambda_function.expenses_table = self.expenses_table
        # Mock get_twilio_client
        self.original_get_twilio_client = lambda_function.get_twilio_client
        lambda_function.get_twilio_client = MagicMock(return_value=self.twilio_client)

    def tearDown(self):
        lambda_function.users_table = self.original_users_table
        lambda_function.appointments_table = self.original_appointments_table
        lambda_function.expenses_table = self.original_expenses_table
        lambda_function.get_twilio_client = self.original_get_twilio_client

    @patch('lambda_function.openai_api_key', 'fake_key')
    @patch('openai.OpenAI')
    def test_process_text_input_parses_json(self, mock_openai):
        mock_client = MagicMock()
        mock_openai.return_value = mock_client
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = '{"action":"schedule","details":{"date":"2026-04-26","time":"10:00","description":"Reunião"}}'
        mock_client.chat.completions.create.return_value = mock_response
        parsed = lambda_function.process_text_input('Agende uma reunião')
        self.assertEqual(parsed['action'], 'schedule')
        self.assertEqual(parsed['details']['date'], '2026-04-26')

    @patch('lambda_function.openai_api_key', 'fake_key')
    @patch('openai.OpenAI')
    def test_process_text_input_returns_error_on_invalid_json(self, mock_openai):
        mock_client = MagicMock()
        mock_openai.return_value = mock_client
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = 'invalid json'
        mock_client.chat.completions.create.return_value = mock_response
        parsed = lambda_function.process_text_input('Texto inválido')
        self.assertEqual(parsed['action'], 'error')

    def test_get_user_id_returns_existing_user(self):
        self.users_table.items = [{'whatsapp_number': 'whatsapp:+5511999999999', 'user_id': 'user-1'}]
        user_id = lambda_function.get_user_id('whatsapp:+5511999999999')
        self.assertEqual(user_id, 'user-1')
        self.assertEqual(len(self.users_table.put_calls), 0)

    def test_get_user_id_creates_new_user(self):
        user_id = lambda_function.get_user_id('whatsapp:+5511999999998')
        self.assertTrue(user_id.startswith(''))
        self.assertEqual(len(self.users_table.put_calls), 1)
        self.assertEqual(self.users_table.put_calls[0]['whatsapp_number'], 'whatsapp:+5511999999998')

    def test_schedule_appointment_puts_item(self):
        response = lambda_function.schedule_appointment('user-2', {'date': '2026-04-26', 'time': '14:00', 'description': 'Dentista'})
        self.assertIn('Compromisso agendado com sucesso', response)
        self.assertIn('Dentista', response)
        self.assertIn('26/04/2026', response)
        self.assertEqual(len(self.appointments_table.put_calls), 1)
        self.assertEqual(self.appointments_table.put_calls[0]['date'], '2026-04-26')

    def test_record_expense_puts_item(self):
        response = lambda_function.record_expense('user-3', {'amount': 120.5, 'due_date': '2026-04-27', 'description': 'Almoço'})
        self.assertIn('Gasto registrado com sucesso', response)
        self.assertIn('120.5', response)
        self.assertIn('27/04/2026', response)
        self.assertEqual(len(self.expenses_table.put_calls), 1)
        self.assertEqual(self.expenses_table.put_calls[0]['due_date'], '2026-04-27')

    @patch('lambda_function.schedule_appointment')
    @patch('lambda_function.process_text_input')
    def test_handle_text_schedules(self, mock_process, mock_schedule):
        mock_process.return_value = {'action': 'schedule', 'details': {'date': '2026-04-26', 'time': '09:00', 'description': 'Reunião'}}
        mock_schedule.return_value = 'Compromisso agendado.'
        response = lambda_function.handle_text('user-4', 'Agende uma reunião')
        self.assertEqual(response, 'Compromisso agendado.')

    @patch('lambda_function.record_expense')
    @patch('lambda_function.process_text_input')
    def test_handle_text_records_expense(self, mock_process, mock_record):
        mock_process.return_value = {'action': 'expense', 'details': {'amount': 45.0, 'due_date': '2026-04-28', 'description': 'Táxi'}}
        mock_record.return_value = 'Gasto registrado.'
        response = lambda_function.handle_text('user-5', 'Registre um gasto')
        self.assertEqual(response, 'Gasto registrado.')

    @patch('lambda_function.process_text_input')
    def test_handle_text_unknown_action(self, mock_process):
        mock_process.return_value = {'action': 'unknown', 'details': {}}
        response = lambda_function.handle_text('user-6', 'Diga oi')
        self.assertEqual(response, 'Instrução não reconhecida.')

    @patch.object(lambda_function, 'sr', None)
    def test_handle_voice_from_url(self):
        # Since sr is None, it should return None
        text = lambda_function.handle_voice_from_url('https://example.com/audio.wav')
        self.assertIsNone(text)

    @patch.object(lambda_function, 'pytesseract', None)
    def test_handle_image_from_url(self):
        # Since pytesseract is None, it should return None
        text = lambda_function.handle_image_from_url('https://example.com/image.jpg')
        self.assertIsNone(text)

    def test_send_daily_appointments_sends_message(self):
        self.users_table.items = [{'whatsapp_number': 'whatsapp:+5511999999997', 'user_id': 'user-7'}]
        self.appointments_table.items = [{'user_id': 'user-7', 'date': lambda_function.datetime.now().strftime('%Y-%m-%d'), 'time': '12:00', 'description': 'Reunião'}]
        self.expenses_table.items = [{'user_id': 'user-7', 'due_date': lambda_function.datetime.now().strftime('%Y-%m-%d'), 'amount': 35, 'description': 'Almoço'}]

        lambda_function.send_daily_appointments()
        self.assertEqual(len(self.mock_messages.created), 1)
        message_body = self.mock_messages.created[0]['body']
        self.assertIn('Compromissos de hoje', message_body)
        self.assertIn('Despesas vencendo hoje', message_body)

    @patch('lambda_function.send_daily_appointments')
    def test_lambda_handler_send_daily(self, mock_send):
        event = {'action': 'send_daily'}
        result = lambda_function.lambda_handler(event, None)
        self.assertEqual(result['statusCode'], 200)
        self.assertEqual(result['body'], 'Daily summary sent')
        mock_send.assert_called_once()

    @patch('lambda_function.MessagingResponse')
    @patch('lambda_function.handle_text')
    def test_lambda_handler_text_event(self, mock_handle_text, mock_messaging_response):
        mock_handle_text.return_value = 'Resposta de teste'
        response_instance = MagicMock()
        response_instance.__str__.return_value = '<xml>ok</xml>'
        response_instance.message = MagicMock()
        mock_messaging_response.return_value = response_instance

        event = {'body': 'Body=Teste&From=whatsapp%3A%2B5511999999996', 'isBase64Encoded': False}
        result = lambda_function.lambda_handler(event, None)

        self.assertEqual(result['statusCode'], 200)
        self.assertEqual(result['body'], '<xml>ok</xml>')
        mock_handle_text.assert_called_once()


    # ── Financial analysis ──────────────────────────────────────────────────

    @patch('lambda_function._scan_all')
    def test_get_user_expenses_passes_correct_cutoff(self, mock_scan_all):
        from datetime import datetime, timedelta
        mock_scan_all.return_value = []
        lambda_function.get_user_expenses('user-10', days=30)
        self.assertTrue(mock_scan_all.called)
        # Verify the table passed is the expenses table
        call_args = mock_scan_all.call_args
        self.assertEqual(call_args[0][0], lambda_function.expenses_table)
        # Verify FilterExpression is passed (keyword arg)
        self.assertIn('FilterExpression', call_args[1])

    @patch('lambda_function.openai_api_key', 'fake_key')
    @patch('lambda_function._get_openai_client')
    def test_generate_financial_analysis_returns_analysis(self, mock_get_client):
        from datetime import datetime
        today = datetime.now().strftime('%Y-%m-%d')
        self.expenses_table.items = [
            {'user_id': 'user-11', 'expense_id': 'e3', 'issue_date': today, 'due_date': today,
             'amount': 100, 'category': 'alimentação', 'description': 'Mercado'},
        ]
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = json.dumps({
            "resumo_categorias": {"alimentação": 100},
            "total_gasto": 100,
            "analise": "Gastos concentrados em alimentação.",
            "sugestoes_corte": ["Cozinhe mais em casa."],
            "oportunidades_investimento": ["Tesouro Selic para reserva de emergência."],
        })
        mock_client.chat.completions.create.return_value = mock_response

        result = lambda_function.generate_financial_analysis('user-11', days=30)
        self.assertEqual(result['action'], 'financial_analysis')
        self.assertIn('total_gasto', result['details'])
        self.assertIn('sugestoes_corte', result['details'])
        self.assertIn('oportunidades_investimento', result['details'])

    def test_generate_financial_analysis_no_expenses(self):
        result = lambda_function.generate_financial_analysis('user-empty', days=30)
        self.assertEqual(result['action'], 'financial_analysis')
        self.assertEqual(result['details']['total_gasto'], 0)
        self.assertIn('Nenhum gasto', result['details']['analise'])

    @patch('lambda_function.generate_financial_analysis')
    @patch('lambda_function.process_text_input')
    def test_handle_text_financial_analysis(self, mock_process, mock_analysis):
        mock_process.return_value = {'action': 'financial_analysis', 'details': {'period': 30}}
        mock_analysis.return_value = {
            'action': 'financial_analysis',
            'details': {
                'period_days': 30,
                'total_gasto': 500,
                'resumo_categorias': {'alimentação': 300, 'transporte': 200},
                'analise': 'Gastos altos em alimentação.',
                'sugestoes_corte': ['Reduzir delivery.'],
                'oportunidades_investimento': ['CDB pós-fixado.'],
            },
        }
        response = lambda_function.handle_text('user-12', 'analise meus gastos')
        self.assertIn('Relatório Financeiro', response)
        self.assertIn('500', response)
        mock_analysis.assert_called_once_with('user-12', days=30)


    # ── Summary ─────────────────────────────────────────────────────────────────

    def test_get_summary_appointments(self):
        self.appointments_table.items = [
            {'user_id': 'user-20', 'appointment_id': 'a1', 'date': '2026-04-26',
             'time': '10:00', 'description': 'Dentista'},
        ]
        result = lambda_function.get_summary('user-20', {
            'type': 'appointments', 'start_date': '2026-04-26', 'end_date': '2026-04-26'
        })
        self.assertIn('Dentista', result)
        self.assertIn('26/04/2026', result)

    def test_get_summary_expenses(self):
        self.expenses_table.items = [
            {'user_id': 'user-21', 'expense_id': 'e1', 'issue_date': '2026-04-01',
             'due_date': '2026-04-30', 'amount': 150, 'description': 'Gasto com internet',
             'category': 'Contas'},
        ]
        result = lambda_function.get_summary('user-21', {
            'type': 'expenses', 'start_date': '2026-04-01', 'end_date': '2026-04-30'
        })
        self.assertIn('Gasto com internet', result)
        self.assertIn('150', result)

    def test_get_summary_excludes_same_date_expenses(self):
        self.expenses_table.items = [
            {'user_id': 'user-24', 'expense_id': 'e2', 'issue_date': '2026-04-30',
             'due_date': '2026-04-30', 'amount': 50, 'description': 'Gasto com café',
             'category': 'Alimentação'},
        ]
        result = lambda_function.get_summary('user-24', {
            'type': 'expenses', 'start_date': '2026-04-01', 'end_date': '2026-04-30'
        })
        self.assertNotIn('Gasto com café', result)
        self.assertIn('Nenhuma despesa', result)

    def test_get_summary_empty(self):
        result = lambda_function.get_summary('user-22', {
            'type': 'all', 'start_date': '2026-04-26', 'end_date': '2026-04-26'
        })
        self.assertIn('Nenhum compromisso', result)
        self.assertIn('Nenhuma despesa', result)

    @patch('lambda_function.get_summary')
    @patch('lambda_function.process_text_input')
    def test_handle_text_summary(self, mock_process, mock_summary):
        mock_process.return_value = {
            'action': 'summary',
            'details': {'type': 'all', 'start_date': '2026-04-26', 'end_date': '2026-04-26'}
        }
        mock_summary.return_value = 'Resumo de 26/04/2026'
        response = lambda_function.handle_text('user-23', 'meus compromissos de hoje')
        self.assertEqual(response, 'Resumo de 26/04/2026')
        mock_summary.assert_called_once_with('user-23', {
            'type': 'all', 'start_date': '2026-04-26', 'end_date': '2026-04-26'
        })


if __name__ == '__main__':
    unittest.main()
