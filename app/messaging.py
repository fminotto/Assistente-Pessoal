from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse

from app.config import Settings


class TwilioMessenger:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client: Client | None = None

    def _get_client(self) -> Client | None:
        if self._client is None and self._settings.twilio_account_sid and self._settings.twilio_auth_token:
            self._client = Client(self._settings.twilio_account_sid, self._settings.twilio_auth_token)
        return self._client

    def send(self, to: str, body: str) -> None:
        client = self._get_client()
        if client:
            client.messages.create(body=body, from_=self._settings.twilio_phone_number, to=to)

    @staticmethod
    def twiml_empty() -> str:
        return str(MessagingResponse())

    @staticmethod
    def twiml_text(body: str) -> str:
        resp = MessagingResponse()
        resp.message(body)
        return str(resp)
