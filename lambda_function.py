import base64
import json
from urllib.parse import parse_qs

import boto3

from app.ai import IntentParser, MediaProcessorFactory, OpenAIService
from app.config import Settings
from app.messaging import TwilioMessenger
from app.repositories import AppointmentRepository, ExpenseRepository, UserRepository
from app.services import (
    ActionRouter,
    AppointmentService,
    ExpenseService,
    FinancialService,
    MediaHandlerService,
    NotificationService,
    SummaryService,
)

# ---------------------------------------------------------------------------
# Wiring — construído uma vez por cold start (DIP: dependências injetadas)
# ---------------------------------------------------------------------------

_settings = Settings()
_openai = OpenAIService(_settings)
_messenger = TwilioMessenger(_settings)

_user_repo = UserRepository(_settings)
_appointment_repo = AppointmentRepository(_settings)
_expense_repo = ExpenseRepository(_settings)

_appointment_service = AppointmentService(_appointment_repo)
_expense_service = ExpenseService(_expense_repo)
_summary_service = SummaryService(_appointment_repo, _expense_repo)
_financial_service = FinancialService(_expense_repo, _openai)

_intent_parser = IntentParser(_openai)
_action_router = ActionRouter(
    _intent_parser,
    _appointment_service,
    _expense_service,
    _summary_service,
    _financial_service,
)

_processor_factory = MediaProcessorFactory(_openai, _settings)
_media_handler = MediaHandlerService(_processor_factory, _expense_service, _action_router, _messenger)
_notification = NotificationService(_user_repo, _appointment_service, _expense_service, _messenger)

_lambda_client = boto3.client('lambda')


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def lambda_handler(event, context):  # pyright: ignore[reportUnusedParameter]
    # Invocação assíncrona para processamento de mídia em background
    if event.get('_async_media'):
        print(f"[ASYNC] Processando mídia: type={event['media_type']} from={event['from_number']}")
        _media_handler.handle(
            event['user_id'],
            event['from_number'],
            event['media_url'],
            event['media_type'],
        )
        return {'statusCode': 200, 'body': 'OK'}

    if event.get('action') == 'send_daily':
        _notification.send_daily_summary()
        return {'statusCode': 200, 'body': 'Daily summary sent'}

    body = event.get('body', '')
    if event.get('isBase64Encoded'):
        body = base64.b64decode(body).decode('utf-8')

    data = parse_qs(body)
    from_number = data.get('From', [''])[0]
    user_id = _user_repo.get_or_create(from_number)

    if int(data.get('NumMedia', ['0'])[0]) > 0:
        media_url = data.get('MediaUrl0', [''])[0]
        media_type = data.get('MediaContentType0', [''])[0]

        # Dispara o processamento de mídia de forma assíncrona
        try:
            _lambda_client.invoke(
                FunctionName=context.invoked_function_arn,
                InvocationType='Event',
                Payload=json.dumps({
                    '_async_media': True,
                    'user_id': user_id,
                    'from_number': from_number,
                    'media_url': media_url,
                    'media_type': media_type,
                }).encode(),
            )
            print(f'[ASYNC] Invocação assíncrona disparada para {media_type}')
        except Exception as e:
            print(f'[ASYNC][ERRO] Falha ao disparar processamento assíncrono: {e}')

        # Retorna o ACK imediatamente via TwiML — chega antes do processamento
        ack = _processor_factory.get_ack_message(media_type)
        twiml = TwilioMessenger.twiml_text(ack) if ack else TwilioMessenger.twiml_empty()
        return {'statusCode': 200, 'headers': {'Content-Type': 'text/xml'}, 'body': twiml}

    incoming_msg = data.get('Body', [''])[0].strip()
    response_text = _action_router.route(user_id, incoming_msg)
    return {'statusCode': 200, 'headers': {'Content-Type': 'text/xml'}, 'body': TwilioMessenger.twiml_text(response_text)}
