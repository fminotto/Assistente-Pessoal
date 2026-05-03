import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr

from app.config import Settings


def _scan_all(table, **kwargs) -> list:
    response = table.scan(**kwargs)
    items = response['Items']
    while 'LastEvaluatedKey' in response:
        response = table.scan(ExclusiveStartKey=response['LastEvaluatedKey'], **kwargs)
        items.extend(response['Items'])
    return items


class UserRepository:
    def __init__(self, settings: Settings):
        self._table = boto3.resource('dynamodb').Table(settings.table_name('users'))

    def get_or_create(self, whatsapp_number: str) -> str:
        response = self._table.get_item(Key={'whatsapp_number': whatsapp_number})
        if 'Item' in response:
            return response['Item']['user_id']
        user_id = str(uuid.uuid4())
        self._table.put_item(Item={'whatsapp_number': whatsapp_number, 'user_id': user_id})
        return user_id

    def find_all(self) -> list:
        return _scan_all(self._table)


class AppointmentRepository:
    def __init__(self, settings: Settings):
        self._table = boto3.resource('dynamodb').Table(settings.table_name('appointments'))

    def save(self, user_id: str, date: str, time: str, description: str) -> None:
        self._table.put_item(Item={
            'user_id': user_id,
            'appointment_id': str(uuid.uuid4()),
            'date': date,
            'time': time,
            'description': description,
        })

    def find_by_date_range(self, user_id: str, start: str, end: str) -> list:
        items = _scan_all(
            self._table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('date').between(start, end),
        )
        return sorted(items, key=lambda a: (a['date'], a['time']))

    def find_by_date(self, user_id: str, date: str) -> list:
        return _scan_all(
            self._table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('date').eq(date),
        )


class ExpenseRepository:
    def __init__(self, settings: Settings):
        self._table = boto3.resource('dynamodb').Table(settings.table_name('expenses'))

    def save(self, user_id: str, issue_date: str, due_date: str,
             amount: Decimal, category: str, description: str) -> None:
        self._table.put_item(Item={
            'user_id': user_id,
            'expense_id': str(uuid.uuid4()),
            'issue_date': issue_date,
            'due_date': due_date,
            'amount': amount,
            'category': category,
            'description': description,
        })

    def find_by_issue_period(self, user_id: str, days: int) -> list:
        cutoff = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        return _scan_all(
            self._table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('issue_date').gte(cutoff),
        )

    def find_by_issue_date_range(self, user_id: str, start: str, end: str) -> list:
        return _scan_all(
            self._table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('issue_date').between(start, end),
        )

    def find_by_due_date_range(self, user_id: str, start: str, end: str) -> list:
        return _scan_all(
            self._table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('due_date').between(start, end),
        )

    def find_by_due_date(self, user_id: str, date: str) -> list:
        return _scan_all(
            self._table,
            FilterExpression=Attr('user_id').eq(user_id) & Attr('due_date').eq(date),
        )
