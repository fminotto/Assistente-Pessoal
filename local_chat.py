import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

from dotenv import load_dotenv
load_dotenv()

from lambda_function import process_text_input

HOST = "127.0.0.1"
PORT = 8000

PAGE_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Assistente Pessoal - Chat de Teste</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 0; padding: 0; background: #f3f4f6; color: #111827; }
    .container { max-width: 720px; margin: 40px auto; padding: 20px; background: #ffffff; border-radius: 10px; box-shadow: 0 10px 30px rgba(0,0,0,0.08); }
    h1 { margin-top: 0; }
    textarea { width: 100%; min-height: 140px; padding: 12px; border: 1px solid #d1d5db; border-radius: 8px; resize: vertical; }
    button { margin-top: 12px; padding: 12px 20px; border: none; border-radius: 8px; background: #2563eb; color: white; cursor: pointer; font-size: 16px; }
    button:hover { background: #1d4ed8; }
    .output { margin-top: 20px; padding: 16px; background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 8px; }
    .output pre { white-space: pre-wrap; word-break: break-word; margin: 0; }
    .label { font-weight: 600; margin-bottom: 8px; display: block; }
  </style>
</head>
<body>
  <div class="container">
    <h1>Assistente Pessoal - Chat de Teste</h1>
    <p>Use esta interface para testar a interpretação de comandos sem integrar ao WhatsApp.</p>
    <label class="label" for="message">Mensagem do usuário</label>
    <textarea id="message" placeholder="Digite algo como: Agende uma reunião amanhã às 16:00"></textarea>
    <button id="sendBtn">Enviar</button>
    <div class="output" id="result" style="display:none;">
      <div><strong>Resposta:</strong></div>
      <pre id="responseText"></pre>
      <div style="margin-top:12px;"><strong>JSON parseado:</strong></div>
      <pre id="parsedJson"></pre>
    </div>
    <div id="status" style="margin-top:12px; color: #6b7280;"></div>
  </div>
  <script>
    document.getElementById('sendBtn').addEventListener('click', async () => {
      const message = document.getElementById('message').value.trim();
      if (!message) {
        document.getElementById('status').textContent = 'Digite uma mensagem antes de enviar.';
        return;
      }
      const statusEl = document.getElementById('status');
      statusEl.textContent = 'Enviando mensagem...';
      statusEl.style.color = '#2563eb';
      try {
        const response = await fetch('/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message })
        });
        if (!response.ok) {
          throw new Error(`Erro HTTP: ${response.status}`);
        }
        const data = await response.json();
        document.getElementById('responseText').textContent = data.response;
        document.getElementById('parsedJson').textContent = JSON.stringify(data.parsed, null, 2);
        document.getElementById('result').style.display = 'block';
        statusEl.textContent = 'Mensagem processada com sucesso!';
        statusEl.style.color = '#059669';
      } catch (error) {
        statusEl.textContent = `Erro ao processar: ${error.message}`;
        statusEl.style.color = '#dc2626';
        document.getElementById('result').style.display = 'none';
      }
    });
  </script>
</body>
</html>"""


def format_response(parsed):
    action = parsed.get('action', 'unknown')
    details = parsed.get('details', {})
    if action == 'schedule':
        return (
            f"Compromisso detectado:\n"
            f"- Descrição: {details.get('description', 'não informado')}\n"
            f"- Data: {details.get('date', 'não informado')}\n"
            f"- Horário: {details.get('time', 'não informado')}"
        )
    if action == 'expense':
        return (
            f"Despesa detectada:\n"
            f"- Descrição: {details.get('description', 'não informado')}\n"
            f"- Valor: R$ {details.get('amount', 'não informado')}\n"
            f"- Categoria: {details.get('category', 'não informado')}\n"
            f"- Data de lançamento: {details.get('issue_date', 'não informado')}\n"
            f"- Vencimento: {details.get('due_date', 'não informado')}"
        )
    if action == 'financial_analysis':
        if not details.get('total_gasto'):
            return details.get('analise', 'Nenhum dado disponível.')
        lines = [
            f"Relatório Financeiro — últimos {details.get('period_days', 30)} dias",
            f"Total gasto: R$ {float(details.get('total_gasto', 0)):.2f}",
        ]
        if details.get('resumo_categorias'):
            lines.append("\nPor categoria:")
            for cat, val in details['resumo_categorias'].items():
                lines.append(f"  • {cat}: R$ {float(val):.2f}")
        if details.get('analise'):
            lines.append(f"\nAnálise:\n{details['analise']}")
        if details.get('sugestoes_corte'):
            lines.append("\nSugestões de corte de gastos:")
            for s in details['sugestoes_corte']:
                lines.append(f"  • {s}")
        if details.get('oportunidades_investimento'):
            lines.append("\nOportunidades de investimento:")
            for o in details['oportunidades_investimento']:
                lines.append(f"  • {o}")
        return "\n".join(lines)
    if action == 'summary':
        return (
            "Resumo solicitado — disponível apenas com dados reais (WhatsApp + AWS).\n"
            f"Tipo: {details.get('type', 'all')} | "
            f"Período: {details.get('start_date', '?')} a {details.get('end_date', '?')}"
        )
    if action == 'error':
        return f"Erro: {details.get('message', 'Erro desconhecido')}"
    return 'Instrução não reconhecida ou não suportada pelo modo de teste.'


class ChatHandler(BaseHTTPRequestHandler):
    def _set_headers(self, status=200, content_type='text/html'):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.end_headers()

    def do_GET(self):
        parsed_path = urlparse(self.path)
        if parsed_path.path == '/':
            self._set_headers(200, 'text/html')
            self.wfile.write(PAGE_HTML.encode('utf-8'))
        else:
            self._set_headers(404, 'text/plain')
            self.wfile.write(b'Not found')

    def do_POST(self):
        parsed_path = urlparse(self.path)
        if parsed_path.path != '/chat':
            self._set_headers(404, 'text/plain')
            self.wfile.write(b'Not found')
            return

        try:
            length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(length).decode('utf-8')
            data = json.loads(body)
            message = data.get('message', '')

            print(f"Mensagem recebida: {message}")
            parsed = process_text_input(message)
            response_text = format_response(parsed)
            print(f"Resposta: {response_text}")
            print(f"Parsed: {parsed}")

            payload = {'parsed': parsed, 'response': response_text}
            self._set_headers(200, 'application/json')
            self.wfile.write(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
        except Exception as e:
            print(f"Erro no do_POST: {e}")
            error_payload = {'parsed': {'action': 'error', 'details': {'message': str(e)}}, 'response': f'Erro interno: {str(e)}'}
            self._set_headers(200, 'application/json')
            self.wfile.write(json.dumps(error_payload, ensure_ascii=False).encode('utf-8'))


def run_server():
    server = HTTPServer((HOST, PORT), ChatHandler)
    print(f"Servidor de teste rodando em http://{HOST}:{PORT}")
    print("Pressione Ctrl+C para parar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
        print('\nServidor parado.')


if __name__ == '__main__':
    run_server()
