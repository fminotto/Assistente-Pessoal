import os
from dotenv import load_dotenv
load_dotenv()

openai_api_key = os.getenv('OPENAI_API_KEY')
print(f"Chave carregada: {openai_api_key[:10]}...")  # Mostra só o início

if not openai_api_key:
    print("Chave não encontrada!")
    exit()

import openai
print(f"Versão OpenAI: {openai.__version__}")

try:
    client = openai.OpenAI(api_key=openai_api_key)
    response = client.chat.completions.create(
        model="gpt-3.5-turbo",
        messages=[{"role": "user", "content": "Olá"}]
    )
    print("Sucesso! Resposta:", response.choices[0].message.content)
except Exception as e:
    print(f"Erro: {e}")