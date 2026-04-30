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

# ─── DynamoDB ────────────────────────────────────────────────────────────────

resource "aws_dynamodb_table" "users" {
  name         = "users"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "whatsapp_number"

  attribute {
    name = "whatsapp_number"
    type = "S"
  }
}

resource "aws_dynamodb_table" "appointments" {
  name         = "appointments"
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
}

resource "aws_dynamodb_table" "expenses" {
  name         = "expenses"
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
}

# ─── IAM ─────────────────────────────────────────────────────────────────────

resource "aws_iam_role" "lambda_role" {
  name = "assistente_lambda_role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "lambda_policy" {
  name = "assistente_lambda_policy"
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
# Instala as dependências em package/ e copia o handler antes de zipar.

resource "null_resource" "build_package" {
  triggers = {
    requirements  = filemd5("${path.module}/requirements-lambda.txt")
    lambda_source = filemd5("${path.module}/lambda_function.py")
  }

  provisioner "local-exec" {
    interpreter = ["powershell", "-Command"]
    command     = <<-EOT
      New-Item -ItemType Directory -Path package -Force | Out-Null
      pip install -r requirements-lambda.txt `
        -t package `
        --quiet `
        --upgrade `
        --platform manylinux2014_x86_64 `
        --python-version 3.11 `
        --only-binary :all:
      Copy-Item lambda_function.py -Destination package\lambda_function.py -Force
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
  function_name    = "assistente-pessoal"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.11"
  timeout          = 60

  environment {
    variables = {
      OPENAI_API_KEY      = var.openai_api_key
      TWILIO_ACCOUNT_SID  = var.twilio_account_sid
      TWILIO_AUTH_TOKEN   = var.twilio_auth_token
      TWILIO_PHONE_NUMBER = var.twilio_phone_number
    }
  }

  depends_on = [data.archive_file.lambda_zip]
}

# ─── API Gateway ─────────────────────────────────────────────────────────────

resource "aws_api_gateway_rest_api" "assistente_api" {
  name        = "assistente-api"
  description = "API for Assistente Pessoal"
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

resource "aws_api_gateway_stage" "prod" {
  deployment_id = aws_api_gateway_deployment.assistente_deployment.id
  rest_api_id   = aws_api_gateway_rest_api.assistente_api.id
  stage_name    = "prod"
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.assistente.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.assistente_api.execution_arn}/*/*"
}

# ─── CloudWatch — resumo diário às 8h (horário de Brasília = 11h UTC) ────────

resource "aws_cloudwatch_event_rule" "daily_summary" {
  name                = "daily-summary-rule"
  description         = "Resumo diário às 8h horário de Brasília"
  schedule_expression = "cron(0 11 * * ? *)"
}

resource "aws_cloudwatch_event_target" "daily_summary_target" {
  rule      = aws_cloudwatch_event_rule.daily_summary.name
  target_id = "lambda"
  arn       = aws_lambda_function.assistente.arn
  input     = jsonencode({ "action" : "send_daily" })
}

resource "aws_lambda_permission" "cloudwatch" {
  statement_id  = "AllowCloudWatchInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.assistente.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.daily_summary.arn
}

# ─── Variáveis ───────────────────────────────────────────────────────────────

variable "openai_api_key" {
  description = "Chave da API OpenAI"
  type        = string
  sensitive   = true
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

# ─── Outputs ─────────────────────────────────────────────────────────────────

output "api_gateway_url" {
  description = "URL do webhook — cole no Twilio Sandbox Settings"
  value       = "${aws_api_gateway_stage.prod.invoke_url}/whatsapp"
}
