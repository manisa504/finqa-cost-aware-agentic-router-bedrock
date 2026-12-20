"""In-memory stand-ins for the low-level DynamoDB, S3 and Step Functions clients (offline tests only).

FakeDynamo understands the small expression subset the 07 adapters use:
  conditions: attribute_not_exists(a), attribute_exists(a), a >= :v, a < :v, a = :v, AND / OR, parentheses
  updates:    SET a = :v, SET a = a + :v, SET a = a - :v (comma-separated), REMOVE a[, b]
A mock never satisfies a live requirement: AWS semantics are checked again in 07-L3 to 07-L6.
"""
import re
import threading
from decimal import Decimal

from botocore.exceptions import ClientError


def _err(code, op):
    return ClientError({'Error': {'Code': code, 'Message': code}}, op)


def _val(typed):
    (kind, value), = typed.items()
    return Decimal(value) if kind == 'N' else value


def _typed(value):
    return {'N': str(value)} if isinstance(value, Decimal) else {'S': value}


_TOKEN = re.compile(r'\s*(attribute_not_exists|attribute_exists|AND|OR|\(|\)|>=|<|=|:\w+|\w+)')


def _tokens(expr):
    out, pos = [], 0
    while pos < len(expr.rstrip()):
        m = _TOKEN.match(expr, pos)
        if not m:
            raise ValueError(f'fake dynamo cannot parse: {expr[pos:]!r}')
        out.append(m.group(1))
        pos = m.end()
    return out


def _condition(expr, item, values):
    toks = _tokens(expr)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take():
        pos[0] += 1
        return toks[pos[0] - 1]

    def atom():
        t = take()
        if t == '(':
            v = disj()
            assert take() == ')'
            return v
        if t in ('attribute_not_exists', 'attribute_exists'):
            assert take() == '('
            name = take()
            assert take() == ')'
            return (name not in item) if t == 'attribute_not_exists' else (name in item)
        op, rhs = take(), _val(values[take()])
        if t not in item:
            return False
        lhs = _val(item[t])
        return {'>=': lhs >= rhs, '<': lhs < rhs, '=': lhs == rhs}[op]

    def conj():
        v = atom()
        while peek() == 'AND':
            take()
            v = atom() and v
        return v

    def disj():
        v = conj()
        while peek() == 'OR':
            take()
            v = conj() or v
        return v

    return disj()


def _update(expr, item, values):
    for clause in re.split(r'\s+(?=SET\s|REMOVE\s)', expr.strip()):
        verb, rest = clause.split(None, 1)
        for part in (p.strip() for p in rest.split(',')):
            if verb == 'REMOVE':
                item.pop(part, None)
                continue
            name, rhs = (x.strip() for x in part.split('=', 1))
            m = re.fullmatch(r'(\w+)\s*([+-])\s*(:\w+)', rhs)
            if m:
                base = _val(item[m.group(1)])
                delta = _val(values[m.group(3)])
                item[name] = _typed(base + delta if m.group(2) == '+' else base - delta)
            else:
                item[name] = values[rhs]


class FakeDynamo:
    def __init__(self):
        self.tables = {}
        self.lock = threading.Lock()
        self.calls = []

    def _table(self, name):
        return self.tables.setdefault(name, {})

    @staticmethod
    def _key(key):
        return tuple(sorted((k, str(v)) for k, v in key.items()))

    def get_item(self, TableName, Key, ConsistentRead=False):
        with self.lock:
            self.calls.append(('get_item', TableName))
            item = self._table(TableName).get(self._key(Key))
            return {'Item': dict(item)} if item is not None else {}

    def put_item(self, TableName, Item, ConditionExpression=None, ExpressionAttributeValues=None):
        with self.lock:
            self.calls.append(('put_item', TableName))
            key = self._key({k: v for k, v in Item.items() if k in ('tkey', 'pk')})
            current = self._table(TableName).get(key, {})
            if ConditionExpression and not _condition(ConditionExpression, current, ExpressionAttributeValues or {}):
                raise _err('ConditionalCheckFailedException', 'PutItem')
            self._table(TableName)[key] = dict(Item)
            return {}

    def update_item(self, TableName, Key, UpdateExpression, ConditionExpression=None,
                    ExpressionAttributeValues=None):
        with self.lock:
            self.calls.append(('update_item', TableName))
            table = self._table(TableName)
            current = dict(table.get(self._key(Key), Key))
            values = ExpressionAttributeValues or {}
            if ConditionExpression and not _condition(ConditionExpression, current, values):
                raise _err('ConditionalCheckFailedException', 'UpdateItem')
            _update(UpdateExpression, current, values)
            table[self._key(Key)] = current
            return {}


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **kw):
        self.objects[(Bucket, Key)] = Body if isinstance(Body, bytes) else Body.encode()
        return {}

    def get_object(self, Bucket, Key):
        import io
        if (Bucket, Key) not in self.objects:
            raise _err('NoSuchKey', 'GetObject')
        return {'Body': io.BytesIO(self.objects[(Bucket, Key)])}


class FakeSFN:
    def __init__(self):
        self.executions = {}

    def start_execution(self, stateMachineArn, name, input):
        if name in self.executions:
            raise _err('ExecutionAlreadyExists', 'StartExecution')
        self.executions[name] = input
        return {'executionArn': f'{stateMachineArn}:{name}'}
