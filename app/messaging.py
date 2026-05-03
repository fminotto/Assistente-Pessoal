import time
import traceback

from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse

from app.config import Settings

_FINAL_STATUSES = {'delivered', 'read', 'sent', 'failed', 'undelivered'}
_MAX_RETRIES = 3
_STATUS_POLL_SECONDS = 15
_RETRY_DELAYS = [2, 4, 8]


class TwilioMessenger:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client: Client | None = None

    def _get_client(self) -> Client | None:
        if self._client is None:
            if self._settings.twilio_account_sid and self._settings.twilio_auth_token:
                self._client = Client(self._settings.twilio_account_sid, self._settings.twilio_auth_token)
            else:
                print('[TWILIO] Cliente não inicializado: credenciais ausentes.')
        return self._client

    def send(self, to: str, body: str) -> bool:
        """Envia mensagem com retry e verificação de status. Retorna True se confirmado."""
        client = self._get_client()
        if not client:
            print(f'[TWILIO] Mensagem não enviada para {to}: cliente indisponível.')
            print(f'[TWILIO] Conteúdo perdido: {body[:200]}')
            return False
        if not self._settings.twilio_phone_number:
            print('[TWILIO] Mensagem não enviada: TWILIO_PHONE_NUMBER não configurado.')
            print(f'[TWILIO] Conteúdo perdido: {body[:200]}')
            return False

        from_number = self._settings.twilio_phone_number

        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                msg = client.messages.create(body=body, from_=from_number, to=to)
                print(f'[TWILIO] Mensagem criada: from={from_number} to={to} sid={msg.sid} status={msg.status} (tentativa {attempt}/{_MAX_RETRIES})')

                status = self._poll_status(client, msg.sid)
                print(f'[TWILIO] Status final: sid={msg.sid} status={status}')

                if status in ('delivered', 'read', 'sent'):
                    return True

                if status in ('failed', 'undelivered'):
                    print(f'[TWILIO][AVISO] Entrega falhou (sid={msg.sid}). Tentativa {attempt}/{_MAX_RETRIES}.')
                    if attempt < _MAX_RETRIES:
                        time.sleep(_RETRY_DELAYS[attempt - 1])
                    continue

                # status 'queued' ou desconhecido — considera enviado
                return True

            except Exception as e:
                error_str = str(e)
                print(f'[TWILIO][ERRO] Tentativa {attempt}/{_MAX_RETRIES}: {type(e).__name__}: {e}')
                print(f'[TWILIO][ERRO] Traceback:\n{traceback.format_exc()}')
                if '429' in error_str or 'daily messages limit' in error_str:
                    print('[TWILIO][ERRO] Limite diário de mensagens atingido. Retries cancelados.')
                    break
                if attempt < _MAX_RETRIES:
                    time.sleep(_RETRY_DELAYS[attempt - 1])

        print(f'[TWILIO][ERRO] Todas as {_MAX_RETRIES} tentativas falharam para {to}.')
        print(f'[TWILIO][ERRO] Conteúdo não entregue: {body[:500]}')
        return False

    def _poll_status(self, client: Client, sid: str) -> str:
        deadline = time.time() + _STATUS_POLL_SECONDS
        while time.time() < deadline:
            try:
                status = client.messages(sid).fetch().status
                if status in _FINAL_STATUSES:
                    return status
            except Exception as e:
                print(f'[TWILIO] Erro ao consultar status {sid}: {e}')
            time.sleep(2)
        return 'unknown'

    @staticmethod
    def twiml_empty() -> str:
        return str(MessagingResponse())

    @staticmethod
    def twiml_text(body: str) -> str:
        resp = MessagingResponse()
        resp.message(body)
        return str(resp)
