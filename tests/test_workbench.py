from __future__ import annotations

import json
import re
import unittest

from braidlz import __version__
from braidlz.workbench import build_workbench


class WorkbenchDocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = build_workbench()
        match = re.search(
            r'<script id="braidlz-data" type="application/json">(.*?)</script>',
            cls.html,
            flags=re.DOTALL,
        )
        if match is None:
            raise AssertionError("workbench is missing its embedded trace payload")
        cls.payload = json.loads(match.group(1))

    def test_document_is_standalone_and_fully_inlined(self) -> None:
        self.assertTrue(self.html.startswith("<!doctype html>"))
        self.assertNotIn("__BRAIDLZ_DATA__", self.html)
        self.assertNotIn("__BRAIDLZ_VERSION__", self.html)
        self.assertNotRegex(self.html, r"<script[^>]+\bsrc\s*=")
        self.assertNotRegex(self.html, r"<link[^>]+\bhref\s*=")
        self.assertNotRegex(self.html, r"url\(\s*['\"]?https?://")

    def test_embedded_payload_is_this_release_and_matches_real_codec_totals(self) -> None:
        self.assertEqual(self.payload["version"], __version__)
        self.assertEqual(self.payload["block_size"], 2048)
        self.assertEqual(self.payload["effort"], "balanced")
        self.assertEqual(self.payload["reference"], {"zlib9": 11006})
        samples = self.payload["samples"]
        self.assertEqual(
            [sample["id"] for sample in samples],
            ["source", "prose", "base64", "runs", "noise"],
        )
        self.assertEqual(sum(sample["original_size"] for sample in samples), 19153)
        self.assertEqual(sum(sample["compressed_size"] for sample in samples), 12754)
        self.assertEqual(sum(sample["saved"] for sample in samples), 6399)
        self.assertAlmostEqual(12754 / 19153, 0.6659, places=4)

    def test_every_winner_has_a_matching_block_and_bit_exact_trace(self) -> None:
        for sample in self.payload["samples"]:
            with self.subTest(sample=sample["id"]):
                blocks = sample["blocks"]
                traces = sample["traces"]
                self.assertEqual(len(blocks), len(traces))
                self.assertGreater(len(blocks), 0)
                self.assertEqual(sum(block["input_size"] for block in blocks), sample["original_size"])
                self.assertEqual(sum(block["output_size"] for block in blocks), sample["compressed_size"])
                for block, trace in zip(blocks, traces):
                    for key in ("index", "offset", "input_size", "method", "output_size", "payload_size", "header_size", "saved"):
                        self.assertEqual(block[key], trace[key], key)
                    self.assertEqual(block["candidate_sizes"][trace["method"]], block["output_size"])
                    self.assertGreater(len(trace["tokens"]), 0)
                    self.assertEqual(
                        sum(token["total_bits"] for token in trace["tokens"]),
                        trace["bitstream_bits"],
                    )
                    self.assertEqual(trace["bitstream_bytes"], (trace["bitstream_bits"] + 7) // 8)
                    for token in trace["tokens"]:
                        if token["kind"] == "store":
                            # Verbatim blocks intentionally have no code words: bytes go straight to the stream.
                            self.assertEqual(token["fields"], [])
                            self.assertEqual(token["total_bits"], token["byte_length"] * 8)
                        else:
                            self.assertEqual(
                                sum(field["width"] for field in token["fields"]),
                                token["total_bits"],
                            )
                            self.assertTrue(all(set(field["bits"]) <= {"0", "1"} for field in token["fields"]))

    def test_sample_method_choices_cover_all_four_looms(self) -> None:
        methods = {
            sample["id"]: [block["method"] for block in sample["blocks"]]
            for sample in self.payload["samples"]
        }
        self.assertEqual(methods["source"], ["LZ", "LZ", "LZ"])
        self.assertEqual(methods["prose"], ["LZ", "LZ", "LZ"])
        self.assertEqual(methods["base64"], ["HUFF", "HUFF"])
        self.assertEqual(methods["runs"], ["RLE"])
        self.assertEqual(methods["noise"], ["STORE", "STORE"])

    def test_noise_stays_honestly_verbatim_without_a_codebook(self) -> None:
        noise = self.payload["samples"][-1]
        self.assertGreater(noise["compressed_size"], noise["original_size"])
        self.assertEqual(noise["saved"], -18)
        for trace in noise["traces"]:
            self.assertEqual(trace["method"], "STORE")
            self.assertEqual(trace["table_size"], 0)
            self.assertEqual(len(trace["tokens"]), 1)


if __name__ == "__main__":
    unittest.main()
