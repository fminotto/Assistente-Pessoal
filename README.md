# Assistente Pessoal — Documentação Executiva

Assistente pessoal baseado em inteligência artificial acessível via WhatsApp, capaz de registrar despesas, agendar compromissos, gerar resumos e análises financeiras. O usuário interage por texto, áudio ou foto — sem instalar nenhum aplicativo adicional.

---

## Sumário

- [Visão Geral](#visão-geral)
- [Canais de Entrada](#canais-de-entrada)
- [Capacidades](#capacidades)
- [Notificação Diária Automática](#notificação-diária-automática)
- [Arquitetura e Infraestrutura](#arquitetura-e-infraestrutura)
- [Modelo de Dados](#modelo-de-dados)
- [APIs e Serviços Externos](#apis-e-serviços-externos)
- [Instalação e Implantação](#instalação-e-implantação)
- [Testes Locais](#testes-locais)
- [Exemplos de Uso](#exemplos-de-uso)

---

## Visão Geral

O assistente funciona como um número de WhatsApp inteligente. O usuário envia uma mensagem — seja um texto digitado, um áudio gravado ou a foto de uma nota fiscal — e o sistema interpreta a intenção, executa a ação correspondente e responde com uma confirmação formatada.

Toda a lógica roda na nuvem AWS (Lambda + DynamoDB), sem servidores para gerenciar. O custo é estritamente proporcional ao uso.

---

## Canais de Entrada

### Texto
O usuário digita livremente em linguagem natural. Não há comandos fixos: o modelo de linguagem interpreta a intenção e extrai os dados necessários.

Exemplos válidos:
- `"Anota aí, gastei 89 reais no mercado hoje"`
- `"Agenda uma reunião na sexta às 14h com o cliente"`
- `"Quais são minhas despesas que vencem essa semana?"`
- `"Me faz um relatório dos últimos 30 dias"`

### Áudio
O usuário envia uma mensagem de voz pelo WhatsApp. O sistema:
1. Envia uma confirmação imediata de recebimento
2. Baixa o arquivo de áudio diretamente do Twilio
3. Transcreve o conteúdo usando **OpenAI Whisper** (modelo `whisper-1`, português)
4. Processa o texto transcrito exatamente como faria com texto digitado

Formatos suportados: OGG, MP3, MP4, WAV, WebM, AMR.

### Imagem
O usuário fotografa uma nota fiscal, comprovante de pagamento ou boleto e envia pelo WhatsApp. O sistema:
1. Envia uma confirmação imediata de recebimento
2. Baixa a imagem diretamente do Twilio
3. Codifica a imagem em base64 e envia para a **API de visão do GPT-4o-mini**
4. O modelo extrai automaticamente: valor, data de emissão, data de vencimento, categoria e descrição
5. Registra a despesa no banco de dados
6. Confirma o registro com os dados identificados

Funciona com notas fiscais eletrônicas, cupons fiscais, boletos bancários, comprovantes de pagamento e recibos em geral.

---

## Capacidades

### 1. Registro de Despesas

Registra um gasto com os seguintes atributos:

| Campo | Descrição |
|---|---|
| `description` | Descrição no formato "Gasto com [item]" |
| `amount` | Valor em reais |
| `category` | Alimentação, Transporte, Lazer, Contas, Saúde ou Outros |
| `issue_date` | Data em que o gasto ocorreu (padrão: hoje) |
| `due_date` | Data de vencimento (padrão: hoje se não informado) |

Se a data não for informada explicitamente, o sistema usa a data atual. O modelo de linguagem interpreta referências relativas como "semana que vem" ou "dia 15".

**Confirmação enviada ao usuário:**
```
Gasto registrado com sucesso!
- Descrição: Gasto com supermercado
- Valor: R$ 312.50
- Categoria: Alimentação
- Data de lançamento: 01/05/2026
- Vencimento: 01/05/2026
```

### 2. Agendamento de Compromissos

Registra um compromisso com data, horário e descrição. O sistema interpreta referências temporais relativas ("amanhã", "próxima segunda", "daqui a três dias").

**Confirmação enviada ao usuário:**
```
Compromisso agendado com sucesso!
- Descrição: Reunião com cliente
- Data: 05/05/2026
- Horário: 14:00
```

### 3. Resumo de Compromissos e Despesas

Consulta e lista compromissos agendados e/ou despesas a vencer em um intervalo de datas. O usuário pode perguntar sobre:

- Um dia específico: `"resumo de hoje"`, `"compromissos de amanhã"`
- Uma semana: `"despesas que vencem essa semana"`
- Um mês: `"meus compromissos desse mês"`
- Qualquer intervalo: `"tudo de segunda a sexta"`

O resumo pode filtrar apenas compromissos, apenas despesas ou ambos.

**Exemplo de resposta:**
```
Resumo de 01/05/2026 a 07/05/2026

Compromissos:
  • 02/05/2026 às 09:00 — Consulta médica
  • 05/05/2026 às 14:00 — Reunião com cliente

Despesas a vencer:
  • 05/05/2026 — Gasto com internet (R$ 120)
  • 07/05/2026 — Gasto com aluguel (R$ 1800)
```

### 4. Análise Financeira

Gera um relatório completo dos gastos do período solicitado (padrão: últimos 30 dias). O relatório inclui:

- **Total gasto** no período
- **Breakdown por categoria** (Alimentação, Transporte, etc.)
- **Análise textual** do perfil de consumo
- **Sugestões de corte de gastos** personalizadas com base nos dados reais
- **Oportunidades de investimento** adequadas ao mercado brasileiro (Tesouro Direto, CDB, fundos de renda fixa, etc.)

**Exemplo de resposta:**
```
*Relatório Financeiro — últimos 30 dias*

Total gasto: R$ 4.230,00

*Por categoria:*
  • Alimentação: R$ 1.850,00
  • Contas: R$ 1.200,00
  • Transporte: R$ 680,00
  • Saúde: R$ 500,00

*Análise:*
Seus gastos estão concentrados em alimentação (44%), acima
da média recomendada de 30%. O item transporte também merece
atenção considerando sua renda estimada...

*Sugestões de corte de gastos:*
  • Considere cozinhar mais em casa para reduzir gastos com restaurantes
  • Avalie planos de internet e telefonia — há opções mais baratas no mercado

*Oportunidades de investimento:*
  • Tesouro Selic: liquidez diária, ideal para reserva de emergência
  • CDB com liquidez diária: rendimento acima da poupança com segurança do FGC
```

---

## Notificação Diária Automática

Todo dia às **8h00 horário de Brasília**, o sistema envia automaticamente para cada usuário cadastrado uma mensagem com:

- Lista de compromissos agendados para o dia
- Lista de despesas com vencimento no dia

A notificação é disparada por um agendamento no **Amazon CloudWatch** (cron) e não requer nenhuma ação do usuário.

**Exemplo de notificação:**
```
Compromissos de hoje:
- Consulta médica às 09:00
- Reunião com cliente às 14:00

Despesas vencendo hoje:
- R$ 120.00 - Gasto com internet
- R$ 1800.00 - Gasto com aluguel
```

---

## Arquitetura e Infraestrutura

```
WhatsApp (usuário)
       │
       ▼
  Twilio API  ──────── webhook POST ────────▶  API Gateway (AWS)
                                                      │
                                                      ▼
                                              Lambda Function
                                            (lambda_function.py)
                                                      │
                              ┌───────────────────────┼───────────────────────┐
                              ▼                       ▼                       ▼
                         OpenAI API             DynamoDB                Twilio API
                    (GPT-4o-mini + Whisper)   (3 tabelas)          (envio de mensagens
                    - Interpretação de texto                         proativas e TwiML)
                    - Visão computacional
                    - Transcrição de áudio
                    - Análise financeira

CloudWatch Events (cron 0 11 * * ? *)
       │
       └──── invoca Lambda ──────▶ lê todos os usuários ──▶ envia resumo diário via Twilio
```

### Componentes AWS

| Componente | Recurso | Finalidade |
|---|---|---|
| **Compute** | AWS Lambda (`assistente-pessoal`) | Processamento de todas as mensagens |
| **API** | API Gateway (`assistente-api`) | Endpoint HTTPS para webhook do Twilio |
| **Banco de dados** | DynamoDB (`users`, `appointments`, `expenses`) | Persistência de dados |
| **Agendamento** | CloudWatch Events (`daily-summary-rule`) | Disparo do resumo diário às 11h UTC |
| **Permissões** | IAM Role (`assistente_lambda_role`) | Acesso do Lambda ao DynamoDB e CloudWatch Logs |

### Especificações do Lambda

| Parâmetro | Valor |
|---|---|
| Runtime | Python 3.11 |
| Timeout | 60 segundos |
| Handler | `lambda_function.lambda_handler` |
| Trigger | API Gateway (POST /whatsapp) + CloudWatch Events |

### Infraestrutura como Código

Toda a infraestrutura é declarada em [main.tf](main.tf) e gerenciada via **Terraform**. O processo de build empacota automaticamente as dependências Python para o ambiente Linux x86_64 do Lambda antes de fazer o deploy.

---

## Modelo de Dados

### Tabela `users`

Mapeia números de WhatsApp a IDs de usuário internos. Criado automaticamente na primeira mensagem recebida.

| Campo | Tipo | Descrição |
|---|---|---|
| `whatsapp_number` | String (PK) | Número no formato `whatsapp:+5511999999999` |
| `user_id` | String | UUID gerado automaticamente |

### Tabela `appointments`

| Campo | Tipo | Descrição |
|---|---|---|
| `user_id` | String (PK) | Referência ao usuário |
| `appointment_id` | String (SK) | UUID do compromisso |
| `date` | String | Data no formato `YYYY-MM-DD` |
| `time` | String | Horário no formato `HH:MM` |
| `description` | String | Descrição do compromisso |

### Tabela `expenses`

| Campo | Tipo | Descrição |
|---|---|---|
| `user_id` | String (PK) | Referência ao usuário |
| `expense_id` | String (SK) | UUID da despesa |
| `issue_date` | String | Data do gasto (`YYYY-MM-DD`) |
| `due_date` | String | Data de vencimento (`YYYY-MM-DD`) |
| `amount` | Number | Valor em reais |
| `category` | String | Alimentação / Transporte / Lazer / Contas / Saúde / Outros |
| `description` | String | Descrição no formato "Gasto com [item]" |

---

## APIs e Serviços Externos

### OpenAI

| Uso | Modelo | Endpoint |
|---|---|---|
| Interpretação de texto (intenção + extração de dados) | `gpt-4o-mini` (configurável via `OPENAI_MODEL`) | Chat Completions |
| Análise financeira | `gpt-4o-mini` | Chat Completions |
| Identificação de despesa em imagem | `gpt-4o-mini` (visão) | Chat Completions |
| Transcrição de áudio | `whisper-1` | Audio Transcriptions |

### Twilio

Usado tanto para receber mensagens (webhook) quanto para enviar mensagens proativas (REST API):

- **Recepção:** webhook POST configurado no Twilio Sandbox (ou número de produção), apontando para o endpoint do API Gateway
- **Envio proativo:** confirmação imediata ao receber imagem ou áudio, e envio do resumo diário
- **Resposta síncrona:** resultado das ações retornado via TwiML na resposta HTTP do webhook

---

## Instalação e Implantação

### Pré-requisitos

- [Terraform](https://developer.hashicorp.com/terraform/downloads) instalado
- AWS CLI configurado com credenciais válidas
- Conta Twilio com número WhatsApp ativo (Sandbox ou produção)
- Chave de API OpenAI

### Passos

1. Copie o arquivo de variáveis:
   ```bash
   cp terraform.tfvars.example terraform.tfvars
   ```

2. Preencha as variáveis em `terraform.tfvars`:
   ```hcl
   openai_api_key      = "sk-..."
   twilio_account_sid  = "AC..."
   twilio_auth_token   = "..."
   twilio_phone_number = "whatsapp:+14155238886"
   ```

3. Inicialize e aplique:
   ```bash
   terraform init
   terraform apply
   ```

4. Ao final, o Terraform exibe a URL do webhook:
   ```
   api_gateway_url = "https://xxxx.execute-api.us-east-1.amazonaws.com/prod/whatsapp"
   ```

5. Configure essa URL no painel do Twilio em **Sandbox Settings → When a message comes in**.

### Reimplantação após alterações no código

O Terraform detecta automaticamente mudanças no `lambda_function.py` e reinstala dependências. Basta executar:

```bash
terraform apply
```

### Importação de recursos existentes

Se os recursos já existem na AWS (deploy anterior sem state), importe-os antes de aplicar:

```bash
terraform import aws_dynamodb_table.users users
terraform import aws_dynamodb_table.appointments appointments
terraform import aws_dynamodb_table.expenses expenses
terraform import aws_iam_role.lambda_role assistente_lambda_role
terraform import aws_iam_role_policy.lambda_policy assistente_lambda_role:assistente_lambda_policy
terraform import aws_lambda_function.assistente assistente-pessoal
terraform import aws_lambda_permission.api_gateway assistente-pessoal/AllowAPIGatewayInvoke
terraform import aws_lambda_permission.cloudwatch assistente-pessoal/AllowCloudWatchInvoke
```

---

## Testes Locais

### Interface de chat no navegador

Permite testar a interpretação de texto sem WhatsApp ou AWS:

```bash
# Configure a variável de ambiente
export OPENAI_API_KEY="sk-..."   # Linux/macOS
$env:OPENAI_API_KEY="sk-..."     # PowerShell

python local_chat.py
```

Acesse `http://127.0.0.1:8000` e use a interface de chat. O servidor usa o mesmo parser de texto do Lambda.

### Interface Streamlit

```bash
streamlit run streamlit_app.py
```

### Testes automatizados

```bash
python -m unittest discover tests
```

Os testes cobrem o handler do Lambda com DynamoDB e OpenAI mockados.

---

## Exemplos de Uso

### Registrar despesa por texto
```
Usuário: gastei 45 reais no almoço hoje
Assistente: Gasto registrado com sucesso!
            - Descrição: Gasto com restaurante
            - Valor: R$ 45
            - Categoria: Alimentação
            - Data de lançamento: 01/05/2026
            - Vencimento: 01/05/2026
```

### Registrar despesa por imagem
```
Usuário: [envia foto da nota fiscal do supermercado]
Assistente: Recebi sua imagem! Estou identificando os dados da despesa, aguarde um momento...
Assistente: Gasto registrado com sucesso!
            - Descrição: Gasto com supermercado
            - Valor: R$ 187.30
            - Categoria: Alimentação
            - Data de lançamento: 01/05/2026
            - Vencimento: 01/05/2026
```

### Registrar despesa por áudio
```
Usuário: [envia áudio] "Anota aí, paguei 89 reais de gasolina hoje"
Assistente: Recebi seu áudio! Estou processando sua mensagem, aguarde um momento...
Assistente: Gasto registrado com sucesso!
            - Descrição: Gasto com gasolina
            - Valor: R$ 89
            - Categoria: Transporte
            - Data de lançamento: 01/05/2026
            - Vencimento: 01/05/2026
```

### Agendar compromisso
```
Usuário: agenda consulta médica para quinta-feira às 9h
Assistente: Compromisso agendado com sucesso!
            - Descrição: Consulta médica
            - Data: 07/05/2026
            - Horário: 09:00
```

### Consultar resumo
```
Usuário: o que tenho essa semana?
Assistente: Resumo de 05/05/2026 a 11/05/2026

            Compromissos:
              • 07/05/2026 às 09:00 — Consulta médica

            Despesas a vencer:
              • 10/05/2026 — Gasto com internet (R$ 120)
```

### Solicitar análise financeira
```
Usuário: analisa meus gastos do mês
Assistente: *Relatório Financeiro — últimos 30 dias*

            Total gasto: R$ 3.450,00

            *Por categoria:*
              • Alimentação: R$ 1.200,00
              • Contas: R$ 1.100,00
              • Transporte: R$ 750,00
              • Saúde: R$ 400,00

            *Análise:*
            ...
```
