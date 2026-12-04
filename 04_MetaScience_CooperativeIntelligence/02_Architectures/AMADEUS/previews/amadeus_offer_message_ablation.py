"""Synthetic companion to amadeus_ikigai_negotiation.py; comparison, not a protocol.

One bounded proposal over 16 fictional public option IDs (public preference: lower ID).
Compare B's candidate-set JSON list with a two-byte exact bitmask, no message,
and a message from a different case in the same family. A locally filters proposals;
an independent oracle checks the actual two candidate sets. A rejected proposal is
not retried in this single-round test. Mask and list reveal the SAME entire set to
the recipient; this deliberately does not model confidentiality or authentication.
No network, paid resources, learning, actual transactions, timer or external writes.
"""
import hashlib
import json
from random import Random
import unittest

WIDTH = 16
CATALOG = frozenset(range(WIDTH))
N = 64
DEV = ("random-dev", 101)
HOLDOUT = (("narrow-window", 251), ("wide-window", 313), ("disjoint", 409))

def wire(x):
    return json.dumps(x, separators=(",", ":")).encode("ascii")

def bitset(values):
    if not values <= CATALOG:
        raise ValueError("outside catalog")
    return sum(1 << i for i in values).to_bytes(2, "big")

def decode(raw):
    if type(raw) is not bytes or len(raw) != 2:
        raise ValueError("wrong message size")
    mask = int.from_bytes(raw, "big")
    return frozenset(i for i in CATALOG if mask & (1 << i))

def cases(family, seed):
    rng = Random(seed)
    for i in range(N):
        v = list(range(WIDTH))
        if family == "random-dev":
            a, b = rng.sample(v, 3), rng.sample(v, 5)
        elif family == "narrow-window":
            j = rng.randrange(0, WIDTH - 3)
            a, b = rng.sample(v, 5), (j, j+1, j+2)
        elif family == "wide-window":
            j = rng.randrange(0, WIDTH - 7)
            a, b = rng.sample(v, 3), tuple(range(j, j+8))
        elif family == "disjoint":
            rng.shuffle(v)
            a, b = v[:5], v[5:10]
        else:
            raise ValueError("unknown family")
        yield frozenset(a), frozenset(b)

def evaluation():
    rows = {}
    for family, seed in HOLDOUT:
        dataset = tuple(cases(family, seed))
        source = [[sorted(a), sorted(b)] for a, b in dataset]
        family_digest = hashlib.sha256(wire(source)).hexdigest()
        stats = {k: {"verified": 0, "rejected": 0, "abstained": 0, "bytes": 0}
                 for k in ("list", "mask", "no_message", "shuffled")}
        possible = 0
        for i, (a, b) in enumerate(dataset):
            possible += bool(a & b)
            fake = dataset[(i + 17) % N][1]
            raw_list = wire(sorted(b))
            raw_mask = bitset(b)
            raw_fake = bitset(fake)
            decoded = {
                "list": (frozenset(json.loads(raw_list)), raw_list),
                "mask": (decode(raw_mask), raw_mask),
                "no_message": (CATALOG, b""),
                "shuffled": (decode(raw_fake), raw_fake),
            }
            for method, (view, raw) in decoded.items():
                row = stats[method]
                row["bytes"] += len(raw)
                option = min(a & view, default=None)
                outcome = ("abstained" if option is None else
                           "verified" if option in a and option in b else "rejected")
                row[outcome] += 1
        rows[family] = {"cases": N, "data_sha256": family_digest,
                        "possible": possible, "methods": stats}
    return rows

class Tests(unittest.TestCase):
    def test_sampled_masks_roundtrip(self):
        for seed in range(100):
            v = frozenset(i for i in CATALOG if (seed * 619) & (1 << i))
            self.assertEqual(decode(bitset(v)), v)
        for bad in (None, 8, b"", b"abc"):
            with self.assertRaises(ValueError):
                decode(bad)
        with self.assertRaises(ValueError):
            bitset({WIDTH})

    def test_exact_protocol_matches_oracle(self):
        for row in evaluation().values():
            methods = row["methods"]
            for kind in ("list", "mask"):
                m = methods[kind]
                self.assertEqual(m["verified"], row["possible"])
                self.assertEqual(m["rejected"], 0)
            self.assertLess(methods["mask"]["bytes"], methods["list"]["bytes"])
            for m in methods.values():
                self.assertEqual(m["verified"] + m["rejected"] + m["abstained"], N)

    def test_declared_development_family_not_scored(self):
        self.assertNotIn(DEV[0], evaluation())
        disjoint = evaluation()["disjoint"]
        self.assertEqual(disjoint["possible"], 0)
        self.assertTrue(all(m["verified"] == 0 for m in disjoint["methods"].values()))

if __name__ == "__main__":
    suite = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not suite.wasSuccessful():
        raise SystemExit(1)
    print(json.dumps(evaluation(), sort_keys=True))
