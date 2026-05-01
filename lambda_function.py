import base64
import json
import os
import re
import uuid
from datetime import datetime, timedelta
from io import BytesIO
from urllib.parse import parse_qs

import boto3
import openai
import requests
from PIL import Image
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse

try:
    import speech_recognition as sr
except ImportError:
    sr = None
try:
    import pytesseract
except ImportError:
    pytesseract = None

openai_api_key = os.environ.get('OPENAI_API_KEY')
twilio_account_sid = os.environ.get('TWILIO_ACCOUNT_SID')
twilio_auth_token = os.environ.get('TWILIO_AUTH_TOKEN')
twilio_number = os.environ.get('TWILIO_PHONE_NUMBER')
OPENAI_MODEL = os.environ.get('OPENAI_MODEL', 'gpt-4o-mini')

_openai_client = None

def _get_openai_client():
    global _openai_client
    if _openai_client is None:
        _openai_client = openai.OpenAI(api_key=openai_api_key)
    return _openai_client

dynamodb = boto3.resource('dynamodb')
users_table = dynamodb.Table('users')
appointments_table = dynamodb.Table('appointments')
expenses_table = dynamodb.Table('expenses')

if pytesseract is not None:
    pytesseract.pytesseract.tesseract_cmd = r'/usr/bin/tesseract'


def get_twilio_client():
    if not twilio_account_sid or not twilio_auth_token:
        return None
    return Client(twilio_account_sid, twilio_auth_token)


_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _fmt_date(iso_date: str) -> str:
    """Converte YYYY-MM-DD para dd/MM/yyyy."""
    try:
        return datetime.strptime(iso_date, '%Y-%m-%d').strftime('%d/%m/%Y')
    except (ValueError, TypeError):
        return iso_date


def _valid_date(value: str | None, fallback: str) -> str:
    """Return value if it is a real YYYY-MM-DD date, otherwise fallback."""
    if value and _DATE_RE.match(value):
        try:
            datetime.strptime(value, '%Y-%m-%d')
            return value
        except ValueError:
            pass
    return fallback


def _build_intent_prompt(today: str) -> str:
    return "\n".join([
        f"Hoje é {today}.",
        "Você é um assistente pessoal. Interprete a instrução do usuário e retorne APENAS JSON válido, sem markdown ou texto extra.",
        "",
        "Agendamento:",
        '{"action": "schedule", "details": {"date": "YYYY-MM-DD", "time": "HH:MM", "description": "texto"}}',
        "",
        "Gasto:",
        '{"action": "expense", "details": {"amount": <número>, "issue_date": "<YYYY-MM-DD>", "due_date": "<YYYY-MM-DD>", "category": "<categoria>", "description": "<texto>"}}',
        f"- issue_date: data em que o gasto foi feito. Se não informada, use {today}.",
        f"- due_date: data de vencimento. Se não informada, use {today}.",
        "- description: descrição do gasto no formato 'Gasto com <item>' (ex: 'Gasto com internet', 'Gasto com gasolina', 'Gasto com supermercado').",
        "- category: uma de Alimentação, Transporte, Lazer, Contas, Saúde, Outros.",
        "- Datas DEVEM ser datas reais no formato YYYY-MM-DD (ex: 2026-04-26). NUNCA retorne placeholders ou strings vazias.",
        "",
        "Análise financeira (ex: 'analise meus gastos', 'relatório financeiro'):",
        '{"action": "financial_analysis", "details": {"period": 30}}',
        "- period em dias, padrão 30.",
        "",
        "Resumo de compromissos e/ou despesas (ex: 'meus compromissos de amanhã', 'despesas que vencem essa semana', 'resumo de hoje'):",
        '{"action": "summary", "details": {"type": "appointments|expenses|all", "start_date": "<YYYY-MM-DD>", "end_date": "<YYYY-MM-DD>"}}',
        "- type: 'appointments' para compromissos, 'expenses' para despesas, 'all' para ambos.",
        f"- start_date / end_date: intervalo de datas. Para 'hoje' use {today}/{today}. Para 'amanhã' use o dia seguinte. Para 'essa semana' use segunda a domingo. Para 'esse mês' use o mês inteiro.",
        "- Datas DEVEM ser reais no formato YYYY-MM-DD. NUNCA retorne placeholders.",
        "",
        "Outros:",
        '{"action": "unknown", "details": {}}',
    ])


def process_text_input(text):
    if not openai_api_key:
        return {"action": "error", "details": {"message": "API key não configurada"}}
    print(f"Processando entrada: {text}")
    today = datetime.now().strftime('%Y-%m-%d')
    try:
        response = _get_openai_client().chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {"role": "system", "content": _build_intent_prompt(today)},
                {"role": "user", "content": text},
            ],
        )
        result = response.choices[0].message.content
        print(f"Resposta do OpenAI: {result}")
    except Exception as e:
        print(f"Erro no OpenAI: {e}")
        return {"action": "error", "details": {"message": str(e)}}
    try:
        clean = result.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(clean)
        if data.get('action') == 'expense':
            details = data.get('details', {})
            details['issue_date'] = _valid_date(details.get('issue_date'), today)
            details['due_date'] = _valid_date(details.get('due_date'), today)
            details['category'] = details.get('category', 'Geral').capitalize()
            data['details'] = details
        print(f"Resultado processado: {data}")
        return data
    except Exception as e:
        print(f"Erro ao parsear JSON: {e}")
        return {"action": "error", "details": {"message": f"Erro ao parsear resposta: {str(e)}"}}


def get_user_id(whatsapp_number):
    response = users_table.get_item(Key={'whatsapp_number': whatsapp_number})
    if 'Item' in response:
        return response['Item']['user_id']
    user_id = str(uuid.uuid4())
    users_table.put_item(Item={'whatsapp_number': whatsapp_number, 'user_id': user_id})
    return user_id


def schedule_appointment(user_id, details):
    appointments_table.put_item(Item={
        'user_id': user_id,
        'appointment_id': str(uuid.uuid4()),
        'date': details['date'],
        'time': details['time'],
        'description': details['description'],
    })
    return (
        "Compromisso agendado com sucesso!\n"
        f"- Descrição: {details['description']}\n"
        f"- Data: {_fmt_date(details['date'])}\n"
        f"- Horário: {details['time']}"
    )


def record_expense(user_id, details):
    issue_date = details.get('issue_date', datetime.now().strftime('%Y-%m-%d'))
    due_date = details['due_date']
    amount = details['amount']
    category = details.get('category', 'Geral')
    description = details['description']

    expenses_table.put_item(Item={
        'user_id': user_id,
        'expense_id': str(uuid.uuid4()),
        'issue_date': issue_date,
        'due_date': due_date,
        'amount': amount,
        'category': category,
        'description': description,
    })
    return (
        "Gasto registrado com sucesso!\n"
        f"- Descrição: {description}\n"
        f"- Valor: R$ {amount}\n"
        f"- Categoria: {category}\n"
        f"- Data de lançamento: {_fmt_date(issue_date)}\n"
        f"- Vencimento: {_fmt_date(due_date)}"
    )


def _scan_all(table, **kwargs):
    """Fetch all items from a DynamoDB scan, handling pagination."""
    response = table.scan(**kwargs)
    items = response['Items']
    while 'LastEvaluatedKey' in response:
        response = table.scan(ExclusiveStartKey=response['LastEvaluatedKey'], **kwargs)
        items.extend(response['Items'])
    return items


def get_user_expenses(user_id, days=30):
    """Return expenses for user_id recorded in the last `days` days."""
    Attr = boto3.dynamodb.conditions.Attr
    cutoff = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
    return _scan_all(
        expenses_table,
        FilterExpression=Attr('user_id').eq(user_id) & Attr('issue_date').gte(cutoff),
    )


def generate_financial_analysis(user_id, days=30):
    """Fetch expenses and ask OpenAI to produce a financial analysis."""
    expenses = get_user_expenses(user_id, days=days)
    if not expenses:
        return {
            "action": "financial_analysis",
            "details": {
                "period_days": days,
                "total_gasto": 0,
                "resumo_categorias": {},
                "analise": "Nenhum gasto registrado no período.",
                "sugestoes_corte": [],
                "oportunidades_investimento": [],
            },
        }

    expense_list = [
        {
            "data": e.get('issue_date', ''),
            "vencimento": e.get('due_date', ''),
            "valor": float(e.get('amount', 0)),
            "categoria": e.get('category', 'Geral'),
            "descricao": e.get('description', ''),
        }
        for e in expenses
    ]
    total = sum(e['valor'] for e in expense_list)

    prompt = (
        f"Analise os gastos do usuário nos últimos {days} dias e retorne APENAS JSON válido com a estrutura:\n"
        "{\n"
        "  \"resumo_categorias\": {\"<categoria>\": <total_R$>},\n"
        "  \"total_gasto\": <número>,\n"
        "  \"analise\": \"<parágrafo com análise do perfil de gastos>\",\n"
        "  \"sugestoes_corte\": [\"<sugestão 1>\", \"<sugestão 2>\", ...],\n"
        "  \"oportunidades_investimento\": [\"<oportunidade 1>\", \"<oportunidade 2>\", ...]\n"
        "}\n\n"
        f"Total geral: R$ {total:.2f}\n"
        f"Gastos: {json.dumps(expense_list, ensure_ascii=False)}"
    )

    try:
        response = _get_openai_client().chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Você é um assessor financeiro pessoal experiente. Analise os gastos fornecidos e produza "
                        "conselhos práticos, realistas e personalizados. Sugestões de investimento devem considerar "
                        "o perfil de gastos e ser adequadas ao mercado brasileiro (Tesouro Direto, CDB, fundos, etc.). "
                        "Retorne apenas JSON válido, sem markdown ou texto extra."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        )
        raw = response.choices[0].message.content
        clean = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        details = json.loads(clean)
        details['period_days'] = days
        return {"action": "financial_analysis", "details": details}
    except Exception as e:
        print(f"Erro na análise financeira: {e}")
        return {"action": "error", "details": {"message": str(e)}}


def get_summary(user_id, details):
    """Busca compromissos e/ou despesas no intervalo de datas informado."""
    Attr = boto3.dynamodb.conditions.Attr
    summary_type = details.get('type', 'all')
    start = details.get('start_date', datetime.now().strftime('%Y-%m-%d'))
    end = details.get('end_date', start)

    appointments, expenses = [], []

    if summary_type in ('appointments', 'all'):
        appointments = _scan_all(
            appointments_table,
            FilterExpression=(
                Attr('user_id').eq(user_id)
                & Attr('date').between(start, end)
            ),
        )
        appointments.sort(key=lambda a: (a['date'], a['time']))

    if summary_type in ('expenses', 'all'):
        today = datetime.now().strftime('%Y-%m-%d')
        expense_start = max(start, today)
        expenses = [
            e for e in _scan_all(
                expenses_table,
                FilterExpression=(
                    Attr('user_id').eq(user_id)
                    & Attr('due_date').between(expense_start, end)
                ),
            )
            if e.get('due_date') != e.get('issue_date')
        ]
        expenses.sort(key=lambda e: e['due_date'])

    return _format_summary_text(appointments, expenses, start, end)


def _format_summary_text(appointments, expenses, start, end):
    period = (
        f"Resumo de {_fmt_date(start)}"
        if start == end
        else f"Resumo de {_fmt_date(start)} a {_fmt_date(end)}"
    )
    lines = [period]

    if appointments is not None:
        lines.append("")
        if appointments:
            lines.append("Compromissos:")
            for a in appointments:
                lines.append(f"  • {_fmt_date(a['date'])} às {a['time']} — {a['description']}")
        else:
            lines.append("Nenhum compromisso no período.")

    if expenses is not None:
        lines.append("")
        if expenses:
            lines.append("Despesas a vencer:")
            for e in expenses:
                lines.append(f"  • {_fmt_date(e['due_date'])} — {e['description']} (R$ {e['amount']})")
        else:
            lines.append("Nenhuma despesa a vencer no período.")

    return "\n".join(lines)


def handle_text(user_id, text):
    parsed = process_text_input(text)
    action = parsed['action']
    if action == 'schedule':
        return schedule_appointment(user_id, parsed['details'])
    if action == 'expense':
        return record_expense(user_id, parsed['details'])
    if action == 'summary':
        return get_summary(user_id, parsed['details'])
    if action == 'financial_analysis':
        days = parsed['details'].get('period', 30)
        result = generate_financial_analysis(user_id, days=days)
        return _format_financial_analysis_text(result['details'])
    return "Instrução não reconhecida."


def _format_financial_analysis_text(details):
    """Format the financial analysis dict into a WhatsApp-friendly message."""
    if not details.get('total_gasto'):
        return details.get('analise', 'Nenhum dado disponível.')

    lines = [
        f"*Relatório Financeiro — últimos {details.get('period_days', 30)} dias*\n",
        f"Total gasto: R$ {details['total_gasto']:.2f}\n",
    ]

    if details.get('resumo_categorias'):
        lines.append("*Por categoria:*")
        for cat, val in details['resumo_categorias'].items():
            lines.append(f"  • {cat}: R$ {float(val):.2f}")
        lines.append("")

    if details.get('analise'):
        lines += [f"*Análise:*\n{details['analise']}\n"]

    if details.get('sugestoes_corte'):
        lines.append("*Sugestões de corte de gastos:*")
        for s in details['sugestoes_corte']:
            lines.append(f"  • {s}")
        lines.append("")

    if details.get('oportunidades_investimento'):
        lines.append("*Oportunidades de investimento:*")
        for o in details['oportunidades_investimento']:
            lines.append(f"  • {o}")

    return "\n".join(lines)


def handle_voice_from_url(media_url):
    if sr is None:
        return None
    auth = (twilio_account_sid, twilio_auth_token) if twilio_account_sid else None
    response = requests.get(media_url, auth=auth, timeout=30)
    with open('/tmp/temp_audio.wav', 'wb') as f:
        f.write(response.content)
    recognizer = sr.Recognizer()
    with sr.AudioFile('/tmp/temp_audio.wav') as source:
        audio = recognizer.record(source)
    try:
        return recognizer.recognize_google(audio, language='pt-BR')
    except sr.UnknownValueError:
        return None


def transcribe_audio_from_url(media_url, media_content_type='audio/ogg'):
    """Download audio from Twilio and transcribe using OpenAI Whisper."""
    ext_map = {
        'audio/ogg': 'ogg',
        'audio/mpeg': 'mp3',
        'audio/mp4': 'mp4',
        'audio/wav': 'wav',
        'audio/webm': 'webm',
        'audio/amr': 'amr',
    }
    ext = ext_map.get(media_content_type.split(';')[0].strip(), 'ogg')
    try:
        auth = (twilio_account_sid, twilio_auth_token) if twilio_account_sid else None
        r = requests.get(media_url, auth=auth, timeout=30)
        r.raise_for_status()
        audio_bytes = BytesIO(r.content)
        audio_bytes.name = f"audio.{ext}"
        transcript = _get_openai_client().audio.transcriptions.create(
            model="whisper-1",
            file=audio_bytes,
            language="pt",
        )
        print(f"Transcrição do áudio: {transcript.text}")
        return transcript.text
    except Exception as e:
        print(f"Erro ao transcrever áudio: {e}")
        return None


def handle_image_from_url(media_url):
    if pytesseract is None:
        return None
    auth = (twilio_account_sid, twilio_auth_token) if twilio_account_sid else None
    response = requests.get(media_url, auth=auth, timeout=30)
    image = Image.open(BytesIO(response.content))
    return pytesseract.image_to_string(image, lang='por')


def analyze_image_for_expense(media_url, media_content_type):
    """Download image from Twilio and use OpenAI vision to extract expense data."""
    today = datetime.now().strftime('%Y-%m-%d')
    prompt = (
        f"Hoje é {today}. Analise esta imagem de comprovante, nota fiscal, boleto ou recibo e extraia os dados da despesa.\n"
        "Retorne APENAS JSON válido com a estrutura:\n"
        '{"amount": <número>, "issue_date": "<YYYY-MM-DD>", "due_date": "<YYYY-MM-DD>", "category": "<categoria>", "description": "<texto>"}\n\n'
        "- amount: valor total em reais (número decimal, sem R$)\n"
        f"- issue_date: data de emissão/compra no formato YYYY-MM-DD. Se ausente, use {today}.\n"
        "- due_date: data de vencimento no formato YYYY-MM-DD. Se ausente, use issue_date.\n"
        "- description: no formato 'Gasto com <item>' (ex: 'Gasto com supermercado', 'Gasto com restaurante', 'Gasto com farmácia')\n"
        "- category: uma de Alimentação, Transporte, Lazer, Contas, Saúde, Outros\n\n"
        'Se não for possível identificar uma despesa, retorne: {"error": "Não foi possível identificar dados de despesa na imagem."}'
    )
    try:
        auth = (twilio_account_sid, twilio_auth_token) if twilio_account_sid else None
        r = requests.get(media_url, auth=auth, timeout=30)
        r.raise_for_status()
        image_b64 = base64.b64encode(r.content).decode('utf-8')
        response = _get_openai_client().chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{media_content_type};base64,{image_b64}"},
                        },
                    ],
                }
            ],
            max_tokens=500,
        )
        raw = response.choices[0].message.content
        clean = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(clean)
        print(f"Dados extraídos da imagem: {data}")
        return data
    except Exception as e:
        print(f"Erro ao analisar imagem com visão: {e}")
        return {"error": str(e)}


def send_daily_appointments():
    twilio_client = get_twilio_client()
    if twilio_client is None:
        return
    today = datetime.now().strftime('%Y-%m-%d')
    Attr = boto3.dynamodb.conditions.Attr

    users = _scan_all(users_table)
    for user in users:
        user_id = user['user_id']
        whatsapp_number = user['whatsapp_number']

        appointments = _scan_all(
            appointments_table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('date').eq(today),
        )
        expenses = _scan_all(
            expenses_table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('due_date').eq(today),
        )

        if appointments:
            summary = "Compromissos de hoje:\n" + "\n".join(
                f"- {a['description']} às {a['time']}" for a in appointments
            ) + "\n\n"
        else:
            summary = "Nenhum compromisso agendado para hoje.\n\n"

        if expenses:
            summary += "Despesas vencendo hoje:\n" + "\n".join(
                f"- R$ {e['amount']} - {e['description']}" for e in expenses
            )
        else:
            summary += "Nenhuma despesa vencendo hoje."

        twilio_client.messages.create(body=summary, from_=twilio_number, to=whatsapp_number)


def lambda_handler(event, context):  # pyright: ignore[reportUnusedParameter]
    if event.get('action') == 'send_daily':
        send_daily_appointments()
        return {'statusCode': 200, 'body': 'Daily summary sent'}

    body = event.get('body', '')
    if event.get('isBase64Encoded'):
        body = base64.b64decode(body).decode('utf-8')

    data = parse_qs(body)
    incoming_msg = data.get('Body', [''])[0].strip()
    from_number = data.get('From', [''])[0]
    user_id = get_user_id(from_number)

    resp = MessagingResponse()
    num_media = int(data.get('NumMedia', ['0'])[0])

    if num_media > 0:
        media_url = data.get('MediaUrl0', [''])[0]
        media_type = data.get('MediaContentType0', [''])[0]
        try:
            if 'audio' in media_type:
                twilio_client = get_twilio_client()
                if twilio_client:
                    twilio_client.messages.create(
                        body="Recebi seu áudio! Estou processando sua mensagem, aguarde um momento...",
                        from_=twilio_number,
                        to=from_number,
                    )
                text = transcribe_audio_from_url(media_url, media_type)
                response_text = handle_text(user_id, text) if text else "Não foi possível entender o áudio."
            elif 'image' in media_type:
                twilio_client = get_twilio_client()
                if twilio_client:
                    twilio_client.messages.create(
                        body="Recebi sua imagem! Estou identificando os dados da despesa, aguarde um momento...",
                        from_=twilio_number,
                        to=from_number,
                    )
                expense_data = analyze_image_for_expense(media_url, media_type)
                if 'error' in expense_data:
                    response_text = expense_data['error']
                else:
                    today_str = datetime.now().strftime('%Y-%m-%d')
                    expense_data['issue_date'] = _valid_date(expense_data.get('issue_date'), today_str)
                    expense_data['due_date'] = _valid_date(expense_data.get('due_date'), expense_data['issue_date'])
                    expense_data['category'] = expense_data.get('category', 'Outros').capitalize()
                    response_text = record_expense(user_id, expense_data)
            else:
                response_text = "Tipo de mídia não suportado."
        except Exception as e:
            print(f"Erro ao processar mídia: {e}")
            response_text = "Ocorreu um erro ao processar sua mensagem. Por favor, tente novamente."
    else:
        response_text = handle_text(user_id, incoming_msg)

    resp.message(response_text)
    return {
        'statusCode': 200,
        'headers': {'Content-Type': 'text/xml'},
        'body': str(resp),
    }
