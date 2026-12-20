"""07: DynamoDB versions of route.Ledger and route.Store (same interfaces, conditional writes).

Ledger item (pk='ledger'): available and spent in USD (DynamoDB numbers, exact decimals).
  reserve: SET available = available - :a  IF available >= :a   (refused -> None, nothing taken)
  settle:  SET available = available + (reserved - charge), spent = spent + charge
Task item (tkey = sha256(request_id)): result_json once answered; claim_until while a worker holds it.
  claim: IF no result AND (no claim OR claim expired) -> 'mine'; else wait (poll) until done or the lease lapses.
"""
import json
import time
from decimal import Decimal

from botocore.exceptions import ClientError


def _conditional_failed(exc):
    return isinstance(exc, ClientError) and exc.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException'


def _n(value):
    return {'N': format(Decimal(value), 'f')}


class DynamoLedger:

    def __init__(self, client, table, funds, pk='ledger'):
        self.client, self.table, self.funds = client, table, Decimal(funds)
        self.key = {'pk': {'S': pk}}

    def ensure(self):
        """Create the ledger once; a later cold start (or a different BudgetUsd) never refills it."""
        try:
            self.client.put_item(TableName=self.table,
                                 Item={**self.key, 'available': _n(self.funds), 'spent': _n(0), 'funds': _n(self.funds)},
                                 ConditionExpression='attribute_not_exists(pk)')
        except ClientError as exc:
            if not _conditional_failed(exc):
                raise

    def reserve(self, amount):
        amount = Decimal(amount)
        try:
            self.client.update_item(TableName=self.table, Key=self.key,
                                    UpdateExpression='SET available = available - :a',
                                    ConditionExpression='available >= :a',
                                    ExpressionAttributeValues={':a': _n(amount)})
        except ClientError as exc:
            if _conditional_failed(exc):
                return None
            raise
        return ('reservation', amount)

    def settle(self, token, charge):
        _, amount = token
        charge = Decimal(charge)
        self.client.update_item(TableName=self.table, Key=self.key,
                                UpdateExpression='SET available = available + :r, spent = spent + :c',
                                ExpressionAttributeValues={':r': _n(amount - charge), ':c': _n(charge)})

    def _item(self):
        return self.client.get_item(TableName=self.table, Key=self.key, ConsistentRead=True).get('Item', {})

    def remaining(self):
        return Decimal(self._item()['available']['N'])

    def spent(self):
        return Decimal(self._item()['spent']['N'])

    def fraction_remaining(self):
        item = self._item()
        funds = Decimal(item['funds']['N'])
        return float(Decimal(item['available']['N']) / funds) if funds else 0.0


class DynamoStore:

    def __init__(self, client, table, lease_s=120, clock=time.time, sleep=time.sleep, poll_s=1.0):
        self.client, self.table = client, table
        self.lease_s, self.clock, self.sleep, self.poll_s = lease_s, clock, sleep, poll_s

    def _key(self, request_id):
        return {'tkey': {'S': request_id}}

    def get(self, request_id):
        item = self.client.get_item(TableName=self.table, Key=self._key(request_id), ConsistentRead=True).get('Item')
        if not item or 'result_json' not in item:
            return None
        return json.loads(item['result_json']['S'])

    def claim(self, request_id):
        while True:
            result = self.get(request_id)
            if result is not None:
                return 'done', result
            now = Decimal(str(self.clock()))
            try:
                self.client.update_item(
                    TableName=self.table, Key=self._key(request_id),
                    UpdateExpression='SET claim_until = :u',
                    ConditionExpression='attribute_not_exists(result_json) AND '
                                        '(attribute_not_exists(claim_until) OR claim_until < :now)',
                    ExpressionAttributeValues={':u': _n(now + self.lease_s), ':now': _n(now)})
                return 'mine', None
            except ClientError as exc:
                if not _conditional_failed(exc):
                    raise
            self.sleep(self.poll_s)  # a twin holds it: wait for its result or for the lease to lapse

    def release(self, request_id):
        self.client.update_item(TableName=self.table, Key=self._key(request_id), UpdateExpression='REMOVE claim_until')

    def put(self, request_id, result):
        self.client.update_item(TableName=self.table, Key=self._key(request_id),
                                UpdateExpression='SET result_json = :r, task_status = :s REMOVE claim_until',
                                ExpressionAttributeValues={':r': {'S': json.dumps(result, sort_keys=True)},
                                                           ':s': {'S': result['status']}})
