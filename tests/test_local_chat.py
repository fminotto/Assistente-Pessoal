import unittest

import local_chat


class TestLocalChat(unittest.TestCase):
    def test_format_response_schedule(self):
        parsed = {
            'action': 'schedule',
            'details': {
                'description': 'Reunião com cliente',
                'date': '2026-04-26',
                'time': '15:00'
            }
        }
        response = local_chat.format_response(parsed)
        self.assertIn('Compromisso detectado', response)
        self.assertIn('Reunião com cliente', response)

    def test_format_response_expense(self):
        parsed = {
            'action': 'expense',
            'details': {
                'description': 'Café',
                'amount': 12.50,
                'due_date': '2026-04-27'
            }
        }
        response = local_chat.format_response(parsed)
        self.assertIn('Despesa detectada', response)
        self.assertIn('R$ 12.5', response)

    def test_format_response_unknown(self):
        parsed = {'action': 'unknown', 'details': {}}
        response = local_chat.format_response(parsed)
        self.assertEqual(response, 'Instrução não reconhecida ou não suportada pelo modo de teste.')

    def test_format_response_financial_analysis(self):
        parsed = {
            'action': 'financial_analysis',
            'details': {
                'period_days': 30,
                'total_gasto': 850.0,
                'resumo_categorias': {'alimentação': 500.0, 'transporte': 350.0},
                'analise': 'Gastos altos em alimentação.',
                'sugestoes_corte': ['Reduzir delivery.', 'Cozinhar em casa.'],
                'oportunidades_investimento': ['Tesouro Selic.'],
            },
        }
        response = local_chat.format_response(parsed)
        self.assertIn('Relatório Financeiro', response)
        self.assertIn('R$ 850.00', response)
        self.assertIn('alimentação', response)
        self.assertIn('Reduzir delivery', response)
        self.assertIn('Tesouro Selic', response)

    def test_format_response_financial_analysis_no_data(self):
        parsed = {
            'action': 'financial_analysis',
            'details': {
                'period_days': 30,
                'total_gasto': 0,
                'analise': 'Nenhum gasto registrado no período.',
            },
        }
        response = local_chat.format_response(parsed)
        self.assertIn('Nenhum gasto', response)


if __name__ == '__main__':
    unittest.main()
