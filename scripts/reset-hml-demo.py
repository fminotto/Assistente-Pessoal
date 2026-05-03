"""
Limpa todas as tabelas do ambiente HML.

Uso:
    python scripts/reset-hml-demo.py
"""

import boto3

ENV = 'hml'


def clear_table(table, hash_key: str, range_key: str | None = None) -> int:
    count = 0
    scan = table.scan()
    while True:
        with table.batch_writer() as batch:
            for item in scan['Items']:
                key = {hash_key: item[hash_key]}
                if range_key:
                    key[range_key] = item[range_key]
                batch.delete_item(Key=key)
                count += 1
        if 'LastEvaluatedKey' not in scan:
            break
        scan = table.scan(ExclusiveStartKey=scan['LastEvaluatedKey'])
    return count


def main():
    dynamodb = boto3.resource('dynamodb', region_name='us-east-1')

    tables = [
        (dynamodb.Table(f'users-{ENV}'),        'whatsapp_number', None),
        (dynamodb.Table(f'appointments-{ENV}'), 'user_id', 'appointment_id'),
        (dynamodb.Table(f'expenses-{ENV}'),     'user_id', 'expense_id'),
    ]

    print(f'\nLimpando tabelas do ambiente {ENV.upper()}...\n')
    for table, hk, rk in tables:
        n = clear_table(table, hk, rk)
        print(f'  {table.table_name}: {n} item(s) removido(s)')

    print('\nAmbiente HML limpo com sucesso.\n')


if __name__ == '__main__':
    main()
