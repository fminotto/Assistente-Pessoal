import os


class Settings:
    def __init__(self):
        self.environment: str = os.environ.get('ENVIRONMENT', 'dev')
        self.openai_api_key: str | None = os.environ.get('OPENAI_API_KEY')
        self.openai_model: str = os.environ.get('OPENAI_MODEL', 'gpt-4o-mini')
        self.twilio_account_sid: str | None = os.environ.get('TWILIO_ACCOUNT_SID')
        self.twilio_auth_token: str | None = os.environ.get('TWILIO_AUTH_TOKEN')
        self.twilio_phone_number: str | None = os.environ.get('TWILIO_PHONE_NUMBER')

    def table_name(self, base: str) -> str:
        return f"{base}-{self.environment}"
