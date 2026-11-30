#!/usr/bin/env python3
"""Unit tests for PhotonicSort — correctness + adaptive routing."""
from __future__ import annotations

import random
import time
import unittest

import hashlib
import struct

from photonic_sort import (
    photonic_sort,
    photonic_probe,
    photonic_collapse,
    compute_ranks,
    negative_time_early_exit,
    __version__,
)


class TestPhotonicSort(unittest.TestCase):
    def assert_sorted_eq(self, data, reverse=False, key=None):
        out = photonic_sort(data, reverse=reverse, key=key)
        expected = sorted(data, reverse=reverse, key=key)
        self.assertEqual(out, expected)
        self.assertEqual(len(out), len(data))

    def test_version(self):
        self.assertTrue(__version__.startswith("1."))

    def test_empty_and_singleton(self):
        self.assertEqual(photonic_sort([]), [])
        self.assertEqual(photonic_sort([42]), [42])

    def test_already_sorted(self):
        data = list(range(200))
        self.assert_sorted_eq(data)
        probe = photonic_probe(data)
        self.assertTrue(probe["is_negative_delay"])
        self.assertEqual(probe["monotone_sign"], 1)

    def test_reverse_sorted(self):
        data = list(range(200, 0, -1))
        self.assert_sorted_eq(data)
        probe = photonic_probe(data)
        self.assertTrue(probe["is_negative_delay"])
        self.assertEqual(probe["monotone_sign"], -1)

    def test_random(self):
        rng = random.Random(0)
        data = [rng.randint(0, 10_000) for _ in range(500)]
        self.assert_sorted_eq(data)

    def test_duplicates(self):
        data = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5]
        self.assert_sorted_eq(data)
        out = photonic_sort(data)
        self.assertEqual(out, sorted(data))

    def test_organpipe(self):
        data = list(range(100)) + list(range(100, 0, -1))
        self.assert_sorted_eq(data)
        probe = photonic_probe(data)
        self.assertTrue(probe["is_negative_delay"] or probe["sortedness"] > 0.3)

    def test_sawtooth(self):
        data = [i % 17 for i in range(300)]
        self.assert_sorted_eq(data)

    def test_force_collapse(self):
        data = [7, 2, 9, 1, 5, 3, 8, 4, 6, 0]
        out = photonic_sort(data, force_collapse=True)
        self.assertEqual(out, list(range(10)))

    def test_key_and_reverse(self):
        data = ["bb", "a", "ccc", "dddd"]
        self.assert_sorted_eq(data, key=len)
        self.assert_sorted_eq(data, reverse=True)
        self.assert_sorted_eq(data, key=len, reverse=True)

    def test_ranks_cover(self):
        data = [40, 10, 30, 20]
        ranks = compute_ranks(data)
        self.assertEqual(sorted(ranks), list(range(4)))
        collapsed = photonic_collapse(data)
        self.assertEqual(collapsed, [10, 20, 30, 40])

    def test_probe_metrics(self):
        probe = photonic_probe(list(range(50)))
        self.assertEqual(probe["n"], 50)
        self.assertGreaterEqual(probe["sortedness"], 0.7)
        self.assertIn("group_delay_proxy", probe)
        self.assertIn("inv_ratio", probe)
        self.assertIn("monotone_sign", probe)

    def test_probe_deterministic(self):
        data = [random.Random(1).randint(0, 1000) for _ in range(800)]
        a = photonic_probe(data)
        b = photonic_probe(data)
        self.assertEqual(a, b)

    def test_on_structure_fast_path(self):
        n = 20_000
        data = list(range(n))
        t0 = time.perf_counter()
        out = photonic_sort(data)
        elapsed = time.perf_counter() - t0
        self.assertEqual(out, data)
        # O(n) reverse+copy should be well under 50ms on any reasonable host
        self.assertLess(elapsed, 0.5)

    def test_reverse_structure_fast_path(self):
        n = 20_000
        data = list(range(n, 0, -1))
        out = photonic_sort(data)
        self.assertEqual(out, list(range(1, n + 1)))

    def test_sample_earlyexit_prereg_regression(self):
        """PREREG_photonic_earlyexit_v1 inputs must come back fully sorted.

        Generators and SHA-256 digests are locked to the prereg (n=8192).
        """
        n = 8192

        def sha(a):
            raw = b"".join(struct.pack("<q", int(x)) for x in a)
            self.assertEqual(len(raw), n * 8)
            return hashlib.sha256(raw).hexdigest()

        # PY-ADV: a[i]=i except a[1]=8192. Python probe omits index 1 at n=8192.
        py_adv = list(range(n))
        py_adv[1] = n
        self.assertEqual(py_adv[0], 0)
        self.assertEqual(py_adv[1], 8192)
        self.assertEqual(py_adv[2], 2)
        self.assertEqual(py_adv[-1], 8191)
        self.assertEqual(
            sha(py_adv),
            "8c921931aaf80833d4bf44c29418553bcde140a15e2fa35698b01a5f84f7923f",
        )
        py_adv_sorted = [0] + list(range(2, n)) + [n]
        self.assertEqual(
            sha(py_adv_sorted),
            "e36bf4f3eb2b62dccdd8de405cfe9817d4e19cf7950cfda5c0b83ed11fd85946",
        )
        probe = photonic_probe(py_adv, key=None, sample_limit=4096)
        out = negative_time_early_exit(py_adv, probe, key=None, reverse=False)
        self.assertEqual(out, py_adv_sorted)
        self.assertEqual(photonic_sort(py_adv), py_adv_sorted)

        # C-ADV: last element is -1. Included here so both registered
        # adversarial generators are in the Python test layout too.
        c_adv = list(range(n))
        c_adv[-1] = -1
        self.assertEqual(
            sha(c_adv),
            "ec25450ee8f558be549fc9eb4bfb91fe6193bdeb8bc005fb4fc4685fc67e2706",
        )
        c_adv_sorted = [-1] + list(range(n - 1))
        self.assertEqual(
            sha(c_adv_sorted),
            "cd8b7c3b39d7772689642147a76fa676e4ec414f408ef615ba2d1f062ec0f973",
        )
        probe = photonic_probe(c_adv, key=None, sample_limit=4096)
        out = negative_time_early_exit(c_adv, probe, key=None, reverse=False)
        self.assertEqual(out, c_adv_sorted)
        self.assertEqual(photonic_sort(c_adv), c_adv_sorted)

        # Shared control: already fully sorted 0..8191.
        ctl = list(range(n))
        self.assertEqual(
            sha(ctl),
            "d7c2866f911c21d6ef9dd404b53dd7516860ff6b088a5135b3b71c81442c0c9e",
        )
        probe = photonic_probe(ctl, key=None, sample_limit=4096)
        out = negative_time_early_exit(ctl, probe, key=None, reverse=False)
        self.assertEqual(out, ctl)
        self.assertEqual(photonic_sort(ctl), ctl)

        # Existing equal-element semantics: all-equal and non-decreasing
        # / non-increasing-with-duplicates must still come back sorted.
        equals = [7] * n
        probe = photonic_probe(equals, key=None, sample_limit=4096)
        self.assertEqual(negative_time_early_exit(equals, probe), equals)
        self.assertEqual(photonic_sort(equals), equals)

        nondec = [i // 2 for i in range(n)]
        probe = photonic_probe(nondec, key=None, sample_limit=4096)
        self.assertEqual(negative_time_early_exit(nondec, probe), nondec)
        self.assertEqual(photonic_sort(nondec), nondec)

        noninc = [(n - 1 - i) // 2 for i in range(n)]
        expect_rev = sorted(noninc)
        probe = photonic_probe(noninc, key=None, sample_limit=4096)
        self.assertEqual(negative_time_early_exit(noninc, probe), expect_rev)
        self.assertEqual(photonic_sort(noninc), expect_rev)


if __name__ == "__main__":
    unittest.main()
