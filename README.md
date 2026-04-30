# Assistente Pessoal

Este é um projeto de assistente pessoal baseado em IA que permite agendar compromissos e registrar gastos via WhatsApp. Aceita instruções via texto, voz ou imagem.

## Funcionalidades

- Receber instruções via WhatsApp (texto, voz, imagem)
- Agendar compromissos (armazenados no banco de dados)
- Registrar gastos com data de vencimento (armazenados no banco de dados)
- Enviar resumo diário de compromissos e despesas vencendo no dia via WhatsApp pela manhã (apenas para o usuário)

## Instalação

1. Instale o Terraform: https://www.terraform.io/downloads
2. Configure as variáveis em `terraform.tfvars` (substitua os placeholders)
3. Execute:
   - `terraform init`
   - `terraform plan`
   - `terraform apply`
4. Configure o webhook do Twilio para a URL da API Gateway (output `api_gateway_url/whatsapp`)

## Uso

Envie mensagens para o número do WhatsApp configurado no Twilio. O assistente processará automaticamente.

## Teste local sem WhatsApp

Você pode testar a aplicação com uma interface de chat local:

1. Defina a variável de ambiente `OPENAI_API_KEY` com sua chave.
2. Execute:
   - `python local_chat.py`
3. Abra o navegador em `http://127.0.0.1:8000`
4. Digite comandos como:
   - `Agende uma reunião amanhã às 10:00`
   - `Registre um gasto de 150 reais para sexta-feira`

Essa interface usa o mesmo parser de texto do Lambda e permite validar a interpretação do assistente sem precisar do WhatsApp ou do webhook do Twilio.

## Executar testes

Use o unittest para rodar os testes criados:

```bash
python -m unittest discover tests
```
