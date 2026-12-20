"""07-C: DynamoDB-backed Ledger and Store keep the route.py contract (offline, fake client)."""
import threading
import unittest
from decimal import Decimal

from _fake_aws import FakeDynamo
from src.agentroute.aws_store import DynamoLedger, DynamoStore


class LedgerTests(unittest.TestCase):

    def ledger(self, funds='1.00'):
        ddb = FakeDynamo()
        ledger = DynamoLedger(ddb, 'ledger-table', Decimal(funds))
        ledger.ensure()
        return ddb, ledger

    def test_reserve_settle_and_refusal(self):
        _, ledger = self.ledger('1.00')
        token = ledger.reserve(Decimal('0.60'))
        self.assertIsNotNone(token)
        self.assertEqual(ledger.remaining(), Decimal('0.40'))
        self.assertIsNone(ledger.reserve(Decimal('0.41')))              # beyond funds: refused
        self.assertEqual(ledger.remaining(), Decimal('0.40'))           # and nothing taken
        ledger.settle(token, Decimal('0.10'))                           # refund the unused reservation
        self.assertEqual(ledger.remaining(), Decimal('0.90'))
        self.assertEqual(ledger.spent(), Decimal('0.10'))
        self.assertIsNotNone(ledger.reserve(Decimal('0.90')))           # exactly the remaining funds

    def test_ensure_is_idempotent(self):
        ddb, ledger = self.ledger('1.00')
        ledger.reserve(Decimal('0.25'))
        DynamoLedger(ddb, 'ledger-table', Decimal('5.00')).ensure()     # a later cold start must not refill
        self.assertEqual(ledger.remaining(), Decimal('0.75'))

    def test_concurrent_reservations_never_overspend(self):
        _, ledger = self.ledger('1.00')
        got = []
        threads = [threading.Thread(target=lambda: got.append(ledger.reserve(Decimal('0.30')))) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(t is not None for t in got), 3)
        self.assertGreaterEqual(ledger.remaining(), Decimal(0))


class StoreTests(unittest.TestCase):

    def store(self, **kw):
        ddb = FakeDynamo()
        ddb.put_item(TableName='tasks', Item={'tkey': {'S': 'k1'}, 'task_status': {'S': 'queued'}})
        clock = [1000.0]
        sleeps = []

        def sleep(s):
            sleeps.append(s)
            clock[0] += s
        return ddb, DynamoStore(ddb, 'tasks', lease_s=60, clock=lambda: clock[0], sleep=sleep, poll_s=5, **kw), sleeps

    def test_claim_put_done(self):
        _, store, _ = self.store()
        self.assertEqual(store.claim('k1'), ('mine', None))
        store.put('k1', {'request_id': 'k1', 'status': 'answered', 'answer_text': '7'})
        self.assertEqual(store.claim('k1')[0], 'done')
        self.assertEqual(store.get('k1')['status'], 'answered')

    def test_twin_waits_then_takes_over_after_lease(self):
        _, store, sleeps = self.store()
        self.assertEqual(store.claim('k1'), ('mine', None))              # first worker holds the claim
        self.assertEqual(store.claim('k1'), ('mine', None))              # a twin waits for the lease to lapse
        self.assertGreaterEqual(sum(sleeps), 60)

    def test_release_frees_claim(self):
        _, store, sleeps = self.store()
        store.claim('k1')
        store.release('k1')                                              # a crash
        self.assertEqual(store.claim('k1'), ('mine', None))
        self.assertEqual(sleeps, [])


if __name__ == '__main__':
    unittest.main()
