terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    null = {
      source  = "hashicorp/null"
      version = "~> 3.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}

# ─── Ambiente ────────────────────────────────────────────────────────────────
# Selecione o workspace antes de aplicar:
#   terraform workspace select dev | hml | prd

locals {
  env    = terraform.workspace          # dev | hml | prd
  prefix = "assistente-${local.env}"   # prefixo de todos os recursos
}

# ─── DynamoDB ────────────────────────────────────────────────────────────────

resource "aws_dynamodb_table" "users" {
  name         = "users-${local.env}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "whatsapp_number"

  attribute {
    name = "whatsapp_number"
    type = "S"
  }

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

resource "aws_dynamodb_table" "appointments" {
  name         = "appointments-${local.env}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"
  range_key    = "appointment_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "appointment_id"
    type = "S"
  }

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

resource "aws_dynamodb_table" "expenses" {
  name         = "expenses-${local.env}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"
  range_key    = "expense_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "expense_id"
    type = "S"
  }

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

# ─── IAM ─────────────────────────────────────────────────────────────────────

resource "aws_iam_role" "lambda_role" {
  name = "${local.prefix}-lambda-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

resource "aws_iam_role_policy" "lambda_policy" {
  name = "${local.prefix}-lambda-policy"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:Scan",
          "dynamodb:Query"
        ]
        Resource = [
          aws_dynamodb_table.users.arn,
          aws_dynamodb_table.appointments.arn,
          aws_dynamodb_table.expenses.arn
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = "arn:aws:lambda:us-east-1:*:function:${local.prefix}-pessoal"
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      }
    ]
  })
}

# ─── Lambda package ──────────────────────────────────────────────────────────

resource "null_resource" "build_package" {
  triggers = {
    requirements  = filemd5("${path.module}/requirements-lambda.txt")
    lambda_source = filemd5("${path.module}/lambda_function.py")
    app_package   = sha256(join("", [
      for f in sort(fileset("${path.module}/app", "**/*.py")) :
      filesha256("${path.module}/app/${f}")
    ]))
  }

  provisioner "local-exec" {
    interpreter = ["powershell", "-Command"]
    command     = <<-EOT
      Remove-Item -Recurse -Force package -ErrorAction SilentlyContinue
      New-Item -ItemType Directory -Path package -Force | Out-Null
      pip install -r requirements-lambda.txt `
        -t package `
        --quiet `
        --upgrade `
        --platform manylinux2014_x86_64 `
        --python-version 3.11 `
        --only-binary :all:
      Copy-Item lambda_function.py -Destination package\lambda_function.py -Force
      Copy-Item app -Destination package\app -Recurse -Force
    EOT
  }
}

data "archive_file" "lambda_zip" {
  depends_on  = [null_resource.build_package]
  type        = "zip"
  source_dir  = "${path.module}/package"
  output_path = "${path.module}/lambda.zip"
}

# ─── Lambda Function ─────────────────────────────────────────────────────────

resource "aws_lambda_function" "assistente" {
  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256
  function_name    = "${local.prefix}-pessoal"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.11"
  timeout          = 120

  environment {
    variables = {
      ENVIRONMENT         = local.env
      OPENAI_API_KEY      = var.openai_api_key
      OPENAI_MODEL        = var.openai_model
      TWILIO_ACCOUNT_SID  = var.twilio_account_sid
      TWILIO_AUTH_TOKEN   = var.twilio_auth_token
      TWILIO_PHONE_NUMBER = var.twilio_phone_number
    }
  }

  depends_on = [data.archive_file.lambda_zip]

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

# ─── API Gateway ─────────────────────────────────────────────────────────────

resource "aws_api_gateway_rest_api" "assistente_api" {
  name        = "${local.prefix}-api"
  description = "API Assistente Pessoal — ${local.env}"

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

resource "aws_api_gateway_resource" "whatsapp" {
  rest_api_id = aws_api_gateway_rest_api.assistente_api.id
  parent_id   = aws_api_gateway_rest_api.assistente_api.root_resource_id
  path_part   = "whatsapp"
}

resource "aws_api_gateway_method" "whatsapp_post" {
  rest_api_id   = aws_api_gateway_rest_api.assistente_api.id
  resource_id   = aws_api_gateway_resource.whatsapp.id
  http_method   = "POST"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "whatsapp_integration" {
  rest_api_id             = aws_api_gateway_rest_api.assistente_api.id
  resource_id             = aws_api_gateway_resource.whatsapp.id
  http_method             = aws_api_gateway_method.whatsapp_post.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.assistente.invoke_arn
}

resource "aws_api_gateway_deployment" "assistente_deployment" {
  depends_on  = [aws_api_gateway_integration.whatsapp_integration]
  rest_api_id = aws_api_gateway_rest_api.assistente_api.id

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "api_stage" {
  deployment_id = aws_api_gateway_deployment.assistente_deployment.id
  rest_api_id   = aws_api_gateway_rest_api.assistente_api.id
  stage_name    = local.env

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.assistente.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.assistente_api.execution_arn}/*/*"
}

# ─── CloudWatch — resumo diário (desabilitado em dev e hml) ──────────────────

resource "aws_cloudwatch_event_rule" "daily_summary" {
  count               = var.enable_daily_summary ? 1 : 0
  name                = "${local.prefix}-daily-summary-rule"
  description         = "Resumo diário às 8h horário de Brasília — ${local.env}"
  schedule_expression = "cron(0 11 * * ? *)"

  tags = { Environment = local.env, Project = "assistente-pessoal" }
}

resource "aws_cloudwatch_event_target" "daily_summary_target" {
  count     = var.enable_daily_summary ? 1 : 0
  rule      = aws_cloudwatch_event_rule.daily_summary[0].name
  target_id = "lambda"
  arn       = aws_lambda_function.assistente.arn
  input     = jsonencode({ action = "send_daily" })
}

resource "aws_lambda_permission" "cloudwatch" {
  count         = var.enable_daily_summary ? 1 : 0
  statement_id  = "AllowCloudWatchInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.assistente.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.daily_summary[0].arn
}

# ─── Variáveis ───────────────────────────────────────────────────────────────

variable "openai_api_key" {
  description = "Chave da API OpenAI"
  type        = string
  sensitive   = true
}

variable "openai_model" {
  description = "Modelo OpenAI a usar"
  type        = string
  default     = "gpt-4o-mini"
}

variable "twilio_account_sid" {
  description = "SID da conta Twilio"
  type        = string
  sensitive   = true
}

variable "twilio_auth_token" {
  description = "Token de autenticação Twilio"
  type        = string
  sensitive   = true
}

variable "twilio_phone_number" {
  description = "Número do Twilio no formato whatsapp:+XXXXXXXXXXX"
  type        = string
}

variable "enable_daily_summary" {
  description = "Habilita o envio automático do resumo diário via CloudWatch (recomendado apenas em prd)"
  type        = bool
  default     = false
}

# ─── Outputs ─────────────────────────────────────────────────────────────────

output "environment" {
  description = "Ambiente deployado"
  value       = local.env
}

output "api_gateway_url" {
  description = "URL do webhook — configure no Twilio"
  value       = "${aws_api_gateway_stage.api_stage.invoke_url}/whatsapp"
}

output "lambda_function_name" {
  description = "Nome da função Lambda"
  value       = aws_lambda_function.assistente.function_name
}
