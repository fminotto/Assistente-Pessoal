import base64
import json
import traceback
from abc import ABC, abstractmethod
from datetime import datetime
from io import BytesIO

import openai
import requests

from app.config import Settings
from app.formatters import strip_json_markdown, valid_date

try:
    import pypdf
except ImportError:
    pypdf = None

try:
    import speech_recognition as sr
except ImportError:
    sr = None

try:
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = r'/usr/bin/tesseract'
except ImportError:
    pytesseract = None


# ---------------------------------------------------------------------------
# OpenAI client (singleton por instância de Settings)
# ---------------------------------------------------------------------------

class OpenAIService:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client: openai.OpenAI | None = None

    def _get_client(self) -> openai.OpenAI:
        if self._client is None:
            self._client = openai.OpenAI(api_key=self._settings.openai_api_key)
        return self._client

    def chat(self, system_prompt: str, user_message: str) -> str:
        response = self._get_client().chat.completions.create(
            model=self._settings.openai_model,
            messages=[
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_message},
            ],
        )
        return response.choices[0].message.content

    def vision(self, prompt: str, image_b64: str, media_content_type: str) -> str:
        response = self._get_client().chat.completions.create(
            model=self._settings.openai_model,
            messages=[{
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': prompt},
                    {'type': 'image_url', 'image_url': {'url': f'data:{media_content_type};base64,{image_b64}'}},
                ],
            }],
            max_tokens=500,
        )
        return response.choices[0].message.content

    def chat_raw(self, system_prompt: str, user_message: str) -> str:
        response = self._get_client().chat.completions.create(
            model=self._settings.openai_model,
            messages=[
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_message},
            ],
        )
        return response.choices[0].message.content

    def transcribe(self, audio_bytes: BytesIO, language: str = 'pt') -> str:
        transcript = self._get_client().audio.transcriptions.create(
            model='whisper-1',
            file=audio_bytes,
            language=language,
        )
        return transcript.text


# ---------------------------------------------------------------------------
# Intent parser (SRP: só interpreta texto em intenção estruturada)
# ---------------------------------------------------------------------------

class IntentParser:
    def __init__(self, openai_service: OpenAIService):
        self._openai = openai_service

    def parse(self, text: str) -> dict:
        today = datetime.now().strftime('%Y-%m-%d')
        try:
            raw = self._openai.chat(self._build_prompt(today), text)
        except Exception as e:
            print(f'[INTENT][ERRO] {type(e).__name__}: {e}')
            return {'action': 'error', 'details': {'message': str(e)}}
        try:
            data = json.loads(strip_json_markdown(raw))
            if data.get('action') == 'expense':
                d = data.get('details', {})
                d['issue_date'] = valid_date(d.get('issue_date'), today)
                d['due_date'] = valid_date(d.get('due_date'), today)
                d['category'] = d.get('category', 'Geral').capitalize()
                data['details'] = d
            return data
        except Exception as e:
            return {'action': 'error', 'details': {'message': f'Erro ao parsear resposta: {e}'}}

    def _build_prompt(self, today: str) -> str:
        return '\n'.join([
            f'Hoje é {today}.',
            'Você é um assistente pessoal. Interprete a instrução do usuário e retorne APENAS JSON válido, sem markdown ou texto extra.',
            '',
            'Agendamento:',
            '{"action": "schedule", "details": {"date": "YYYY-MM-DD", "time": "HH:MM", "description": "texto"}}',
            '',
            'Gasto:',
            '{"action": "expense", "details": {"amount": <número>, "issue_date": "<YYYY-MM-DD>", "due_date": "<YYYY-MM-DD>", "category": "<categoria>", "description": "<texto>"}}',
            f'- issue_date: data em que o gasto foi feito. Se não informada, use {today}.',
            f'- due_date: data de vencimento. Se não informada, use {today}.',
            "- description: no formato 'Gasto com <item>' (ex: 'Gasto com internet', 'Gasto com supermercado').",
            '- category: uma de Alimentação, Transporte, Lazer, Contas, Saúde, Outros.',
            '- Datas DEVEM ser datas reais no formato YYYY-MM-DD. NUNCA retorne placeholders.',
            '',
            "Análise financeira (ex: 'analise meus gastos', 'relatório financeiro'):",
            '{"action": "financial_analysis", "details": {"period": 30}}',
            '- period em dias, padrão 30.',
            '',
            'Resumo de compromissos e/ou despesas:',
            '{"action": "summary", "details": {"type": "appointments|expenses|all", "start_date": "<YYYY-MM-DD>", "end_date": "<YYYY-MM-DD>", "expense_filter": "due|issued"}}',
            "- type: 'appointments' para compromissos, 'expenses' para despesas, 'all' para ambos.",
            f'- start_date / end_date: intervalo de datas. Para hoje use {today}/{today}.',
            "- expense_filter: use 'due' quando o usuario perguntar sobre despesas que VENCEM em um periodo (ex: 'despesas que vencem essa semana', 'contas a pagar'). Use 'issued' quando perguntar sobre despesas LANCADAS ou REGISTRADAS em um periodo (ex: 'despesas lancadas esse mes', 'tudo que gastei', 'todas as despesas'). Padrao: 'due'.",
            '- Datas DEVEM ser reais. NUNCA retorne placeholders.',
            '',
            "Ajuda / tutorial (ex: 'o que voce faz?', 'como funciona?', 'quais sao as funcionalidades?', 'me ajuda'):",
            '{"action": "help", "details": {}}',
            '',
            "Saudacao / cumprimento (ex: 'oi', 'ola', 'bom dia', 'tudo bem?', 'boa tarde', 'boa noite'):",
            '{"action": "greeting", "details": {}}',
            '',
            'Outros:',
            '{"action": "unknown", "details": {}}',
        ])


# ---------------------------------------------------------------------------
# Media processors (OCP: novos tipos de mídia = nova subclasse)
# ---------------------------------------------------------------------------

class MediaProcessor(ABC):
    """Baixa e processa um arquivo de mídia, retornando um dict padronizado."""

    _EXPENSE_PROMPT_TEMPLATE = (
        'Hoje é {today}. Analise {source} e extraia os dados da despesa.\n'
        'Retorne APENAS JSON válido:\n'
        '{{"amount": <número>, "issue_date": "<YYYY-MM-DD>", "due_date": "<YYYY-MM-DD>", '
        '"category": "<categoria>", "description": "<texto>"}}\n\n'
        '- amount: valor total em reais (número decimal, sem R$)\n'
        '- issue_date: data de emissão/compra. Se ausente, use {today}.\n'
        '- due_date: data de vencimento. Se ausente, use issue_date.\n'
        "- description: no formato 'Gasto com <item>'\n"
        '- category: uma de Alimentação, Transporte, Lazer, Contas, Saúde, Outros\n\n'
        'Se não identificar despesa: {{"error": "Não foi possível identificar dados de despesa."}}'
    )

    def __init__(self, openai_service: OpenAIService, settings: Settings):
        self._openai = openai_service
        self._settings = settings

    @abstractmethod
    def process(self, media_url: str, media_content_type: str) -> dict:
        """Retorna dict com dados da despesa, {'text': str} para áudio, ou {'error': str}."""

    def _download(self, url: str) -> bytes:
        auth = (self._settings.twilio_account_sid, self._settings.twilio_auth_token) \
            if self._settings.twilio_account_sid else None
        r = requests.get(url, auth=auth, timeout=30)
        r.raise_for_status()
        return r.content

    def _parse_expense_response(self, raw: str, label: str) -> dict:
        print(f'[{label}] Resposta bruta: {raw}')
        data = json.loads(strip_json_markdown(raw))
        print(f'[{label}] Dados extraídos: {data}')
        if 'error' in data:
            return {'result_type': 'error', 'error': data['error']}
        return {'result_type': 'expense', **data}


class ImageProcessor(MediaProcessor):
    def process(self, media_url: str, media_content_type: str) -> dict:
        today = datetime.now().strftime('%Y-%m-%d')
        prompt = self._EXPENSE_PROMPT_TEMPLATE.format(
            today=today,
            source='esta imagem de comprovante, nota fiscal, boleto ou recibo',
        )
        try:
            print(f'[IMAGEM] Baixando: url={media_url} content_type={media_content_type}')
            content = self._download(media_url)
            print(f'[IMAGEM] Download: {len(content)} bytes')
            image_b64 = base64.b64encode(content).decode('utf-8')
            print(f'[IMAGEM] Enviando para Vision: model={self._settings.openai_model}')
            raw = self._openai.vision(prompt, image_b64, media_content_type)
            return self._parse_expense_response(raw, 'IMAGEM')
        except Exception as e:
            print(f'[IMAGEM][ERRO] {type(e).__name__}: {e}\n{traceback.format_exc()}')
            return {'result_type': 'error', 'error': str(e)}


class AudioProcessor(MediaProcessor):
    _EXT_MAP = {
        'audio/ogg': 'ogg', 'audio/mpeg': 'mp3', 'audio/mp4': 'mp4',
        'audio/wav': 'wav', 'audio/webm': 'webm', 'audio/amr': 'amr',
    }

    def process(self, media_url: str, media_content_type: str) -> dict:
        """Retorna {'result_type': 'text', 'text': str} ou {'result_type': 'error', 'error': str}."""
        ext = self._EXT_MAP.get(media_content_type.split(';')[0].strip(), 'ogg')
        try:
            print(f'[AUDIO] Baixando: url={media_url} ext={ext}')
            content = self._download(media_url)
            print(f'[AUDIO] Download: {len(content)} bytes')
            audio_bytes = BytesIO(content)
            audio_bytes.name = f'audio.{ext}'
            text = self._openai.transcribe(audio_bytes)
            print(f'[AUDIO] Transcrição: "{text}"')
            return {'result_type': 'text', 'text': text}
        except Exception as e:
            print(f'[AUDIO][ERRO] {type(e).__name__}: {e}\n{traceback.format_exc()}')
            return {'result_type': 'error', 'error': str(e)}


class PDFProcessor(MediaProcessor):
    def process(self, media_url: str, media_content_type: str) -> dict:
        if pypdf is None:
            return {'error': 'Processamento de PDF não disponível neste ambiente.'}
        today = datetime.now().strftime('%Y-%m-%d')
        try:
            print(f'[PDF] Baixando: url={media_url}')
            content = self._download(media_url)
            print(f'[PDF] Download: {len(content)} bytes')
            reader = pypdf.PdfReader(BytesIO(content))
            full_text = '\n'.join(page.extract_text() or '' for page in reader.pages).strip()
            print(f'[PDF] Texto extraído: {len(full_text)} chars de {len(reader.pages)} página(s)')
            if not full_text:
                return {'result_type': 'error', 'error': 'Não foi possível extrair texto do PDF. Tente fotografar e enviar como imagem.'}
            prompt = (
                self._EXPENSE_PROMPT_TEMPLATE.format(
                    today=today,
                    source='o texto abaixo extraído de um comprovante, nota fiscal, boleto ou recibo em PDF',
                ) + f'\n\nTexto do PDF:\n{full_text[:4000]}'
            )
            raw = self._openai.chat('Você é um assistente que extrai dados de despesas.', prompt)
            return self._parse_expense_response(raw, 'PDF')
        except Exception as e:
            print(f'[PDF][ERRO] {type(e).__name__}: {e}\n{traceback.format_exc()}')
            return {'result_type': 'error', 'error': str(e)}


class MediaProcessorFactory:
    """OCP: para suportar novo tipo de mídia, apenas adicione um novo MediaProcessor e registre aqui."""

    _ACK_MESSAGES = {
        'audio': 'Recebi seu áudio! Deixa eu ouvir aqui e já te respondo...',
        'image': 'Recebi sua imagem! Deixa eu dar uma olhada e já extraio os dados pra você...',
        'pdf':   'Recebi seu PDF! Deixa eu analisar aqui e já te retorno...',
    }

    def __init__(self, openai_service: OpenAIService, settings: Settings):
        self._openai = openai_service
        self._settings = settings

    def get_processor(self, media_type: str) -> MediaProcessor | None:
        if 'audio' in media_type:
            return AudioProcessor(self._openai, self._settings)
        if 'image' in media_type:
            return ImageProcessor(self._openai, self._settings)
        if 'pdf' in media_type:
            return PDFProcessor(self._openai, self._settings)
        return None

    def get_ack_message(self, media_type: str) -> str | None:
        for key, msg in self._ACK_MESSAGES.items():
            if key in media_type:
                return msg
        return None
